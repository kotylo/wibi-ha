"""Verify moved school events reschedule one checked occurrence only."""

from datetime import date, datetime, timedelta, timezone
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock

spec = spec_from_file_location(
    "wibi_calendar_moves",
    Path(__file__).parents[1] / "custom_components/wibi/calendar_moves.py",
)
moves = module_from_spec(spec)
spec.loader.exec_module(moves)

TZ = timezone(timedelta(hours=1))
START = datetime(2026, 12, 3, 19, 0, tzinfo=TZ)
NEW_START = datetime(2026, 12, 10, 19, 0, tzinfo=TZ)
NOW = datetime(2026, 11, 30, 15, 0, tzinfo=TZ)
TITLE = "Pack sports shoes"


def event(**changes):
    values = {
        "id": "reminder123",
        "summary": TITLE,
        "start": SimpleNamespace(value=START),
        "end": SimpleNamespace(value=START + timedelta(minutes=15)),
        "recurrence": [],
        "status": SimpleNamespace(value="confirmed"),
    }
    return SimpleNamespace(**{**values, **changes})


class CalendarMoveTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.event = event()
        self.api = SimpleNamespace(
            async_get_event=AsyncMock(return_value=self.event),
            async_patch_event=AsyncMock(),
        )

    async def move(self, **changes):
        arguments = {
            "event_id": self.event.id,
            "expected_start": START,
            "expected_title": TITLE,
            "new_start": NEW_START,
            "now": NOW,
        }
        return await moves.async_move_calendar_occurrence(
            self.api, "family", **{**arguments, **changes}
        )

    async def test_moves_start_and_keeps_duration(self):
        result = await self.move()
        self.api.async_patch_event.assert_awaited_once_with(
            "family",
            "reminder123",
            {
                "start": {"dateTime": "2026-12-10T19:00:00+01:00"},
                "end": {"dateTime": "2026-12-10T19:15:00+01:00"},
            },
        )
        self.assertTrue(result["moved"])
        self.assertEqual(result["end"], "2026-12-10T19:15:00+01:00")

    async def test_retry_after_move_is_noop(self):
        self.api.async_get_event.return_value = event(
            start=SimpleNamespace(value=NEW_START),
            end=SimpleNamespace(value=NEW_START + timedelta(minutes=15)),
        )
        self.assertFalse((await self.move())["moved"])
        self.api.async_patch_event.assert_not_awaited()

    async def test_rejects_series_master(self):
        self.event.recurrence = ["RRULE:FREQ=WEEKLY;BYDAY=TH"]
        with self.assertRaisesRegex(moves.CalendarMoveError, "single occurrence"):
            await self.move()
        self.api.async_patch_event.assert_not_awaited()

    async def test_rejects_stale_or_unsafe_proposals(self):
        for changes, kwargs, message in (
            ({"summary": "Other"}, {}, "renamed"),
            ({"start": SimpleNamespace(value=START + timedelta(hours=1))}, {}, "moved"),
            ({}, {"now": START}, "already started"),
            ({}, {"new_start": NOW - timedelta(hours=1)}, "future"),
            ({"status": SimpleNamespace(value="cancelled")}, {}, "cancelled"),
            ({"start": SimpleNamespace(value=date(2026, 12, 3))}, {}, "all-day"),
            ({}, {"new_start": NEW_START.replace(tzinfo=None)}, "UTC offset"),
        ):
            with self.subTest(message=message):
                self.api.async_get_event.return_value = event(**changes)
                with self.assertRaisesRegex(moves.CalendarMoveError, message):
                    await self.move(**kwargs)
        self.api.async_patch_event.assert_not_awaited()


if __name__ == "__main__":
    unittest.main()
