"""Verify remembered school-free days stay valid, upcoming and deduplicated."""

from datetime import date
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
import unittest

spec = spec_from_file_location(
    "wibi_school_free_days",
    Path(__file__).parents[1] / "custom_components/wibi/school_free_days.py",
)
free = module_from_spec(spec)
spec.loader.exec_module(free)

TODAY = date(2026, 11, 27)


class SchoolFreeDayTests(unittest.TestCase):
    def test_adds_sorted_days_and_prunes_past_ones(self):
        stored = {"2026-11-20": "old", "2026-12-24": "Ferien"}
        result = free.update_school_free_days(
            stored, ["2026-12-08", "2026-12-07"], TODAY, note=" am 7.12.\n und  8.12. "
        )
        self.assertEqual(list(result), ["2026-12-07", "2026-12-08", "2026-12-24"])
        self.assertEqual(result["2026-12-07"], "am 7.12. und 8.12.")
        self.assertEqual(result["2026-12-24"], "Ferien")
        self.assertEqual(stored["2026-11-20"], "old")

    def test_repeat_without_note_keeps_existing_note(self):
        result = free.update_school_free_days(
            {"2026-12-07": "schulfrei"}, ["2026-12-07"], TODAY
        )
        self.assertEqual(result, {"2026-12-07": "schulfrei"})

    def test_forgetting_days(self):
        result = free.update_school_free_days(
            {"2026-12-07": "", "2026-12-08": ""},
            ["2026-12-07", "2026-12-31"],
            TODAY,
            school_free=False,
        )
        self.assertEqual(result, {"2026-12-08": ""})

    def test_rejects_invalid_past_and_distant_dates(self):
        for value in ("7.12.", "2026-02-30", None, "2026-11-26", "2027-11-29"):
            with self.subTest(value=value), self.assertRaises(ValueError):
                free.update_school_free_days({}, [value], TODAY)

    def test_today_and_one_year_ahead_are_allowed(self):
        self.assertEqual(
            list(free.update_school_free_days({}, ["2026-11-27", "2027-11-28"], TODAY)),
            ["2026-11-27", "2027-11-28"],
        )

    def test_ignores_malformed_storage(self):
        self.assertEqual(free.upcoming_school_free_days(None, TODAY), {})
        self.assertEqual(
            free.upcoming_school_free_days({"2026-12-07": None, 5: "x"}, TODAY),
            {"2026-12-07": ""},
        )

    def test_long_notes_are_trimmed(self):
        result = free.update_school_free_days({}, ["2026-12-07"], TODAY, note="x" * 500)
        self.assertEqual(len(result["2026-12-07"]), free.NOTE_LENGTH)


if __name__ == "__main__":
    unittest.main()
