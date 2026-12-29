"""Saved looks: they are made in the side panel and chosen as effects of the light."""

import uuid
from collections.abc import Awaitable, Callable
from typing import TYPE_CHECKING, Any, NamedTuple

import voluptuous as vol
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.storage import Store

from .const import DOMAIN, MAX_KELVIN, MIN_KELVIN

if TYPE_CHECKING:
    from .lamp import Lamp

type Item = dict[str, Any]

SNAPSHOT = "snapshot"

_BYTE = vol.All(int, vol.Range(0, 255))
_PERCENT = vol.All(int, vol.Range(1, 100))


class Kind(NamedTuple):
    """How items of one kind are checked and shown."""

    schema: vol.Schema
    apply: Callable[[Lamp, dict[str, Any]], Awaitable[None]]
    preview: Callable[[Lamp, dict[str, Any]], Awaitable[None]]


async def _apply_snapshot(lamp: Lamp, data: dict[str, Any]) -> None:
    await lamp.show_snapshot(data)


async def _preview_snapshot(lamp: Lamp, data: dict[str, Any]) -> None:
    await lamp.show_snapshot(data, only_changes=True)


KINDS: dict[str, Kind] = {
    SNAPSHOT: Kind(
        vol.Schema(
            {
                vol.Required("brightness"): _PERCENT,
                vol.Required("zones"): [
                    {
                        vol.Required("rgb"): vol.All([_BYTE], vol.Length(3, 3)),
                        vol.Required("kelvin"): vol.Any(None, vol.All(int, vol.Range(MIN_KELVIN, MAX_KELVIN))),
                        vol.Required("brightness"): _PERCENT,
                    }
                ],
            }
        ),
        _apply_snapshot,
        _preview_snapshot,
    )
}


class InvalidItem(ValueError):
    """The item cannot be stored or shown."""


def check(lamp: Lamp, kind: str, data: Any) -> dict[str, Any]:
    """Return the data if this lamp can show it."""
    if kind not in KINDS:
        raise InvalidItem(f"unknown kind {kind}")
    try:
        checked = KINDS[kind].schema(data)
    except vol.Invalid as err:
        raise InvalidItem(str(err)) from err
    if kind == SNAPSHOT and len(checked["zones"]) != len(lamp.zones):
        raise InvalidItem(f"this lamp has {len(lamp.zones)} zones")
    return checked


class Library:
    """The saved items of one lamp."""

    def __init__(self, hass: HomeAssistant, entry_id: str) -> None:
        """Choose the file; `load` reads it."""
        self._store: Store[dict[str, list[Item]]] = Store(hass, 1, f"{DOMAIN}.{entry_id}")
        self.items: list[Item] = []

    async def load(self) -> None:
        """Read the items."""
        self.items = ((await self._store.async_load()) or {}).get("items", [])

    async def remove(self) -> None:
        """Delete the file."""
        await self._store.async_remove()

    @callback
    def find(self, name: str) -> Item | None:
        """The item with this name."""
        return next((item for item in self.items if item["name"] == name), None)

    @callback
    def get(self, item_id: str) -> Item | None:
        """The item with this ID."""
        return next((item for item in self.items if item["id"] == item_id), None)

    async def save(self, name: str, kind: str, data: dict[str, Any], item_id: str | None = None) -> Item:
        """Add an item, or replace the one with this ID. Names are unique, because an effect is chosen by name."""
        name = name.strip()
        if not name or name.casefold() == "off":  # Home Assistant reserves "off"
            raise InvalidItem("invalid_name")
        if (other := self.find(name)) and other["id"] != item_id:
            raise InvalidItem("name_taken")
        item = {"id": item_id or uuid.uuid4().hex, "name": name, "kind": kind, "data": data}
        if item_id is None:
            self.items = [*self.items, item]
        elif self.get(item_id) is None:
            raise InvalidItem("not_found")
        else:
            self.items = [item if old["id"] == item_id else old for old in self.items]
        await self._store.async_save({"items": self.items})
        return item

    async def delete(self, item_id: str) -> None:
        """Forget an item."""
        self.items = [item for item in self.items if item["id"] != item_id]
        await self._store.async_save({"items": self.items})
