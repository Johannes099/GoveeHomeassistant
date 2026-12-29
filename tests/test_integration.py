import asyncio

import pytest
from homeassistant.exceptions import HomeAssistantError

from custom_components.govee_h60a1 import ble as ble_module
from custom_components.govee_h60a1 import protocol

from .conftest import ADDRESS, DEVICE, HOST

MAIN = "light.lampe"
SEGMENTS = [f"light.lampe_segment_{n}" for n in range(1, 14)]
RED, BLUE = (255, 0, 0), (0, 0, 255)


async def until(check, limit=5):
    async with asyncio.timeout(limit):
        while not check():
            await asyncio.sleep(0.01)


async def switch(hass, service, entity, **data):
    await hass.services.async_call("light", service, {"entity_id": entity, **data}, blocking=True)


async def ready(lamp):
    """Connected, and the first read is done."""
    await until(lambda: lamp.ble.connected and lamp.known and lamp.zones[13].look.rgb == (10, 20, 30))


ALL_ENCRYPTIONS = pytest.mark.parametrize("fake", [(0,), (1,), (2, 100), (2, 20)], indirect=True)


def test_frames():
    assert protocol.zone_rgb([0, 13], RED).hex(" ") == "33 05 15 01 ff 00 00 00 00 00 00 00 01 20 00 00 00 00 00 fc"
    assert protocol.power(True).hex(" ", 1)[:8] == "33 01 01"


@ALL_ENCRYPTIONS
async def test_state_and_commands_with_every_encryption(hass, setup, fake):
    lamp = await setup(ble=True)
    await ready(lamp)
    assert (lamp.firmware, lamp.hardware, lamp.min_kelvin) == ("1.02.35", "1.04.03", 2700)
    assert hass.states.get(MAIN).attributes["brightness"] == 204
    await switch(hass, "turn_on", SEGMENTS[4], rgb_color=RED, brightness=128)
    assert fake.colours[4] == RED and fake.levels[4] == 50
    assert fake.colours[3] == (10, 20, 30)
    assert lamp.last_route == "bluetooth"


async def test_scene_becomes_one_command_per_colour(hass, setup, fake):
    await ready(await setup(ble=True))
    await asyncio.gather(
        *(switch(hass, "turn_on", s, rgb_color=RED if n < 7 else BLUE) for n, s in enumerate(SEGMENTS))
    )
    assert len(fake.commands) == 2
    assert fake.colours[:13] == [RED] * 7 + [BLUE] * 6


async def test_slider_sends_only_the_newest_value(hass, setup, fake):
    await ready(await setup(ble=True))
    await asyncio.gather(*(switch(hass, "turn_on", SEGMENTS[0], rgb_color=(n, 0, 1)) for n in range(100)))
    assert len(fake.commands) <= 2
    assert fake.colours[0] == (99, 0, 1)


async def test_one_segment_from_off_lights_only_that_segment(hass, setup, fake):
    lamp = await setup(ble=True)
    await ready(lamp)
    await switch(hass, "turn_off", MAIN)
    assert not fake.on
    await switch(hass, "turn_on", SEGMENTS[2], rgb_color=RED)
    assert fake.on
    assert [zone for zone, colour in enumerate(fake.colours) if colour != (0, 0, 0)] == [2]
    assert hass.states.get(SEGMENTS[2]).state == "on"
    assert hass.states.get(SEGMENTS[3]).state == "off"
    # The last lit segment takes the lamp with it, and the lamp comes back lit.
    await switch(hass, "turn_off", SEGMENTS[2])
    assert not fake.on
    await switch(hass, "turn_on", MAIN)
    assert fake.on and all(colour != (0, 0, 0) for colour in fake.colours)


async def test_whole_lamp_and_segments_in_one_scene(hass, setup, fake):
    await ready(await setup(ble=True))
    await switch(hass, "turn_off", MAIN)
    await asyncio.gather(
        switch(hass, "turn_on", SEGMENTS[0], rgb_color=RED), switch(hass, "turn_on", MAIN, rgb_color=BLUE)
    )
    assert fake.colours == [RED] + [BLUE] * 13


async def test_white_stays_in_range(hass, setup, fake):
    await ready(await setup(ble=True))
    await switch(hass, "turn_on", MAIN, color_temp_kelvin=2000)
    assert fake.kelvin == 2700
    assert hass.states.get(MAIN).attributes["color_mode"] == "color_temp"
    await switch(hass, "turn_on", "light.lampe_panel", rgb_color=RED)
    assert fake.colours[13] == RED


async def test_follows_changes_from_elsewhere(hass, setup, fake):
    await ready(await setup(ble=True))
    fake.tell(0xEE, 0x30, 1, 0)
    assert hass.states.get(MAIN).state == "off"
    fake.tell(0xEE, 0x20, 40)
    assert hass.states.get(MAIN).attributes["brightness"] is None  # it is off
    fake.tell(0xEE, 0x30, 1, 1)
    assert hass.states.get(MAIN).attributes["brightness"] == 102


async def test_reconnects(hass, setup, fake, monkeypatch):
    monkeypatch.setattr(ble_module, "FIRST_RETRY", 0.01)
    lamp = await setup(ble=True)
    await ready(lamp)
    fake.drop()
    assert not lamp.ble.connected
    await until(lambda: lamp.ble.connected)
    assert fake.connects == 2
    await switch(hass, "turn_on", SEGMENTS[0], rgb_color=RED)
    assert fake.colours[0] == RED


async def test_a_restart_lets_the_lamp_go(hass, setup, fake):
    """A connection that stays open hides the lamp from the next start."""
    await ready(await setup(ble=True))
    hass.bus.async_fire("homeassistant_stop")
    await until(lambda: not fake.is_connected)


