"""Bluetooth session encryption of Govee lamps.

Version 1 is AES-ECB with an RC4 tail, version 2 is AES-GCM. The protocol was worked out by the authors of
https://github.com/teh-hippo/ha-govee-led-ble (MIT), see NOTICE.md.
"""

import os
from typing import Protocol

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.decrepit.ciphers.algorithms import ARC4
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes

from .protocol import FRAME_SIZE, frame

V1_KEY = b"MakingLifeSmarte"
V2_KEY = bytes.fromhex("fc03783c7c42cb83e202a1643648aff6")
V2_DEVICE_KEY = bytes.fromhex("ae028b630bae6ecc4bff1b249e22f955")
_NONCE = 12
_IV = 8
_SKU = 5
_MAC = 6
_IDENTITY = _IV + _SKU + _MAC
_TAG = 16
_SPLIT_TAG = 12
_CHUNK = 20
# Shorter writes than this need every message cut into pieces of 20 bytes.
V2_WHOLE_SIZE = 3 + _NONCE + _IDENTITY + _TAG


class CryptoError(Exception):
    """The lamp sent something that cannot be decrypted."""


class Session(Protocol):
    """An open session."""

    def encode(self, plain: bytes) -> list[bytes]:
        """Turn a frame into the packets to write."""

    def decode(self, packet: bytes) -> bytes | None:
        """Turn a notification into a frame; None while pieces are missing."""


class PlainSession:
    """For lamps without encryption."""

    def encode(self, plain: bytes) -> list[bytes]:
        """Pass the frame on."""
        return [plain]

    def decode(self, packet: bytes) -> bytes | None:
        """Pass the frame on."""
        return packet


def v1_transform(data: bytes, key: bytes, *, encrypt: bool) -> bytes:
    """AES-ECB over whole blocks, RC4 over the rest."""
    boundary = len(data) - len(data) % 16
    aes = Cipher(algorithms.AES(key), modes.ECB())
    blocks = aes.encryptor() if encrypt else aes.decryptor()
    tail = Cipher(ARC4(key), mode=None).encryptor()
    return blocks.update(data[:boundary]) + blocks.finalize() + tail.update(data[boundary:]) + tail.finalize()


def v1_request(step: int) -> bytes:
    """Handshake step 1 asks for a session key, step 2 confirms it."""
    return v1_transform(frame(0xE7, step, *os.urandom(17)), V1_KEY, encrypt=True)


def v1_reply(packet: bytes, step: int) -> bytes | None:
    """The 16 bytes that a handshake reply carries, None when it is something else."""
    if len(packet) != FRAME_SIZE:
        return None
    plain = v1_transform(packet, V1_KEY, encrypt=False)
    return plain[2:18] if plain[:2] == bytes((0xE7, step)) else None


class V1Session:
    """AES-ECB and RC4 with a key that the lamp chose."""

    def __init__(self, key: bytes) -> None:
        """Keep the session key."""
        self._key = key

    def encode(self, plain: bytes) -> list[bytes]:
        """Encrypt one frame."""
        return [v1_transform(plain, self._key, encrypt=True)]

    def decode(self, packet: bytes) -> bytes | None:
        """Decrypt one frame."""
        return v1_transform(packet, self._key, encrypt=False)


def _seal(key: bytes, nonce: bytes, plain: bytes, aad: bytes, tag: int) -> bytes:
    encryptor = Cipher(algorithms.AES(key), modes.GCM(nonce)).encryptor()
    encryptor.authenticate_additional_data(aad)
    return encryptor.update(plain) + encryptor.finalize() + encryptor.tag[:tag]


def _open(key: bytes, nonce: bytes, sealed: bytes, aad: bytes, tag: int) -> bytes:
    if len(sealed) < tag:
        raise CryptoError("message too short")
    decryptor = Cipher(algorithms.AES(key), modes.GCM(nonce, sealed[-tag:], min_tag_length=tag)).decryptor()
    decryptor.authenticate_additional_data(aad)
    try:
        return decryptor.update(sealed[:-tag]) + decryptor.finalize()
    except InvalidTag as err:
        raise CryptoError("message failed authentication") from err


def _device_key(sku: bytes, mac: bytes) -> bytes:
    encryptor = Cipher(algorithms.AES(V2_DEVICE_KEY), modes.ECB()).encryptor()
    return encryptor.update((sku + mac).ljust(16, b"\0")) + encryptor.finalize()


