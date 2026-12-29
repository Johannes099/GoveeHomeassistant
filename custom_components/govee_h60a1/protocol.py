"""The 20-byte frames that the H60A1 takes over Bluetooth."""

from collections.abc import Iterable
from typing import NamedTuple

from .const import ZONE_COUNT

type Rgb = tuple[int, int, int]

FRAME_SIZE = 20
COMMAND = 0x33
QUERY = 0xAA
UPLOAD = 0xA3
STATIC_MODE = 0x15
SEGMENTS_PER_PAGE = 4
SEGMENT_PAGES = -(-ZONE_COUNT // SEGMENTS_PER_PAGE)


def frame(*data: int) -> bytes:
    """Pad to 19 bytes and add the XOR checksum."""
    body = bytes(data).ljust(FRAME_SIZE - 1, b"\0")
    checksum = 0
    for byte in body:
        checksum ^= byte
    return body + bytes((checksum,))


def is_valid(data: bytes) -> bool:
    """Whether this is a complete frame with a correct checksum."""
    return len(data) == FRAME_SIZE and frame(*data[:-1]) == data


def zone_mask(zones: Iterable[int]) -> tuple[int, int]:
    """Bit n selects zone n, little endian."""
    mask = sum(1 << zone for zone in set(zones))
    return mask & 0xFF, mask >> 8


def power(on: bool) -> bytes:
    """Switch the whole lamp."""
    return frame(COMMAND, 0x01, int(on))


def brightness(percent: int) -> bytes:
    """Brightness of the whole lamp."""
    return frame(COMMAND, 0x04, percent)


def zone_rgb(zones: Iterable[int], rgb: Rgb) -> bytes:
    """One colour for any number of zones."""
    return frame(COMMAND, 0x05, STATIC_MODE, 0x01, *rgb, 0, 0, 0, 0, 0, *zone_mask(zones))


def zone_kelvin(zones: Iterable[int], kelvin: int, preview: Rgb) -> bytes:
    """One white for any number of zones. `preview` is how that white looks as RGB."""
    return frame(
        COMMAND, 0x05, STATIC_MODE, 0x01, 255, 255, 255, *kelvin.to_bytes(2, "big"), *preview, *zone_mask(zones)
    )


def zone_brightness(zones: Iterable[int], percent: int) -> bytes:
    """Brightness of zones, relative to that of the whole lamp."""
    return frame(COMMAND, 0x05, STATIC_MODE, 0x02, percent, *zone_mask(zones))


QUERY_POWER = frame(QUERY, 0x01)
QUERY_BRIGHTNESS = frame(QUERY, 0x04)
QUERY_MODE = frame(QUERY, 0x05, 0x01)
QUERY_FIRMWARE = frame(QUERY, 0x06)
QUERY_HARDWARE = frame(QUERY, 0x07, 0x03)


def query_segments(page: int) -> bytes:
    """Ask for four zones; the first page is 1."""
    return frame(QUERY, 0xA5, page)


def answer_to(first: bytes) -> bytes:
    """What `is_reply` compares. An upload is answered with its kind, which the first frame has further back."""
    return bytes((UPLOAD, first[4])) if first[0] == UPLOAD else first


def is_reply(request: bytes, reply: bytes) -> bool:
    """Whether `reply` answers `request`."""
    if request[:2] != reply[:2]:
        return False
    return request[1] != 0xA5 or request[0] != QUERY or request[2] == reply[2]


class ZoneReport(NamedTuple):
    """What the lamp says about one zone."""

    zone: int
    brightness: int
    rgb: Rgb


def parse_segments(reply: bytes) -> list[ZoneReport]:
    """Read a page of four zones: brightness, red, green, blue each."""
    first = (reply[2] - 1) * SEGMENTS_PER_PAGE
    reports = []
    for slot in range(SEGMENTS_PER_PAGE):
        if (zone := first + slot) >= ZONE_COUNT:
            break
        level, red, green, blue = reply[3 + slot * 4 : 7 + slot * 4]
        reports.append(ZoneReport(zone, level, (red, green, blue)))
    return reports


def parse_kelvin(reply: bytes) -> int | None:
    """The white temperature in a reply to QUERY_MODE, 0 for a colour, None when a scene or similar is running."""
    if reply[2] != STATIC_MODE:
        return None
    kelvin = int.from_bytes(reply[4:6], "big", signed=True)
    return max(kelvin, 0)


def parse_version(data: bytes) -> str:
    """A version text such as 1.02.35."""
    return data.split(b"\0", 1)[0].decode("ascii", "ignore").strip()
