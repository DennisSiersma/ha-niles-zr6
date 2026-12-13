"""Setup, entities, actions and flows against a fake ZR-6."""

import pytest
from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import ATTR_ENTITY_ID
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.exceptions import ServiceValidationError
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.niles_zr6.const import DOMAIN


async def _setup(hass: HomeAssistant, entry: MockConfigEntry) -> None:
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()


async def test_setup_creates_entities_and_unloads(hass, mock_entry, fake_zr6):
    await _setup(hass, mock_entry)
    assert mock_entry.state is ConfigEntryState.LOADED
    state = hass.states.get("media_player.niles_zr_6_kitchen")
    assert state is not None
    assert state.state == "off"
    assert hass.states.get("binary_sensor.niles_zr_6_connection").state == "on"
    assert await hass.config_entries.async_unload(mock_entry.entry_id)
    assert mock_entry.state is ConfigEntryState.NOT_LOADED


async def test_select_source_and_unknown_source(hass, mock_entry, fake_zr6):
    await _setup(hass, mock_entry)
    await hass.services.async_call(
        "media_player",
        "select_source",
        {ATTR_ENTITY_ID: "media_player.niles_zr_6_kitchen", "source": "Source 3"},
        blocking=True,
    )
    state = hass.states.get("media_player.niles_zr_6_kitchen")
    assert state.state == "on"
    assert state.attributes["source"] == "Source 3"
    with pytest.raises(ServiceValidationError):
        await hass.services.async_call(
            "media_player",
            "select_source",
            {ATTR_ENTITY_ID: "media_player.niles_zr_6_kitchen", "source": "Nope"},
            blocking=True,
        )


async def test_actions_validate_input(hass, mock_entry, fake_zr6):
    await _setup(hass, mock_entry)
    resp = await hass.services.async_call(
        DOMAIN, "send_command", {"command": "znc,5"}, blocking=True, return_response=True
    )
    assert resp["response"][0].startswith("usc,2,")
    with pytest.raises(Exception):
        await hass.services.async_call(
            DOMAIN, "send_command", {"command": "znc,5\rzsc,1,10"}, blocking=True,
            return_response=True,
        )
    with pytest.raises(Exception):
        await hass.services.async_call(
            DOMAIN, "tune", {"frequency": "abc"}, blocking=True
        )
    await hass.services.async_call(DOMAIN, "all_zones_off", {}, blocking=True)
    assert "znt,10,h" in fake_zr6.commands


async def test_options_flow_reloads(hass, mock_entry, fake_zr6):
    await _setup(hass, mock_entry)
    result = await hass.config_entries.options.async_init(mock_entry.entry_id)
    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {"num_zones": 1, "scan_interval": 60, "connection_mode": "shared", "linked_zones": []},
    )
    assert result["step_id"] == "names"
    names = {"zone_1_name": "Kitchen"} | {f"source_{i}_name": f"S{i}" for i in range(1, 7)}
    result = await hass.config_entries.options.async_configure(result["flow_id"], names)
    assert result["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()
    assert mock_entry.state is ConfigEntryState.LOADED
    # Zone 2 entities are removed after the automatic reload.
    assert hass.states.get("media_player.niles_zr_6_patio") is None
    assert hass.states.get("media_player.niles_zr_6_kitchen").attributes["source_list"][0] == "S1"


async def test_user_flow(hass, fake_zr6):
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": "user"})
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"host": "127.0.0.1", "port": fake_zr6.port, "num_zones": 1}
    )
    assert result["step_id"] == "names"
    names = {"zone_1_name": "Kitchen"} | {f"source_{i}_name": f"S{i}" for i in range(1, 7)}
    result = await hass.config_entries.flow.async_configure(result["flow_id"], names)
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["result"].unique_id == f"127.0.0.1:{fake_zr6.port}"


async def test_user_flow_cannot_connect(hass):
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": "user"})
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"host": "127.0.0.1", "port": 1, "num_zones": 1}
    )
    assert result["errors"] == {"base": "cannot_connect"}


async def test_reconfigure_updates_unique_id(hass, mock_entry, fake_zr6):
    await _setup(hass, mock_entry)
    second = type(fake_zr6)()
    await second.start()
    try:
        result = await mock_entry.start_reconfigure_flow(hass)
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], {"host": "127.0.0.1", "port": second.port}
        )
        assert result["reason"] == "reconfigure_successful"
        await hass.async_block_till_done()
        assert mock_entry.unique_id == f"127.0.0.1:{second.port}"
        assert mock_entry.state is ConfigEntryState.LOADED
    finally:
        await hass.config_entries.async_unload(mock_entry.entry_id)
        await second.stop()
