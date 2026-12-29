"""A Bluetooth connection to the lamp that stays open, so that a command does not wait for a connect."""

import asyncio
import logging
from collections.abc import Callable, Iterable, Sequence

from bleak import BleakClient
from bleak.backends.characteristic import BleakGATTCharacteristic
from bleak.exc import BleakError
from bleak_retry_connector import (
    BleakClientWithServiceCache,
    close_stale_connections_by_address,
    establish_connection,
)
from homeassistant.components import bluetooth
from homeassistant.const import EVENT_HOMEASSISTANT_STOP
from homeassistant.core import CALLBACK_TYPE, Event, HomeAssistant, callback

from . import protocol
from .crypto import (
    CryptoError,
    PlainSession,
    Session,
    V1Session,
    V2Handshake,
    advertises_encryption,
    marker_version,
    v1_reply,
    v1_request,
)
from .lab import Effect

_LOGGER = logging.getLogger(__name__)

NOTIFY_UUID = "00010203-0405-0607-0809-0a0b0c0d2b10"
WRITE_UUID = "00010203-0405-0607-0809-0a0b0c0d2b11"
MARKER_UUID = "00010203-0405-0607-0809-0a0b0c0d2b12"

HANDSHAKE_TIMEOUT = 6.0
REPLY_TIMEOUT = 1.5
UPLOAD_TIMEOUT = 3.0
ATTEMPTS = 2
KEEPALIVE_INTERVAL = 2.0  # the lamp ends a connection on which nothing happens
FIRST_RETRY = 1.0
LAST_RETRY = 60.0


class BleError(Exception):
    """The lamp could not be reached over Bluetooth."""


