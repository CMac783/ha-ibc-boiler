"""Config flow for the IBC Boiler integration (boilers and AHUs)."""

from __future__ import annotations

import logging
from typing import Any

import voluptuous as vol

from homeassistant.config_entries import (
    ConfigEntry,
    ConfigFlow,
    ConfigFlowResult,
    OptionsFlowWithReload,
)
from homeassistant.const import CONF_HOST
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.selector import (
    EntitySelector,
    EntitySelectorConfig,
    NumberSelector,
    NumberSelectorConfig,
    NumberSelectorMode,
    TextSelector,
)

from .api import (
    IBCBoilerConnectionError,
    IBCBoilerError,
    async_detect_device,
    normalize_host,
)
from .const import (
    CONF_DEVICE_TYPE,
    CONF_FAN_THERMOSTAT,
    CONF_SCAN_INTERVAL,
    DEFAULT_AHU_TITLE,
    DEFAULT_OPTIONS,
    DEFAULT_SCAN_INTERVAL,
    DEFAULT_TITLE,
    DEVICE_AHU,
    DEVICE_BOILER,
    DOMAIN,
    MAX_SCAN_INTERVAL,
    MIN_SCAN_INTERVAL,
    load_name_key,
)
from .model import LOAD_NUMBERS

_LOGGER = logging.getLogger(__name__)

HOST_SCHEMA = vol.Schema({vol.Required(CONF_HOST): TextSelector()})


async def _async_detect(hass: HomeAssistant, host: str) -> str:
    """Return which kind of IBC device answers at this host."""
    device_type, _ = await async_detect_device(host, async_get_clientsession(hass))
    return device_type


class IBCBoilerConfigFlow(ConfigFlow, domain=DOMAIN):
    """Handle a config flow for an IBC boiler or AHU."""

    VERSION = 1

    async def _async_try_host(
        self, user_input: dict[str, Any]
    ) -> tuple[str, str | None, dict[str, str]]:
        """Normalize and test a host; return it, its device type and any errors."""
        host = normalize_host(user_input[CONF_HOST])
        errors: dict[str, str] = {}
        device_type: str | None = None
        try:
            device_type = await _async_detect(self.hass, host)
        except IBCBoilerConnectionError:
            errors["base"] = "cannot_connect"
        except IBCBoilerError:
            errors["base"] = "invalid_response"
        except Exception:  # noqa: BLE001
            _LOGGER.exception("Unexpected error checking IBC device at %s", host)
            errors["base"] = "unknown"
        return host, device_type, errors

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Ask for the device's address; work out if it's a boiler or an AHU."""
        errors: dict[str, str] = {}
        if user_input is not None:
            host = normalize_host(user_input[CONF_HOST])
            await self.async_set_unique_id(host)
            self._abort_if_unique_id_configured()
            host, device_type, errors = await self._async_try_host(user_input)
            if not errors:
                if device_type == DEVICE_AHU:
                    return self.async_create_entry(
                        title=DEFAULT_AHU_TITLE,
                        data={CONF_HOST: host, CONF_DEVICE_TYPE: DEVICE_AHU},
                        options={CONF_SCAN_INTERVAL: DEFAULT_SCAN_INTERVAL},
                    )
                return self.async_create_entry(
                    title=DEFAULT_TITLE,
                    data={CONF_HOST: host, CONF_DEVICE_TYPE: DEVICE_BOILER},
                    options=dict(DEFAULT_OPTIONS),
                )
        return self.async_show_form(
            step_id="user",
            data_schema=self.add_suggested_values_to_schema(HOST_SCHEMA, user_input),
            errors=errors,
        )

    async def async_step_reconfigure(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Change the device's address."""
        entry = self._get_reconfigure_entry()
        errors: dict[str, str] = {}
        if user_input is not None:
            host, device_type, errors = await self._async_try_host(user_input)
            expected = entry.data.get(CONF_DEVICE_TYPE, DEVICE_BOILER)
            if not errors and device_type != expected:
                errors["base"] = "wrong_device"
            if not errors:
                if host != entry.unique_id:
                    await self.async_set_unique_id(host)
                    self._abort_if_unique_id_configured()
                return self.async_update_reload_and_abort(
                    entry,
                    unique_id=host,
                    data_updates={CONF_HOST: host, CONF_DEVICE_TYPE: expected},
                )
        return self.async_show_form(
            step_id="reconfigure",
            data_schema=self.add_suggested_values_to_schema(
                HOST_SCHEMA, user_input or {CONF_HOST: entry.data[CONF_HOST]}
            ),
            errors=errors,
        )

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> IBCBoilerOptionsFlow:
        """Return the options flow."""
        return IBCBoilerOptionsFlow()


class IBCBoilerOptionsFlow(OptionsFlowWithReload):
    """Polling interval (and load names, for a boiler); saving reloads the entry."""

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Show the options form."""
        if user_input is not None:
            options = {
                CONF_SCAN_INTERVAL: int(
                    user_input.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL)
                )
            }
            if self._is_ahu:
                if user_input.get(CONF_FAN_THERMOSTAT):
                    options[CONF_FAN_THERMOSTAT] = user_input[CONF_FAN_THERMOSTAT]
                return self.async_create_entry(data=options)
            for number in LOAD_NUMBERS:
                key = load_name_key(number)
                options[key] = str(user_input.get(key) or "").strip()
            return self.async_create_entry(data=options)

        current = self.config_entry.options
        fields: dict[Any, Any] = {
            vol.Required(
                CONF_SCAN_INTERVAL,
                default=current.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL),
            ): NumberSelector(
                NumberSelectorConfig(
                    min=MIN_SCAN_INTERVAL,
                    max=MAX_SCAN_INTERVAL,
                    step=1,
                    mode=NumberSelectorMode.BOX,
                    unit_of_measurement="s",
                )
            ),
        }
        if self._is_ahu:
            fields[
                vol.Optional(
                    CONF_FAN_THERMOSTAT,
                    description={"suggested_value": current.get(CONF_FAN_THERMOSTAT)},
                )
            ] = EntitySelector(EntitySelectorConfig(domain="climate"))
            return self.async_show_form(
                step_id="init_ahu", data_schema=vol.Schema(fields)
            )
        for number in LOAD_NUMBERS:
            key = load_name_key(number)
            fields[
                vol.Optional(key, description={"suggested_value": current.get(key, "")})
            ] = TextSelector()

        return self.async_show_form(step_id="init", data_schema=vol.Schema(fields))

    @property
    def _is_ahu(self) -> bool:
        return self.config_entry.data.get(CONF_DEVICE_TYPE, DEVICE_BOILER) == DEVICE_AHU

    async def async_step_init_ahu(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Handle the AHU options form (polling interval, fan thermostat)."""
        return await self.async_step_init(user_input)
