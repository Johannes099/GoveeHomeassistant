"""A lamp that speaks the Bluetooth protocol, written from the packet layout and not from the code under test."""

import os
from types import SimpleNamespace

from cryptography.hazmat.decrepit.ciphers.algorithms import ARC4
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes

PSK = b"MakingLifeSmarte"
V2_KEY = bytes.fromhex("fc03783c7c42cb83e202a1643648aff6")
V2_DEVICE_KEY = bytes.fromhex("ae028b630bae6ecc4bff1b249e22f955")
MARKER, WRITE, NOTIFY = (f"00010203-0405-0607-0809-0a0b0c0d2b1{n}" for n in (2, 1, 0))


def xor(data):
    result = 0
    for byte in data:
        result ^= byte
    return result


def pad(*data):
    body = bytes(data) + bytes(19 - len(data))
    return body + bytes([xor(body)])


def ecb(key, data, *, encrypt):
    cipher = Cipher(algorithms.AES(key), modes.ECB())
    worker = cipher.encryptor() if encrypt else cipher.decryptor()
    return worker.update(data) + worker.finalize()


def v1(key, data, *, encrypt):
    return ecb(key, data[:16], encrypt=encrypt) + Cipher(ARC4(key), None).encryptor().update(data[16:])


def gcm_seal(key, nonce, plain, aad, tag):
    worker = Cipher(algorithms.AES(key), modes.GCM(nonce)).encryptor()
    worker.authenticate_additional_data(aad)
    return worker.update(plain) + worker.finalize() + worker.tag[:tag]


def gcm_open(key, nonce, sealed, aad, tag):
    worker = Cipher(algorithms.AES(key), modes.GCM(nonce, sealed[-tag:], tag)).decryptor()
    worker.authenticate_additional_data(aad)
    return worker.update(sealed[:-tag]) + worker.finalize()


