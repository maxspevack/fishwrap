"""
Tests for scripts/cron_fit.py: a start delay is measured from the slot that
fired it, and a slot is scored by where slot + delay lands in local time.

Run: python3 scripts/test_cron_fit.py
Or:  make test
"""
import os
import sys
import unittest
from datetime import date, datetime, time, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import cron_fit as cf  # noqa: E402

TZ = "America/Los_Angeles"


def utc(iso: str) -> datetime:
    return datetime.fromisoformat(iso).replace(tzinfo=timezone.utc)


class DelayTests(unittest.TestCase):
    def test_same_day(self):
        self.assertAlmostEqual(cf.delay_hours(utc("2026-11-27T20:30:00"), time(12, 0)), 8.5)

    def test_start_after_utc_midnight_belongs_to_yesterdays_slot(self):
        # The 12:00 slot of 11-30 started at 00:48 on 12-01: 12.8 hours late.
        self.assertAlmostEqual(cf.delay_hours(utc("2026-12-01T00:48:00"), time(12, 0)), 12.8)

    def test_a_start_just_before_the_slot_is_yesterdays(self):
        self.assertAlmostEqual(cf.delay_hours(utc("2026-12-01T01:17:00"), time(1, 47)), 23.5)


class SharesTests(unittest.TestCase):
    WINTER = date(2026, 12, 1)   # PST, UTC-8
    SUMMER = date(2026, 7, 1)    # PDT, UTC-7

    def test_inside_early_late_in_winter(self):
        # Slot 02:00 UTC is 18:00 PST; the window is the next 00:00-06:00 PST, 08:00-14:00 UTC.
        slot = time(2, 0)
        self.assertEqual(cf.shares([8], slot, tz=TZ, on=self.WINTER), (1.0, 0.0, 0.0))    # 02:00 PST
        self.assertEqual(cf.shares([5], slot, tz=TZ, on=self.WINTER), (0.0, 1.0, 0.0))    # 23:00 PST, the evening before
        self.assertEqual(cf.shares([12], slot, tz=TZ, on=self.WINTER), (0.0, 0.0, 1.0))   # 06:00 PST: the window is closed
        self.assertEqual(cf.shares([5, 8, 12, 9], slot, tz=TZ, on=self.WINTER), (0.5, 0.25, 0.25))

    def test_the_window_edges(self):
        slot = time(2, 0)
        self.assertEqual(cf.shares([6], slot, tz=TZ, on=self.WINTER)[0], 1.0)      # exactly midnight is inside
        self.assertEqual(cf.shares([5.99], slot, tz=TZ, on=self.WINTER)[1], 1.0)   # a moment before is early

    def test_drift_moves_every_start(self):
        slot = time(2, 0)
        self.assertEqual(cf.shares([5], slot, tz=TZ, drift=1, on=self.WINTER), (1.0, 0.0, 0.0))
        self.assertEqual(cf.shares([11], slot, tz=TZ, drift=2, on=self.WINTER), (0.0, 0.0, 1.0))

    def test_summer_time_moves_the_window_an_hour_earlier_in_utc(self):
        # In PDT the window is 07:00-13:00 UTC, so an 11-hour delay from 02:00 UTC is late.
        slot = time(2, 0)
        self.assertEqual(cf.shares([11], slot, tz=TZ, on=self.WINTER), (1.0, 0.0, 0.0))
        self.assertEqual(cf.shares([11], slot, tz=TZ, on=self.SUMMER), (0.0, 0.0, 1.0))

    def test_a_slot_inside_the_window_aims_at_the_next_one(self):
        # 10:00 UTC is 02:00 PST: that morning's window opened two hours ago, so the target is tomorrow's.
        self.assertEqual(cf.shares([1], time(10, 0), tz=TZ, on=self.WINTER), (0.0, 1.0, 0.0))
        self.assertEqual(cf.shares([23], time(10, 0), tz=TZ, on=self.WINTER), (1.0, 0.0, 0.0))


if __name__ == "__main__":
    unittest.main()
