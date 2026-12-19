"""The Niles ZR-6 MultiZone Receiver integration."""

from __future__ import annotations

import re

import voluptuous as vol
from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import ATTR_CONFIG_ENTRY_ID, CONF_HOST, CONF_PORT, Platform
from homeassistant.core import (
    HomeAssistant,
    ServiceCall,
    ServiceResponse,
    SupportsResponse,
)
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.typing import ConfigType

from .card import async_register_card
from .const import (
    ATTR_COMMAND,
    ATTR_FREQUENCY,
    ATTR_SOURCE,
    CONF_CONNECTION_MODE,
    CONF_LINKED_ZONES,
    CONF_NUM_ZONES,
    CONF_SCAN_INTERVAL,
    DEFAULT_CONNECTION_MODE,
    DEFAULT_SCAN_INTERVAL,
    DOMAIN,
    MODE_EXCLUSIVE,
    NUM_SOURCES,
    SERVICE_ALL_ZONES_OFF,
    SERVICE_ALL_ZONES_SOURCE,
    SERVICE_SEND_COMMAND,
    SERVICE_TUNE,
)
from .coordinator import NilesZR6ConfigEntry, NilesZR6Coordinator
from .protocol import CMD_OFF, CMD_SOURCE, NilesZR6Client, NilesZR6Error

PLATFORMS: list[Platform] = [
    Platform.BINARY_SENSOR,
    Platform.MEDIA_PLAYER,
    Platform.NUMBER,
    Platform.SENSOR,
]

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)

# FM 'XXX.X' (e.g. 102.7) or AM 'XXXX' (e.g. 0560), per the protocol document.
_FREQUENCY_RE = re.compile(r"^(\d{2,3}\.\d|\d{4})$")
# One printable ASCII protocol line: no CR/LF, so a single service call can
# never smuggle extra commands onto the bus.
_RAW_COMMAND_RE = re.compile(r"^[\x20-\x7e]{1,64}$")

_ENTRY_SCHEMA = {vol.Optional(ATTR_CONFIG_ENTRY_ID): cv.string}

SERVICE_ALL_ZONES_SOURCE_SCHEMA = vol.Schema(
    {
        **_ENTRY_SCHEMA,
        vol.Required(ATTR_SOURCE): vol.All(
            vol.Coerce(int), vol.Range(min=1, max=NUM_SOURCES)
        ),
    }
)
SERVICE_ALL_ZONES_OFF_SCHEMA = vol.Schema(_ENTRY_SCHEMA)
SERVICE_TUNE_SCHEMA = vol.Schema(
    {
        **_ENTRY_SCHEMA,
        vol.Required(ATTR_FREQUENCY): vol.All(cv.string, vol.Match(_FREQUENCY_RE)),
    }
)
SERVICE_SEND_COMMAND_SCHEMA = vol.Schema(
    {
        **_ENTRY_SCHEMA,
        vol.Required(ATTR_COMMAND): vol.All(cv.string, vol.Match(_RAW_COMMAND_RE)),
    }
)


