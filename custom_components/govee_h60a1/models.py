"""What the supported devices have in common, and where they differ."""

from dataclasses import dataclass
from typing import Any

type Version = tuple[int, ...]


@dataclass(frozen=True)
class Model:
    """One Govee product."""

    sku: str
    segments: int  # parts of the ring or strip that take a colour of their own
    page: int  # zones in one reply to a segment query
    min_kelvin: int
    max_kelvin: int
    lights: int  # what a layered effect is fitted to
    panel_zone: int | None = None  # the zone behind the segments that is a lamp of its own
    paints: bool = False  # takes painted effects, light by light
    music: bool = False  # has a microphone
    bluetooth_only: bool = False
    static_modes: frozenset[int] = frozenset({0x15})
    zones_in_any_mode: bool = False  # segment replies show the static colours while an effect runs, too
    reports_power: bool = True  # an 0xEE 0x30 report says whether it is on
    new_scenes: tuple[Version, Version] | None = None  # firmware and hardware that newer scenes need
    whole: bool = False  # one colour for everything: a bulb, which is a lamp with a single segment here
    palettes: bool = True  # takes the colour effects of the lab
    white_everywhere: bool = False  # while it reports a white, its segment replies do not show it
    edges: tuple[int, ...] = ()  # neighbouring segments that share one brightness, as numbers of segments

    @property
    def zones(self) -> int:
        """Segments, and the panel if there is one."""
        return self.segments + (self.panel_zone is not None)

    def shares_level(self, zone: int) -> range:
        """The zones that get their brightness together with this one."""
        start = 0
        for size in self.edges:
            if zone < start + size:
                return range(start, start + size)
            start += size
        return range(zone, zone + 1)


def _strip(sku: str, lights: int, *, segments: int = 15, scenes_from: Version = (1, 0, 3)) -> Model:
    """The H617 family and its relatives: Bluetooth, microphone."""
    return Model(
        sku=sku,
        segments=segments,
        page=3,
        min_kelvin=2000,
        max_kelvin=9000,
        lights=lights,
        paints=True,
        music=True,
        bluetooth_only=True,
        static_modes=frozenset({0x02, 0x0D, 0x15}),  # 0x0B also appears while an effect runs
        zones_in_any_mode=True,
        reports_power=False,
        new_scenes=((1, 6, 0), scenes_from),
    )


def _lamp(sku: str, segments: int, page: int, kelvin: tuple[int, int], **differences: Any) -> Model:
    """A lamp that takes segments like the H60A1, but has no separate panel."""
    return Model(
        sku=sku,
        segments=segments,
        page=page,
        min_kelvin=kelvin[0],
        max_kelvin=kelvin[1],
        lights=segments,
        bluetooth_only=True,
        reports_power=False,
        palettes=False,
        **differences,
    )


def _bulb(sku: str) -> Model:
    """One colour, and a mode of its own for it."""
    return _lamp(sku, 1, 1, (2700, 6500), whole=True, static_modes=frozenset({0x0D}))


TV_EDGES = (3, 4, 3, 4)

H60A1 = Model(sku="H60A1", segments=13, page=4, min_kelvin=2200, max_kelvin=6500, lights=14, panel_zone=13)

MODELS = {
    model.sku: model
    for model in (
        H60A1,
        # Strips
        _strip("H617A", 15),
        _strip("H617C", 30),
        _strip("H617E", 30),
        _strip("H617F", 45),
        _strip("H618A", 15, scenes_from=(1, 0, 2)),
        _strip("H619A", 20, segments=10, scenes_from=(1, 0, 2)),
        # Lamps and light bars
        _lamp("H6042", 5, 4, (2000, 9000), zones_in_any_mode=True),
        _lamp("H6072", 8, 3, (2000, 9000), zones_in_any_mode=True, white_everywhere=True),
        _lamp("H607C", 13, 4, (2200, 6500), zones_in_any_mode=True, white_everywhere=True),
        _lamp("H60B2", 3, 3, (2700, 6500), zones_in_any_mode=True, white_everywhere=True),
        _lamp("H70C2", 10, 4, (2000, 9000), zones_in_any_mode=True),
        # TV backlights
        _lamp("H605C", 14, 4, (2000, 9000), edges=TV_EDGES),
        _lamp("H6097", 14, 4, (2000, 9000), edges=TV_EDGES, white_everywhere=True),
        _lamp("H6099", 14, 4, (2000, 9000), edges=TV_EDGES, white_everywhere=True),
        _lamp("H66A0", 14, 4, (2700, 6500), edges=TV_EDGES),
        _lamp("H8604", 14, 4, (2000, 9000), edges=TV_EDGES),
        # Bulbs and downlights
        *(_bulb(sku) for sku in ("H6006", "H6008", "H600A", "H600B", "H601C")),
    )
}


def parse_version(text: str | None) -> Version:
    """1.04.03 becomes (1, 4, 3); empty when it is unknown."""
    try:
        return tuple(int(part) for part in (text or "").split("."))
    except ValueError:
        return ()


def model_from_name(name: str | None) -> Model | None:
    """The model in a Bluetooth name such as GVH617E1234 or Govee_H60A1_48DE."""
    name = (name or "").upper()
    return next((model for sku, model in MODELS.items() if sku in name or f"GV{sku[1:]}" in name), None)
