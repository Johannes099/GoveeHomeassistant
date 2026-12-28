"""Govee's cloud API, the fallback for segments without Bluetooth."""

import asyncio
import uuid
from collections.abc import Iterable
from typing import Any

from aiohttp import ClientError, ClientSession

from .const import MODEL
from .protocol import Rgb

_BASE = "https://openapi.api.govee.com/router/api/v1"
_TIMEOUT = 10
_PARALLEL = 3


class CloudError(Exception):
    """Govee's cloud did not do it."""


class CloudAuthError(CloudError):
    """Govee does not accept the API key."""


class CloudApi:
    """The calls that this integration needs."""

    def __init__(self, session: ClientSession, api_key: str) -> None:
        """Keep the key."""
        self._session = session
        self._headers = {"Govee-API-Key": api_key}

    async def _call(self, method: str, path: str, payload: dict[str, Any] | None = None) -> dict[str, Any]:
        body = {"requestId": str(uuid.uuid4()), "payload": payload} if payload is not None else None
        try:
            async with (
                asyncio.timeout(_TIMEOUT),
                self._session.request(method, f"{_BASE}{path}", headers=self._headers, json=body) as response,
            ):
                if response.status in (401, 403):
                    raise CloudAuthError("Govee does not accept the API key")
                if response.status == 429:
                    raise CloudError("Govee's request limit is reached")
                if response.status != 200:
                    raise CloudError(f"Govee answered with status {response.status}")
                answer = await response.json(content_type=None)
        except (ClientError, TimeoutError, ValueError) as err:
            raise CloudError(f"Govee's cloud is not reachable: {err or type(err).__name__}") from err
        if not isinstance(answer, dict) or answer.get("code", 200) != 200:
            reason = answer.get("message") or answer.get("msg") if isinstance(answer, dict) else None
            raise CloudError(f"Govee refused the request: {reason}")
        return answer

    async def lamps(self) -> dict[str, str]:
        """Device ID and name of every H60A1 in the account."""
        answer = await self._call("GET", "/user/devices")
        return {
            device["device"]: device.get("deviceName") or MODEL
            for device in answer.get("data") or []
            if device.get("sku") == MODEL
        }

    async def control(self, device_id: str, kind: str, instance: str, value: Any) -> None:
        """Send one command."""
        capability = {"type": f"devices.capabilities.{kind}", "instance": instance, "value": value}
        await self._call("POST", "/device/control", {"sku": MODEL, "device": device_id, "capability": capability})

    async def state(self, device_id: str) -> dict[str, Any]:
        """The lamp's values by instance name."""
        answer = await self._call("POST", "/device/state", {"sku": MODEL, "device": device_id})
        return {
            item["instance"]: item.get("state", {}).get("value")
            for item in (answer.get("payload") or {}).get("capabilities", [])
        }


class CloudLamp:
    """One lamp in the cloud."""

    def __init__(self, api: CloudApi, device_id: str) -> None:
        """Remember which lamp it is."""
        self.api = api
        self.device_id = device_id
        self._slots = asyncio.Semaphore(_PARALLEL)

    async def _control(self, kind: str, instance: str, value: Any) -> None:
        async with self._slots:
            await self.api.control(self.device_id, kind, instance, value)

    async def power(self, on: bool) -> None:
        """Switch the lamp."""
        await self._control("on_off", "powerSwitch", int(on))

    async def brightness(self, percent: int) -> None:
        """Set the brightness."""
        await self._control("range", "brightness", percent)

    async def colour(self, rgb: Rgb) -> None:
        """Set one colour everywhere."""
        await self._control("color_setting", "colorRgb", int.from_bytes(bytes(rgb), "big"))

    async def white(self, kelvin: int) -> None:
        """Set a white temperature."""
        await self._control("color_setting", "colorTemperatureK", kelvin)

    async def segment_colour(self, segments: Iterable[int], rgb: Rgb) -> None:
        """One colour for several segments in one request."""
        value = {"segment": sorted(segments), "rgb": int.from_bytes(bytes(rgb), "big")}
        await self._control("segment_color_setting", "segmentedColorRgb", value)

    async def segment_brightness(self, segments: Iterable[int], percent: int) -> None:
        """One brightness for several segments in one request."""
        value = {"segment": sorted(segments), "brightness": percent}
        await self._control("segment_color_setting", "segmentedBrightness", value)

    async def state(self) -> dict[str, Any]:
        """Ask for the state."""
        return await self.api.state(self.device_id)