class _Pieces:
    """Put messages back together: pieces after the first start with their number, the last one with 0xff."""

    def __init__(self, magic: bytes, size: int) -> None:
        self._magic = magic
        self._size = size
        self._data = b""

    def feed(self, packet: bytes) -> bytes | None:
        if packet.startswith(self._magic) and len(packet) == _CHUNK:
            self._data = packet
            return None
        if not self._data:
            return None
        self._data += packet[1:]
        if packet[0] != 0xFF:
            return None
        data, self._data = self._data, b""
        if len(data) != self._size:
            raise CryptoError("incomplete message")
        return data


def _cut(message: bytes) -> list[bytes]:
    return [message[:_CHUNK], b"\xff" + message[_CHUNK:]]


class V2Session:
    """AES-GCM with counters."""

    def __init__(self, client_iv: bytes, device_iv: bytes, key: bytes, *, split: bool) -> None:
        """Start both counters."""
        self._client_iv = client_iv
        self._device_iv = device_iv
        self._key = key
        self._split = split
        self._sent = 0
        self._received = 0
        self._pieces = _Pieces(b"\xe7\x1a\x02", 7 + FRAME_SIZE + _SPLIT_TAG)

    def encode(self, plain: bytes) -> list[bytes]:
        """Encrypt one frame."""
        self._sent += 1
        counter = self._sent.to_bytes(4, "big")
        if not self._split:
            return [counter + _seal(self._key, self._client_iv + counter, plain, counter, _TAG)]
        aad = b"\xe7\x1a\x02" + counter
        return _cut(aad + _seal(self._key, self._client_iv + counter, plain, aad, _SPLIT_TAG))

    def decode(self, packet: bytes) -> bytes | None:
        """Decrypt one frame and refuse repeated ones."""
        if self._split:
            if (message := self._pieces.feed(packet)) is None:
                return None
            aad, sealed, tag = message[:7], message[7:], _SPLIT_TAG
        else:
            aad, sealed, tag = packet[:4], packet[4:], _TAG
        counter = aad[-4:]
        plain = _open(self._key, self._device_iv + counter, sealed, aad, tag)
        if (number := int.from_bytes(counter, "big")) <= self._received:
            raise CryptoError("repeated message")
        self._received = number
        return plain


class V2Handshake:
    """One request, one reply."""

    def __init__(self, max_packet: int) -> None:
        """Prepare the request for the packet size that the connection allows."""
        self._split = max_packet < V2_WHOLE_SIZE
        self._client_iv = os.urandom(_IV)
        nonce = os.urandom(_NONCE)
        if self._split:
            aad = b"\xe7\x19\x01\x02" + nonce + bytes((_SPLIT_TAG,))
            self.request = _cut(aad + _seal(V2_KEY, nonce, self._client_iv, aad, _SPLIT_TAG))
        else:
            aad = b"\xe7\x11\x01" + nonce + bytes((_TAG,))
            self.request = [aad + _seal(V2_KEY, nonce, self._client_iv, aad, _TAG)]
        self._pieces = _Pieces(b"\xe7\x19\x00\x03", 4 + _NONCE + _IDENTITY + _SPLIT_TAG)

    def feed(self, packet: bytes) -> V2Session | None:
        """Return the session once the reply is complete."""
        if self._split:
            if (message := self._pieces.feed(packet)) is None:
                return None
            header, tag = 4 + _NONCE, _SPLIT_TAG
        else:
            message, header, tag = packet, 3 + _NONCE, _TAG
            if len(packet) != V2_WHOLE_SIZE or not packet.startswith(b"\xe7\x11\x00"):
                return None
        aad = message[:header]
        identity = _open(V2_KEY, aad[-_NONCE:], message[header:], aad, tag)
        key = _device_key(identity[_IV : _IV + _SKU], identity[_IV + _SKU :])
        return V2Session(self._client_iv, identity[:_IV], key, split=self._split)


def marker_version(marker: bytes) -> int:
    """The encryption version in the lamp's marker characteristic; 0 when it names none."""
    return marker[1] if len(marker) >= 2 and marker[0] in (1, 2) and marker[1] in (1, 2) else 0


def advertises_encryption(manufacturer_data: dict[int, bytes]) -> bool:
    """Whether the lamp's advertisement asks for encryption."""
    return any(
        company >> 8 == 0x88 and company & 0x40 and data[:1] == b"\xec" for company, data in manufacturer_data.items()
    )
