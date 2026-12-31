"""Bulbs, lamps and TV backlights. Colour frames and names come from the tests of ha-govee-led-ble."""

import json
from pathlib import Path

import pytest

from custom_components.govee_h60a1 import lab, protocol
from custom_components.govee_h60a1.models import MODELS, model_from_name

from .fake_lamp import FakeLamp, pad
from .test_effects import Panel
from .test_integration import BLUE, MAIN, RED, switch, until

BULBS = ["H6006", "H6008", "H600A", "H600B", "H601C"]
TV = ["H605C", "H6097", "H6099", "H66A0", "H8604"]
LAMPS = [
    sku for sku, model in MODELS.items() if not model.whole and model.panel_zone is None and not sku.startswith("H617")
]


class FakeBulb(FakeLamp):
    """One colour in a mode of its own; it knows no segments."""

    count = 1

    def __init__(self):
        super().__init__()
        self.mode, self.colour = b"\x0d", (10, 20, 30)

    def _handle(self, frame):
        if frame[:3] == b"\x33\x05\x0d":
            self.commands.append(frame.hex())
            self.mode, self.on = b"\x0d", True
            self.kelvin = int.from_bytes(frame[6:8], "big")
            self.colour = tuple(frame[3:6])
            self.tell(0x33, 5, 0)
            return
        assert frame[:3] != b"\x33\x05\x15" and frame[:2] != b"\xaa\xa5"
        super()._handle(frame)

    def _answer(self, frame):
        if frame[1] == 5 and self.mode == b"\x0d":
            self.tell(0xAA, 5, 0x0D, *self.colour, *self.kelvin.to_bytes(2, "big"))
        elif frame[1] == 7:
            self.tell(0xAA, 7, *b"1.02.01")  # some bulbs leave out the 3
        else:
            super()._answer(frame)


class FakeSections(FakeLamp):
    def __init__(self, sku):
        self.count, self.page = MODELS[sku].segments, MODELS[sku].page
        super().__init__()


@pytest.fixture
def fake(request):
    sku = request.node.callspec.params["sku"]
    return FakeBulb() if sku in BULBS else FakeSections(sku)


async def reread(lamp):
    lamp._changed_at = 0
    await lamp._read()


@pytest.mark.parametrize("sku", BULBS)
async def test_bulb(hass, setup, fake, sku):
    lamp = await setup(ble=True, model=sku)
    await until(lambda: lamp.known and lamp.look.rgb == (10, 20, 30))
    assert hass.states.async_entity_ids("light") == [MAIN] and lamp.hardware == "1.02.01"
    await switch(hass, "turn_on", MAIN, rgb_color=(17, 34, 51))
    assert bytes.fromhex(fake.commands[0]) == pad(0x33, 5, 0x0D, 17, 34, 51)
    await switch(hass, "turn_on", MAIN, color_temp_kelvin=2700, brightness=128)
    await reread(lamp)
    state = hass.states.get(MAIN).attributes
    assert (state["color_mode"], state["color_temp_kelvin"], state["brightness"]) == ("color_temp", 2700, 128)
    fake.colour, fake.kelvin = BLUE, 0  # from the app
    await reread(lamp)
    assert hass.states.get(MAIN).attributes["rgb_color"] == BLUE
    await switch(hass, "turn_on", MAIN, effect="Forest")
    assert fake.uploads[0][0] == lab.BODY_PALETTE_SCENE
    assert fake.mode[1:3] == lamp.scenes["Forest"].code.to_bytes(2, "little")
    await reread(lamp)
    assert hass.states.get(MAIN).attributes["effect"] == "Forest"
    await switch(hass, "turn_off", MAIN)
    assert not fake.on


@pytest.mark.parametrize("sku", ["H6008"])
async def test_bulb_snapshot(hass, setup, fake, sku, hass_ws_client):
    lamp = await setup(ble=True, model=sku)
    await until(lambda: lamp.known)
    [entry] = hass.config_entries.async_entries("govee_h60a1")
    panel = Panel(await hass_ws_client(hass), entry.entry_id)
    zones = [{"rgb": list(RED), "kelvin": None, "brightness": 40}]
    await panel.call("save", item={"name": "Mine", "kind": "snapshot", "data": {"brightness": 30, "zones": zones}})
    await switch(hass, "turn_on", MAIN, effect="Mine")
    assert fake.colour == RED and fake.level == 30


@pytest.mark.parametrize("sku", LAMPS)
async def test_segments(hass, setup, fake, sku):
    lamp = await setup(ble=True, model=sku)
    count = MODELS[sku].segments
    await until(lambda: lamp.known and lamp.zones[-1].look.rgb == (10, 20, 30))
    assert len(hass.states.async_entity_ids("light")) == count + 1
    await switch(hass, "turn_on", f"light.lampe_segment_{count}", rgb_color=RED, brightness=128)
    assert fake.colours == [(10, 20, 30)] * (count - 1) + [RED] and fake.levels[-1] == 50
    kelvin = MODELS[sku].max_kelvin
    await switch(hass, "turn_on", MAIN, color_temp_kelvin=kelvin)
    await reread(lamp)
    assert fake.kelvin == kelvin and hass.states.get(MAIN).attributes["color_temp_kelvin"] == kelvin


@pytest.mark.parametrize("sku", TV)
async def test_an_edge_of_the_tv_shares_its_brightness(hass, setup, fake, sku):
    lamp = await setup(ble=True, model=sku)
    await until(lambda: lamp.known and lamp.zones[-1].look.rgb == (10, 20, 30))
    await switch(hass, "turn_on", "light.lampe_segment_5", rgb_color=RED, brightness=128)
    assert fake.levels == [100] * 3 + [50] * 4 + [100] * 7
    assert [zone.brightness for zone in lamp.zones] == fake.levels
    assert [n for n, colour in enumerate(fake.colours) if colour == RED] == [4]


@pytest.mark.parametrize("sku", ["H6006"])
def test_frames_of_a_bulb(sku):
    white = protocol.whole_kelvin(2700, (255, 174, 84))
    assert white == pad(*bytes.fromhex("33050dffffff0a8cffae54"))


@pytest.mark.parametrize("sku", MODELS)
def test_every_model_is_discovered_and_complete(sku):
    folder = Path(lab.__file__).parent
    names = {item["local_name"] for item in json.loads((folder / "manifest.json").read_text())["bluetooth"]}
    assert {f"ihoment_{sku}_*", f"GV{sku[1:]}*"} <= names or sku == "H60A1"
    for name in (f"ihoment_{sku}_1A2B", f"Govee_{sku}_1A2B", f"GV{sku}1A2B", f"GV{sku[1:]}1A2B"):
        assert model_from_name(name) is MODELS[sku]
    model = MODELS[sku]
    assert not model.edges or sum(model.edges) == model.segments
    assert lab.describe(model, lab.catalogue(sku))["scenes"]