def _get_coordinator(hass: HomeAssistant, call: ServiceCall) -> NilesZR6Coordinator:
    """Return the coordinator targeted by a service call.

    With a single configured receiver ``config_entry_id`` may be omitted.
    """
    if entry_id := call.data.get(ATTR_CONFIG_ENTRY_ID):
        entry = hass.config_entries.async_get_entry(entry_id)
        if entry is None or entry.domain != DOMAIN:
            raise ServiceValidationError(
                translation_domain=DOMAIN, translation_key="entry_not_found"
            )
        if entry.state is not ConfigEntryState.LOADED:
            raise ServiceValidationError(
                translation_domain=DOMAIN, translation_key="entry_not_loaded"
            )
        return entry.runtime_data
    entries = hass.config_entries.async_loaded_entries(DOMAIN)
    if not entries:
        raise ServiceValidationError(
            translation_domain=DOMAIN, translation_key="entry_not_loaded"
        )
    if len(entries) > 1:
        raise ServiceValidationError(
            translation_domain=DOMAIN, translation_key="entry_required"
        )
    return entries[0].runtime_data


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Register the actions and the dashboard card (once, independent of entries)."""
    await async_register_card(hass)

    async def _all_zones_source(call: ServiceCall) -> None:
        coordinator = _get_coordinator(hass, call)
        source: int = call.data[ATTR_SOURCE]
        try:
            await coordinator.client.async_global_command(CMD_SOURCE[source])
        except NilesZR6Error as err:
            raise HomeAssistantError(str(err)) from err
        await coordinator.async_request_refresh()

    async def _all_zones_off(call: ServiceCall) -> None:
        coordinator = _get_coordinator(hass, call)
        try:
            await coordinator.client.async_global_command(CMD_OFF)
        except NilesZR6Error as err:
            raise HomeAssistantError(str(err)) from err
        await coordinator.async_request_refresh()

    async def _tune(call: ServiceCall) -> None:
        coordinator = _get_coordinator(hass, call)
        try:
            await coordinator.client.async_tune(call.data[ATTR_FREQUENCY])
        except NilesZR6Error as err:
            raise HomeAssistantError(str(err)) from err

    async def _send_command(call: ServiceCall) -> ServiceResponse:
        coordinator = _get_coordinator(hass, call)
        try:
            lines = await coordinator.client.async_send_raw(call.data[ATTR_COMMAND])
        except NilesZR6Error as err:
            raise HomeAssistantError(str(err)) from err
        return {"response": lines}

    hass.services.async_register(
        DOMAIN,
        SERVICE_ALL_ZONES_SOURCE,
        _all_zones_source,
        schema=SERVICE_ALL_ZONES_SOURCE_SCHEMA,
    )
    hass.services.async_register(
        DOMAIN, SERVICE_ALL_ZONES_OFF, _all_zones_off, schema=SERVICE_ALL_ZONES_OFF_SCHEMA
    )
    hass.services.async_register(
        DOMAIN, SERVICE_TUNE, _tune, schema=SERVICE_TUNE_SCHEMA
    )
    hass.services.async_register(
        DOMAIN,
        SERVICE_SEND_COMMAND,
        _send_command,
        schema=SERVICE_SEND_COMMAND_SCHEMA,
        supports_response=SupportsResponse.ONLY,
    )
    return True


async def async_setup_entry(hass: HomeAssistant, entry: NilesZR6ConfigEntry) -> bool:
    """Set up Niles ZR-6 from a config entry."""
    conf = {**entry.data, **entry.options}
    client = NilesZR6Client(
        conf[CONF_HOST],
        conf[CONF_PORT],
        persistent=conf.get(CONF_CONNECTION_MODE, DEFAULT_CONNECTION_MODE)
        == MODE_EXCLUSIVE,
    )

    num_zones: int = conf[CONF_NUM_ZONES]
    zones = list(range(1, num_zones + 1))
    scan_interval: int = conf.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL)

    # Clean up entities for zones that are no longer configured.
    ent_reg = er.async_get(hass)
    for reg_entry in er.async_entries_for_config_entry(ent_reg, entry.entry_id):
        if "_zone_" in reg_entry.unique_id:
            suffix = reg_entry.unique_id.rsplit("_zone_", 1)[1]
            # unique_ids look like <entry>_zone_<n> or <entry>_zone_<n>_bass.
            zone_part = suffix.split("_", 1)[0]
            if zone_part.isdigit() and int(zone_part) > num_zones:
                ent_reg.async_remove(reg_entry.entity_id)

    linked_zones = [int(z) for z in conf.get(CONF_LINKED_ZONES, [])]
    coordinator = NilesZR6Coordinator(
        hass, entry, client, zones, scan_interval, linked_zones
    )
    try:
        await coordinator.async_config_entry_first_refresh()
    except Exception:
        # Never leak a (persistent) connection when setup fails: a stale
        # connection would block the single-client bridge for every retry.
        await client.async_disconnect()
        raise

    entry.runtime_data = coordinator
    # Options changes reload the entry via OptionsFlowWithReload; reconfigure
    # uses async_update_reload_and_abort. No separate update listener (that
    # combination is an error from Home Assistant 2026.12).
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: NilesZR6ConfigEntry) -> bool:
    """Unload a config entry."""
    unload_ok = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unload_ok:
        await entry.runtime_data.client.async_disconnect()
    return unload_ok
