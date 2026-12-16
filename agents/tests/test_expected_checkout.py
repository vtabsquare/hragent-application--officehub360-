"""ATT-02 uses the Attendance Monitor's expected checkout, not the plain shift end."""
import unittest
from datetime import date, datetime, timedelta, timezone

from agents.domain.shift import Shift
from agents.specialists.attendance import expected_checkout_at

TZ = timezone(timedelta(hours=5, minutes=30))
DAY = date(2026, 12, 15)
SHIFT = Shift("09:00", "18:00", 15, 0, "mon-fri")


def at(h, m=0):
    return datetime(2026, 12, 15, h, m, tzinfo=TZ)


class ExpectedCheckoutTest(unittest.TestCase):
    def test_late_check_in_moves_the_expected_checkout(self):
        self.assertEqual(expected_checkout_at(SHIFT, {"last_session_start": at(10, 30)}, DAY, TZ), at(19, 30))

    def test_owed_permission_hours_are_added(self):
        snap = {"last_session_start": at(9), "owed_comp_hours": 1.5}
        self.assertEqual(expected_checkout_at(SHIFT, snap, DAY, TZ), at(19, 30))

    def test_time_worked_in_earlier_sessions_is_subtracted(self):
        snap = {"last_session_start": at(14), "base_seconds": 5 * 3600}
        self.assertEqual(expected_checkout_at(SHIFT, snap, DAY, TZ), at(18))

    def test_without_a_session_start_it_falls_back_to_shift_end(self):
        self.assertEqual(expected_checkout_at(SHIFT, {}, DAY, TZ), at(18))

    def test_overnight_shift_length(self):
        night = Shift("22:00", "06:00", 15, 0, "mon-fri")
        start = datetime(2026, 12, 15, 22, 0, tzinfo=TZ)
        self.assertEqual(expected_checkout_at(night, {"last_session_start": start}, DAY, TZ), start + timedelta(hours=8))


if __name__ == "__main__":
    unittest.main()
