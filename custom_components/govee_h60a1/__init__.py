"""Govee lights over Bluetooth: fast control of the light and of each segment."""

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.typing import ConfigType

from . import lab, panel
from .ble import BleLink
from .cloud import CloudApi, CloudLamp
from .const import CONF_ADDRESS, CONF_API_KEY, CONF_DEVICE_ID, CONF_HOST, CONF_MODEL, DOMAIN
from .effects import Library
from .lamp import Lamp
from .lan import LanLamp, async_get_hub
from .models import H60A1, MODELS

PLATFORMS = [Platform.LIGHT]
CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)

type GoveeConfigEntry = ConfigEntry[Lamp]


async def async_setup(hass: HomeAssistant, _config: ConfigType) -> bool:
    """Prepare the side panel."""
    await panel.async_register(hass)
    return True


async def async_setup_entry(hass: HomeAssistant, entry: GoveeConfigEntry) -> bool:
    """Set up one lamp with every way to it that was configured."""
    model = MODELS.get(entry.data.get(CONF_MODEL, ""), H60A1)
    await hass.async_add_executor_job(lab.warm_up, model)
    lamp = Lamp(hass, model)
    if address := entry.data.get(CONF_ADDRESS):
        lamp.ble = BleLink(hass, address, lamp.ble_frame, lamp.ble_connection)
        lamp.library = Library(hass, entry.entry_id)
        await lamp.library.load()
    if host := entry.data.get(CONF_HOST):
        lamp.lan = LanLamp(await async_get_hub(hass), host)
    if (api_key := entry.data.get(CONF_API_KEY)) and (device_id := entry.data.get(CONF_DEVICE_ID)):
        lamp.cloud = CloudLamp(CloudApi(async_get_clientsession(hass), api_key), device_id)
    entry.runtime_data = lamp
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    lamp.start()
    entry.async_on_unload(lamp.stop)
    await panel.async_show(hass)
    entry.async_on_unload(entry.async_on_state_change(lambda: panel.devices_changed(hass)))
    entry.async_on_unload(lambda: panel.devices_changed(hass))
    return True


async def async_unload_entry(hass: HomeAssistant, entry: GoveeConfigEntry) -> bool:
    """Remove the lamp."""
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)


async def async_remove_entry(hass: HomeAssistant, entry: GoveeConfigEntry) -> None:
    """Forget the saved looks, and the panel with the last lamp."""
    await Library(hass, entry.entry_id).remove()
    if not any(other.entry_id != entry.entry_id for other in hass.config_entries.async_entries(DOMAIN)):
        panel.async_hide(hass)
