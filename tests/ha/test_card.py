"""The dashboard card is served and loaded, and has what it needs to pair zones."""

import hashlib
from unittest.mock import AsyncMock, MagicMock

from homeassistant.components.frontend import DATA_EXTRA_MODULE_URL
from homeassistant.core import HomeAssistant
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.niles_zr6.card import CARD_PATH, CARD_URL, async_register_card


async def _setup(hass: HomeAssistant, entry: MockConfigEntry) -> None:
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()


def test_card_file_is_packaged():
    source = CARD_PATH.read_text(encoding="utf-8")
    assert 'customElements.define("niles-zr6-card"' in source
    assert "niles-zr6-card-editor" in source


async def test_card_registered_with_versioned_url(hass):
    hass.config.components.add("frontend")
    hass.http = MagicMock(async_register_static_paths=AsyncMock())
    hass.data[DATA_EXTRA_MODULE_URL] = set()

    await async_register_card(hass)

    (paths,), _ = hass.http.async_register_static_paths.call_args
    assert paths[0].url_path == CARD_URL
    assert paths[0].path == str(CARD_PATH)
    (url,) = hass.data[DATA_EXTRA_MODULE_URL]
    version, digest = url.removeprefix(f"{CARD_URL}?v=").rsplit("-", 1)
    assert version and version != "None"
    assert digest == hashlib.sha256(CARD_PATH.read_bytes()).hexdigest()[:8]


async def test_card_skipped_without_frontend(hass):
    hass.http = MagicMock(async_register_static_paths=AsyncMock())
    await async_register_card(hass)
    hass.http.async_register_static_paths.assert_not_called()


async def test_tone_numbers_expose_zone_and_control(hass, mock_entry, fake_zr6):
    await _setup(hass, mock_entry)
    attrs = hass.states.get("number.niles_zr_6_patio_treble").attributes
    assert attrs["zone"] == 2
    assert attrs["control"] == "treble"
    assert hass.states.get("media_player.niles_zr_6_patio").attributes["zone"] == 2
