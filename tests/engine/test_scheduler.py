"""The daily run starts by itself, catches up a missed day, and tries again after a problem."""
import unittest
from datetime import datetime, time, timedelta

from engine.ledger import Ledger
from engine.service import Scheduler


class FakeEngine:
    def __init__(self):
        self.running, self.starts = False, 0

    def start(self, trigger="Run now", full=False):
        self.starts += 1
        return True


class TestScheduler(unittest.TestCase):
    def make(self, now):
        self.now = now
        self.ledger, self.engine = Ledger(":memory:"), FakeEngine()
        return Scheduler(self.engine, self.ledger, time(7, 0), lambda: self.now)

    def run_at(self, when, error=""):
        rid = self.ledger.start_run(when)
        self.ledger.finish_run(rid, when, 1, 0, error)

    def test_first_ever_tick_runs(self):
        s = self.make(datetime(2026, 12, 21, 1, 50))
        self.assertTrue(s.tick())

    def test_not_again_before_the_next_run_time(self):
        s = self.make(datetime(2026, 12, 21, 6, 55))
        self.run_at(datetime(2026, 12, 21, 1, 50))          # a Run now at night
        self.assertFalse(s.tick())
        self.now = datetime(2026, 12, 21, 7, 0)
        self.assertTrue(s.tick())                            # the daily run at 07:00

    def test_a_missed_day_is_caught_up_once(self):
        s = self.make(datetime(2026, 12, 23, 10, 0))
        self.run_at(datetime(2026, 12, 20, 7, 0))            # machine was off for two days
        self.assertTrue(s.tick())
        self.run_at(self.now)
        self.assertFalse(s.tick())

    def test_a_run_with_a_problem_is_tried_again_an_hour_later(self):
        s = self.make(datetime(2026, 12, 21, 7, 30))
        self.run_at(datetime(2026, 12, 21, 7, 0), error="Could not read the Drive folder")
        self.assertFalse(s.tick())
        self.now += timedelta(minutes=31)
        self.assertTrue(s.tick())

    def test_never_while_a_run_is_going(self):
        s = self.make(datetime(2026, 12, 21, 7, 5))
        self.engine.running = True
        self.assertFalse(s.tick())


if __name__ == "__main__":
    unittest.main()
