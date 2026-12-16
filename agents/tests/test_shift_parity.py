"""The agents' shift logic must match the app's exactly.

The app's functions live inside backend/unified_server.py, which cannot be
imported safely (it starts every scheduler). So this test lifts just the pure
helper functions out of the source with `ast` and runs both implementations
on the same fixtures.
"""
import ast
import os
import sys
import unittest
from datetime import date, datetime, timedelta, timezone

from agents.domain import shift as agent_shift

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
BACKEND = os.path.join(ROOT, "backend")
FUNCS = ["_normalize_shift_time", "_time_to_minutes", "_normalize_work_week", "_normalize_tolerance_minutes",
         "_shift_duration_minutes_from_times", "_effective_shift_from_employee_row", "_is_late_login_for_shift"]
IST = timezone(timedelta(hours=5, minutes=30))


def load_app_functions():
    src_path = os.path.join(BACKEND, "unified_server.py")
    with open(src_path, encoding="utf-8") as fh:
        tree = ast.parse(fh.read())
    nodes = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name in FUNCS]
    module = ast.Module(body=nodes, type_ignores=[])
    ns = {"DEFAULT_TOLERANCE_MINUTES": 15, "datetime": datetime, "_attendance_business_tz": lambda: IST}
    sys.path.insert(0, BACKEND)  # for `from attendance_shift_status import normalize_tolerance_minutes`
    try:
        exec(compile(module, src_path, "exec"), ns)
    finally:
        sys.path.remove(BACKEND)
    missing = set(FUNCS) - set(ns)
    if missing:
        raise AssertionError(f"app functions not found (renamed?): {missing}")
    return ns


ROWS = [
    {"shift_start": "10:00", "shift_end": "19:00", "grace_minutes": 15, "work_week": "mon-fri", "tolerance_minutes": 20},
    {"shift_start": "9:5", "shift_end": "18:00:00", "grace_minutes": None, "work_week": "MON-SAT"},
    {"shift_start": "bad", "shift_end": "", "tolerance_minutes": 500},
    {"shift_start": "11:00", "shift_end": "13:00", "tolerance_minutes": 400, "work_week": None},
    {"preset_id": "p1"},
    {"preset_id": "missing", "shift_start": "08:30", "shift_end": "17:30"},
]
PRESETS = {"p1": {"id": "p1", "name": "Shift 2", "shift_start": "11:00", "shift_end": "21:00", "work_week": "mon-fri",
                  "grace_minutes": 15, "tolerance_minutes": 15}}
DEFAULTS = {"shift_start": "09:00", "shift_end": "18:00", "grace_minutes": 15, "tolerance_minutes": 15, "work_week": "mon-sat"}


class ShiftParityTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = load_app_functions()

    def test_effective_shift_matches(self):
        for row in ROWS:
            ours = agent_shift.effective_shift(row, PRESETS, DEFAULTS)
            theirs = self.app["_effective_shift_from_employee_row"](row, PRESETS, DEFAULTS)
            for k in ("shift_start", "shift_end", "grace_minutes", "tolerance_minutes", "work_week"):
                self.assertEqual(getattr(ours, k), theirs[k], f"{k} differs for {row}")

    def test_normalizers_match(self):
        for v in ["9:00", "23:59", "24:00", "07:5", "", None, "x:y", "12"]:
            self.assertEqual(agent_shift.normalize_shift_time(v, "09:00"), self.app["_normalize_shift_time"](v, "09:00"))
        for v, d in [(15, 540), (500, 120), ("x", None), (-4, 60), (30, 10)]:
            self.assertEqual(agent_shift.normalize_tolerance_minutes(v, d), self.app["_normalize_tolerance_minutes"](v, d))

    def test_late_rule_matches(self):
        shift = agent_shift.effective_shift(ROWS[0], PRESETS, DEFAULTS)
        for hh, mm in [(10, 0), (10, 15), (10, 16), (9, 59), (12, 0)]:
            local = datetime(2026, 12, 2, hh, mm, tzinfo=IST)
            ours = agent_shift.is_late(local, shift)
            theirs = self.app["_is_late_login_for_shift"](local.isoformat(), shift.shift_start, shift.grace_minutes)
            self.assertEqual(ours, theirs, f"late flag differs at {hh}:{mm}")

    def test_work_week(self):
        fri, sat, sun = date(2026, 12, 4), date(2026, 12, 5), date(2026, 12, 6)
        mf = agent_shift.effective_shift({"work_week": "mon-fri"}, {}, DEFAULTS)
        ms = agent_shift.effective_shift({"work_week": "mon-sat"}, {}, DEFAULTS)
        self.assertTrue(mf.is_working_day(fri)) ; self.assertFalse(mf.is_working_day(sat))
        self.assertTrue(ms.is_working_day(sat)) ; self.assertFalse(ms.is_working_day(sun))


if __name__ == "__main__":
    unittest.main()