async def test_a_stale_connection_is_closed_and_any_error_is_retried(hass, setup, fake, bluetooth, monkeypatch):
    monkeypatch.setattr(ble_module, "FIRST_RETRY", 0.01)
    bluetooth.close_stale.side_effect = [KeyError("dbus"), None]
    await ready(await setup(ble=True))
    assert bluetooth.close_stale.await_count == 2


async def test_a_lost_lamp_becomes_unavailable(hass, setup, fake, bluetooth):
    """Entities have to hear of it at once, not only with the next change."""
    await ready(await setup(ble=True))
    assert hass.states.get(MAIN).state == "on"
    bluetooth.visible = False
    fake.drop()
    await until(lambda: hass.states.get(MAIN).state == "unavailable", 2)


async def test_a_silent_lamp_becomes_unavailable(hass, setup, fake, bluetooth, monkeypatch):
    monkeypatch.setattr(ble_module, "KEEPALIVE_INTERVAL", 0.05)
    monkeypatch.setattr(ble_module, "REPLY_TIMEOUT", 0.05)
    await ready(await setup(ble=True))
    bluetooth.visible = False
    fake.silent = True
    await until(lambda: hass.states.get(MAIN).state == "unavailable", 2)


async def test_says_when_only_a_shelly_hears_the_lamp(hass, setup, bluetooth):
    bluetooth.visible, bluetooth.heard = False, True
    lamp = await setup(ble=True)
    await until(lambda: lamp.ble.last_error)
    assert "Shelly" in lamp.ble.last_error


async def test_silent_lamp_falls_back_to_the_cloud(hass, setup, fake, cloud, monkeypatch):
    monkeypatch.setattr(ble_module, "REPLY_TIMEOUT", 0.05)
    lamp = await setup(ble=True, cloud=True)
    await ready(lamp)
    fake.silent = True
    await switch(hass, "turn_on", SEGMENTS[0], rgb_color=RED)
    assert cloud == [("segmentedColorRgb", {"segment": [0], "rgb": 0xFF0000})]
    assert lamp.last_route == "cloud"


async def test_error_without_any_way(hass, setup, bluetooth, quick):
    bluetooth.visible = False
    lamp = await setup(ble=True)
    with pytest.raises(HomeAssistantError, match="no Bluetooth adapter or ESPHome Bluetooth proxy"):
        await lamp.set_zones([0])


async def test_without_bluetooth_lan_and_cloud_share_the_work(hass, setup, lan, cloud):
    lamp = await setup(lan=True, cloud=True)
    assert hass.states.get("light.lampe_panel") is None
    lamp._lan_status(HOST, {"onOff": 1, "brightness": 70, "color": {"r": 1, "g": 2, "b": 3}, "colorTemInKelvin": 0})
    assert hass.states.get(MAIN).state == "on"
    lan.clear()
    await switch(hass, "turn_on", MAIN, rgb_color=BLUE)
    assert ("colorwc", {"color": {"r": 0, "g": 0, "b": 255}, "colorTemInKelvin": 0}) in lan
    assert not cloud
    await asyncio.gather(*(switch(hass, "turn_on", s, rgb_color=RED, brightness=255) for s in SEGMENTS))
    everything = list(range(13))
    assert cloud == [
        ("segmentedColorRgb", {"segment": everything, "rgb": 0xFF0000}),
        ("segmentedBrightness", {"segment": everything, "brightness": 100}),
    ]


async def test_lan_reports_do_not_wipe_out_segments(hass, setup):
    lamp = await setup(lan=True, cloud=True)
    report = {"onOff": 1, "brightness": 70, "color": {"r": 1, "g": 2, "b": 3}, "colorTemInKelvin": 0}
    lamp._lan_status(HOST, report)
    await switch(hass, "turn_on", SEGMENTS[0], rgb_color=RED)
    lamp._changed_at = 0
    lamp._lan_status(HOST, report)
    assert lamp.zones[0].look.rgb == RED


async def test_unload(hass, setup, fake):
    lamp = await setup(ble=True)
    await ready(lamp)
    [entry] = hass.config_entries.async_entries("govee_h60a1")
    assert await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()
    assert not fake.is_connected


async def test_config_flow(hass, setup):
    result = await hass.config_entries.flow.async_init("govee_h60a1", context={"source": "user"})
    assert result["type"] == "form"
    configure = hass.config_entries.flow.async_configure
    for wrong, error in (
        ({}, {"base": "nothing"}),
        ({"address": "abc"}, {"address": "invalid_address"}),
        ({"host": "lamp"}, {"host": "invalid_host"}),
    ):
        result = await configure(result["flow_id"], wrong)
        assert result["errors"] == error
    result = await configure(result["flow_id"], {"address": ADDRESS.lower(), "api_key": "key"})
    assert result["type"] == "create_entry" and result["title"] == "Wohnzimmer"
    assert result["data"] == {"model": "H60A1", "address": ADDRESS, "api_key": "key", "device_id": DEVICE}
    await hass.async_block_till_done()

    entry = result["result"]
    result = await hass.config_entries.flow.async_init(
        "govee_h60a1", context={"source": "reconfigure", "entry_id": entry.entry_id}
    )
    result = await configure(result["flow_id"], {"address": ADDRESS, "host": HOST})
    assert result["reason"] == "reconfigure_successful"
    assert entry.data == {"model": "H60A1", "address": ADDRESS, "host": HOST}
    await hass.async_block_till_done()
    await hass.config_entries.async_unload(entry.entry_id)
