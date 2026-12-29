import pytest
from homeassistant.setup import async_setup_component

from custom_components.govee_h60a1.effects import Library

from .test_integration import BLUE, MAIN, RED, ready, switch, until

BLACK = (0, 0, 0)
P = "govee_h60a1"


def app_shows_one_percent_blue(fake):
    """The owner's snapshot: panel off, all segments blue at 1%."""
    fake.colours = [BLUE] * 13 + [(255, 255, 255)]
    fake.levels = [1] * 13 + [0]
    fake.level = 100
    fake.on = True


ONE_PERCENT_BLUE = {
    "brightness": 100,
    "zones": [{"rgb": [0, 0, 255], "kelvin": None, "brightness": 1}] * 13
    + [{"rgb": [0, 0, 0], "kelvin": None, "brightness": 100}],
}


@pytest.fixture
async def lamp(hass, setup, fake):
    lamp = await setup(ble=True)
    await ready(lamp)
    return lamp


@pytest.fixture
def entry(hass, lamp):
    return hass.config_entries.async_entries(P)[0]


class Panel:
    """The browser's side of the websocket."""

    def __init__(self, client, entry_id):
        self.client, self.entry_id = client, entry_id

    async def call(self, command, **data):
        await self.client.send_json_auto_id({"type": f"{P}/effects/{command}", "entry_id": self.entry_id, **data})
        while (answer := await self.client.receive_json())["type"] != "result":
            pass
        return answer["result"] if answer["success"] else answer["error"]

    async def save(self, name, data=ONE_PERCENT_BLUE, item_id=None):
        return await self.call("save", item={"id": item_id, "name": name, "kind": "snapshot", "data": data})


@pytest.fixture
async def panel(hass, entry, hass_ws_client):
    assert await async_setup_component(hass, "websocket_api", {})
    return Panel(await hass_ws_client(hass), entry.entry_id)


async def test_snapshot_becomes_an_effect(hass, lamp, fake, panel):
    assert "1% blue" not in hass.states.get(MAIN).attributes["effect_list"]
    saved = await panel.save("1% blue")
    assert saved["name"] == "1% blue"
    assert hass.states.get(MAIN).attributes["effect_list"][:2] == ["1% blue", "Sunrise"]
    assert hass.states.get(MAIN).attributes["effect"] is None

    await switch(hass, "turn_on", MAIN, rgb_color=RED, brightness=255)
    await switch(hass, "turn_off", MAIN)
    fake.commands.clear()
    await switch(hass, "turn_on", MAIN, effect="1% blue")
    assert fake.on and fake.colours == [BLUE] * 13 + [BLACK] and fake.levels[:13] == [1] * 13
    assert hass.states.get(MAIN).attributes["effect"] == "1% blue"
    assert hass.states.get("light.lampe_panel").state == "off"
    # Nothing may flash up: the panel goes dark and the level down before the colour comes.
    frames = [bytes.fromhex(command) for command in fake.commands]
    assert len(frames) == 5
    assert frames[0][1:7] == bytes((5, 0x15, 1, 0, 0, 0))
    assert frames[2][1:5] == bytes((5, 0x15, 2, 1))
    assert frames[3][1:7] == bytes((5, 0x15, 1, 0, 0, 255))

    await switch(hass, "turn_on", "light.lampe_segment_1", rgb_color=RED)
    assert hass.states.get(MAIN).attributes["effect"] is None


async def test_recognises_what_the_app_shows(hass, lamp, fake, panel):
    await panel.save("1% blue")
    app_shows_one_percent_blue(fake)
    await lamp._read()
    assert lamp.snapshot() == ONE_PERCENT_BLUE
    assert hass.states.get(MAIN).attributes["effect"] == "1% blue"


async def test_painting_sends_only_what_changed(hass, lamp, fake, panel):
    data = lamp.snapshot()
    fake.commands.clear()
    data["zones"][3] = {"rgb": [255, 0, 0], "kelvin": None, "brightness": 100}
    await panel.call("preview", item={"kind": "snapshot", "data": data})
    assert fake.colours[3] == RED and fake.colours[4] == (10, 20, 30)
    assert len(fake.commands) == 2  # the colour and the power


