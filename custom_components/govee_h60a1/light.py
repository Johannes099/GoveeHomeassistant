"""Lights: the whole lamp, the panel, the ring and every segment of the ring."""

from collections.abc import Iterable
from typing import Any

from homeassistant.components.light import (
    ATTR_BRIGHTNESS,
    ATTR_COLOR_TEMP_KELVIN,
    ATTR_EFFECT,
    ATTR_RGB_COLOR,
    ColorMode,
    LightEntity,
    LightEntityFeature,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers.device_registry import CONNECTION_BLUETOOTH, DeviceInfo
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import GoveeConfigEntry
from .const import CONF_ADDRESS, DOMAIN, MANUFACTURER, PANEL_ZONE, RING_ZONES
from .lamp import Lamp, Look

PARALLEL_UPDATES = 0


def to_percent(brightness: int) -> int:
    """Home Assistant counts to 255, the lamp to 100."""
    return max(1, round(brightness * 100 / 255))


def from_percent(percent: int) -> int:
    """The way back."""
    return round(percent * 255 / 100)


async def async_setup_entry(
    hass: HomeAssistant, entry: GoveeConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    """Add the lights of one lamp."""
    lamp = entry.runtime_data
    entities: list[GoveeLight] = [MainLight(entry, lamp)]
    if lamp.ble and lamp.model.panel_zone is not None:
        entities.append(PanelLight(entry, lamp))
    if lamp.ble or lamp.cloud:
        if lamp.model.panel_zone is not None:
            entities.append(ZoneLight(entry, lamp, "ring", RING_ZONES))
        if not lamp.model.whole:
            entities += [
                ZoneLight(entry, lamp, "segment", (zone,), number=zone + 1) for zone in range(lamp.model.segments)
            ]
    async_add_entities(entities)


class GoveeLight(LightEntity):
    """What all lights share."""

    _attr_has_entity_name = True
    _attr_should_poll = False

    def __init__(self, entry: GoveeConfigEntry, lamp: Lamp, key: str) -> None:
        """Name the entity and its device."""
        self._lamp = lamp
        self._attr_max_color_temp_kelvin = lamp.model.max_kelvin
        unique_id = entry.unique_id or entry.entry_id
        self._attr_unique_id = f"{unique_id}_{key}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, unique_id)},
            manufacturer=MANUFACTURER,
            model=lamp.model.sku,
            name=entry.title,
            sw_version=lamp.firmware,
            hw_version=lamp.hardware,
        )
        if address := entry.data.get(CONF_ADDRESS):
            self._attr_device_info["connections"] = {(CONNECTION_BLUETOOTH, address)}

    async def async_added_to_hass(self) -> None:
        """Follow the lamp."""
        self.async_on_remove(self._lamp.listen(self.async_write_ha_state))

    @property
    def min_color_temp_kelvin(self) -> int:
        """Depends on the lamp's hardware."""
        return self._lamp.min_kelvin

    def _requested(self, kwargs: dict[str, Any]) -> tuple[Look | None, int | None]:
        look = None
        if ATTR_COLOR_TEMP_KELVIN in kwargs:
            look = Look.white(self._lamp.limit(kwargs[ATTR_COLOR_TEMP_KELVIN]))
        elif ATTR_RGB_COLOR in kwargs:
            look = Look(tuple(kwargs[ATTR_RGB_COLOR]))
        brightness = to_percent(kwargs[ATTR_BRIGHTNESS]) if ATTR_BRIGHTNESS in kwargs else None
        return look, brightness


class MainLight(GoveeLight):
    """The whole lamp."""

    _attr_name = None
    _attr_supported_color_modes = {ColorMode.RGB, ColorMode.COLOR_TEMP}

    def __init__(self, entry: GoveeConfigEntry, lamp: Lamp) -> None:
        """Create the light."""
        super().__init__(entry, lamp, "main")

    @property
    def available(self) -> bool:
        """Whether the lamp can be reached at all."""
        return self._lamp.available

    @property
    def is_on(self) -> bool | None:
        """Unknown until the lamp said something or was switched."""
        return self._lamp.on if self._lamp.known or self._lamp.on else None

    @property
    def brightness(self) -> int:
        """The master brightness."""
        return from_percent(self._lamp.brightness)

    @property
    def color_mode(self) -> ColorMode:
        """White or colour."""
        return ColorMode.RGB if self._lamp.look.kelvin is None else ColorMode.COLOR_TEMP

    @property
    def rgb_color(self) -> tuple[int, int, int] | None:
        """The colour."""
        return self._lamp.look.rgb if self._lamp.look.kelvin is None else None

    @property
    def color_temp_kelvin(self) -> int | None:
        """The white temperature."""
        return self._lamp.look.kelvin

    @property
    def supported_features(self) -> LightEntityFeature:
        """The effect list only shows when there is something in it."""
        return LightEntityFeature.EFFECT if self._lamp.effects else LightEntityFeature(0)

    @property
    def effect_list(self) -> list[str] | None:
        """The saved looks and the scenes."""
        return self._lamp.effects or None

    @property
    def effect(self) -> str | None:
        """The one that is shown."""
        return self._lamp.effect

    async def async_turn_on(self, **kwargs: Any) -> None:
        """Switch on, or change."""
        if ATTR_EFFECT in kwargs:
            await self._lamp.start_effect(kwargs[ATTR_EFFECT])
            kwargs = {key: value for key, value in kwargs.items() if key == ATTR_BRIGHTNESS}
            if not kwargs:
                return
        look, brightness = self._requested(kwargs)
        await self._lamp.turn_on(look=look, brightness=brightness)

    async def async_turn_off(self, **kwargs: Any) -> None:
        """Switch off."""
        await self._lamp.turn_off()


class ZoneLight(GoveeLight):
    """Some zones of the lamp."""

    _attr_supported_color_modes = {ColorMode.RGB}
    _attr_color_mode = ColorMode.RGB

    def __init__(
        self, entry: GoveeConfigEntry, lamp: Lamp, key: str, zones: Iterable[int], *, number: int | None = None
    ) -> None:
        """Create the light."""
        super().__init__(entry, lamp, key if number is None else f"{key}_{number}")
        self._attr_translation_key = key
        if number is not None:
            self._attr_translation_placeholders = {"number": str(number)}
        self._zones = tuple(zones)

    @property
    def available(self) -> bool:
        """Whether segments can be set."""
        return self._lamp.zones_available

    @property
    def _shown(self) -> Any:
        """The first lit zone stands for all of them."""
        zones = [self._lamp.zones[zone] for zone in self._zones]
        return next((zone for zone in zones if zone.lit), zones[0])

    @property
    def is_on(self) -> bool:
        """Whether one of the zones is lit."""
        return self._lamp.on and self._shown.lit

    @property
    def brightness(self) -> int:
        """Relative to the brightness of the whole lamp."""
        return from_percent(self._shown.brightness)

    @property
    def rgb_color(self) -> tuple[int, int, int]:
        """The colour, or the last one while dark."""
        zone = self._shown
        return (zone.look if zone.lit else zone.last).rgb

    async def async_turn_on(self, **kwargs: Any) -> None:
        """Light these zones only."""
        look, brightness = self._requested(kwargs)
        if look is not None and look.rgb == (0, 0, 0):
            await self._lamp.clear_zones(self._zones)
            return
        await self._lamp.set_zones(self._zones, look=look, brightness=brightness)

    async def async_turn_off(self, **kwargs: Any) -> None:
        """Make these zones dark."""
        await self._lamp.clear_zones(self._zones)


class PanelLight(ZoneLight):
    """The panel, which also has real white LEDs."""

    _attr_supported_color_modes = {ColorMode.RGB, ColorMode.COLOR_TEMP}

    def __init__(self, entry: GoveeConfigEntry, lamp: Lamp) -> None:
        """Create the light."""
        super().__init__(entry, lamp, "panel", (PANEL_ZONE,))

    @property
    def available(self) -> bool:
        """Only over Bluetooth."""
        return self._lamp.panel_available

    @property
    def _look(self) -> Look:
        zone = self._shown
        return zone.look if zone.lit else zone.last

    @property
    def color_mode(self) -> ColorMode:
        """White or colour."""
        return ColorMode.RGB if self._look.kelvin is None else ColorMode.COLOR_TEMP

    @property
    def rgb_color(self) -> tuple[int, int, int] | None:  # type: ignore[override]
        """The colour."""
        return self._look.rgb if self._look.kelvin is None else None

    @property
    def color_temp_kelvin(self) -> int | None:
        """The white temperature."""
        return self._look.kelvin
