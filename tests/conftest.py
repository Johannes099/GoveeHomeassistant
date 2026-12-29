from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.govee_h60a1 import lamp as lamp_module
from custom_components.govee_h60a1.cloud import CloudApi
from custom_components.govee_h60a1.const import DOMAIN
from custom_components.govee_h60a1.lan import LanHub

from .fake_lamp import FakeLamp

ADDRESS = "D0:C9:07:AA:48:DE"
HOST = "192.0.2.5"
DEVICE = "1D:95:D0:C9:07:AA:48:DE"


@pytest.fixture(autouse=True)
def _setup(enable_custom_integrations, hass):
    """Bluetooth itself is not part of the test."""
    hass.config.components.add("bluetooth")
    hass.config.components.add("bluetooth_adapters")


@pytest.fixture
def fake(request):
    return FakeLamp(*getattr(request, "param", ()))


@pytest.fixture(autouse=True)
def bluetooth(fake):
    """The lamp is in range as long as `visible` says so."""
    world = SimpleNamespace(visible=True, heard=False, close_stale=AsyncMock())

    async def establish(_cls, _device, _name, disconnected_callback):
        return fake.connect(disconnected_callback)

    base = "custom_components.govee_h60a1.ble."
    with (
        patch(base + "establish_connection", establish),
        patch(base + "close_stale_connections_by_address", world.close_stale),
        patch(
            base + "bluetooth.async_ble_device_from_address",
            lambda *a, **k: MagicMock() if world.visible else None,
        ),
        patch(base + "bluetooth.async_address_present", lambda *a, **k: world.heard),
        patch(base + "bluetooth.async_last_service_info", return_value=None),
        patch(base + "bluetooth.async_register_callback", return_value=lambda: None),
        patch("custom_components.govee_h60a1.config_flow.async_discovered_service_info", return_value=[]),
    ):
        yield world


@pytest.fixture(autouse=True)
def lan():
    """Everything that goes to the LAN."""
    sent = []

    async def open_(self):
        self.receives = True

    def send(self, host, command, data, port=4003):
        sent.append((command, data))

    with (
        patch.object(LanHub, "open", open_),
        patch.object(LanHub, "send", send),
        patch.object(LanHub, "discover", AsyncMock(return_value={})),
    ):
        yield sent


@pytest.fixture(autouse=True)
def cloud():
    """Everything that goes to the cloud."""
    calls = []

    async def control(self, device_id, kind, instance, value):
        assert device_id == DEVICE
        calls.append((instance, value))

    state = AsyncMock(return_value={"online": True, "powerSwitch": 1, "brightness": 50, "colorRgb": 255})
    with (
        patch.object(CloudApi, "control", control),
        patch.object(CloudApi, "state", state),
        patch.object(CloudApi, "lamps", AsyncMock(return_value={DEVICE: "Wohnzimmer"})),
    ):
        yield calls


@pytest.fixture
def setup(hass):
    """Set up a lamp and wait until it is ready."""
    entries = []

    async def run(*, ble=False, lan=False, cloud=False, model=None):
        data = {"model": model} if model else {}
        if ble:
            data["address"] = ADDRESS
        if lan:
            data["host"] = HOST
        if cloud:
            data |= {"api_key": "key", "device_id": DEVICE}
        entry = MockConfigEntry(domain=DOMAIN, title="Lampe", data=data, unique_id="lamp")
        entry.add_to_hass(hass)
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
        entries.append(entry)
        return entry.runtime_data

    return run


@pytest.fixture
def quick(monkeypatch):
    monkeypatch.setattr(lamp_module, "CONNECT_WAIT", 0.1)