class BleLink:
    """Keep one connection open and run one request at a time on it."""

    def __init__(
        self,
        hass: HomeAssistant,
        address: str,
        on_frame: Callable[[bytes], None],
        on_connection: Callable[[bool], None],
    ) -> None:
        """Prepare the link; `start` opens it."""
        self._hass = hass
        self.address = address
        self._on_frame = on_frame
        self._on_connection = on_connection
        self._client: BleakClient | None = None
        self._session: Session | None = None
        self._handshake: Callable[[bytes], None] | None = None
        self._lock = asyncio.Lock()
        self._request: bytes | None = None
        self._reply: asyncio.Future[bytes] | None = None
        self._ready = asyncio.Event()
        self._lost = asyncio.Event()
        self._seen = asyncio.Event()
        self._task: asyncio.Task[None] | None = None
        self._unsubscribe: CALLBACK_TYPE | None = None
        self._unsubscribe_stop: CALLBACK_TYPE | None = None
        self._warned = False
        self._encrypted = False
        self.encryption = 0
        self.last_error: str | None = None

    @property
    def connected(self) -> bool:
        """Whether commands can be sent right now."""
        return self._ready.is_set()

    def start(self) -> None:
        """Connect in the background and stay connected."""
        self._unsubscribe = bluetooth.async_register_callback(
            self._hass,
            self._advertised,
            bluetooth.BluetoothCallbackMatcher(address=self.address, connectable=True),
            bluetooth.BluetoothScanningMode.ACTIVE,
        )
        # Entries are not unloaded when Home Assistant stops. A connection that stays open in the Bluetooth
        # system keeps the lamp from advertising, and nobody finds it after the restart.
        self._unsubscribe_stop = self._hass.bus.async_listen_once(EVENT_HOMEASSISTANT_STOP, self._hass_stops)
        self._task = self._hass.async_create_background_task(self._run(), f"govee_h60a1 {self.address}")

    async def _hass_stops(self, _event: Event) -> None:
        self._unsubscribe_stop = None
        await self.stop()

    async def stop(self) -> None:
        """Close the connection for good."""
        if self._unsubscribe_stop:
            self._unsubscribe_stop()
            self._unsubscribe_stop = None
        if self._unsubscribe:
            self._unsubscribe()
            self._unsubscribe = None
        if self._task:
            self._task.cancel()
            await asyncio.gather(self._task, return_exceptions=True)
            self._task = None

    async def wait_connected(self, timeout: float) -> bool:
        """Wait for the connection, for example just after a restart."""
        self._seen.set()
        try:
            async with asyncio.timeout(timeout):
                await self._ready.wait()
        except TimeoutError:
            return False
        return True

    @callback
    def _advertised(self, info: bluetooth.BluetoothServiceInfoBleak, _change: bluetooth.BluetoothChange) -> None:
        self._encrypted = advertises_encryption(info.manufacturer_data)
        self._seen.set()

    async def _run(self) -> None:
        retry = FIRST_RETRY
        while True:
            self._seen.clear()
            self._lost.clear()
            announced = False
            try:
                await self._connect()
                self.last_error = None
                self._warned = False
                retry = FIRST_RETRY
                self._ready.set()
                announced = True
                self._on_connection(True)
                await self._keep_alive()
            except (BleError, BleakError, CryptoError, TimeoutError) as err:
                self.last_error = str(err) or type(err).__name__
                _LOGGER.debug("%s: %s", self.address, self.last_error)
            except Exception as err:
                # Whatever the Bluetooth system comes up with, the next attempt has to happen.
                self.last_error = f"{type(err).__name__}: {err}"
                _LOGGER.exception("%s: unexpected error", self.address)
            finally:
                await self._disconnect()
                if announced:  # _ready is already cleared when the lamp ended the connection
                    self._on_connection(False)
            if retry >= LAST_RETRY and not self._warned:
                self._warned = True
                _LOGGER.warning("No Bluetooth connection to %s, still trying: %s", self.address, self.last_error)
            # An advertisement means that the lamp is back, so it ends the wait early.
            await asyncio.sleep(FIRST_RETRY)
            try:
                async with asyncio.timeout(retry):
                    await self._seen.wait()
            except TimeoutError:
                pass
            retry = min(retry * 2, LAST_RETRY)

    async def _connect(self) -> None:
        # Left over from a Home Assistant that did not end cleanly.
        await close_stale_connections_by_address(self.address)
        device = bluetooth.async_ble_device_from_address(self._hass, self.address, connectable=True)
        if device is None:
            if bluetooth.async_address_present(self._hass, self.address, connectable=False):
                raise BleError(
                    "the lamp is in range, but only of devices that cannot connect to it, such as a Shelly. "
                    "It needs an ESPHome Bluetooth proxy or a Bluetooth adapter nearby"
                )
            raise BleError("no Bluetooth adapter or ESPHome Bluetooth proxy sees the lamp")
        if info := bluetooth.async_last_service_info(self._hass, self.address, connectable=True):
            self._encrypted = advertises_encryption(info.manufacturer_data)
        client = await establish_connection(
            BleakClientWithServiceCache, device, self.address, disconnected_callback=self._disconnected
        )
        self._client = client
        writer = client.services.get_characteristic(WRITE_UUID)
        if writer is None or client.services.get_characteristic(NOTIFY_UUID) is None:
            await client.clear_cache()
            raise BleError("the lamp does not offer the Govee service")
        version = 0
        if client.services.get_characteristic(MARKER_UUID) is not None:
            async with asyncio.timeout(HANDSHAKE_TIMEOUT):
                version = marker_version(bytes(await client.read_gatt_char(MARKER_UUID)))
        self.encryption = version or int(self._encrypted)
        await client.start_notify(NOTIFY_UUID, self._notified)
        if self.encryption == 1:
            await self._open_v1(client)
        elif self.encryption == 2:
            await self._open_v2(client, writer)
        else:
            self._session = PlainSession()
        if self._lost.is_set():
            raise BleError("the lamp ended the connection")

    async def _open_v1(self, client: BleakClient) -> None:
        key = await self._shake(client, [v1_request(1)], lambda packet: v1_reply(packet, 1))
        await self._shake(client, [v1_request(2)], lambda packet: v1_reply(packet, 2))
        self._session = V1Session(key)

    async def _open_v2(self, client: BleakClient, writer: BleakGATTCharacteristic) -> None:
        handshake = V2Handshake(writer.max_write_without_response_size)
        self._session = await self._shake(client, handshake.request, handshake.feed)

    async def _shake[T](self, client: BleakClient, packets: Iterable[bytes], read: Callable[[bytes], T | None]) -> T:
        """Send a handshake step and return what `read` makes of the reply."""
        done: asyncio.Future[T] = self._hass.loop.create_future()

        def receive(packet: bytes) -> None:
            if done.done():
                return
            try:
                if (result := read(packet)) is not None:
                    done.set_result(result)
            except CryptoError as err:
                done.set_exception(err)

        self._handshake = receive
        try:
            async with asyncio.timeout(HANDSHAKE_TIMEOUT):
                for packet in packets:
                    await client.write_gatt_char(WRITE_UUID, packet, response=False)
                return await done
        except TimeoutError as err:
            raise BleError("the lamp did not answer the handshake") from err
        finally:
            self._handshake = None

    async def _keep_alive(self) -> None:
        while not self._lost.is_set():
            try:
                async with asyncio.timeout(KEEPALIVE_INTERVAL):
                    await self._lost.wait()
            except TimeoutError:
                await self.request(protocol.QUERY_POWER)
        raise BleError("the lamp ended the connection")

    async def _disconnect(self) -> None:
        self._ready.clear()
        self._session = None
        if self._reply and not self._reply.done():
            self._reply.set_exception(BleError("the connection was lost"))
        client, self._client = self._client, None
        if client is not None:
            try:
                async with asyncio.timeout(10):
                    await client.disconnect()
            except (BleakError, TimeoutError) as err:
                _LOGGER.debug("%s: disconnect failed: %s", self.address, err)

    @callback
    def _disconnected(self, client: BleakClient) -> None:
        if self._client is None or client is self._client:
            self._ready.clear()
            self._lost.set()
            if self._reply and not self._reply.done():
                self._reply.set_exception(BleError("the connection was lost"))

    @callback
    def _notified(self, _sender: BleakGATTCharacteristic, data: bytearray) -> None:
        packet = bytes(data)
        if self._handshake is not None:
            self._handshake(packet)
            return
        if self._session is None:
            return
        try:
            frame = self._session.decode(packet)
        except CryptoError as err:
            _LOGGER.debug("%s: dropped a notification: %s", self.address, err)
            return
        # The lamp repeats its handshake reply, which decrypts to nonsense here.
        if frame is None or not protocol.is_valid(frame):
            return
        if self._request and self._reply and not self._reply.done() and protocol.is_reply(self._request, frame):
            self._reply.set_result(frame)
        self._on_frame(frame)

    async def request(self, frame: bytes) -> bytes:
        """Send a frame and return the lamp's answer to it."""
        async with self._lock:
            answer = await self._exchange((frame,), REPLY_TIMEOUT)
        if frame[0] == protocol.COMMAND and answer[2] != 0:
            raise BleError(f"the lamp refused {frame.hex(' ')}")
        return answer

    async def play(self, effect: Effect, *, pause: float = 0) -> None:
        """Upload an effect and start it, with nothing else in between."""
        async with self._lock:
            if effect.upload:
                # A device may take three seconds for every four frames.
                timeout = UPLOAD_TIMEOUT * -(-len(effect.upload) // 4)
                answer = await self._exchange(effect.upload, timeout, pause)
                if answer[effect.status_at] != 0:
                    raise BleError("the lamp refused the effect")
            answer = await self._exchange((effect.start,), REPLY_TIMEOUT, pause)
            if answer[2] != 0:
                raise BleError("the lamp did not start the effect")

    async def _exchange(self, frames: Sequence[bytes], timeout: float, pause: float = 0) -> bytes:
        """Write frames and return the answer, which comes after the last one."""
        for _ in range(ATTEMPTS):
            client, session = self._client, self._session
            if client is None or session is None or self._lost.is_set():
                raise BleError("not connected")
            self._request = protocol.answer_to(frames[0])
            self._reply = reply = self._hass.loop.create_future()
            try:
                async with asyncio.timeout(timeout + pause * len(frames)):
                    for frame in frames:
                        if pause:
                            await asyncio.sleep(pause)
                        for packet in session.encode(frame):
                            await client.write_gatt_char(WRITE_UUID, packet, response=False)
                    return await reply
            except TimeoutError:
                continue
            except BleakError as err:
                self._lost.set()
                raise BleError(str(err)) from err
            finally:
                self._request = self._reply = None
        # A connection on which the lamp stays silent is dead, even if Bluetooth says otherwise.
        self._ready.clear()
        self._lost.set()
        raise BleError("the lamp did not answer")
