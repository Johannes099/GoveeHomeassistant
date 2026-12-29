"""An H617E strip, and effects that run on the device."""

import asyncio

import pytest
from homeassistant.exceptions import HomeAssistantError
from homeassistant.setup import async_setup_component

from custom_components.govee_h60a1 import ble as ble_module
from custom_components.govee_h60a1 import lab
from custom_components.govee_h60a1 import lamp as lamp_module

from .conftest import ADDRESS
from .fake_lamp import FakeStrip
from .test_effects import Panel
from .test_integration import BLUE, MAIN, RED, ready, switch, until

SEGMENTS = [f"light.lampe_segment_{n}" for n in range(1, 16)]
PALETTE = {"effects": [["fade", "whole"]], "speed": 40, "colours": [[255, 0, 0], [0, 0, 255]]}


@pytest.fixture
def fake(request):
    return FakeStrip(*getattr(request, "param", ()))


@pytest.fixture
async def strip(hass, setup, fake):
    lamp = await setup(ble=True, model="H617E")
    await until(lambda: lamp.ble.connected and lamp.known and lamp.zones[14].look.rgb == (10, 20, 30))
    return lamp


@pytest.fixture
async def panel(hass, strip, hass_ws_client):
    assert await async_setup_component(hass, "websocket_api", {})
    [entry] = hass.config_entries.async_entries("govee_h60a1")
    return Panel(await hass_ws_client(hass), entry.entry_id)


def effect(hass):
    return hass.states.get(MAIN).attributes["effect"]


async def test_segments(hass, strip, fake):
    assert hass.states.get("light.lampe_ring") is None and hass.states.get("light.lampe_panel") is None
    assert len(hass.states.async_entity_ids("light")) == 16
    await asyncio.gather(
        *(switch(hass, "turn_on", s, rgb_color=RED if n < 7 else BLUE) for n, s in enumerate(SEGMENTS))
    )
    assert fake.colours == [RED] * 7 + [BLUE] * 8
    await switch(hass, "turn_off", MAIN)
    await switch(hass, "turn_on", SEGMENTS[14], rgb_color=RED, brightness=128)
    assert fake.on and fake.levels[14] == 50
    assert [n for n, colour in enumerate(fake.colours) if colour != (0, 0, 0)] == [14]


async def test_white_survives_reading(hass, strip, fake):
    await switch(hass, "turn_on", MAIN, color_temp_kelvin=9000)
    assert fake.kelvin == 9000
    strip._changed_at = 0
    await strip._read()
    assert hass.states.get(MAIN).attributes["color_temp_kelvin"] == 9000


async def test_white_from_the_app(hass, strip, fake):
    fake.colours, fake.kelvin = [(255, 180, 107)] * 15, 3000
    await strip._read()
    assert hass.states.get(MAIN).attributes["color_temp_kelvin"] == 3000


@pytest.mark.parametrize("fake", [(0,), (1,), (2, 100), (2, 20)], indirect=True)
async def test_scene(hass, strip, fake):
    await switch(hass, "turn_off", MAIN)
    scene = strip.scenes["Forest"]
    await switch(hass, "turn_on", MAIN, effect="Forest", brightness=255)
    assert fake.on and fake.level == 100
    [(kind, body)] = fake.uploads
    assert kind == 2 and body.startswith(scene.param)
    assert fake.mode[:3] == bytes((4, *scene.code.to_bytes(2, "little")))
    strip._changed_at = 0
    await strip._read()
    assert effect(hass) == "Forest"
    await switch(hass, "turn_on", MAIN, rgb_color=RED)
    assert effect(hass) is None and fake.colours == [RED] * 15


async def test_recognises_what_the_app_starts(hass, strip, fake):
    fake.mode = bytes((4, *strip.scenes["Forest"].code.to_bytes(2, "little"), 0, 0))
    await strip._read()
    assert effect(hass) == "Forest"
    fake.mode = b"\x15\x01"
    await strip._read()
    assert effect(hass) is None


async def test_own_effect(hass, strip, fake, panel):
    saved = await panel.call("save", item={"name": "Mine", "kind": "palette", "data": PALETTE})
    assert hass.states.get(MAIN).attributes["effect_list"][0] == "Mine"
    await switch(hass, "turn_on", MAIN, effect="Mine")
    assert fake.uploads[0][0] == 4 and fake.mode[:2] == bytes((10, lab.slot(saved["id"])))
    assert effect(hass) == "Mine"
    strip._playing = None  # as after a restart
    await strip._read()
    assert effect(hass) == "Mine"


