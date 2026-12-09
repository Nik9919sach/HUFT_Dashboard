"""When the daily run is due. Pure logic: nothing in the app starts it yet."""
import unittest
from datetime import datetime, time

from engine.schedule import is_due, latest_due_slot, next_run_after

SEVEN = time(7, 0)


def dt(day, hh, mm=0, month=12, year=2026):
    return datetime(year, month, day, hh, mm)


class TestSchedule(unittest.TestCase):
    def test_next_run_today_if_before_slot(self):
        self.assertEqual(next_run_after(dt(9, 6), SEVEN), dt(9, 7))

    def test_next_run_tomorrow_if_after_slot(self):
        self.assertEqual(next_run_after(dt(9, 7, 30), SEVEN), dt(10, 7))

    def test_exactly_on_slot_gives_next_day(self):
        self.assertEqual(next_run_after(dt(9, 7), SEVEN), dt(10, 7))

    def test_latest_due_slot_before_slot_is_yesterday(self):
        self.assertEqual(latest_due_slot(dt(9, 6), SEVEN), dt(8, 7))

    def test_latest_due_slot_on_slot_is_now(self):
        self.assertEqual(latest_due_slot(dt(9, 7), SEVEN), dt(9, 7))

    def test_is_due_when_never_run(self):
        self.assertTrue(is_due(dt(9, 6), None, SEVEN))

    def test_not_due_after_todays_run(self):
        self.assertFalse(is_due(dt(9, 15), dt(9, 7, 2), SEVEN))

    def test_due_at_slot_after_yesterdays_run(self):
        self.assertTrue(is_due(dt(10, 7), dt(9, 7, 2), SEVEN))

    def test_not_due_before_slot_after_yesterdays_run(self):
        self.assertFalse(is_due(dt(10, 6, 59), dt(9, 7, 2), SEVEN))

    def test_due_after_missed_day(self):
        self.assertTrue(is_due(dt(11, 8), dt(9, 7, 1), SEVEN))

    def test_month_and_year_rollover(self):
        self.assertEqual(next_run_after(dt(31, 23), SEVEN), datetime(2027, 1, 1, 7, 0))
        self.assertEqual(latest_due_slot(datetime(2027, 1, 1, 6, 0), SEVEN), dt(31, 7))

    def test_run_time_with_minutes(self):
        self.assertEqual(next_run_after(dt(9, 7, 10), time(7, 30)), dt(9, 7, 30))


if __name__ == "__main__":
    unittest.main()