class FakeLamp:
    """State, and the client that Home Assistant's Bluetooth would return."""

    count, page, white_as_colour = 14, 4, False

    def __init__(self, version=1, packet=100):
        self.version, self.packet = version, packet
        self.on, self.level, self.kelvin = True, 80, 0
        self.colours = [(10, 20, 30)] * self.count
        self.levels = [100] * self.count
        self.hardware = b"1.04.03"
        self.commands = []
        self.mode = b"\x15\x01"
        self.uploads = []  # kind and body
        self.refuse = False
        self.layers_prefix = False
        self._pieces = []
        self.silent = False
        self.connects = 0
        self.is_connected = False
        self._forget()

    def _forget(self):
        self._key = None
        self._ivs = None
        self._sent = 0
        self._parts = b""

    # The client's side

    @property
    def services(self):
        known = {
            NOTIFY: SimpleNamespace(uuid=NOTIFY),
            WRITE: SimpleNamespace(uuid=WRITE, max_write_without_response_size=self.packet),
            MARKER: SimpleNamespace(uuid=MARKER),
        }
        return SimpleNamespace(get_characteristic=known.get)

    def connect(self, disconnected):
        self._forget()
        self._disconnected = disconnected
        self.is_connected = True
        self.connects += 1
        return self

    async def read_gatt_char(self, uuid):
        assert uuid == MARKER
        return bytes([1, self.version])

    async def start_notify(self, uuid, receive):
        assert uuid == NOTIFY
        self._receive = lambda data: receive(None, bytearray(data))

    async def write_gatt_char(self, uuid, data, response):
        assert uuid == WRITE and response is False and len(data) <= self.packet
        if self.silent:
            return
        if self.version == 0:
            self._handle(data)
        elif self.version == 1:
            self._write_v1(data)
        else:
            self._write_v2(data)

    async def disconnect(self):
        self.is_connected = False

    async def clear_cache(self):
        return True

    def drop(self):
        """The connection breaks."""
        self.is_connected = False
        self._disconnected(self)

    # Encryption

    def _write_v1(self, data):
        if self._key is None:
            plain = v1(PSK, data, encrypt=False)
            assert plain[0] == 0xE7 and xor(plain) == 0
            if plain[1] == 1:
                self._offered = os.urandom(16)
                self._receive(v1(PSK, pad(0xE7, 1, *self._offered), encrypt=True))
            else:
                assert plain[1] == 2
                confirm = v1(PSK, pad(0xE7, 2), encrypt=True)
                self._key = self._offered
                self._receive(confirm)
                self._receive(confirm)  # real lamps repeat it
            return
        self._handle(v1(self._key, data, encrypt=False))

    def _write_v2(self, data):
        split = self.packet < 50
        if split:
            if data[:2] in (b"\xe7\x19", b"\xe7\x1a") and len(data) == 20:
                self._parts = data
                return
            assert data[0] == 0xFF
            data = self._parts + data[1:]
        tag = 12 if split else 16
        if self._key is None:
            head = 17 if split else 16
            assert data[: head - 13] == (b"\xe7\x19\x01\x02" if split else b"\xe7\x11\x01")
            assert data[head - 1] == tag
            client_iv = gcm_open(V2_KEY, data[head - 13 : head - 1], data[head:], data[:head], tag)
            device_iv, nonce, identity = os.urandom(8), os.urandom(12), b"H60A1" + b"\x01\x02\x03\x04\x05\x06"
            self._key = ecb(V2_DEVICE_KEY, identity + bytes(5), encrypt=True)
            self._ivs = client_iv, device_iv
            aad = (b"\xe7\x19\x00\x03" if split else b"\xe7\x11\x00") + nonce
            reply = aad + gcm_seal(V2_KEY, nonce, device_iv + identity, aad, tag)
            if split:
                for part in (reply[:20], b"\x02" + reply[20:39], b"\xff" + reply[39:]):
                    self._receive(part)
            else:
                self._receive(reply)
            return
        head = 7 if split else 4
        self._handle(gcm_open(self._key, self._ivs[0] + data[head - 4 : head], data[head:], data[:head], tag))

    def tell(self, *data):
        """Send a frame to Home Assistant."""
        plain = pad(*data)
        if self.version == 1:
            plain = v1(self._key, plain, encrypt=True)
        elif self.version == 2:
            self._sent += 1
            counter = self._sent.to_bytes(4, "big")
            if self.packet < 50:
                aad = b"\xe7\x1a\x02" + counter
                whole = aad + gcm_seal(self._key, self._ivs[1] + counter, plain, aad, 12)
                self._receive(whole[:20])
                plain = b"\xff" + whole[20:]
            else:
                plain = counter + gcm_seal(self._key, self._ivs[1] + counter, plain, counter, 16)
        self._receive(plain)

    # The lamp itself

    def _handle(self, frame):
        assert len(frame) == 20 and xor(frame) == 0
        if frame[0] == 0xAA:
            self._answer(frame)
            return
        if frame[0] == 0xA3:
            self._upload(frame)
            return
        assert frame[0] == 0x33
        self.commands.append(frame.hex())
        if frame[1] == 1:
            self.on = bool(frame[2])
        elif frame[1] == 4:
            assert 1 <= frame[2] <= 100
            self.level = frame[2]
        elif frame[1] == 5 and frame[2] in (0x04, 0x0A, 0x13):
            self.mode = frame[2:19]
        else:
            assert frame[1:3] == b"\x05\x15"
            self.mode = b"\x15\x01"
            at = 12 if frame[3] == 1 else 5
            mask = int.from_bytes(frame[at : at + 2], "little")
            assert 0 < mask < 1 << self.count
            for zone in (zone for zone in range(self.count) if mask >> zone & 1):
                if frame[3] == 1:
                    self.kelvin = int.from_bytes(frame[7:9], "big")
                    self.colours[zone] = tuple(frame[9:12] if self.kelvin else frame[4:7])
                    self.on = True
                else:
                    self.levels[zone] = frame[4]
        self.tell(0x33, frame[1], 0)

    def _upload(self, frame):
        assert frame[1] in (len(self._pieces), 0xFF)
        self._pieces.append(frame[2:19])
        if frame[1] == 0xFF:
            data, self._pieces = b"".join(self._pieces), []
            assert data[:2] == bytes((1, len(data) // 17))
            self.uploads.append((data[2], data[3:]))
            own_layers = data[2] == 2 and self.layers_prefix
            self.tell(0xA3, data[2], *([1] if own_layers else []), int(self.refuse))

    def _answer(self, frame):
        kind = frame[1]
        if kind == 1:
            self.tell(0xAA, 1, int(self.on))
        elif kind == 4:
            self.tell(0xAA, 4, self.level)
        elif kind == 5:
            static = self.mode[0] == 0x15
            self.tell(0xAA, 5, *(self.mode[:2] + self.kelvin.to_bytes(2, "big") if static else self.mode[:5]))
        elif kind == 6:
            self.tell(0xAA, 6, *b"1.02.35")
        elif kind == 7:
            self.tell(0xAA, 7, 3, *self.hardware)
        else:
            first = (frame[2] - 1) * self.page
            values = [
                v
                for zone in range(first, min(first + self.page, self.count))
                for v in (self.levels[zone], *self.colours[zone])
            ]
            self.tell(0xAA, 0xA5, frame[2], *values)


class FakeStrip(FakeLamp):
    """An H617E: 15 segments, three to a page."""

    count, page = 15, 3

    def __init__(self, *args):
        super().__init__(*args)
        self.hardware = b"3.01.01"

    def _answer(self, frame):
        if frame[1] == 6:
            self.tell(0xAA, 6, *b"1.06.10")
        else:
            super()._answer(frame)
