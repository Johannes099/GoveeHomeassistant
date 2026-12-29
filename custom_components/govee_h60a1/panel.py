"""The side panel and the websocket commands behind it."""

from pathlib import Path
from typing import Any

import voluptuous as vol
from homeassistant.components import frontend, panel_custom, websocket_api
from homeassistant.components.http import StaticPathConfig
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.dispatcher import async_dispatcher_connect, async_dispatcher_send
from homeassistant.loader import async_get_integration

from . import lab
from .const import DOMAIN
from .effects import KINDS, InvalidItem, check
from .lamp import Lamp

URL_PATH = "govee"
STATIC_URL = f"/{DOMAIN}_frontend"
SIGNAL_DEVICES = f"{DOMAIN}_devices"  # a lamp was set up or removed


async def async_register(hass: HomeAssistant) -> None:
    """Serve the files and answer the commands; once per start."""
    folder = str(Path(__file__).with_name("frontend"))
    await hass.http.async_register_static_paths([StaticPathConfig(STATIC_URL, folder, False)])
    for command in (ws_subscribe, ws_save, ws_delete, ws_apply, ws_preview, ws_lab, ws_lab_scene):
        websocket_api.async_register_command(hass, command)


async def async_show(hass: HomeAssistant) -> None:
    """Put the panel into the sidebar."""
    if frontend.async_panel_exists(hass, URL_PATH):
        return
    version = (await async_get_integration(hass, DOMAIN)).version
    await panel_custom.async_register_panel(
        hass,
        frontend_url_path=URL_PATH,
        webcomponent_name="govee-panel",
        sidebar_title="Govee",
        sidebar_icon="mdi:ceiling-light",
        module_url=f"{STATIC_URL}/govee-panel.js?v={version}",
        require_admin=True,
    )


@callback
def async_hide(hass: HomeAssistant) -> None:
    """Remove the panel with the last lamp."""
    frontend.async_remove_panel(hass, URL_PATH, warn_if_unknown=False)


@callback
def devices_changed(hass: HomeAssistant) -> None:
    """Tell open panels that a lamp came or went."""
    async_dispatcher_send(hass, SIGNAL_DEVICES)


def _lamps(hass: HomeAssistant) -> dict[str, Lamp]:
    return {
        entry.entry_id: entry.runtime_data
        for entry in hass.config_entries.async_entries(DOMAIN)
        if entry.state is ConfigEntryState.LOADED
    }


def _describe(hass: HomeAssistant, entry_id: str, lamp: Lamp) -> dict[str, Any]:
    """Everything the panel has to know about a lamp."""
    entry = hass.config_entries.async_get_known_entry(entry_id)
    unique_id = f"{entry.unique_id or entry_id}_main"
    return {
        "entry_id": entry_id,
        "entity_id": er.async_get(hass).async_get_entity_id("light", DOMAIN, unique_id),
        "name": entry.title,
        "model": lamp.model.sku,
        "available": lamp.panel_available,
        "error": lamp.ble.last_error if lamp.ble else None,
        "segments": lamp.model.segments,
        "panel_zone": lamp.model.panel_zone,
        "min_kelvin": lamp.min_kelvin,
        "max_kelvin": lamp.model.max_kelvin,
        "on": lamp.on,
        "effect": lamp.effect,
        "state": lamp.snapshot(),
        "items": lamp.library.items if lamp.library else [],
    }


