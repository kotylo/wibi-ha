"""Remembered school-free days, kept in the config entry and shown in the card."""

from __future__ import annotations

from datetime import date, timedelta

# School notices announce closures weeks or months ahead, never years.
HORIZON_DAYS = 366
NOTE_LENGTH = 200


def upcoming_school_free_days(stored: object, today: date) -> dict[str, str]:
    """Return remembered days from today on, ignoring malformed stored values."""
    if not isinstance(stored, dict):
        return {}
    first = today.isoformat()
    days = {
        day: note if isinstance(note, str) else ""
        for day, note in stored.items()
        if isinstance(day, str) and day >= first
    }
    return dict(sorted(days.items()))


def update_school_free_days(
    stored: object,
    dates: list[str],
    today: date,
    *,
    note: str = "",
    school_free: bool = True,
) -> dict[str, str]:
    """Add or forget days, dropping past ones so the stored set stays small."""
    days = upcoming_school_free_days(stored, today)
    last = today + timedelta(days=HORIZON_DAYS)
    note = " ".join(note.split())[:NOTE_LENGTH]
    for value in dates:
        try:
            day = date.fromisoformat(value)
        except (TypeError, ValueError) as err:
            raise ValueError(f"Use YYYY-MM-DD dates, not {value!r}.") from err
        if school_free and not today <= day <= last:
            raise ValueError("School-free days must be within the next year.")
        if school_free:
            # Keep an existing note when a later notice repeats the same day.
            days[day.isoformat()] = note or days.get(day.isoformat(), "")
        else:
            days.pop(day.isoformat(), None)
    return dict(sorted(days.items()))
