"""Set up a lamp in the user interface."""

import ipaddress
from typing import Any

import voluptuous as vol
from homeassistant.components.bluetooth import BluetoothServiceInfoBleak, async_discovered_service_info
from homeassistant.config_entries import SOURCE_RECONFIGURE, ConfigFlow, ConfigFlowResult
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.device_registry import format_mac
from homeassistant.helpers.selector import (
    SelectOptionDict,
    SelectSelector,
    SelectSelectorConfig,
    SelectSelectorMode,
    TextSelector,
    TextSelectorConfig,
    TextSelectorType,
)

from .cloud import CloudApi, CloudAuthError, CloudError
from .const import CONF_ADDRESS, CONF_API_KEY, CONF_DEVICE_ID, CONF_HOST, CONF_MODEL, DOMAIN
from .lan import async_get_hub
from .models import H60A1, MODELS, Model, model_from_name


def _belongs(device_id: str, address: str) -> bool:
    """Govee's device ID ends with the Bluetooth address."""
    return device_id.replace(":", "").upper().endswith(address.replace(":", "").upper())


class GoveeConfigFlow(ConfigFlow, domain=DOMAIN):
    """Collect the ways to the lamp: Bluetooth, LAN and cloud."""

    VERSION = 1

    def __init__(self) -> None:
        """Start empty."""
        self._data: dict[str, Any] = {}
        self._lamps: dict[str, str] = {}

    async def async_step_bluetooth(self, discovery_info: BluetoothServiceInfoBleak) -> ConfigFlowResult:
        """Home Assistant saw a lamp."""
        await self.async_set_unique_id(format_mac(discovery_info.address))
        self._abort_if_unique_id_configured()
        self._async_abort_entries_match({CONF_ADDRESS: discovery_info.address})
        self._data[CONF_ADDRESS] = discovery_info.address
        if model := model_from_name(discovery_info.name):
            self._data[CONF_MODEL] = model.sku
        self.context["title_placeholders"] = {"name": discovery_info.name}
        return await self.async_step_user()

    async def async_step_reconfigure(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Change the ways to a lamp."""
        self._data = dict(self._get_reconfigure_entry().data)
        return await self.async_step_user()

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Ask for the ways."""
        errors: dict[str, str] = {}
        if user_input is not None:
            data = {key: value.strip() for key, value in user_input.items() if value and value.strip()}
            errors = await self._check(data)
            if not errors:
                self._data = data
                if len(self._lamps) > 1:
                    return await self.async_step_lamp()
                return await self._finish()
        else:
            data = self._data or {}
            if (
                CONF_HOST not in data
                and not self._model(data).bluetooth_only
                and (host := await self._find_host(data.get(CONF_ADDRESS)))
            ):
                data = {**data, CONF_HOST: host}
        return self.async_show_form(
            step_id="user",
            data_schema=self.add_suggested_values_to_schema(
                self._schema(data.get(CONF_ADDRESS)), {CONF_MODEL: H60A1.sku, **data}
            ),
            errors=errors,
        )

    async def async_step_lamp(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """The account has several of these lamps."""
        if user_input is not None:
            self._data[CONF_DEVICE_ID] = user_input[CONF_DEVICE_ID]
            return await self._finish()
        options = [SelectOptionDict(value=device, label=f"{name} ({device})") for device, name in self._lamps.items()]
        return self.async_show_form(
            step_id="lamp",
            data_schema=vol.Schema(
                {vol.Required(CONF_DEVICE_ID): SelectSelector(SelectSelectorConfig(options=options))}
            ),
        )

    def _names(self) -> dict[str, str]:
        """The supported devices that Bluetooth sees."""
        return {
            info.address: info.name
            for info in async_discovered_service_info(self.hass, connectable=True)
            if model_from_name(info.name)
        }

    def _model(self, data: dict[str, Any]) -> Model:
        """The device's own name knows better than the form."""
        return (
            model_from_name(self._names().get(data.get(CONF_ADDRESS, "")))
            or MODELS.get(data.get(CONF_MODEL, ""))
            or H60A1
        )

    def _schema(self, address: str | None) -> vol.Schema:
        seen = {address: f"{name} ({address})" for address, name in self._names().items()}
        if address:
            seen.setdefault(address, address)
        addresses = SelectSelector(
            SelectSelectorConfig(
                options=[SelectOptionDict(value=value, label=label) for value, label in seen.items()],
                custom_value=True,
                mode=SelectSelectorMode.DROPDOWN,
            )
        )
        return vol.Schema(
            {
                vol.Optional(CONF_MODEL): SelectSelector(
                    SelectSelectorConfig(options=list(MODELS), mode=SelectSelectorMode.DROPDOWN)
                ),
                vol.Optional(CONF_ADDRESS): addresses,
                vol.Optional(CONF_HOST): TextSelector(),
                vol.Optional(CONF_API_KEY): TextSelector(TextSelectorConfig(type=TextSelectorType.PASSWORD)),
            }
        )

    async def _find_host(self, address: str | None) -> str | None:
        """Look for the lamp on the LAN."""
        taken = {entry.data.get(CONF_HOST) for entry in self._async_current_entries()}
        found = {
            host: str(lamp.get("device", ""))
            for host, lamp in (await (await async_get_hub(self.hass)).discover()).items()
            if host not in taken
        }
        if address:
            return next((host for host, device_id in found.items() if _belongs(device_id, address)), None)
        return next(iter(found), None) if len(found) == 1 else None

    async def _check(self, data: dict[str, Any]) -> dict[str, str]:
        """Say what is wrong, and complete `data`."""
        self._lamps = {}
        if not data.keys() - {CONF_MODEL}:
            return {"base": "nothing"}
        if address := data.get(CONF_ADDRESS):
            address = format_mac(address).upper()
            if len(address) != 17 or address.count(":") != 5:
                return {CONF_ADDRESS: "invalid_address"}
            data[CONF_ADDRESS] = address
        model = self._model(data)
        data[CONF_MODEL] = model.sku
        if model.bluetooth_only:
            if not address:
                return {CONF_ADDRESS: "needs_address"}
            if data.keys() & {CONF_HOST, CONF_API_KEY}:
                return {"base": "bluetooth_only"}
        if host := data.get(CONF_HOST):
            try:
                ipaddress.IPv4Address(host)
            except ValueError:
                return {CONF_HOST: "invalid_host"}
        if api_key := data.get(CONF_API_KEY):
            try:
                lamps = await CloudApi(async_get_clientsession(self.hass), api_key).lamps()
            except CloudAuthError:
                return {CONF_API_KEY: "invalid_auth"}
            except CloudError:
                return {"base": "cannot_connect"}
            if address and (match := [device for device in lamps if _belongs(device, address)]):
                lamps = {match[0]: lamps[match[0]]}
            if not lamps:
                return {CONF_API_KEY: "no_lamp"}
            self._lamps = lamps
            if len(lamps) == 1:
                data[CONF_DEVICE_ID] = next(iter(lamps))
        return {}

    async def _finish(self) -> ConfigFlowResult:
        if self.source == SOURCE_RECONFIGURE:
            return self.async_update_reload_and_abort(self._get_reconfigure_entry(), data=self._data)
        if address := self._data.get(CONF_ADDRESS):
            await self.async_set_unique_id(format_mac(address), raise_on_progress=False)
        else:
            await self.async_set_unique_id(self._data.get(CONF_DEVICE_ID) or self._data[CONF_HOST])
        self._abort_if_unique_id_configured()
        for key in (CONF_ADDRESS, CONF_HOST, CONF_DEVICE_ID):
            if key in self._data:
                self._async_abort_entries_match({key: self._data[key]})
        name = self._lamps.get(self._data.get(CONF_DEVICE_ID, ""))
        return self.async_create_entry(title=name or f"Govee {self._data[CONF_MODEL]}", data=self._data)
