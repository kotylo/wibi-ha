"""Checked removal of one Google Calendar occurrence, never a whole series."""

from __future__ import annotations

from datetime import datetime
from typing import Any


class CalendarRemovalError(ValueError):
    """A removal proposal no longer identifies the occurrence that was shown."""


async def async_remove_calendar_occurrence(
    api: Any,
    calendar_id: str,
    *,
    event_id: str,
    expected_start: datetime,
    expected_title: str,
    now: datetime,
) -> dict[str, object]:
    """Recheck a confirmed occurrence and delete only that instance."""
    if expected_start.tzinfo is None or now.tzinfo is None:
        raise CalendarRemovalError("Removal timestamps must include a UTC offset")
    event = await api.async_get_event(calendar_id, event_id)
    # A recurring master carries recurrence rules; deleting it would remove
    # every school day. Expanded instances have their own IDs and no rules.
    if event.id != event_id or event.recurrence:
        raise CalendarRemovalError("Select a single occurrence, not a recurring series")
    # Google keeps a deleted instance as "cancelled", so a retry is a no-op.
    if getattr(event.status, "value", event.status) == "cancelled":
        return {"event_id": event_id, "removed": False}
    if not isinstance(event.start.value, datetime):
        raise CalendarRemovalError("Select a timed event, not an all-day event")
    if (event.summary or "") != expected_title:
        raise CalendarRemovalError("The event was renamed; review a fresh proposal")
    if event.start.value != expected_start or expected_start <= now:
        raise CalendarRemovalError(
            "The event moved or has already started; propose it again"
        )
    await api.async_delete_event(calendar_id, event_id)
    return {"event_id": event_id, "removed": True}
