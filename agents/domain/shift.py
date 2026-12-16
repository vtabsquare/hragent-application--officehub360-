"""Read-only port of the app's shift rules.

Mirrors these functions in backend/unified_server.py so the agents compute the
exact same shift / grace / work-week the app uses, without importing the Flask
app (importing it would start every in-process scheduler):

    _normalize_shift_time, _time_to_minutes, _normalize_work_week,
    _normalize_tolerance_minutes, _shift_duration_minutes_from_times,
    _effective_shift_from_employee_row, _resolve_employee_shift,
    _is_late_login_for_shift

agents/tests/test_shift_parity.py checks the two implementations agree.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, time, timedelta, tzinfo
from typing import Any, Dict, Iterable, Optional

DEFAULT_TOLERANCE_MINUTES = 15
DEFAULTS = {
    "shift_start": "09:00",
    "shift_end": "18:00",
    "grace_minutes": 15,
    "tolerance_minutes": DEFAULT_TOLERANCE_MINUTES,
    "work_week": "mon-sat",
}


def normalize_shift_time(value: Any, fallback: str) -> str:
    try:
        raw = str(value or "").strip()
        parts = raw.split(":")
        if len(parts) < 2:
            return fallback
        hh = int(parts[0])
        mm = int(parts[1])
        if hh < 0 or hh > 23 or mm < 0 or mm > 59:
            return fallback
        return f"{hh:02d}:{mm:02d}"
    except Exception:
        return fallback


def time_to_minutes(time_str: Any) -> int:
    hh, mm = normalize_shift_time(time_str, "00:00").split(":")
    return int(hh) * 60 + int(mm)


def normalize_work_week(value: Any, default: str = "mon-sat") -> str:
    return "mon-fri" if str(value or "").strip().lower() == "mon-fri" else "mon-sat"


def shift_duration_minutes(shift_start: Any, shift_end: Any) -> Optional[int]:
    try:
        return time_to_minutes(shift_end) - time_to_minutes(shift_start)
    except Exception:
        return None


def normalize_tolerance_minutes(value: Any, duration_minutes: Optional[int] = None) -> int:
    try:
        minutes = int(value)
    except (TypeError, ValueError):
        minutes = DEFAULT_TOLERANCE_MINUTES
    minutes = max(0, min(120, minutes))
    if duration_minutes is not None:
        minutes = min(minutes, max(0, int(duration_minutes) - 1))
    return minutes


@dataclass(frozen=True)
class Shift:
    shift_start: str
    shift_end: str
    grace_minutes: int
    tolerance_minutes: int
    work_week: str
    preset_name: Optional[str] = None

    def start_at(self, day: date, tz: tzinfo) -> datetime:
        hh, mm = self.shift_start.split(":")
        return datetime.combine(day, time(int(hh), int(mm)), tz)

    def end_at(self, day: date, tz: tzinfo) -> datetime:
        hh, mm = self.shift_end.split(":")
        return datetime.combine(day, time(int(hh), int(mm)), tz)

    def grace_deadline(self, day: date, tz: tzinfo) -> datetime:
        return self.start_at(day, tz) + timedelta(minutes=self.grace_minutes)

    def midpoint(self, day: date, tz: tzinfo) -> datetime:
        start, end = self.start_at(day, tz), self.end_at(day, tz)
        return start + (end - start) / 2

    def is_working_day(self, day: date) -> bool:
        if self.work_week == "all":  # demo data only; the app never produces this value
            return True
        wd = day.weekday()  # Mon=0 .. Sun=6
        if wd == 6:
            return False
        if self.work_week == "mon-fri" and wd == 5:
            return False
        return True

    def as_dict(self) -> Dict[str, Any]:
        return {
            "shift_start": self.shift_start,
            "shift_end": self.shift_end,
            "grace_minutes": self.grace_minutes,
            "tolerance_minutes": self.tolerance_minutes,
            "work_week": self.work_week,
            "preset_name": self.preset_name,
        }


def normalize_preset(row: Dict[str, Any]) -> Dict[str, Any]:
    start = normalize_shift_time(row.get("shift_start"), "09:00")
    end = normalize_shift_time(row.get("shift_end"), "18:00")
    return {
        "id": str(row.get("id")),
        "name": str(row.get("name") or "").strip(),
        "shift_start": start,
        "shift_end": end,
        "work_week": normalize_work_week(row.get("work_week")),
        "grace_minutes": int(row.get("grace_minutes") or 15),
        "tolerance_minutes": normalize_tolerance_minutes(
            row.get("tolerance_minutes", DEFAULT_TOLERANCE_MINUTES), shift_duration_minutes(start, end)
        ),
    }


def effective_shift(row: Optional[Dict[str, Any]], presets: Dict[str, Dict[str, Any]],
                    defaults: Dict[str, Any] = DEFAULTS) -> Shift:
    """Same precedence as the app: employee preset > employee row > defaults."""
    if not row:
        start = normalize_shift_time(defaults.get("shift_start"), "09:00")
        end = normalize_shift_time(defaults.get("shift_end"), "18:00")
        return Shift(
            shift_start=start,
            shift_end=end,
            grace_minutes=int(defaults.get("grace_minutes") or 15),
            tolerance_minutes=normalize_tolerance_minutes(
                defaults.get("tolerance_minutes", DEFAULT_TOLERANCE_MINUTES), shift_duration_minutes(start, end)),
            work_week=normalize_work_week(defaults.get("work_week"), "mon-sat"),
        )
    preset_id = row.get("preset_id")
    if preset_id is not None:
        preset = presets.get(str(preset_id))
        if preset:
            return Shift(
                shift_start=preset["shift_start"],
                shift_end=preset["shift_end"],
                grace_minutes=int(preset.get("grace_minutes") or 15),
                tolerance_minutes=int(preset.get("tolerance_minutes", DEFAULT_TOLERANCE_MINUTES)),
                work_week=preset["work_week"],
                preset_name=preset.get("name"),
            )
    start = normalize_shift_time(row.get("shift_start"), defaults.get("shift_start", "09:00"))
    end = normalize_shift_time(row.get("shift_end"), defaults.get("shift_end", "18:00"))
    tol = row.get("tolerance_minutes")
    if tol is None:
        tol = defaults.get("tolerance_minutes", DEFAULT_TOLERANCE_MINUTES)
    return Shift(
        shift_start=start,
        shift_end=end,
        grace_minutes=int(row.get("grace_minutes") or defaults.get("grace_minutes") or 15),
        tolerance_minutes=normalize_tolerance_minutes(tol, shift_duration_minutes(start, end)),
        work_week=normalize_work_week(row.get("work_week"), defaults.get("work_week", "mon-sat")),
    )


class ShiftBook:
    """All shifts for one tick, resolved once from a single DB read."""

    def __init__(self, employee_rows: Iterable[Dict[str, Any]], preset_rows: Iterable[Dict[str, Any]]):
        self.presets = {}
        for p in preset_rows or []:
            if p.get("id"):
                np = normalize_preset(p)
                self.presets[np["id"]] = np
        self.rows = {}
        for r in employee_rows or []:
            key = str(r.get("employee_id") or "").strip().upper()
            if key:
                self.rows[key] = r

    def for_employee(self, employee_id: str) -> Shift:
        return effective_shift(self.rows.get(str(employee_id or "").strip().upper()), self.presets)


def is_late(checkin_local: datetime, shift: Shift) -> bool:
    minutes = checkin_local.hour * 60 + checkin_local.minute
    return minutes > time_to_minutes(shift.shift_start) + int(shift.grace_minutes or 15)
