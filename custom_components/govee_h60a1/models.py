"""What the supported devices have in common, and where they differ."""

from dataclasses import dataclass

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

    @property
    def zones(self) -> int:
        """Segments, and the panel if there is one."""
        return self.segments + (self.panel_zone is not None)


def _strip(sku: str, lights: int) -> Model:
    """The H617 family: 15 segments, Bluetooth, microphone."""
    return Model(
        sku=sku,
        segments=15,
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
        new_scenes=((1, 6, 0), (1, 0, 3)),
    )


H60A1 = Model(sku="H60A1", segments=13, page=4, min_kelvin=2200, max_kelvin=6500, lights=14, panel_zone=13)

MODELS = {
    model.sku: model
    for model in (H60A1, _strip("H617A", 15), _strip("H617C", 30), _strip("H617E", 30), _strip("H617F", 45))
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
