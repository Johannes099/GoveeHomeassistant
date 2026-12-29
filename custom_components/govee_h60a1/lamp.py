"""The lamp's state, and the queue that turns many small changes into few commands."""

import asyncio
import logging
import time
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field, replace
from datetime import timedelta
from typing import Any

from homeassistant.core import CALLBACK_TYPE, HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.event import async_call_later, async_track_time_interval
from homeassistant.util.color import color_temperature_to_rgb

from . import protocol
from .ble import BleError, BleLink
from .cloud import CloudError, CloudLamp
from .const import (
    ALL_ZONES,
    DOMAIN,
    MAX_KELVIN,
    MIN_KELVIN,
    MIN_KELVIN_NEW_HARDWARE,
    NEW_HARDWARE,
    PANEL_ZONE,
    ZONE_COUNT,
)
from .effects import KINDS, SNAPSHOT, InvalidItem, Item, Library, check
from .lan import LanLamp
from .protocol import Rgb

_LOGGER = logging.getLogger(__name__)

BLACK: Rgb = (0, 0, 0)
WHITE: Rgb = (255, 255, 255)
# Home Assistant switches the lights of a scene one by one; this is long enough to catch them all.
COLLECT = 0.02
CONNECT_WAIT = 10.0
READ_BACK = 1.0
POLL = timedelta(seconds=10)
CLOUD_POLL_EVERY = 6  # one in this many polls, as Govee allows 10,000 requests a day
SETTLE = 4.0  # answers from the LAN and the cloud lag behind for this long


def preview(kelvin: int) -> Rgb:
    """How a white temperature looks as a colour."""
    red, green, blue = color_temperature_to_rgb(kelvin)
    return round(red), round(green), round(blue)


@dataclass(frozen=True)
class Look:
    """A colour, or a white temperature."""

    rgb: Rgb
    kelvin: int | None = None

    @classmethod
    def white(cls, kelvin: int) -> Look:
        """A white temperature."""
        return cls(preview(kelvin), kelvin)


OFF = Look(BLACK)


@dataclass
class Zone:
    """What one zone shows."""

    look: Look = field(default_factory=lambda: Look(WHITE))
    brightness: int = 100
    last: Look = field(default_factory=lambda: Look(WHITE))
    muted: bool = False  # the Govee app switched it off with brightness 0, so a colour alone would not light it

    @property
    def lit(self) -> bool:
        """Whether light comes out while the lamp is on."""
        return self.look.rgb != BLACK

    def show(self, look: Look) -> None:
        """Change the colour and remember the last one that was not black."""
        self.look = look
        if self.lit:
            self.last = look


@dataclass
class Batch:
    """Changes that have not been sent yet. A newer one replaces an older one of its kind."""

    power: bool | None = None
    brightness: int | None = None
    whole: Look | None = None
    zones: dict[int, Look] = field(default_factory=dict)
    implied: set[int] = field(default_factory=set)  # zones that nobody asked for by name
    levels: dict[int, int] = field(default_factory=dict)

    def __bool__(self) -> bool:
        return self != Batch()


def _groups[T](values: dict[int, T]) -> list[tuple[T, list[int]]]:
    """Zones that get the same value."""
    groups: dict[T, list[int]] = {}
    for zone, value in values.items():
        groups.setdefault(value, []).append(zone)
    return list(groups.items())


