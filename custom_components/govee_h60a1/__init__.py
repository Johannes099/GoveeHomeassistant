"""Govee H60A1 ceiling light: fast control of the lamp and of each segment."""

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .ble import BleLink
from .cloud import CloudApi, CloudLamp
from .const import CONF_ADDRESS, CONF_API_KEY, CONF_DEVICE_ID, CONF_HOST
from .lamp import Lamp
from .lan import LanLamp, async_get_hub

PLATFORMS = [Platform.LIGHT]

type GoveeConfigEntry = ConfigEntry[Lamp]


async def async_setup_entry(hass: HomeAssistant, entry: GoveeConfigEntry) -> bool:
    """Set up one lamp with every way to it that was configured."""
    lamp = Lamp(hass)
    if address := entry.data.get(CONF_ADDRESS):
        lamp.ble = BleLink(hass, address, lamp.ble_frame, lamp.ble_connection)
    if host := entry.data.get(CONF_HOST):
        lamp.lan = LanLamp(await async_get_hub(hass), host)
    if (api_key := entry.data.get(CONF_API_KEY)) and (device_id := entry.data.get(CONF_DEVICE_ID)):
        lamp.cloud = CloudLamp(CloudApi(async_get_clientsession(hass), api_key), device_id)
    entry.runtime_data = lamp
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    lamp.start()
    entry.async_on_unload(lamp.stop)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: GoveeConfigEntry) -> bool:
    """Remove the lamp."""
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
