"""Auto-register and serve the WiBi Lovelace card."""

from __future__ import annotations

from hashlib import sha256
import logging
from pathlib import Path

from homeassistant.core import HomeAssistant

from .const import DOMAIN

_LOGGER = logging.getLogger(__name__)

CARD_URL = "/wibi/doctor-visit-card.js"
_REGISTERED = "_frontend_registered"


def _card_url(card_path: str) -> str:
    """Return a URL whose cache key changes whenever the bundled card changes."""
    card = Path(card_path)
    digest = sha256(
        card.read_bytes() + card.with_name("notice-editor.js").read_bytes()
    ).hexdigest()[:12]
    return f"{CARD_URL}?v={digest}"


async def _async_register_lovelace_resource(hass: HomeAssistant, card_url: str) -> None:
    """Persist the card as a Lovelace resource in storage resource mode."""
    from homeassistant.components.lovelace.const import (
        CONF_RESOURCE_TYPE_WS,
        DOMAIN as LOVELACE_DOMAIN,
        MODE_STORAGE,
    )
    from homeassistant.const import CONF_ID, CONF_TYPE, CONF_URL

    lovelace = hass.data.get(LOVELACE_DOMAIN)
    if lovelace is None:
        return

    if isinstance(lovelace, dict):
        resource_mode = lovelace.get("resource_mode", lovelace.get("mode"))
        resources = lovelace.get("resources")
    else:
        resource_mode = lovelace.resource_mode
        resources = lovelace.resources
    if resource_mode != MODE_STORAGE or resources is None:
        return

    await resources.async_get_info()
    existing = next(
        (
            item
            for item in resources.async_items()
            if item.get(CONF_URL, "").partition("?")[0] == CARD_URL
        ),
        None,
    )
    if existing is None:
        await resources.async_create_item(
            {CONF_RESOURCE_TYPE_WS: "module", CONF_URL: card_url}
        )
    elif existing.get(CONF_URL) != card_url or existing.get(CONF_TYPE) != "module":
        await resources.async_update_item(
            existing[CONF_ID],
            {CONF_RESOURCE_TYPE_WS: "module", CONF_URL: card_url},
        )


async def async_register_frontend(hass: HomeAssistant) -> None:
    """Serve and register the card once per Home Assistant instance."""
    domain_data = hass.data.setdefault(DOMAIN, {})
    if domain_data.get(_REGISTERED):
        return

    if "http" not in hass.config.components or "frontend" not in hass.config.components:
        _LOGGER.debug("http/frontend not available; skipping card auto-registration")
        return

    try:
        from homeassistant.components.frontend import add_extra_js_url
        from homeassistant.components.http import StaticPathConfig

        card_path = Path(__file__).with_name("doctor-visit-card.js")
        card_url = await hass.async_add_executor_job(_card_url, str(card_path))
        await hass.http.async_register_static_paths(
            [
                StaticPathConfig(CARD_URL, str(card_path), cache_headers=False),
                StaticPathConfig(
                    "/wibi/notice-editor.js",
                    str(card_path.with_name("notice-editor.js")),
                    cache_headers=False,
                ),
            ]
        )

        add_extra_js_url(hass, card_url)
        try:
            await _async_register_lovelace_resource(hass, card_url)
        except Exception as err:  # noqa: BLE001 - extra-module fallback remains usable
            _LOGGER.warning("Could not register WiBi as a Lovelace resource: %s", err)

        domain_data[_REGISTERED] = True
        _LOGGER.debug("Registered WiBi dashboard card at %s", card_url)
    except Exception as err:  # noqa: BLE001 - never block setup over a UI nicety
        _LOGGER.warning(
            "Could not auto-register the WiBi dashboard card "
            "(you can still add it manually): %s",
            err,
        )
