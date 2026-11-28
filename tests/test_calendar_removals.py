"""Verify school-free-day removals delete one checked occurrence only."""

from datetime import date, datetime, timedelta, timezone
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock

spec = spec_from_file_location(
    "wibi_calendar_removals",
    Path(__file__).parents[1] / "custom_components/wibi/calendar_removals.py",
)
removals = module_from_spec(spec)
spec.loader.exec_module(removals)

START = datetime(2026, 12, 7, 7, 30, tzinfo=timezone(timedelta(hours=1)))
NOW = datetime(2026, 11, 27, 15, 0, tzinfo=timezone(timedelta(hours=1)))
TITLE = "Someone should bring Kid to school"


def event(**changes):
    values = {
        "id": "school_run_20261207T063000Z",
        "summary": TITLE,
        "start": SimpleNamespace(value=START),
        "recurrence": [],
        "recurring_event_id": "school_run",
        "status": SimpleNamespace(value="confirmed"),
    }
    return SimpleNamespace(**{**values, **changes})


class CalendarRemovalTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.event = event()
        self.api = SimpleNamespace(
            async_get_event=AsyncMock(return_value=self.event),
            async_delete_event=AsyncMock(),
        )

    async def remove(self, **changes):
        arguments = {
            "event_id": self.event.id,
            "expected_start": START,
            "expected_title": TITLE,
            "now": NOW,
        }
        return await removals.async_remove_calendar_occurrence(
            self.api, "family", **{**arguments, **changes}
        )

    async def test_deletes_only_selected_occurrence(self):
        result = await self.remove()
        self.api.async_delete_event.assert_awaited_once_with(
            "family", "school_run_20261207T063000Z"
        )
        self.assertEqual(
            result, {"event_id": "school_run_20261207T063000Z", "removed": True}
        )

    async def test_retry_after_removal_is_noop(self):
        self.event.status = SimpleNamespace(value="cancelled")
        self.assertFalse((await self.remove())["removed"])
        self.api.async_delete_event.assert_not_awaited()

    async def test_rejects_series_master(self):
        self.event.recurrence = ["RRULE:FREQ=WEEKLY;BYDAY=MO,TU,WE,TH,FR"]
        with self.assertRaisesRegex(removals.CalendarRemovalError, "single occurrence"):
            await self.remove()
        self.api.async_delete_event.assert_not_awaited()

    async def test_rejects_series_id_resolving_to_other_event(self):
        with self.assertRaisesRegex(removals.CalendarRemovalError, "single occurrence"):
            await self.remove(event_id="school_run")

    async def test_rejects_stale_or_unsafe_proposals(self):
        for changes, kwargs, message in (
            ({"summary": "Pick Kid up"}, {}, "renamed"),
            ({"start": SimpleNamespace(value=START + timedelta(hours=1))}, {}, "moved"),
            ({}, {"now": START}, "already started"),
            ({"start": SimpleNamespace(value=date(2026, 12, 7))}, {}, "all-day"),
            ({}, {"expected_start": START.replace(tzinfo=None)}, "UTC offset"),
        ):
            with self.subTest(message=message):
                self.api.async_get_event.return_value = event(**changes)
                with self.assertRaisesRegex(removals.CalendarRemovalError, message):
                    await self.remove(**kwargs)
        self.api.async_delete_event.assert_not_awaited()


if __name__ == "__main__":
    unittest.main()
