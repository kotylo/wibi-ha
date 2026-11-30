"""Checked rescheduling of one Google Calendar occurrence, never a whole series."""

from __future__ import annotations

from datetime import datetime
from typing import Any


class CalendarMoveError(ValueError):
    """A move proposal no longer identifies the occurrence that was shown."""


async def async_move_calendar_occurrence(
    api: Any,
    calendar_id: str,
    *,
    event_id: str,
    expected_start: datetime,
    expected_title: str,
    new_start: datetime,
    now: datetime,
) -> dict[str, object]:
    """Recheck a confirmed occurrence and move it, keeping its duration."""
    if (
        expected_start.tzinfo is None
        or new_start.tzinfo is None
        or now.tzinfo is None
    ):
        raise CalendarMoveError("Move timestamps must include a UTC offset")
    event = await api.async_get_event(calendar_id, event_id)
    # A recurring master carries recurrence rules; moving it would shift
    # every occurrence. Expanded instances have their own IDs and no rules.
    if event.id != event_id or event.recurrence:
        raise CalendarMoveError("Select a single occurrence, not a recurring series")
    if getattr(event.status, "value", event.status) == "cancelled":
        raise CalendarMoveError("The calendar event was cancelled")
    if not isinstance(event.start.value, datetime) or not isinstance(
        event.end.value, datetime
    ):
        raise CalendarMoveError("Select a timed event, not an all-day event")
    if (event.summary or "") != expected_title:
        raise CalendarMoveError("The event was renamed; review a fresh proposal")
    # A retry after a successful move finds the event already at its target.
    if event.start.value == new_start:
        return {"event_id": event_id, "moved": False, "start": new_start.isoformat()}
    if event.start.value != expected_start or expected_start <= now:
        raise CalendarMoveError(
            "The event moved or has already started; propose it again"
        )
    if new_start <= now:
        raise CalendarMoveError("The new start must be in the future")
    new_end = new_start + (event.end.value - event.start.value)
    await api.async_patch_event(
        calendar_id,
        event_id,
        {
            "start": {"dateTime": new_start.isoformat()},
            "end": {"dateTime": new_end.isoformat()},
        },
    )
    return {
        "event_id": event_id,
        "moved": True,
        "start": new_start.isoformat(),
        "end": new_end.isoformat(),
    }
