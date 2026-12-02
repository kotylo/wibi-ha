"""Days a child was reported sick, kept in the config entry and shown in the card."""

from __future__ import annotations

from datetime import date


def upcoming_sick_days(stored: object, today: date) -> dict[str, list[str]]:
    """Return pupil IDs by reported day from today on, ignoring malformed values."""
    if not isinstance(stored, dict):
        return {}
    first = today.isoformat()
    days = {
        day: [pupil for pupil in pupils if isinstance(pupil, str)]
        for day, pupils in stored.items()
        if isinstance(day, str) and day >= first and isinstance(pupils, list)
    }
    return dict(sorted(days.items()))


def add_sick_day(stored: object, day: str, pupil_id: str, today: date):
    """Remember one reported day, dropping past ones so the stored set stays small."""
    days = upcoming_sick_days(stored, today)
    pupils = days.setdefault(day, [])
    if pupil_id not in pupils:
        pupils.append(pupil_id)
    return dict(sorted(days.items()))


def sick_dates(stored: object, today: date, pupil_id: str | None) -> set[str]:
    """Dates on which the selected pupil is already reported sick."""
    if not pupil_id:
        return set()
    return {
        day
        for day, pupils in upcoming_sick_days(stored, today).items()
        if pupil_id in pupils
    }
