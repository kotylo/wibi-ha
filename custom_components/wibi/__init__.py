"""WiBi Home Assistant integration."""

from __future__ import annotations

from datetime import datetime
from functools import partial
import logging
from pathlib import Path
from typing import Any

import voluptuous as vol

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, ServiceCall, SupportsResponse
from homeassistant.exceptions import (
    ConfigEntryAuthFailed,
    ConfigEntryError,
    ConfigEntryNotReady,
    HomeAssistantError,
    ServiceValidationError,
)
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.event import async_track_time_interval
from homeassistant.helpers.storage import Store

from .api import (
    WibiAuthenticationError,
    WibiClient,
    WibiConnectionError,
    WibiError,
)
from .attachments import ATTACHMENT_DIRECTORY, async_download_attachments
from .blueprints import async_install_blueprints
from .calendar_services import (
    async_register_calendar_services,
    async_unregister_calendar_services,
)
from .const import (
    ATTR_MESSAGE_ID,
    CONF_AUTH,
    CONF_PERSISTENT_NOTIFICATIONS,
    DOMAIN,
    PLATFORMS,
    SERVICE_CONFIRM_LAST_MESSAGE,
    SERVICE_CONFIRM_MESSAGE,
    SERVICE_DOWNLOAD_ATTACHMENTS,
    SERVICE_GET_MESSAGES,
    TOKEN_REFRESH_INTERVAL,
)
from .coordinator import WibiDataUpdateCoordinator
from .doctor_services import async_register_doctor_services
from .frontend import async_register_frontend
from .notifications import WibiMessageNotifier

_LOGGER = logging.getLogger(__name__)

# Known message versions survive restarts so edits made meanwhile are noticed.
MESSAGE_VERSIONS_STORAGE_VERSION = 1
MESSAGE_VERSIONS_SAVE_DELAY = 10

type WibiConfigEntry = ConfigEntry[WibiDataUpdateCoordinator]


async def async_setup_entry(hass: HomeAssistant, entry: WibiConfigEntry) -> bool:
    """Set up WiBi and validate its persisted authentication token."""
    await async_register_frontend(hass)
    await async_install_blueprints(hass)
    client = WibiClient(async_get_clientsession(hass), entry.data[CONF_AUTH])

    try:
        await _async_refresh_and_persist(hass, entry, client)
    except WibiAuthenticationError as error:
        raise ConfigEntryAuthFailed("WiBi authentication expired") from error
    except WibiConnectionError as error:
        raise ConfigEntryNotReady("Unable to connect to WiBi") from error
    except WibiError as error:
        raise ConfigEntryError("WiBi returned an invalid response") from error

    coordinator = WibiDataUpdateCoordinator(hass, entry, client)
    await coordinator.async_config_entry_first_refresh()
    entry.runtime_data = coordinator
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    _async_register_services(hass, entry, coordinator)
    async_register_doctor_services(hass, entry)
    async_register_calendar_services(hass)
    version_store: Store[dict[str, Any]] = Store(
        hass, MESSAGE_VERSIONS_STORAGE_VERSION, f"{DOMAIN}.{entry.entry_id}.messages"
    )
    stored_versions = await version_store.async_load()
    notifier = WibiMessageNotifier(
        hass,
        coordinator,
        show_persistent_notifications=entry.options.get(
            CONF_PERSISTENT_NOTIFICATIONS, True
        ),
        known_versions=(
            stored_versions.get("messages")
            if isinstance(stored_versions, dict)
            else None
        ),
        save_versions=lambda versions: version_store.async_delay_save(
            lambda: {"messages": versions}, MESSAGE_VERSIONS_SAVE_DELAY
        ),
    )
    entry.async_on_unload(coordinator.async_add_listener(notifier.async_handle_update))
    entry.async_on_unload(
        async_track_time_interval(
            hass,
            partial(_async_periodic_refresh, hass, entry, client),
            TOKEN_REFRESH_INTERVAL,
        )
    )
    return True


async def async_unload_entry(hass: HomeAssistant, entry: WibiConfigEntry) -> bool:
    """Unload a WiBi config entry."""
    unloaded = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unloaded:
        async_unregister_calendar_services(hass)
        hass.services.async_remove(DOMAIN, SERVICE_GET_MESSAGES)
        hass.services.async_remove(DOMAIN, SERVICE_DOWNLOAD_ATTACHMENTS)
        hass.services.async_remove(DOMAIN, SERVICE_CONFIRM_MESSAGE)
        hass.services.async_remove(DOMAIN, SERVICE_CONFIRM_LAST_MESSAGE)
    return unloaded


