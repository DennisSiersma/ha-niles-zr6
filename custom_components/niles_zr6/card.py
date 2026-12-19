"""Serve the Niles ZR-6 dashboard card and load it in the frontend.

The card ships with the integration, so users get it without adding a
dashboard resource. The URL carries the integration version, which makes
browsers fetch the new card after an update.
"""

from __future__ import annotations

from pathlib import Path

from homeassistant.components.frontend import add_extra_js_url
from homeassistant.components.http import StaticPathConfig
from homeassistant.core import HomeAssistant
from homeassistant.loader import async_get_integration

from .const import DOMAIN

CARD_FILENAME = "niles-zr6-card.js"
CARD_PATH = Path(__file__).parent / "frontend" / CARD_FILENAME
CARD_URL = f"/{DOMAIN}/{CARD_FILENAME}"


async def async_register_card(hass: HomeAssistant) -> None:
    """Serve the card and add it to every dashboard (once per start)."""
    # Without a frontend (e.g. a headless test setup) there is nothing to do.
    if "frontend" not in hass.config.components or getattr(hass, "http", None) is None:
        return
    integration = await async_get_integration(hass, DOMAIN)
    await hass.http.async_register_static_paths(
        [StaticPathConfig(CARD_URL, str(CARD_PATH), True)]
    )
    add_extra_js_url(hass, f"{CARD_URL}?v={integration.version}")
