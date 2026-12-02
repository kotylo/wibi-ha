"""Verify remembered sick days stay per child, upcoming and deduplicated."""

from datetime import date
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
import unittest

spec = spec_from_file_location(
    "wibi_sick_days", Path(__file__).parents[1] / "custom_components/wibi/sick_days.py"
)
sick = module_from_spec(spec)
spec.loader.exec_module(sick)

TODAY = date(2026, 11, 27)


class SickDayTests(unittest.TestCase):
    def test_adds_per_child_and_prunes_past_days(self):
        stored = {"2026-11-20": ["a"], "2026-11-30": ["b"]}
        result = sick.add_sick_day(stored, "2026-11-27", "a", TODAY)
        result = sick.add_sick_day(result, "2026-11-27", "a", TODAY)
        self.assertEqual(result, {"2026-11-27": ["a"], "2026-11-30": ["b"]})
        self.assertEqual(sick.sick_dates(result, TODAY, "a"), {"2026-11-27"})
        self.assertEqual(sick.sick_dates(result, TODAY, None), set())

    def test_ignores_malformed_storage(self):
        self.assertEqual(sick.upcoming_sick_days("bad", TODAY), {})
        self.assertEqual(
            sick.upcoming_sick_days({"2026-12-01": "a", 5: ["a"]}, TODAY), {}
        )


if __name__ == "__main__":
    unittest.main()