def _async_register_services(
    hass: HomeAssistant,
    entry: WibiConfigEntry,
    coordinator: WibiDataUpdateCoordinator,
) -> None:
    """Register message, attachment, and acknowledgement actions for WiBi."""

    async def async_get_messages(_call: ServiceCall) -> dict[str, object]:
        await coordinator.async_request_refresh()
        messages = coordinator.data
        return {
            "count": len(messages),
            "messages": [message.as_dict() for message in messages],
        }

    async def async_download_message_attachments(
        call: ServiceCall,
    ) -> dict[str, object]:
        message_id = call.data[ATTR_MESSAGE_ID]
        if not any(message.id == message_id for message in coordinator.data):
            await coordinator.async_request_refresh()
        if not any(message.id == message_id for message in coordinator.data):
            raise ServiceValidationError(f"Unknown WiBi message ID: {message_id}")
        try:
            return await async_download_attachments(
                coordinator.client,
                Path(hass.config.path(ATTACHMENT_DIRECTORY, entry.entry_id)),
                message_id,
                call.data.get("file_name"),
            )
        except WibiAuthenticationError as error:
            entry.async_start_reauth(hass)
            raise HomeAssistantError("WiBi authentication expired") from error
        except WibiError as error:
            raise HomeAssistantError(str(error)) from error

    async def async_confirm_message(call: ServiceCall) -> dict[str, object]:
        message_id = call.data[ATTR_MESSAGE_ID]
        message = next(
            (message for message in coordinator.data if message.id == message_id), None
        )
        if message is None:
            raise ServiceValidationError(f"Unknown WiBi message ID: {message_id}")
        if message.is_owned:
            raise ServiceValidationError("Sent WiBi messages cannot be confirmed")
        return await _async_confirm(message.id, message.as_dict())

    async def async_confirm_last_message(_call: ServiceCall) -> dict[str, object]:
        await coordinator.async_request_refresh()
        message = next(
            (message for message in coordinator.data if not message.is_owned), None
        )
        if message is None:
            raise ServiceValidationError("No received WiBi message is available")
        return await _async_confirm(message.id, message.as_dict())

    async def _async_confirm(
        message_id: str, message_data: dict[str, object]
    ) -> dict[str, object]:
        try:
            await coordinator.async_confirm(message_id)
        except WibiAuthenticationError as error:
            entry.async_start_reauth(hass)
            raise HomeAssistantError("WiBi authentication expired") from error
        except WibiError as error:
            raise HomeAssistantError(str(error)) from error
        return {
            "message_id": message_id,
            "confirmed": True,
            "message": {
                **message_data,
                "is_confirmed": True,
                "can_confirm": False,
            },
        }

    hass.services.async_register(
        DOMAIN,
        SERVICE_GET_MESSAGES,
        async_get_messages,
        schema=vol.Schema({}),
        supports_response=SupportsResponse.ONLY,
    )
    hass.services.async_register(
        DOMAIN,
        SERVICE_DOWNLOAD_ATTACHMENTS,
        async_download_message_attachments,
        schema=vol.Schema(
            {
                vol.Required(ATTR_MESSAGE_ID): cv.string,
                vol.Optional("file_name"): cv.string,
            }
        ),
        supports_response=SupportsResponse.ONLY,
    )
    hass.services.async_register(
        DOMAIN,
        SERVICE_CONFIRM_MESSAGE,
        async_confirm_message,
        schema=vol.Schema({vol.Required(ATTR_MESSAGE_ID): cv.string}),
        supports_response=SupportsResponse.OPTIONAL,
    )
    hass.services.async_register(
        DOMAIN,
        SERVICE_CONFIRM_LAST_MESSAGE,
        async_confirm_last_message,
        schema=vol.Schema({}),
        supports_response=SupportsResponse.OPTIONAL,
    )


async def _async_refresh_and_persist(
    hass: HomeAssistant,
    entry: WibiConfigEntry,
    client: WibiClient,
) -> None:
    """Refresh authentication and persist a rotated token."""
    refreshed_auth = await client.async_refresh_auth()
    if refreshed_auth != entry.data[CONF_AUTH]:
        hass.config_entries.async_update_entry(
            entry,
            data={**entry.data, CONF_AUTH: refreshed_auth},
        )


async def _async_periodic_refresh(
    hass: HomeAssistant,
    entry: WibiConfigEntry,
    client: WibiClient,
    _now: datetime,
) -> None:
    """Keep the WiBi session active and request reauthentication if needed."""
    try:
        await _async_refresh_and_persist(hass, entry, client)
    except WibiAuthenticationError:
        _LOGGER.warning("WiBi authentication expired; reauthentication is required")
        entry.async_start_reauth(hass)
    except WibiError as error:
        _LOGGER.warning("Unable to refresh WiBi authentication: %s", error)
