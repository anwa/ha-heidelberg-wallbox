"""Set up wallboxes in the UI."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

import probatio

from homeassistant.config_entries import (
    ConfigEntry,
    ConfigFlow,
    ConfigFlowResult,
    OptionsFlow,
    OptionsFlowWithReload,
)
from homeassistant.const import CONF_HOST, CONF_NAME, CONF_PORT, CONF_SCAN_INTERVAL
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.selector import (
    BooleanSelector,
    EntitySelector,
    EntitySelectorConfig,
    NumberSelector,
    NumberSelectorConfig,
    NumberSelectorMode,
    TextSelector,
)

from .const import (
    CONF_CONTROL,
    CONF_RELEASE_ENTITY,
    CONF_RELEASE_TIMEOUT,
    CONF_UNIT_ID,
    DEFAULT_PORT,
    DEFAULT_SCAN_INTERVAL,
    DOMAIN,
    MAX_RELEASE_TIMEOUT,
    MAX_SCAN_INTERVAL,
    MIN_SCAN_INTERVAL,
)
from .link import async_get_temporary_link
from .wallbox import READ_ERRORS, NotAWallboxError, Wallbox


def _whole_number(minimum: int, maximum: int, unit: str | None = None) -> probatio.All:
    config = NumberSelectorConfig(
        min=minimum, max=maximum, step=1, mode=NumberSelectorMode.BOX
    )
    if unit:
        config["unit_of_measurement"] = unit
    return probatio.All(NumberSelector(config), probatio.Coerce(int))


def _connection_schema(defaults: Mapping[str, Any]) -> dict[Any, Any]:
    return {
        probatio.Required(CONF_HOST, default=defaults.get(CONF_HOST, "")): (
            TextSelector()
        ),
        probatio.Required(CONF_PORT, default=defaults.get(CONF_PORT, DEFAULT_PORT)): (
            _whole_number(1, 65535)
        ),
        probatio.Required(CONF_UNIT_ID, default=defaults.get(CONF_UNIT_ID, 1)): (
            _whole_number(1, 247)
        ),
    }


async def _async_check(hass: HomeAssistant, data: Mapping[str, Any]) -> dict[str, str]:
    """Return the errors to show for these settings."""
    try:
        async with async_get_temporary_link(hass, data) as link:
            await Wallbox(link).async_identify()
    except NotAWallboxError:
        return {"base": "not_a_wallbox"}
    except READ_ERRORS:
        return {"base": "cannot_connect"}
    except HomeAssistantError:
        return {"base": "device_in_use"}
    return {}


class WallboxConfigFlow(ConfigFlow, domain=DOMAIN):
    """Add or change a wallbox."""

    VERSION = 1

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlow:
        """Return the options flow."""
        return WallboxOptionsFlow()

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Add a wallbox."""
        errors: dict[str, str] = {}
        if user_input is not None:
            data = {**user_input, CONF_HOST: user_input[CONF_HOST].strip()}
            name = data.pop(CONF_NAME).strip()
            self._async_abort_entries_match(data)
            errors = await _async_check(self.hass, data)
            if not errors:
                return self.async_create_entry(title=name or "Wallbox", data=data)

        defaults = user_input or {}
        return self.async_show_form(
            step_id="user",
            data_schema=probatio.Schema(
                {
                    probatio.Required(
                        CONF_NAME, default=defaults.get(CONF_NAME, "Wallbox")
                    ): TextSelector(),
                    **_connection_schema(defaults),
                }
            ),
            errors=errors,
        )

    async def async_step_reconfigure(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Change how a wallbox is reached."""
        entry = self._get_reconfigure_entry()
        errors: dict[str, str] = {}
        if user_input is not None:
            data = {**user_input, CONF_HOST: user_input[CONF_HOST].strip()}
            if data != entry.data:
                self._async_abort_entries_match(data)
            errors = await _async_check(self.hass, data)
            if not errors:
                return self.async_update_reload_and_abort(entry, data=data)

        return self.async_show_form(
            step_id="reconfigure",
            data_schema=probatio.Schema(_connection_schema(user_input or entry.data)),
            errors=errors,
        )


OPTIONS_SCHEMA = probatio.Schema(
    {
        probatio.Required(CONF_SCAN_INTERVAL, default=DEFAULT_SCAN_INTERVAL): (
            _whole_number(MIN_SCAN_INTERVAL, MAX_SCAN_INTERVAL, "s")
        ),
        probatio.Required(CONF_CONTROL, default=False): BooleanSelector(),
        probatio.Optional(CONF_RELEASE_ENTITY): EntitySelector(
            EntitySelectorConfig(domain=["binary_sensor", "input_boolean"])
        ),
        probatio.Required(CONF_RELEASE_TIMEOUT, default=0): (
            _whole_number(0, MAX_RELEASE_TIMEOUT, "s")
        ),
    }
)


class WallboxOptionsFlow(OptionsFlowWithReload):
    """Change how often the wallbox is read, and whether it is controlled."""

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Ask for the options."""
        errors: dict[str, str] = {}
        if user_input is not None:
            if user_input[CONF_CONTROL] and not self._can_control():
                errors[CONF_CONTROL] = "no_control"
            else:
                return self.async_create_entry(data=user_input)
        return self.async_show_form(
            step_id="init",
            data_schema=self.add_suggested_values_to_schema(
                OPTIONS_SCHEMA, user_input or self.config_entry.options
            ),
            errors=errors,
        )

    def _can_control(self) -> bool:
        """Return False only if the wallbox is known to lack the registers."""
        coordinator = getattr(self.config_entry, "runtime_data", None)
        return coordinator is None or coordinator.info.has_control
