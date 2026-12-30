"""Effects that the devices run by themselves: Govee's scenes and what the effect lab builds.

A device takes an effect as an upload in several frames and a command that starts it. The formats and the scene
catalogues come from https://github.com/teh-hippo/ha-govee-led-ble (MIT), see NOTICE.md.
"""

import json
import zlib
from base64 import b64decode
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from functools import cache
from pathlib import Path
from typing import Any

import voluptuous as vol

from .models import Model, Version
from .protocol import COMMAND, FRAME_SIZE, UPLOAD, frame

DATA = Path(__file__).parent / "data"

LAST = 0xFF
CHUNK = FRAME_SIZE - 3

MODE_SCENE = 0x04
MODE_DIY = 0x0A
MODE_MUSIC = 0x13

BODY_PALETTE_SCENE = 1
BODY_LAYERS = 2
BODY_PAINT = 3
BODY_PALETTE = 4

LAYERS_CODE = 402  # the scene number that own layers run under
DIY_CODES = 240
COMBINED = 0xFF
MOST_LAYERS = 8
MOST_BODY = 254 * CHUNK - 3

# Family: its styles, and the most colours it takes
FAMILIES = {
    "fade": (0, {"whole": 0, "sections": 1, "cycle": 2}),
    "jumping": (1, {"whole": 0, "cycle": 2}),
    "twinkle": (2, {"whole": 0, "sections": 1, "cycle": 2}),
    "marquee": (3, {"straight": 3, "gather": 4, "disperse": 5}),
    "chasing": (8, {"clockwise": 9, "counterclockwise": 10}),
    "rainbow": (9, {"clockwise": 9, "counterclockwise": 10}),
    "crossing": (10, {"default": 0}),
}
PAINT_STYLES = {"cycle": 2, "clockwise": 9, "counterclockwise": 10, "twinkle": 15, "gradient": 19, "breathe": 20}
MUSIC_MODES = {"energetic": 5, "rhythm": 3, "spectrum": 4, "rolling": 6}


@dataclass(frozen=True)
class Effect:
    """Something the device plays without further help."""

    mode: int  # what the device reports while it runs
    code: int
    start: bytes
    upload: tuple[bytes, ...] = ()
    status_at: int = 2  # where the reply to the upload says whether it was accepted
    slow: bool = True  # old hardware needs a pause before every frame


