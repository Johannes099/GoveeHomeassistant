"""The frames of the effect lab. The expected bytes come from the encoders of ha-govee-led-ble 7.41."""

import pytest
import voluptuous as vol

from custom_components.govee_h60a1 import lab
from custom_components.govee_h60a1.models import H60A1, MODELS, model_from_name

H617E = MODELS["H617E"]
RED, BLUE = [255, 0, 0], [0, 0, 255]


def body(effect):
    """Join the frames again and check how they were cut."""
    frames = effect.upload
    assert all(len(frame) == 20 and frame[0] == 0xA3 for frame in frames)
    assert [frame[1] for frame in frames] == [*range(len(frames) - 1), 0xFF]
    data = b"".join(frame[2:-1] for frame in frames)
    assert data[:2] == bytes((1, len(frames)))
    return data[2:]


@pytest.mark.parametrize("model", MODELS.values(), ids=MODELS)
def test_every_scene_can_be_played(model):
    scenes = lab.catalogue(model.sku)
    assert len(scenes) >= 15
    for scene in scenes.values():
        effect = scene.effect()
        assert effect.start[:3] == bytes((0x33, 5, 4)) and effect.start[3:5] == scene.code.to_bytes(2, "little")
        if scene.type:
            assert body(effect).startswith(bytes((scene.type,)) + scene.param)
        if scene.type == lab.BODY_LAYERS:
            layers = lab.decode_layers(scene.param)
            assert lab.LAYERS({"layers": layers})["layers"] == layers
            assert lab.encode_layers(layers) == scene.param.rstrip(b"\0") or lab.encode_layers(layers) == scene.param


def test_old_strips_do_not_get_new_scenes():
    old = lab.scenes(H617E, (1, 5, 0), (1, 0, 3))
    new = lab.scenes(H617E, (1, 6, 0), (1, 0, 3))
    assert len(old) == 169 and len(new) == 240
    assert not any(scene.format for scene in old.values())


def test_palette_frames():
    data = {"effects": [["marquee", "gather"]], "speed": 50, "colours": [RED, [0, 255, 0], BLUE] * 2}
    effect = lab.build(H617E, "palette", lab.PALETTE(data), "an id")
    assert [frame.hex(" ") for frame in effect.upload] == [
        "a3 00 01 02 04 03 04 32 12 ff 00 00 00 ff 00 00 00 ff ff 83",
        "a3 ff 00 00 00 ff 00 00 00 ff 00 00 00 00 00 00 00 00 00 5c",
    ]
    assert effect.start[:3] == bytes((0x33, 5, 0x0A)) and 1 <= effect.start[3] <= 240
    data = {"effects": [["fade", "sections"], ["chasing", "counterclockwise"]], "speed": 70, "colours": [RED, BLUE]}
    effect = lab.build(H617E, "palette", lab.PALETTE(data), "an id")
    assert [frame.hex(" ") for frame in effect.upload] == [
        "a3 00 01 02 04 ff 00 46 06 ff 00 00 00 00 ff 04 00 01 08 16",
        "a3 ff 0a 00 00 00 00 00 00 00 00 00 00 00 00 00 00 00 00 56",
    ]


def test_paint_frames():
    lights = [RED, RED, None, None, None, BLUE, *[None] * 23, RED]
    data = {"style": "clockwise", "speed": 60, "brightness": 90, "background": [1, 2, 3], "lights": lights}
    effect = lab.build(H617E, "paint", lab.PAINT(data), "an id")
    assert [frame.hex(" ") for frame in effect.upload] == [
        "a3 00 01 02 03 09 3c 5a 01 02 03 02 03 ff 00 00 00 01 1d 2e",
        "a3 ff 01 00 00 ff 05 00 00 00 00 00 00 00 00 00 00 00 00 a7",
    ]


def test_colours_that_the_device_does_not_take():
    crossing = {"effects": [["crossing", "default"]], "speed": 5, "colours": [RED] * 3}
    lab.PALETTE(crossing)
    for wrong in (
        {**crossing, "colours": [RED] * 4},
        {**crossing, "effects": [["crossing", "default"], ["fade", "whole"]]},
        {**crossing, "effects": [["fade", "clockwise"]]},
        {**crossing, "effects": [["nothing", "whole"]]},
        {**crossing, "speed": 101},
        {**crossing, "colours": [[1, 2, 300]]},
    ):
        with pytest.raises(vol.Invalid):
            lab.PALETTE(wrong)


def test_layers_are_fitted_to_the_lights():
    layer = {**lab.templates(30)[0]["layers"][0], "area": [0, 5], "select": [1, 1, 0], "move": [16, 200, 9]}
    [fitted] = lab.decode_layers(lab.encode_layers([layer], 30))
    assert fitted["select"] == [1, 0, 15] and fitted["move"] == [16, 13, 9]
    layer["select"] = [2, 40, 30]
    [fitted] = lab.decode_layers(lab.encode_layers([layer], 30))
    assert fitted["select"] == [2, 15, 15]


def test_every_template_can_be_played():
    for sku in ("H617A", "H617C", "H617E", "H617F"):
        model = MODELS[sku]
        for template in lab.templates(model.lights):
            data = lab.LAYERS({"layers": template["layers"]})
            assert body(lab.build(model, "layers", data))[0] == lab.BODY_LAYERS


def test_music():
    effect = lab.build(H617E, "music", lab.MUSIC({"mode": "spectrum", "sensitivity": 80, "colour": BLUE}))
    assert effect.start.hex(" ").startswith("33 05 13 04 50 00 01 00 00 ff 00") and not effect.upload
    effect = lab.build(H617E, "music", lab.MUSIC({"mode": "rhythm", "sensitivity": 80, "calm": True}))
    assert effect.start.hex(" ").startswith("33 05 13 03 50 01 00 00")


def test_a_model_plays_only_its_own_kinds():
    assert lab.kinds(H60A1) == ["palette"]
    assert lab.kinds(H617E) == ["palette", "paint", "layers", "music"]
    with pytest.raises(ValueError, match="H60A1"):
        lab.build(H60A1, "music", lab.MUSIC({"mode": "rhythm", "sensitivity": 1}))
    with pytest.raises(ValueError, match="30 lights"):
        lab.build(
            H617E, "paint", {"style": "cycle", "speed": 1, "brightness": 1, "background": RED, "lights": [None] * 15}
        )


def test_model_from_name():
    names = {"GVH617E1A2B": "H617E", "ihoment_H617E_1A2B": "H617E", "GV60A148DE": "H60A1", "GBK_H617A_1": "H617A"}
    for name, sku in names.items():
        assert model_from_name(name).sku == sku
    assert model_from_name("Govee_H6199_1234") is None and model_from_name(None) is None