@websocket_api.websocket_command({vol.Required("type"): f"{DOMAIN}/subscribe"})
@websocket_api.require_admin
@callback
def ws_subscribe(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    """Send all lamps now and after every change."""
    following: dict[str, Any] = {}

    @callback
    def send() -> None:
        devices = [_describe(hass, entry_id, lamp) for entry_id, lamp in _lamps(hass).items()]
        connection.send_message(websocket_api.event_message(msg["id"], {"devices": devices}))

    @callback
    def follow() -> None:
        stop_following()
        for entry_id, lamp in _lamps(hass).items():
            following[entry_id] = lamp.listen(send)
            lamp.refresh()  # the Govee app may have changed something
        send()

    @callback
    def stop_following() -> None:
        for stop in following.values():
            stop()
        following.clear()

    disconnect = async_dispatcher_connect(hass, SIGNAL_DEVICES, follow)

    @callback
    def unsubscribe() -> None:
        disconnect()
        stop_following()

    connection.subscriptions[msg["id"]] = unsubscribe
    connection.send_result(msg["id"])
    follow()


def _lamp(hass: HomeAssistant, msg: dict[str, Any]) -> Lamp:
    if (lamp := _lamps(hass).get(msg["entry_id"])) is None:
        raise InvalidItem("not_found")
    return lamp


def _report(connection: websocket_api.ActiveConnection, msg: dict[str, Any], err: Exception) -> None:
    code = "invalid" if isinstance(err, InvalidItem) else "failed"
    connection.send_error(msg["id"], code, str(err))


@websocket_api.websocket_command(
    {
        vol.Required("type"): f"{DOMAIN}/effects/save",
        vol.Required("entry_id"): str,
        vol.Required("item"): {
            vol.Optional("id"): vol.Any(str, None),
            vol.Required("name"): str,
            vol.Required("kind"): str,
            vol.Required("data"): object,
        },
    }
)
@websocket_api.require_admin
@websocket_api.async_response
async def ws_save(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    """Add an item, or change it when it has an ID."""
    item = msg["item"]
    try:
        lamp = _lamp(hass, msg)
        data = check(lamp, item["kind"], item["data"])
        saved = await lamp.save_item(item["name"], item["kind"], data, item.get("id"))
    except InvalidItem as err:
        _report(connection, msg, err)
        return
    connection.send_result(msg["id"], saved)


@websocket_api.websocket_command(
    {vol.Required("type"): f"{DOMAIN}/effects/delete", vol.Required("entry_id"): str, vol.Required("item_id"): str}
)
@websocket_api.require_admin
@websocket_api.async_response
async def ws_delete(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    """Delete an item."""
    try:
        await _lamp(hass, msg).delete_item(msg["item_id"])
    except InvalidItem as err:
        _report(connection, msg, err)
        return
    connection.send_result(msg["id"])


@websocket_api.websocket_command(
    {vol.Required("type"): f"{DOMAIN}/effects/apply", vol.Required("entry_id"): str, vol.Required("item_id"): str}
)
@websocket_api.require_admin
@websocket_api.async_response
async def ws_apply(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    """Show a saved item."""
    try:
        await _lamp(hass, msg).apply_item(msg["item_id"])
    except (InvalidItem, HomeAssistantError) as err:
        _report(connection, msg, err)
        return
    connection.send_result(msg["id"])


@websocket_api.websocket_command(
    {
        vol.Required("type"): f"{DOMAIN}/effects/preview",
        vol.Required("entry_id"): str,
        vol.Required("item"): {vol.Required("kind"): str, vol.Required("data"): object},
    }
)
@websocket_api.require_admin
@websocket_api.async_response
async def ws_preview(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    """Show something without saving it."""
    item = msg["item"]
    try:
        lamp = _lamp(hass, msg)
        await KINDS[item["kind"]].preview(lamp, check(lamp, item["kind"], item["data"]))
    except (InvalidItem, KeyError, HomeAssistantError) as err:
        _report(connection, msg, err)
        return
    connection.send_result(msg["id"])


@websocket_api.websocket_command({vol.Required("type"): f"{DOMAIN}/lab", vol.Required("entry_id"): str})
@websocket_api.require_admin
@callback
def ws_lab(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    """What the effect lab can build for a lamp."""
    try:
        lamp = _lamp(hass, msg)
    except InvalidItem as err:
        _report(connection, msg, err)
        return
    connection.send_result(msg["id"], lab.describe(lamp.model, lamp.scenes))


@websocket_api.websocket_command(
    {vol.Required("type"): f"{DOMAIN}/lab/scene", vol.Required("entry_id"): str, vol.Required("name"): str}
)
@websocket_api.require_admin
@callback
def ws_lab_scene(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    """The layers of a scene, to start an own effect from."""
    try:
        scene = _lamp(hass, msg).scenes.get(msg["name"])
        if scene is None or scene.type != lab.BODY_LAYERS:
            raise InvalidItem("not_found")
    except InvalidItem as err:
        _report(connection, msg, err)
        return
    connection.send_result(msg["id"], lab.decode_layers(scene.param))