class Lamp:
    """One H60A1."""

    def __init__(self, hass: HomeAssistant) -> None:
        """Start without any way to reach the lamp; setup adds them."""
        self.hass = hass
        self.ble: BleLink | None = None
        self.lan: LanLamp | None = None
        self.cloud: CloudLamp | None = None

        self.on = False
        self.known = False
        self.brightness = 100
        self.look = Look(WHITE)
        self.zones = [Zone() for _ in range(ZONE_COUNT)]
        self.firmware: str | None = None
        self.hardware: str | None = None
        self.library: Library | None = None
        self.reports: list[str] = []
        self.last_route: str | None = None
        self.last_duration: float | None = None

        self._listeners: set[Callable[[], None]] = set()
        self._batch = Batch()
        self._waiters: list[asyncio.Future[None]] = []
        self._task: asyncio.Task[None] | None = None
        self._sending = False
        self._changed_at = float("-inf")
        self._changes = 0
        self._lan_look: Look | None = None
        self._lan_seen = float("-inf")
        self._cloud_ok = False
        self._polls = 0
        self._cancel_read: CALLBACK_TYPE | None = None
        self._cancel: list[CALLBACK_TYPE] = []

    # Setup

    def start(self) -> None:
        """Connect and follow the state."""
        self._cancel.append(async_track_time_interval(self.hass, self._poll, POLL))
        if self.lan:
            self._cancel.append(self.lan.hub.listen(self.lan.host, self._lan_status))
            self.lan.ask()
        if self.ble:
            self.ble.start()

    async def stop(self) -> None:
        """Close everything."""
        for cancel in self._cancel:
            cancel()
        self._cancel.clear()
        if self._cancel_read:
            self._cancel_read()
            self._cancel_read = None
        if self._task:
            self._task.cancel()
            await asyncio.gather(self._task, return_exceptions=True)
        for waiter in self._waiters:
            waiter.cancel()
        if self.ble:
            await self.ble.stop()

    @callback
    def listen(self, listener: Callable[[], None]) -> CALLBACK_TYPE:
        """Call `listener` after every change of the state."""
        self._listeners.add(listener)
        return lambda: self._listeners.discard(listener)

    @callback
    def _notify(self) -> None:
        for listener in list(self._listeners):
            listener()

    @property
    def available(self) -> bool:
        """Whether a command has a way to the lamp."""
        if self.ble and self.ble.connected:
            return True
        if self.lan:
            # Without port 4002 nothing can say whether the lamp is there.
            if not self.lan.hub.receives:
                return True
            if time.monotonic() - self._lan_seen < 3.5 * POLL.total_seconds():
                return True
        return self._cloud_ok

    @property
    def zones_available(self) -> bool:
        """Whether ring segments can be set."""
        return bool(self.ble and self.ble.connected) or (self.cloud is not None and self.available)

    @property
    def panel_available(self) -> bool:
        """Only Bluetooth can set the panel apart from the ring."""
        return bool(self.ble and self.ble.connected)

    @property
    def min_kelvin(self) -> int:
        """The warmest white that this lamp takes."""
        try:
            version = tuple(int(part) for part in (self.hardware or "").split("."))
        except ValueError:
            return MIN_KELVIN
        return MIN_KELVIN_NEW_HARDWARE if version >= NEW_HARDWARE else MIN_KELVIN

    def limit(self, kelvin: int) -> int:
        """The lamp switches off when it is asked for a white outside its range."""
        return max(self.min_kelvin, min(kelvin, MAX_KELVIN))

    # Commands

    async def turn_on(self, *, look: Look | None = None, brightness: int | None = None) -> None:
        """Switch on the whole lamp, with a new look if there is one."""
        batch = self._batch
        if look is None and not any(zone.lit for zone in self.zones):
            look = self.look  # it was switched off zone by zone and would stay dark
        if look is not None:
            batch.whole = look
            for zone in batch.implied:
                batch.zones.pop(zone, None)
            batch.implied.clear()
            self.look = look
            for index, zone in enumerate(self.zones):
                if index not in batch.zones:
                    zone.show(look)
                    # The whole lamp gets one look, also after a snapshot that dimmed the ring.
                    if self.panel_available and zone.brightness != 100 and index not in batch.levels:
                        batch.levels[index] = zone.brightness = 100
        if brightness is not None:
            batch.brightness = self.brightness = brightness
        batch.power = self.on = True
        await self._send()

    async def turn_off(self) -> None:
        """Switch off the whole lamp."""
        self._batch.power = self.on = False
        await self._send()

    async def set_zones(
        self, indexes: Iterable[int], *, look: Look | None = None, brightness: int | None = None
    ) -> None:
        """Switch on some zones and leave the others as they are."""
        batch, indexes = self._batch, set(indexes)
        if not self.on:
            # Only these zones may come on, not what the lamp showed before.
            for index in self._reachable() - indexes:
                if index not in batch.zones or index in batch.implied:
                    batch.zones[index] = OFF
                    batch.implied.add(index)
                    self.zones[index].show(OFF)
            batch.power = self.on = True
        for index in indexes:
            zone = self.zones[index]
            batch.zones[index] = new = look or (zone.look if zone.lit else zone.last)
            batch.implied.discard(index)
            zone.show(new)
            if brightness is not None:
                batch.levels[index] = zone.brightness = brightness
        await self._send()

    async def clear_zones(self, indexes: Iterable[int]) -> None:
        """Make some zones dark. The lamp goes off with the last one."""
        batch = self._batch
        for index in set(indexes):
            batch.zones[index] = OFF
            batch.implied.discard(index)
            self.zones[index].show(OFF)
        if self.on and not any(zone.lit for zone in self.zones):
            batch.power = self.on = False
        await self._send()

    # Saved looks

    def snapshot(self) -> dict[str, Any]:
        """What the lamp shows, in the form that is stored. Dark zones are all alike."""
        zones = self.zones
        if (white := zones[PANEL_ZONE]).look.kelvin is not None:
            # The ring stays dark next to the white panel, whatever colour the lamp reports for it.
            zones = [replace(zone, look=white.look) for zone in zones]
        return {
            "brightness": self.brightness,
            "zones": [
                {"rgb": list(zone.look.rgb), "kelvin": zone.look.kelvin, "brightness": zone.brightness}
                if zone.lit
                else {"rgb": list(BLACK), "kelvin": None, "brightness": 100}
                for zone in zones
            ],
        }

    async def show_snapshot(self, data: dict[str, Any], *, only_changes: bool = False) -> None:
        """Show a stored look. While somebody paints, only what is new has to be sent."""
        only_changes = only_changes and self.on
        if not only_changes:
            self._batch = Batch()
        batch = self._batch  # while painting, what still waits belongs to the same picture
        batch.power = True
        looks = [
            Look(tuple(zone["rgb"]), None if zone["kelvin"] is None else self.limit(zone["kelvin"]))
            for zone in data["zones"]
        ]
        panel = looks[PANEL_ZONE]
        if panel.kelvin is not None:
            looks = [panel] * len(looks)
            if not only_changes or self.zones[PANEL_ZONE].look != panel:
                batch.whole = panel
                batch.zones.clear()
        for index, (zone, look) in enumerate(zip(self.zones, looks, strict=True)):
            level = data["zones"][index]["brightness"]
            if panel.kelvin is None and (not only_changes or zone.look != look):
                batch.zones[index] = look
                batch.implied.discard(index)
            if look != OFF and (not only_changes or zone.brightness != level):
                batch.levels[index] = zone.brightness = level
            zone.show(look)
        if not only_changes or self.brightness != data["brightness"]:
            batch.brightness = self.brightness = data["brightness"]
        if panel != OFF:
            self.look = panel
        self.on = True
        await self._send()

    @property
    def effects(self) -> list[str]:
        """What can be chosen as an effect."""
        return [item["name"] for item in self.library.items] if self.library else []

    @property
    def effect(self) -> str | None:
        """The saved look that the lamp shows, also when the Govee app set it."""
        if not self.library or not self.on:
            return None
        shown = self.snapshot()
        return next(
            (item["name"] for item in self.library.items if item["kind"] == SNAPSHOT and item["data"] == shown), None
        )

    async def start_effect(self, name: str) -> None:
        """Show a saved look by its name."""
        if not self.library or (item := self.library.find(name)) is None:
            raise HomeAssistantError(f"The lamp has no effect named {name}")
        await self.apply_item(item["id"])

    async def apply_item(self, item_id: str) -> None:
        """Show a saved look."""
        if not self.library or (item := self.library.get(item_id)) is None:
            raise InvalidItem("not_found")
        await KINDS[item["kind"]].apply(self, check(self, item["kind"], item["data"]))

    async def save_item(self, name: str, kind: str, data: dict[str, Any], item_id: str | None) -> Item:
        """Store a look and offer it as an effect."""
        if not self.library:
            raise InvalidItem("needs_bluetooth")
        item = await self.library.save(name, kind, data, item_id)
        self._notify()
        return item

    async def delete_item(self, item_id: str) -> None:
        """Forget a look."""
        if self.library:
            await self.library.delete(item_id)
            self._notify()

    @callback
    def refresh(self) -> None:
        """Read the lamp soon."""
        self._schedule_read(0)

    def _reachable(self) -> set[int]:
        """The cloud knows the ring only."""
        zones = set(ALL_ZONES)
        return zones if self.ble else zones - {PANEL_ZONE}

    async def _send(self) -> None:
        """Show the change at once, and return when the lamp has it."""
        self._touch()
        self._notify()
        waiter: asyncio.Future[None] = self.hass.loop.create_future()
        self._waiters.append(waiter)
        if self._task is None or self._task.done():
            self._task = self.hass.async_create_background_task(self._work(), f"{DOMAIN} send")
        await waiter

    def _touch(self) -> None:
        self._changed_at = time.monotonic()
        self._changes += 1

    async def _work(self) -> None:
        """Send until nothing is left. What arrives meanwhile goes into the next batch, so a slider cannot pile up."""
        while self._batch:
            await asyncio.sleep(COLLECT)
            batch, self._batch = self._batch, Batch()
            waiters, self._waiters = self._waiters, []
            started = time.monotonic()
            self._sending = True
            error: Exception | None = None
            try:
                self.last_route = await self._deliver(batch)
                self.last_duration = time.monotonic() - started
            except (BleError, CloudError) as err:
                error = HomeAssistantError(f"The lamp did not take the command: {err}")
            except Exception as err:
                error = err
            finally:
                self._sending = False
                self._touch()
                for waiter in waiters:
                    if waiter.done():
                        continue
                    if error:
                        waiter.set_exception(error)
                    else:
                        waiter.set_result(None)
            self._schedule_read()

    async def _deliver(self, batch: Batch) -> str:
        """Take the fastest way that works, and say which one it was."""
        failure: BleError | None = None
        elsewhere = self._works_elsewhere(batch)
        if self.ble and (self.ble.connected or (not elsewhere and await self.ble.wait_connected(CONNECT_WAIT))):
            try:
                await self._deliver_ble(self.ble, batch)
                return "bluetooth"
            except BleError as err:
                failure = err
        if not elsewhere:
            raise failure or BleError((self.ble and self.ble.last_error) or "this needs Bluetooth or a Govee API key")
        needs_cloud = await self._deliver_whole(batch)
        if batch.zones or batch.levels:
            assert self.cloud
            await self._deliver_zones(self.cloud, batch)
            needs_cloud = True
        return "cloud" if needs_cloud else "lan"

    def _works_elsewhere(self, batch: Batch) -> bool:
        """Whether the batch can go without Bluetooth."""
        named = (set(batch.zones) - batch.implied) | set(batch.levels)
        if PANEL_ZONE in named:
            return False
        return self.cloud is not None or (self.lan is not None and not named)

    async def _deliver_ble(self, ble: BleLink, batch: Batch) -> None:
        looks = dict.fromkeys(ALL_ZONES, batch.whole) if batch.whole else {}
        looks |= batch.zones
        # A colour switches the lamp on. What stays dark and the brightness go first, so that nothing flashes up.
        if dark := [zone for zone, look in looks.items() if look == OFF]:
            await ble.request(protocol.zone_rgb(dark, BLACK))
        if batch.brightness is not None:
            await ble.request(protocol.brightness(batch.brightness))
        muted = [zone for zone, look in looks.items() if look and look != OFF and self.zones[zone].muted]
        levels = {zone: self.zones[zone].brightness for zone in muted} | batch.levels
        for level, zones in _groups(levels):
            await ble.request(protocol.zone_brightness(zones, level))
            for zone in zones:
                self.zones[zone].muted = False
        for look, zones in _groups({zone: look for zone, look in looks.items() if look and look != OFF}):
            if look.kelvin is not None:
                await ble.request(protocol.zone_kelvin(zones, look.kelvin, look.rgb))
            else:
                await ble.request(protocol.zone_rgb(zones, look.rgb))
        if batch.power is not None:
            await ble.request(protocol.power(batch.power))

    async def _deliver_whole(self, batch: Batch) -> bool:
        """What concerns the whole lamp. Say whether the cloud was needed."""
        way = self.lan or self.cloud
        assert way
        if batch.power is not None:
            await _maybe(way.power(batch.power))
        if batch.power is False:
            return way is self.cloud
        if batch.whole is not None:
            if batch.whole.kelvin is not None:
                await _maybe(way.white(batch.whole.kelvin))
            else:
                await _maybe(way.colour(batch.whole.rgb))
        if batch.brightness is not None:
            await _maybe(way.brightness(batch.brightness))
        return way is self.cloud

    async def _deliver_zones(self, cloud: CloudLamp, batch: Batch) -> None:
        if batch.power is False:
            return  # a colour would switch the lamp on again
        looks = {zone: look for zone, look in batch.zones.items() if zone != PANEL_ZONE}
        await asyncio.gather(*(cloud.segment_colour(zones, look.rgb) for look, zones in _groups(looks)))
        await asyncio.gather(*(cloud.segment_brightness(zones, level) for level, zones in _groups(batch.levels)))

    # State

    @callback
    def ble_connection(self, connected: bool) -> None:
        """Read everything after a connect."""
        if connected:
            self._schedule_read(0)
        self._notify()

    @callback
    def ble_frame(self, frame: bytes) -> None:
        """Follow what the lamp says, also when nobody asked: 0xEE frames are its own reports."""
        if self._unsettled(0.5):
            return
        on, level = self.on, self.brightness
        if frame[:2] == b"\xaa\x01":
            on = bool(frame[2] & 1)
        elif frame[:2] == b"\xee\x30":
            on = bool(frame[3] & 1)
        elif frame[:2] in (b"\xaa\x04", b"\xee\x20"):
            level = max(1, min(frame[2], 100))
        else:
            return
        if (on, level, True) != (self.on, self.brightness, self.known):
            self.on, self.brightness, self.known = on, level, True
            self._notify()

    def _unsettled(self, seconds: float) -> bool:
        """Whether a change is on its way or too fresh for reports to be right."""
        return bool(self._batch) or self._sending or time.monotonic() - self._changed_at < seconds

    @callback
    def _schedule_read(self, delay: float = READ_BACK) -> None:
        if self._cancel_read:
            self._cancel_read()

        async def run(_now: Any) -> None:
            self._cancel_read = None
            await self._read()

        self._cancel_read = async_call_later(self.hass, delay, run)

    async def _poll(self, _now: Any) -> None:
        self._polls += 1
        await self._read()

    async def _read(self) -> None:
        """Ask the lamp for its state, the fastest way that works."""
        if self.ble and self.ble.connected:
            try:
                await self._read_ble(self.ble)
            except BleError as err:
                _LOGGER.debug("Reading the state failed: %s", err)
            return
        if self.lan:
            self.lan.ask()
            if self.lan.hub.receives:
                self._notify()  # the lamp may have become unavailable
                return
        if self.cloud and (not self._cloud_ok or self._polls % CLOUD_POLL_EVERY == 0):
            await self._read_cloud(self.cloud)

    async def _read_ble(self, ble: BleLink) -> None:
        if self.hardware is None:
            self.firmware = protocol.parse_version((await ble.request(protocol.QUERY_FIRMWARE))[2:-1])
            self.hardware = protocol.parse_version((await ble.request(protocol.QUERY_HARDWARE))[3:-1])
        changes = self._changes
        await ble.request(protocol.QUERY_POWER)
        await ble.request(protocol.QUERY_BRIGHTNESS)
        mode = await ble.request(protocol.QUERY_MODE)
        pages = [await ble.request(protocol.query_segments(page)) for page in range(1, protocol.SEGMENT_PAGES + 1)]
        self.reports = [page.hex(" ") for page in (mode, *pages)]
        kelvin = protocol.parse_kelvin(mode)
        reports = [report for page in pages for report in protocol.parse_segments(page)]
        # A change during the read makes it worthless; while a scene runs, the zones say nothing.
        if changes != self._changes or kelvin is None:
            return
        has_levels = any(report.brightness for report in reports)
        for report in reports:
            zone = self.zones[report.zone]
            look = Look(report.rgb, kelvin if report.zone == PANEL_ZONE and kelvin else None)
            zone.muted = has_levels and not report.brightness
            if look.rgb == BLACK or zone.muted:
                look = OFF  # a zone can be dark and still report its colour
            if look != zone.look:
                zone.show(look)
            if report.brightness:
                zone.brightness = min(report.brightness, 100)
        panel = self.zones[PANEL_ZONE]
        if kelvin and self.look.kelvin != kelvin:
            self.look = Look.white(kelvin)
        elif not kelvin and panel.lit and panel.look.kelvin is None:
            self.look = panel.look
        self.known = True
        self._notify()

    @callback
    def _lan_status(self, _host: str, status: dict[str, Any]) -> None:
        self._lan_seen = time.monotonic()
        if (self.ble and self.ble.connected) or self._unsettled(READ_BACK * 0.5):
            return
        colour = status.get("color") or {}
        self._whole_status(
            on=bool(status.get("onOff")),
            brightness=status.get("brightness"),
            rgb=(colour.get("r", 0), colour.get("g", 0), colour.get("b", 0)),
            kelvin=status.get("colorTemInKelvin"),
        )

    async def _read_cloud(self, cloud: CloudLamp) -> None:
        changes = self._changes
        try:
            state = await cloud.state()
        except CloudError as err:
            _LOGGER.debug("Reading the state failed: %s", err)
            if self._cloud_ok:
                self._cloud_ok = False
                self._notify()
            return
        self._cloud_ok = state.get("online") is not False
        if changes == self._changes and not self._unsettled(SETTLE) and state.get("powerSwitch") is not None:
            self._whole_status(
                on=bool(state["powerSwitch"]),
                brightness=state.get("brightness"),
                rgb=tuple(int(state.get("colorRgb") or 0).to_bytes(3, "big")),  # type: ignore[arg-type]
                kelvin=state.get("colorTemperatureK"),
            )
        self._notify()

    @callback
    def _whole_status(self, *, on: bool, brightness: int | None, rgb: Rgb, kelvin: int | None) -> None:
        """The LAN and the cloud say one colour for the whole lamp, and nothing about its zones."""
        self.on, self.known = on, True
        if brightness:
            self.brightness = max(1, min(int(brightness), 100))
        look = Look.white(int(kelvin)) if kelvin else Look(rgb)
        # Take over a colour only when it is new, so that it does not wipe out the segments.
        previous, self._lan_look = self._lan_look, look
        if look.rgb != BLACK and look not in (previous, self.look) and not self._unsettled(SETTLE):
            self.look = look
            if previous is not None or not any(zone.look != Zone().look for zone in self.zones):
                for zone in self.zones:
                    zone.show(look)
        self._notify()

    def diagnostics(self) -> dict[str, Any]:
        """The state for a problem report."""
        return {
            "on": self.on,
            "brightness": self.brightness,
            "kelvin": self.look.kelvin,
            "rgb": self.look.rgb,
            "zones": [{"rgb": zone.look.rgb, "brightness": zone.brightness} for zone in self.zones],
            "reports": self.reports,
            "firmware": self.firmware,
            "hardware": self.hardware,
            "bluetooth": self.ble
            and {"connected": self.ble.connected, "encryption": self.ble.encryption, "error": self.ble.last_error},
            "lan": self.lan and {"receives": self.lan.hub.receives, "answered": self._lan_seen > 0},
            "cloud": self.cloud and {"ok": self._cloud_ok},
            "last_command": {"route": self.last_route, "seconds": self.last_duration},
        }


async def _maybe(result: Any) -> None:
    """The LAN sends at once, the cloud has to be awaited."""
    if asyncio.iscoroutine(result):
        await result
