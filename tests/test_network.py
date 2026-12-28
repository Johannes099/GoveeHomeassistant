"""The LAN and cloud messages themselves."""

import asyncio
import json

import pytest

from custom_components.govee_h60a1 import lan
from custom_components.govee_h60a1.cloud import CloudApi, CloudAuthError, CloudError, CloudLamp

REAL_OPEN, REAL_SEND = lan.LanHub.open, lan.LanHub.send
REAL_CONTROL, REAL_LAMPS, REAL_STATE = CloudApi.control, CloudApi.lamps, CloudApi.state
URL = "https://openapi.api.govee.com/router/api/v1"


async def test_lan_round_trip(monkeypatch, socket_enabled):
    monkeypatch.setattr(lan.LanHub, "open", REAL_OPEN)
    monkeypatch.setattr(lan.LanHub, "send", REAL_SEND)
    received, states = [], []

    class Lamp(asyncio.DatagramProtocol):
        def connection_made(self, transport):
            self.transport = transport

        def datagram_received(self, data, addr):
            message = json.loads(data)["msg"]
            received.append(message)
            if message["cmd"] == "devStatus":
                answer = {"msg": {"cmd": "devStatus", "data": {"onOff": 1, "brightness": 7}}}
                self.transport.sendto(json.dumps(answer).encode(), ("127.0.0.1", lan.LISTEN_PORT))
                self.transport.sendto(b"nonsense", ("127.0.0.1", lan.LISTEN_PORT))

    loop = asyncio.get_running_loop()
    transport, _ = await loop.create_datagram_endpoint(Lamp, local_addr=("127.0.0.1", lan.COMMAND_PORT))
    hub, second = lan.LanHub(), lan.LanHub()
    await hub.open()
    await second.open()
    assert hub.receives and not second.receives  # as next to govee2mqtt
    hub.listen("127.0.0.1", lambda host, state: states.append(state))
    lan.LanLamp(second, "127.0.0.1").white(3000)
    lan.LanLamp(hub, "127.0.0.1").ask()
    await asyncio.sleep(0.1)
    assert received[0] == {"cmd": "colorwc", "data": {"color": {"r": 0, "g": 0, "b": 0}, "colorTemInKelvin": 3000}}
    assert states == [{"onOff": 1, "brightness": 7}]
    for closing in (transport, hub, second):
        closing.close()


async def test_cloud_messages(hass, aioclient_mock, monkeypatch):
    from homeassistant.helpers.aiohttp_client import async_get_clientsession

    monkeypatch.setattr(CloudApi, "control", REAL_CONTROL)
    monkeypatch.setattr(CloudApi, "lamps", REAL_LAMPS)
    monkeypatch.setattr(CloudApi, "state", REAL_STATE)
    api = CloudApi(async_get_clientsession(hass), "key")
    aioclient_mock.get(
        f"{URL}/user/devices",
        json={"code": 200, "data": [{"sku": "H60A1", "device": "A", "deviceName": "N"}, {"sku": "H1", "device": "B"}]},
    )
    assert await api.lamps() == {"A": "N"}
    aioclient_mock.post(f"{URL}/device/control", json={"code": 200})
    await CloudLamp(api, "A").segment_colour([3, 1], (1, 2, 3))
    body, headers = aioclient_mock.mock_calls[-1][2:4]
    assert headers["Govee-API-Key"] == "key"
    assert body["payload"] == {
        "sku": "H60A1",
        "device": "A",
        "capability": {
            "type": "devices.capabilities.segment_color_setting",
            "instance": "segmentedColorRgb",
            "value": {"segment": [1, 3], "rgb": 0x010203},
        },
    }
    aioclient_mock.post(
        f"{URL}/device/state",
        json={"code": 200, "payload": {"capabilities": [{"instance": "powerSwitch", "state": {"value": 1}}]}},
    )
    assert await api.state("A") == {"powerSwitch": 1}
    for status, error in ((401, CloudAuthError), (429, CloudError), (500, CloudError)):
        aioclient_mock.clear_requests()
        aioclient_mock.get(f"{URL}/user/devices", status=status)
        with pytest.raises(error):
            await api.lamps()
