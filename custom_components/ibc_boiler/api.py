"""Clients for the local JSON endpoints of IBC boilers and AHUs."""

from __future__ import annotations

import asyncio
import json
from typing import Any
from urllib.parse import quote

import aiohttp
from yarl import URL

from .const import (
    AHU_SETTINGS_OBJECT,
    AHU_STATUS_OBJECT,
    DEVICE_AHU,
    DEVICE_BOILER,
    REQ_INFO,
    REQ_RUNTIME,
    REQ_STATUS,
)
from .model import ahu_save_payload, ahu_save_succeeded, parse_response


class IBCBoilerError(Exception):
    """Base error talking to the boiler."""


class IBCBoilerConnectionError(IBCBoilerError):
    """The boiler could not be reached."""


class IBCBoilerResponseError(IBCBoilerError):
    """The boiler answered with something we don't understand."""


def normalize_host(host: str) -> str:
    """Strip scheme, path and whitespace from a user-entered host."""
    host = host.strip()
    for prefix in ("http://", "https://"):
        if host.lower().startswith(prefix):
            host = host[len(prefix) :]
    return host.split("/", 1)[0]


class IBCBoilerClient:
    """Talk to an IBC G3 boiler over its local web interface."""

    def __init__(
        self, host: str, session: aiohttp.ClientSession, timeout: float = 8.0
    ) -> None:
        """Initialize the client."""
        self._host = normalize_host(host)
        self._session = session
        self._timeout = timeout

    @property
    def host(self) -> str:
        """Return the boiler host."""
        return self._host

    async def async_request(self, object_request: int, **extra: Any) -> dict[str, Any]:
        """Send one bc2-cgi request and return the decoded JSON object."""
        payload = {
            "object_no": 100,
            "object_request": object_request,
            "boiler_no": -1,
            **extra,
        }
        # Match what the boiler's own web page sends: braces left as-is,
        # quotes percent-encoded.
        query = quote(json.dumps(payload, separators=(",", ":")), safe="{}:,-[]")
        url = URL(f"http://{self._host}/cgi-bin/bc2-cgi?json={query}", encoded=True)
        try:
            async with asyncio.timeout(self._timeout):
                async with self._session.get(url) as resp:
                    resp.raise_for_status()
                    raw = await resp.read()
        except (aiohttp.ClientError, TimeoutError) as err:
            raise IBCBoilerConnectionError(
                f"Error talking to boiler at {self._host}: {err}"
            ) from err
        try:
            return parse_response(raw.decode("utf-8", errors="replace"))
        except ValueError as err:
            raise IBCBoilerResponseError(
                f"Unexpected response from boiler at {self._host}: {err}"
            ) from err

    async def async_get_status(self) -> dict[str, Any]:
        """Return live status data."""
        data = await self.async_request(REQ_STATUS)
        if "Status" not in data:
            raise IBCBoilerResponseError("Status data is missing the 'Status' field")
        return data

    async def async_get_info(self) -> dict[str, Any]:
        """Return model and firmware data."""
        return await self.async_request(REQ_INFO)

    async def async_get_runtime(self) -> dict[str, Any]:
        """Return run-time counters."""
        return await self.async_request(REQ_RUNTIME)


class IBCAHUClient:
    """Talk to an IBC AHU (hydronic air handler) over its local web interface.

    The AHU uses different firmware from the G3 boilers: its page reads
    ``/cgi-bin?json={ "object": "<name>", "request": "get" }``.
    """

    def __init__(
        self, host: str, session: aiohttp.ClientSession, timeout: float = 8.0
    ) -> None:
        """Initialize the client."""
        self._host = normalize_host(host)
        self._session = session
        self._timeout = timeout

    @property
    def host(self) -> str:
        """Return the AHU host."""
        return self._host

    async def _async_send(self, payload: str) -> dict[str, Any]:
        """Send one JSON command and return the decoded reply."""
        # Sent exactly as the AHU's own web page sends it, spaces included:
        # the firmware's parser misreads compact JSON.
        query = quote(payload, safe="{}:,")
        url = URL(f"http://{self._host}/cgi-bin?json={query}", encoded=True)
        try:
            async with asyncio.timeout(self._timeout):
                async with self._session.get(url) as resp:
                    resp.raise_for_status()
                    raw = await resp.read()
        except (aiohttp.ClientError, TimeoutError) as err:
            raise IBCBoilerConnectionError(
                f"Error talking to AHU at {self._host}: {err}"
            ) from err
        try:
            return parse_response(raw.decode("utf-8", errors="replace"))
        except ValueError as err:
            raise IBCBoilerResponseError(
                f"Unexpected response from AHU at {self._host}: {err}"
            ) from err

    async def async_get_object(self, name: str) -> dict[str, Any]:
        """Read one object (StatusBasic, StatusFull, Settings...) and return its JSON."""
        return await self._async_send('{ "object": "%s", "request": "get" }' % name)

    async def async_get_settings(self) -> dict[str, Any]:
        """Return the AHU's stored settings."""
        data = await self.async_get_object(AHU_SETTINGS_OBJECT)
        if "FanOnlyMin" not in data:
            raise IBCBoilerResponseError("AHU settings are missing the fan speeds")
        return data

    async def async_save_settings(self, values: dict[str, int]) -> None:
        """Save fan settings to the AHU. Raises if it didn't store every value."""
        try:
            payload = ahu_save_payload(values)
        except ValueError as err:
            raise IBCBoilerResponseError(str(err)) from err
        reply = await self._async_send(payload)
        if not ahu_save_succeeded(reply, len(values)):
            raise IBCBoilerResponseError(
                f"AHU at {self._host} did not save the settings: {reply}"
            )

    async def async_get_status(self) -> dict[str, Any]:
        """Return the AHU's full live status."""
        data = await self.async_get_object(AHU_STATUS_OBJECT)
        if "Cycle" not in data:
            raise IBCBoilerResponseError("AHU status is missing the 'Cycle' field")
        return data


async def async_detect_device(
    host: str, session: aiohttp.ClientSession
) -> tuple[str, dict[str, Any]]:
    """Work out whether an IBC boiler or an IBC AHU answers at this host.

    Returns the device type and its first status reading. Raises
    IBCBoilerConnectionError if nothing answers, or IBCBoilerResponseError if
    something answers that is neither.
    """
    errors: list[IBCBoilerError] = []
    try:
        return DEVICE_BOILER, await IBCBoilerClient(host, session).async_get_status()
    except IBCBoilerError as err:
        errors.append(err)
    try:
        return DEVICE_AHU, await IBCAHUClient(host, session).async_get_status()
    except IBCBoilerError as err:
        errors.append(err)
    if all(isinstance(err, IBCBoilerConnectionError) for err in errors):
        raise errors[-1]
    raise IBCBoilerResponseError(
        f"{host} answered, but not like an IBC boiler or AHU"
    )
