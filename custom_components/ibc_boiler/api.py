"""Client for the IBC boiler's local bc2-cgi JSON endpoint."""

from __future__ import annotations

import asyncio
import json
from typing import Any
from urllib.parse import quote

import aiohttp
from yarl import URL

from .const import REQ_INFO, REQ_RUNTIME, REQ_STATUS
from .model import parse_response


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