async def test_layers_and_music(hass, strip, fake, panel):
    fake.layers_prefix = True
    layers = lab.templates(30)[4]["layers"]
    assert await panel.call("preview", item={"kind": "layers", "data": {"layers": layers}}) is None
    assert fake.uploads[-1][0] == 2 and fake.mode[:3] == b"\x04\x92\x01"
    assert await panel.call("preview", item={"kind": "music", "data": {"mode": "rolling", "sensitivity": 9}}) is None
    assert fake.mode[:3] == bytes((0x13, 6, 9))


async def test_wrong_items(hass, strip, fake, panel):
    for item in (
        {"kind": "palette", "data": {**PALETTE, "speed": 1000}},
        {"kind": "paint", "data": {"style": "cycle", "speed": 1, "brightness": 1, "background": [0] * 3, "lights": []}},
    ):
        assert (await panel.call("preview", item=item))["code"] == "invalid"
    assert (await panel.call("preview", item={"kind": "scene", "data": {"name": "?"}}))["code"] == "failed"
    assert not fake.uploads


async def test_refused_effect(hass, strip, fake):
    fake.refuse = True
    with pytest.raises(HomeAssistantError, match="refused"):
        await strip.play_scene("Forest")
    assert fake.mode[0] == 0x15 and strip.ble.connected


async def test_old_hardware_gets_time(hass, strip, fake, monkeypatch):
    monkeypatch.setattr(lamp_module, "SLOW_PAUSE", 0.02)
    pauses = []
    play = ble_module.BleLink.play

    async def spy(self, effect, *, pause=0):
        pauses.append(pause)
        await play(self, effect, pause=pause)

    monkeypatch.setattr(ble_module.BleLink, "play", spy)
    await strip.play_scene("Forest")
    strip.hardware = "1.00.03"
    await strip.play_scene("Forest")
    assert pauses == [0, 0.02]


async def test_lab_describes_the_device(hass, strip, panel):
    async def ask(command, **data):
        await panel.client.send_json_auto_id({"type": f"govee_h60a1/{command}", "entry_id": panel.entry_id, **data})
        return await panel.client.receive_json()

    info = (await ask("lab"))["result"]
    assert info["lights"] == 30 and len(info["scenes"]) == 240 and "layers" in info["kinds"]
    assert len((await ask("lab/scene", name="Forest"))["result"]) == 3
    assert not (await ask("lab/scene", name="Sunrise"))["success"]


async def test_snapshot_of_a_strip(hass, strip, fake, panel):
    data = strip.snapshot()
    data["zones"][3] = {"rgb": [0, 0, 255], "kelvin": None, "brightness": 7}
    await strip.play_scene("Forest")
    assert await panel.call("preview", item={"kind": "snapshot", "data": data}) is None
    assert fake.colours[3] == BLUE and fake.levels[3] == 7 and fake.mode[0] == 0x15
    await panel.save("Look", data)
    assert effect(hass) == "Look"


async def test_config_flow(hass, setup):
    start = hass.config_entries.flow.async_init
    configure = hass.config_entries.flow.async_configure
    flow = await start("govee_h60a1", context={"source": "user"})
    result = await configure(flow["flow_id"], {"model": "H617E", "host": "192.0.2.1"})
    assert result["errors"] == {"address": "needs_address"}
    result = await configure(flow["flow_id"], {"model": "H617E", "address": ADDRESS, "host": "192.0.2.1"})
    assert result["errors"] == {"base": "bluetooth_only"}
    result = await configure(flow["flow_id"], {"model": "H617E", "address": ADDRESS})
    assert result["title"] == "Govee H617E" and result["data"] == {"model": "H617E", "address": ADDRESS}
    await hass.async_block_till_done()
    await hass.config_entries.async_unload(result["result"].entry_id)


@pytest.mark.parametrize("fake", [()], indirect=True)
async def test_h60a1_is_still_the_default(hass, setup, monkeypatch):
    from .fake_lamp import FakeLamp

    lamp = FakeLamp()
    monkeypatch.setattr(
        "custom_components.govee_h60a1.ble.establish_connection",
        lambda *a, disconnected_callback: _connect(lamp, a, disconnected_callback),
    )
    device = await setup(ble=True)
    await ready(device)
    assert device.model.sku == "H60A1" and len(device.scenes) == 79
    await switch(hass, "turn_on", MAIN, effect="Forest")
    assert lamp.mode[0] == 4 and effect(hass) == "Forest"


async def _connect(lamp, _args, disconnected):
    return lamp.connect(disconnected)


async def test_a_restart_lets_the_strip_go(hass, strip, fake, bluetooth):
    bluetooth.close_stale.assert_awaited_once_with(ADDRESS)
    hass.bus.async_fire("homeassistant_stop")
    await until(lambda: not fake.is_connected)