def fragment(kind: int, body: bytes) -> tuple[bytes, ...]:
    """Cut an upload into frames. The first one carries their number, the last one is marked."""
    if len(body) > MOST_BODY:
        raise ValueError("the effect is too large for the device")
    count = max(2, -(-(len(body) + 3) // CHUNK))
    data = (bytes((1, count, kind)) + body).ljust(count * CHUNK, b"\0")
    return tuple(
        frame(UPLOAD, LAST if index == count - 1 else index, *data[index * CHUNK : (index + 1) * CHUNK])
        for index in range(count)
    )


def _start(mode: int, code: int) -> bytes:
    return frame(COMMAND, 0x05, mode, *code.to_bytes(2, "little"))


# Scenes


@dataclass(frozen=True)
class Scene:
    """An effect from Govee's catalogue."""

    name: str
    category: str
    code: int
    type: int
    format: int
    param: bytes

    def effect(self) -> Effect:
        """How to play it."""
        upload = fragment(self.type, self.param) if self.type else ()
        return Effect(MODE_SCENE, self.code, _start(MODE_SCENE, self.code), upload)


@cache
def catalogue(sku: str) -> dict[str, Scene]:
    """Every scene of a model by name. This reads a file, so the setup calls it outside the event loop first."""
    raw = json.loads((DATA / f"scenes_{sku.lower()}.json").read_text(encoding="utf-8"))
    return {item["name"]: Scene(**{**item, "param": b64decode(item["param"])}) for item in raw}


@cache
def templates(lights: int) -> list[dict[str, Any]]:
    """Layered effects to start from. This reads a file, too."""
    return json.loads((DATA / "templates.json").read_text(encoding="utf-8")).get(str(lights), [])


def scenes(model: Model, firmware: Version, hardware: Version) -> dict[str, Scene]:
    """The scenes that this device can play."""
    found = catalogue(model.sku)
    if model.new_scenes and (firmware < model.new_scenes[0] or hardware < model.new_scenes[1]):
        return {name: scene for name, scene in found.items() if not scene.format}
    return found


# What the effect lab saves

_BYTE = vol.All(int, vol.Range(0, 255))
_PERCENT = vol.All(int, vol.Range(0, 100))
_RGB = vol.All([_BYTE], vol.Length(3, 3))
_MOVE = vol.All([_BYTE], vol.Length(3, 3))


def _hex(value: Any) -> str:
    bytes.fromhex(value if isinstance(value, str) else "?")
    return value


def _styled(value: Any) -> list[str]:
    if not isinstance(value, list) or len(value) != 2 or value[0] not in FAMILIES:
        raise vol.Invalid("unknown effect")
    if value[1] not in FAMILIES[value[0]][1]:
        raise vol.Invalid("unknown style")
    return value


def _palette_rules(data: dict[str, Any]) -> dict[str, Any]:
    if any(name == "crossing" for name, _ in data["effects"]):
        if len(data["effects"]) > 1:
            raise vol.Invalid("crossing cannot be combined")
        if len(data["colours"]) > 3:
            raise vol.Invalid("crossing takes at most three colours")
    return data


PALETTE = vol.Schema(
    vol.All(
        {
            vol.Required("effects"): vol.All([_styled], vol.Length(1, 4)),
            vol.Required("speed"): _PERCENT,
            vol.Required("colours"): vol.All([_RGB], vol.Length(1, 8)),
        },
        _palette_rules,
    )
)
PAINT = vol.Schema(
    {
        vol.Required("style"): vol.In(PAINT_STYLES),
        vol.Required("speed"): _PERCENT,
        vol.Required("brightness"): vol.All(int, vol.Range(1, 100)),
        vol.Required("background"): _RGB,
        vol.Required("lights"): vol.All([vol.Any(None, _RGB)], vol.Length(1, 255)),
    }
)
LAYER = vol.Schema(
    {
        vol.Required("area"): vol.All([vol.All(int, vol.Range(0, 15))], vol.Length(2, 2)),  # start, width in tenths
        vol.Required("select"): vol.All([_BYTE], vol.Length(3, 3)),
        vol.Required("flags"): _BYTE,
        vol.Required("brightness"): vol.All([vol.All([_BYTE], vol.Length(6, 6))], vol.Length(0, 8)),
        vol.Required("distribution"): _BYTE,
        vol.Required("colour_speed"): _BYTE,
        vol.Required("colour_retention"): _BYTE,
        vol.Required("palette"): vol.All([_RGB], vol.Length(0, 32)),
        vol.Required("move"): _MOVE,  # flags, distance, speed: inside the area, and of the area itself
        vol.Required("move_all"): _MOVE,
        vol.Required("priority"): _BYTE,
        vol.Optional("rest", default=""): _hex,
    }
)
LAYERS = vol.Schema({vol.Required("layers"): vol.All([LAYER], vol.Length(1, MOST_LAYERS))})
MUSIC = vol.Schema(
    {
        vol.Required("mode"): vol.In(MUSIC_MODES),
        vol.Required("sensitivity"): vol.All(int, vol.Range(0, 99)),
        vol.Optional("calm", default=False): bool,
        vol.Optional("colour", default=None): vol.Any(None, _RGB),
    }
)
NUMBERED = ("palette", "paint")  # kinds whose items run under a number of their own
SCHEMAS = {"palette": PALETTE, "paint": PAINT, "layers": LAYERS, "music": MUSIC}


def kinds(model: Model) -> list[str]:
    """What the lab can build for a model."""
    return [
        *(["palette"] if model.palettes else []),
        *(["paint"] if model.paints else []),
        *(["layers"] if templates(model.lights) else []),
        *(["music"] if model.music else []),
    ]


def slot(item_id: str) -> int:
    """The number that an own effect runs under. It only has to be the same every time."""
    return zlib.crc32(item_id.encode()) % DIY_CODES + 1


def build(model: Model, kind: str, data: Mapping[str, Any], item_id: str = "") -> Effect:
    """Turn a saved item into what the device takes. Raises ValueError when the model cannot play it."""
    if kind not in kinds(model):
        raise ValueError(f"the {model.sku} cannot play this kind of effect")
    if kind == "layers":
        body = encode_layers(data["layers"], model.lights)
        return Effect(MODE_SCENE, LAYERS_CODE, _start(MODE_SCENE, LAYERS_CODE), fragment(BODY_LAYERS, body), 3)
    if kind == "music":
        return _music(data)
    code = slot(item_id)
    if kind == "paint":
        return Effect(MODE_DIY, code, _start(MODE_DIY, code), fragment(BODY_PAINT, _paint(data, model.lights)))
    return Effect(MODE_DIY, code, _start(MODE_DIY, code), fragment(BODY_PALETTE, _palette(data)), slow=False)


def _music(data: Mapping[str, Any]) -> Effect:
    mode, colour = MUSIC_MODES[data["mode"]], data.get("colour")
    fixed = (1, *colour) if colour else (0,)
    calm = int(bool(data.get("calm")) and data["mode"] == "rhythm")
    return Effect(MODE_MUSIC, mode, frame(COMMAND, 0x05, MODE_MUSIC, mode, data["sensitivity"], calm, *fixed))


def _palette(data: Mapping[str, Any]) -> bytes:
    pairs = [(FAMILIES[family][0], FAMILIES[family][1][style]) for family, style in data["effects"]]
    colours = bytes(value for colour in data["colours"] for value in colour)
    if len(pairs) == 1:
        # Alone, an effect stands still at speed 0.
        return bytes((*pairs[0], max(1, data["speed"]), len(colours))) + colours
    parts = bytes(value for pair in pairs for value in pair)
    return bytes((COMBINED, 0, data["speed"], len(colours))) + colours + bytes((len(parts),)) + parts


def _paint(data: Mapping[str, Any], lights: int) -> bytes:
    if len(data["lights"]) != lights:
        raise ValueError(f"a painted effect needs {lights} lights")
    groups: dict[tuple[int, ...], list[int]] = {}
    for index, colour in enumerate(data["lights"]):
        if colour is not None:
            groups.setdefault(tuple(colour), []).append(index)
    head = bytes((PAINT_STYLES[data["style"]], data["speed"], data["brightness"], *data["background"], len(groups)))
    return head + b"".join(bytes((len(indexes), *colour, *indexes)) for colour, indexes in groups.items())


# Layers

_WHOLE_AREA = 10
_SPARE = 2
_MOST_RANDOM = 25


def _fit(layer: Mapping[str, Any], lights: int) -> tuple[list[int], list[int], list[int]]:
    """Keep the selection and the distances within the lights that the area has."""
    width = layer["area"][1] or _WHOLE_AREA
    area = lights if width == _WHOLE_AREA else lights // _WHOLE_AREA * width
    kind, first, second = layer["select"]
    if kind in (0, 1):
        quantity = min(first << 8 | second, area if kind else area // 2)
        first, second = quantity >> 8, quantity & 0xFF
    elif kind == 2:
        if first > (most := min(area, _MOST_RANDOM)):
            first, second = most, min(second, most)
    elif kind == 3:
        first, second = min(first, area), min(second, max(0, area - _SPARE))
    limit = max(0, area - _SPARE)
    moves = ([flags, min(distance, limit), speed] for flags, distance, speed in (layer["move"], layer["move_all"]))
    return [kind, first, second], *moves


def encode_layers(layers: Sequence[Mapping[str, Any]], lights: int | None = None) -> bytes:
    """Layers as the device takes them, fitted to its number of lights if that is given."""
    result = bytearray((len(layers),))
    for layer in layers:
        select, move, move_all = layer["select"], layer["move"], layer["move_all"]
        if lights:
            select, move, move_all = _fit(layer, lights)
        start, width = layer["area"]
        body = bytes(
            (
                width << 4 | start,
                *select,
                layer["flags"],
                len(layer["brightness"]),
                *(value for block in layer["brightness"] for value in block),
                layer["distribution"],
                layer["colour_speed"],
                layer["colour_retention"],
                len(layer["palette"]),
                *(value for colour in layer["palette"] for value in colour),
                *move,
                *move_all,
                layer["priority"],
            )
        ) + bytes.fromhex(layer.get("rest", ""))
        if len(body) > 0xFF:
            raise ValueError("a layer has too many colours")
        result.append(len(body))
        result += body
    return bytes(result)


def decode_layers(param: bytes) -> list[dict[str, Any]]:
    """The way back, so that a scene can be the start of an own effect."""
    layers, at = [], 1
    for _ in range(param[0]):
        body = param[at + 1 : at + 1 + param[at]]
        at += 1 + param[at]
        blocks = 6 + body[5] * 6
        colours = blocks + 4 + body[blocks + 3] * 3
        layers.append(
            {
                "area": [body[0] & 0xF, body[0] >> 4],
                "select": list(body[1:4]),
                "flags": body[4],
                "brightness": [list(body[i : i + 6]) for i in range(6, blocks, 6)],
                "distribution": body[blocks],
                "colour_speed": body[blocks + 1],
                "colour_retention": body[blocks + 2],
                "palette": [list(body[i : i + 3]) for i in range(blocks + 4, colours, 3)],
                "move": list(body[colours : colours + 3]),
                "move_all": list(body[colours + 3 : colours + 6]),
                "priority": body[colours + 6],
                "rest": body[colours + 7 :].hex(),
            }
        )
    return layers


def describe(model: Model, available: Mapping[str, Scene]) -> dict[str, Any]:
    """What the effect lab in the side panel needs to know about a device."""
    return {
        "kinds": kinds(model),
        "lights": model.lights,
        "families": {name: list(styles) for name, (_, styles) in FAMILIES.items()},
        "paint_styles": list(PAINT_STYLES),
        "music_modes": list(MUSIC_MODES),
        "templates": templates(model.lights),
        "scenes": [
            {"name": scene.name, "category": scene.category, "layered": scene.type == BODY_LAYERS}
            for scene in available.values()
        ],
    }


def warm_up(model: Model) -> None:
    """Read the files of a model."""
    catalogue(model.sku)
    templates(model.lights)
