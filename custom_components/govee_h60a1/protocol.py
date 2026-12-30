"""The 20-byte frames that the H60A1 takes over Bluetooth."""

from collections.abc import Iterable
from typing import NamedTuple

type Rgb = tuple[int, int, int]

FRAME_SIZE = 20
COMMAND = 0x33
QUERY = 0xAA
UPLOAD = 0xA3
STATIC_MODE = 0x15
WHOLE_MODE = 0x0D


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


def whole_rgb(rgb: Rgb) -> bytes:
    """The colour of a bulb."""
    return frame(COMMAND, 0x05, WHOLE_MODE, *rgb)


def whole_kelvin(kelvin: int, preview: Rgb) -> bytes:
    """The white of a bulb."""
    return frame(COMMAND, 0x05, WHOLE_MODE, 255, 255, 255, *kelvin.to_bytes(2, "big"), *preview)


def zone_brightness(zones: Iterable[int], percent: int) -> bytes:
    """Brightness of zones, relative to that of the whole lamp."""
    return frame(COMMAND, 0x05, STATIC_MODE, 0x02, percent, *zone_mask(zones))


QUERY_POWER = frame(QUERY, 0x01)
QUERY_BRIGHTNESS = frame(QUERY, 0x04)
QUERY_MODE = frame(QUERY, 0x05, 0x01)
QUERY_FIRMWARE = frame(QUERY, 0x06)
QUERY_HARDWARE = frame(QUERY, 0x07, 0x03)


def query_segments(page: int) -> bytes:
    """Ask for a page of zones; the first page is 1."""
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


def parse_segments(reply: bytes, zones: int, size: int) -> list[ZoneReport]:
    """Read a page of `size` zones: brightness, red, green, blue each."""
    first = (reply[2] - 1) * size
    reports = []
    for slot in range(size):
        if (zone := first + slot) >= zones:
            break
        level, red, green, blue = reply[3 + slot * 4 : 7 + slot * 4]
        reports.append(ZoneReport(zone, level, (red, green, blue)))
    return reports


def parse_kelvin(reply: bytes) -> int:
    """The white temperature in a reply to QUERY_MODE, 0 for a colour. Only for static modes."""
    kelvin = int.from_bytes(reply[4:6], "big", signed=True)
    return max(kelvin, 0)


def parse_whole(reply: bytes) -> tuple[Rgb, int]:
    """Colour and white temperature of a bulb in a reply to QUERY_MODE. The temperature is 0 for a colour."""
    return (reply[3], reply[4], reply[5]), max(int.from_bytes(reply[6:8], "big", signed=True), 0)


def parse_hardware(reply: bytes) -> str:
    """The hardware version. Some bulbs leave out the 3 in front of it."""
    return parse_version(reply[2 + (reply[2] == 3) : -1])


def parse_version(data: bytes) -> str:
    """A version text such as 1.02.35."""
    return data.split(b"\0", 1)[0].decode("ascii", "ignore").strip()