async def test_white(hass, lamp, fake, panel):
    white = {"rgb": [255, 200, 150], "kelvin": 4000, "brightness": 100}
    await panel.call("preview", item={"kind": "snapshot", "data": {"brightness": 60, "zones": [white] * 14}})
    assert fake.kelvin == 4000 and fake.level == 60
    data = lamp.snapshot()
    await panel.save("White", data)
    await switch(hass, "turn_on", MAIN, rgb_color=RED)
    await switch(hass, "turn_on", MAIN, effect="White")
    assert fake.kelvin == 4000
    assert hass.states.get(MAIN).attributes["color_mode"] == "color_temp"


async def test_changing_and_deleting(hass, lamp, entry, panel):
    item = await panel.save("A")
    assert (await panel.save("A"))["message"] == "name_taken"
    assert (await panel.save(" "))["message"] == "invalid_name"
    assert (await panel.save("B", item_id="nope"))["message"] == "not_found"
    assert (await panel.save("C", {**ONE_PERCENT_BLUE, "zones": []}))["code"] == "invalid"
    assert (await panel.save("C", {"zones": 1}))["code"] == "invalid"
    assert (await panel.save("B", item_id=item["id"]))["id"] == item["id"]

    assert await hass.config_entries.async_reload(entry.entry_id)
    await until(lambda: entry.runtime_data.ble.connected)
    assert hass.states.get(MAIN).attributes["effect_list"][:2] == ["B", "Sunrise"]
    assert await panel.call("apply", item_id=item["id"]) is None
    assert await panel.call("delete", item_id=item["id"]) is None
    assert (await panel.call("apply", item_id=item["id"]))["message"] == "not_found"
    assert "B" not in hass.states.get(MAIN).attributes["effect_list"]


async def test_panel_follows_the_lamp(hass, lamp, entry, hass_ws_client):
    client = await hass_ws_client(hass)
    await client.send_json_auto_id({"type": f"{P}/subscribe"})
    assert (await client.receive_json())["success"]

    async def device():
        [found] = (await client.receive_json())["event"]["devices"]
        return found

    first = await device()
    assert (first["segments"], first["panel_zone"], first["entity_id"]) == (13, 13, MAIN)
    assert first["available"] and len(first["state"]["zones"]) == 14
    await switch(hass, "turn_on", MAIN, rgb_color=RED)
    while (await device())["state"]["zones"][0]["rgb"] != [255, 0, 0]:
        pass
    await hass.config_entries.async_unload(entry.entry_id)
    while (await client.receive_json())["event"]["devices"]:
        pass


async def test_needs_an_admin(hass, lamp, entry, hass_ws_client, hass_read_only_access_token):
    client = await hass_ws_client(hass, hass_read_only_access_token)
    answer = await Panel(client, entry.entry_id).save("A")
    assert answer["code"] == "unauthorized"


async def test_removing_the_lamp_removes_the_rest(hass, lamp, entry, panel):
    from homeassistant.components import frontend

    await panel.save("A")
    assert frontend.async_panel_exists(hass, "govee")
    await hass.config_entries.async_remove(entry.entry_id)
    assert not frontend.async_panel_exists(hass, "govee")
    library = Library(hass, entry.entry_id)
    await library.load()
    assert library.items == []


async def test_a_panel_that_the_app_switched_off_lights_up_again(hass, lamp, fake, panel):
    app_shows_one_percent_blue(fake)
    await lamp._read()
    data = lamp.snapshot()
    data["zones"][13] = {"rgb": [255, 0, 0], "kelvin": None, "brightness": 100}
    await panel.call("preview", item={"kind": "snapshot", "data": data})
    assert fake.colours[13] == RED and fake.levels == [1] * 13 + [100]


async def test_a_colour_for_the_whole_lamp_ends_the_dimming(hass, lamp, fake, panel):
    app_shows_one_percent_blue(fake)
    await lamp._read()
    await switch(hass, "turn_on", MAIN, rgb_color=RED)
    assert fake.colours == [RED] * 14 and fake.levels == [100] * 14
