"""Install the bundled automation blueprints into Home Assistant."""

from __future__ import annotations

import logging
from pathlib import Path

from homeassistant.core import HomeAssistant

from ..const import DOMAIN

_LOGGER = logging.getLogger(__name__)

AUTOMATION_DOMAIN = "automation"
SERVICE_RELOAD = "reload"


def _install(source: Path, target: Path) -> bool:
    """Copy new or changed blueprints and return whether any was written."""
    written = False
    for blueprint in sorted(source.glob("*.yaml")):
        content = blueprint.read_bytes()
        installed = target / blueprint.name
        if installed.is_file() and installed.read_bytes() == content:
            continue
        target.mkdir(parents=True, exist_ok=True)
        installed.write_bytes(content)
        written = True
    return written


async def async_install_blueprints(hass: HomeAssistant) -> None:
    """Offer the bundled blueprints in the automation editor.

    Home Assistant has no way for an integration to provide blueprints, so they
    are copied into the configuration's blueprint folder. Automations that
    already use an older copy are reloaded.
    """
    target = Path(hass.config.path("blueprints", AUTOMATION_DOMAIN, DOMAIN))
    try:
        written = await hass.async_add_executor_job(
            _install, Path(__file__).parent, target
        )
    except OSError as err:
        _LOGGER.warning("Could not install the WiBi automation blueprints: %s", err)
        return
    if written and hass.services.has_service(AUTOMATION_DOMAIN, SERVICE_RELOAD):
        await hass.services.async_call(AUTOMATION_DOMAIN, SERVICE_RELOAD)
