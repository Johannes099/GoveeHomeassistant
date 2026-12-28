"""Govee's LAN API: whole lamp only, the H60A1 ignores segment commands there."""

import asyncio
import json
import logging
import socket
from collections.abc import Callable
from contextlib import suppress
from typing import Any

from homeassistant.core import HomeAssistant, callback
from homeassistant.util.hass_dict import HassKey

from .const import DOMAIN, MODEL
from .protocol import Rgb

_LOGGER = logging.getLogger(__name__)

MULTICAST = "239.255.255.250"
SCAN_PORT = 4001
LISTEN_PORT = 4002
COMMAND_PORT = 4003

type Listener = Callable[[str, dict[str, Any]], None]


class LanHub(asyncio.DatagramProtocol):
    """One socket for all lamps, because answers always go to port 4002."""

    def __init__(self) -> None:
        """Start without a socket."""
        self._transport: asyncio.DatagramTransport | None = None
        self._listeners: dict[str, Listener] = {}
        self._found: dict[str, dict[str, Any]] = {}
        self.receives = False

    async def open(self) -> None:
        """Listen on port 4002. When another integration has it, only sending works."""
        loop = asyncio.get_running_loop()
        try:
            await loop.create_datagram_endpoint(lambda: self, local_addr=("0.0.0.0", LISTEN_PORT))
            self.receives = True
        except OSError as err:
            _LOGGER.info("Port %s is in use (%s): LAN commands work, but not the state", LISTEN_PORT, err)
            await loop.create_datagram_endpoint(lambda: self, local_addr=("0.0.0.0", 0))

    def close(self) -> None:
        """Close the socket."""
        if self._transport:
            self._transport.close()

    def connection_made(self, transport: asyncio.DatagramTransport) -> None:  # type: ignore[override]
        """Keep the socket."""
        self._transport = transport

    def datagram_received(self, data: bytes, addr: tuple[str, int]) -> None:
        """Hand an answer to the lamp that it is from."""
        try:
            message = json.loads(data)["msg"]
            command, content = message["cmd"], message["data"]
        except ValueError, KeyError, TypeError:
            return
        if not isinstance(content, dict):
            return
        if command == "scan" and content.get("sku") == MODEL:
            self._found[addr[0]] = content
        elif command == "devStatus" and (listener := self._listeners.get(addr[0])):
            listener(addr[0], content)

    def error_received(self, exc: Exception) -> None:
        """Ignore ICMP errors: the lamp is off."""
        _LOGGER.debug("LAN: %s", exc)

    @callback
    def listen(self, host: str, listener: Listener) -> Callable[[], None]:
        """Pass on the state of the lamp at `host`."""
        self._listeners[host] = listener

        def stop() -> None:
            self._listeners.pop(host, None)

        return stop

    def send(self, host: str, command: str, data: dict[str, Any], port: int = COMMAND_PORT) -> None:
        """Send one message; there is no acknowledgement."""
        if self._transport is None or self._transport.is_closing():
            return
        payload = json.dumps({"msg": {"cmd": command, "data": data}}, separators=(",", ":"))
        self._transport.sendto(payload.encode(), (host, port))

    async def discover(self, wait: float = 2.0) -> dict[str, dict[str, Any]]:
        """Find H60A1 lamps that have LAN control switched on, by address."""
        if not self.receives or self._transport is None:
            return {}
        self._found.clear()
        sock = self._transport.get_extra_info("socket")
        with suppress(OSError):
            sock.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_TTL, 2)
        self.send(MULTICAST, "scan", {"account_topic": "reserve"}, SCAN_PORT)
        await asyncio.sleep(wait)
        return dict(self._found)


_HUB: HassKey[asyncio.Task[LanHub]] = HassKey(f"{DOMAIN}_lan")


async def async_get_hub(hass: HomeAssistant) -> LanHub:
    """The shared socket, opened on first use and kept until Home Assistant stops."""

    async def create() -> LanHub:
        hub = LanHub()
        await hub.open()
        hass.bus.async_listen_once("homeassistant_stop", lambda _event: hass.loop.call_soon_threadsafe(hub.close))
        return hub

    if (task := hass.data.get(_HUB)) is None or (task.done() and task.exception()):
        task = hass.data[_HUB] = hass.async_create_task(create())
    return await asyncio.shield(task)


class LanLamp:
    """One lamp on the LAN."""

    def __init__(self, hub: LanHub, host: str) -> None:
        """Remember where the lamp is."""
        self.hub = hub
        self.host = host

    def power(self, on: bool) -> None:
        """Switch the lamp."""
        self.hub.send(self.host, "turn", {"value": int(on)})

    def brightness(self, percent: int) -> None:
        """Set the brightness."""
        self.hub.send(self.host, "brightness", {"value": percent})

    def colour(self, rgb: Rgb) -> None:
        """Set one colour everywhere."""
        red, green, blue = rgb
        self.hub.send(self.host, "colorwc", {"color": {"r": red, "g": green, "b": blue}, "colorTemInKelvin": 0})

    def white(self, kelvin: int) -> None:
        """Set a white temperature."""
        self.hub.send(self.host, "colorwc", {"color": {"r": 0, "g": 0, "b": 0}, "colorTemInKelvin": kelvin})

    def ask(self) -> None:
        """Ask for the state."""
        self.hub.send(self.host, "devStatus", {})
