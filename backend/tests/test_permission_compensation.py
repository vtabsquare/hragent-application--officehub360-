"""18 plan, P1: permission compensation at checkout, status calculation, admin correction (made-up data only)."""
from datetime import date, datetime, timedelta, timezone

import pytest

import permission as perm
from conftest import token

IST = timezone(timedelta(hours=5, minutes=30))
TODAY = date(2026, 12, 17)


@pytest.fixture
def setup(db, monkeypatch):
    monkeypatch.setattr(perm, "_now_local", lambda: datetime(2026, 12, 17, 21, 0, tzinfo=IST))
    monkeypatch.setattr(perm, "_get_biz_tz", lambda: IST)
    monkeypatch.setattr(perm, "RESOLVE_SHIFT_FUNC", lambda emp: {"shift_start": "09:00", "shift_end": "18:00"})
    monkeypatch.setattr(perm, "SHIFT_DURATION_FUNC", lambda a, b: 540)
    upgraded = []
    monkeypatch.setattr(perm, "_upgrade_attendance_status_to_present", lambda emp, d: upgraded.append((emp, d)))
    worked = {}
    monkeypatch.setattr(perm, "_get_worked_seconds_for_date", lambda emp, d: worked.get((emp, d), 0))
    return {"db": db, "upgraded": upgraded, "worked": worked}


def add_permission(db, emp="EMP001", day="2026-12-17", start="11:00:00", end="13:00:00", mode="today",
                   makeup=None, status="Pending", **extra):
    hours = 2.0 if mode != "none" else 0
    return db.add("crc6f_permissions", crc6f_permission_code=f"PRM-{len(db.rows('crc6f_permissions'))}",
                  crc6f_employeeid=emp, crc6f_date=day, crc6f_starttime=start, crc6f_endtime=end,
                  crc6f_status=status, crc6f_compensationmode=mode, crc6f_compensationhours=hours,
                  crc6f_makeupdate=makeup or (day if mode == "today" else None), crc6f_compensated=False,
                  created_at=f"{day}T08:00:00+05:30", **extra)


def checkout(emp, hh, mm, checkin=(14, 0), day=TODAY):
    out = datetime(day.year, day.month, day.day, hh, mm, tzinfo=IST)
    cin = datetime(day.year, day.month, day.day, *checkin, tzinfo=IST)
    return perm.apply_checkout_compensation(emp, checkout_dt=out, session_checkin_dt=cin, makeup_day=day)


def fresh(db, row):
    return next(r for r in db.rows("crc6f_permissions") if r["crc6f_permissionid"] == row["crc6f_permissionid"])


def test_staying_two_hours_past_shift_end_completes_and_marks_present(setup):
    row = add_permission(setup["db"])
    res = checkout("EMP001", 20, 5)
    assert res[0]["status"] == "completed" and res[0]["credited_hours"] == 2.0
    saved = fresh(setup["db"], row)
    assert saved["crc6f_compensated"] is True and saved["crc6f_compensationstatus"] == "completed"
    assert setup["upgraded"] == [("EMP001", "2026-12-17")]
    assert "marked Present" in perm.compensation_message(res)


def test_one_hour_is_partial_then_overdue_after_the_deadline(setup):
    row = add_permission(setup["db"])
    res = checkout("EMP001", 19, 0)
    assert res[0]["status"] == "partial" and res[0]["remaining_hours"] == 1.0
    assert "remaining" in perm.compensation_message(res)
    later = perm.compute_compensation_status(fresh(setup["db"], row), today=TODAY + timedelta(days=1))
    assert later["status"] == "overdue" and later["remaining_hours"] == 1.0


def test_checkout_before_shift_end_credits_nothing(setup):
    row = add_permission(setup["db"])
    res = checkout("EMP001", 17, 30)
    assert res[0]["credited_hours"] == 0
    assert perm.compute_compensation_status(fresh(setup["db"], row), today=TODAY)["status"] == "pending"
    assert setup["upgraded"] == []


def test_overdue_only_after_the_deadline_day(setup):
    row = add_permission(setup["db"], day="2026-12-15", mode="week", makeup="2026-12-16")
    assert perm.compute_compensation_status(row, today=TODAY)["status"] == "overdue"
    row2 = add_permission(setup["db"], day="2026-12-16", mode="week", makeup="2026-12-17")
    assert perm.compute_compensation_status(row2, today=TODAY)["status"] == "pending"


def test_cancelled_or_rejected_is_never_overdue(setup):
    row = add_permission(setup["db"], day="2026-12-10", mode="week", makeup="2026-12-11", status="Rejected")
    assert perm.compute_compensation_status(row, today=TODAY)["status"] == "cancelled"
    assert checkout("EMP001", 21, 0, day=date(2026, 12, 11)) == []


def test_two_permissions_same_day_are_paid_oldest_first(setup):
    first = add_permission(setup["db"], day="2026-12-15", mode="week", makeup="2026-12-17")
    second = add_permission(setup["db"], day="2026-12-16", mode="week", makeup="2026-12-17")
    res = checkout("EMP001", 21, 0)
    by_id = {r["id"]: r for r in res}
    assert by_id[first["crc6f_permissionid"]]["status"] == "completed"
    assert by_id[second["crc6f_permissionid"]]["compensated_hours"] == 1.0


def test_the_same_session_is_never_credited_twice(setup):
    row = add_permission(setup["db"])
    checkout("EMP001", 19, 0)
    checkout("EMP001", 19, 0)
    assert fresh(setup["db"], row)["crc6f_compensatedhours"] == 1.0


def test_scheduler_and_checkout_never_double_count(setup):
    row = add_permission(setup["db"], day="2026-12-15", mode="week", makeup="2026-12-16")
    checkout("EMP001", 19, 0, day=date(2026, 12, 16))  # 1h credited at checkout
    setup["worked"][("EMP001", "2026-12-16")] = 10 * 3600  # 9h shift + the same 1h
    perm._process_compensation_fulfillment()
    saved = fresh(setup["db"], row)
    assert saved["crc6f_compensatedhours"] == 1.0 and saved["crc6f_compensationstatus"] == "overdue"
    setup["worked"][("EMP001", "2026-12-16")] = 11 * 3600  # a regularised checkout shows 2h extra
    perm._process_compensation_fulfillment()
    saved = fresh(setup["db"], row)
    assert saved["crc6f_compensationstatus"] == "completed" and setup["upgraded"] == [("EMP001", "2026-12-15")]


def test_compensation_due_lists_statuses_and_hides_inactive(setup, client):
    add_permission(setup["db"], day="2026-12-15", mode="week", makeup="2026-12-16")
    add_permission(setup["db"], emp="EMP004")
    add_permission(setup["db"], emp="EMP006")
    next(r for r in setup["db"].rows("crc6f_table12s") if r["crc6f_employeeid"] == "EMP006")["crc6f_activeflag"] = False
    import employee_scope
    employee_scope.clear_cache()
    body = client.get("/api/permissions/compensation-due", headers=token("EMP003")).get_json()
    statuses = {(d["employee_id"], d["status"]) for d in body["due"]}
    assert statuses == {("EMP001", "overdue"), ("EMP004", "pending")}
    employee_scope.clear_cache()


def test_admin_correction_is_logged_and_overdue_cannot_be_set(setup, client):
    row = add_permission(setup["db"], day="2026-12-15", mode="week", makeup="2026-12-16")
    pid = row["crc6f_permissionid"]
    admin = token("EMP005")
    assert client.patch(f"/api/permissions/{pid}/compensation", json={"status": "overdue", "reason": "x"},
                        headers=admin).status_code == 400
    assert client.patch(f"/api/permissions/{pid}/compensation", json={"compensated_hours": 1},
                        headers=admin).status_code == 400  # reason required
    assert client.patch(f"/api/permissions/{pid}/compensation", json={"compensated_hours": 5, "reason": "x"},
                        headers=admin).status_code == 400  # more than owed
    res = client.patch(f"/api/permissions/{pid}/compensation",
                       json={"status": "completed", "reason": "Worked Saturday, confirmed by lead"}, headers=admin)
    assert res.status_code == 200 and res.get_json()["compensation"]["status"] == "completed"
    log = setup["db"].rows("crc6f_permission_compensation_log")
    assert log[-1]["event_type"] == "admin_correction" and log[-1]["performed_by"] == "EMP005"
    assert log[-1]["before_json"]["status"] == "overdue" and log[-1]["after_json"]["status"] == "completed"
    assert setup["upgraded"] == [("EMP001", "2026-12-15")]
    detail = client.get(f"/api/permissions/{pid}/compensation", headers=admin).get_json()
    assert detail["log"] and detail["compensation"]["remaining_hours"] == 0


def test_only_monitor_users_can_correct(setup, client):
    row = add_permission(setup["db"])
    res = client.patch(f"/api/permissions/{row['crc6f_permissionid']}/compensation",
                       json={"status": "completed", "reason": "x"}, headers=token("EMP006"))
    assert res.status_code == 403


def test_recalculate_uses_real_attendance(setup, client):
    row = add_permission(setup["db"], day="2026-12-15", mode="week", makeup="2026-12-16")
    setup["worked"][("EMP001", "2026-12-16")] = int(10.5 * 3600)
    res = client.post(f"/api/permissions/{row['crc6f_permissionid']}/compensation/recalculate", headers=token("EMP005"))
    body = res.get_json()
    assert res.status_code == 200 and body["result"]["compensated_hours"] == 1.5
    assert body["compensation"]["status"] == "overdue"  # deadline passed, 30 min still owed


def test_mode_today_counts_the_lost_permission_time(setup):
    row = add_permission(setup["db"])  # 2h permission today, shift 9h
    setup["worked"][("EMP001", "2026-12-17")] = 9 * 3600  # 7h normal work + 2h after shift end
    hours, detail = perm.recompute_compensation_from_attendance(row)
    assert hours == 2.0 and detail["permission_hours_that_day"] == 2.0


def test_a_failure_inside_compensation_never_breaks_checkout(setup, monkeypatch):
    add_permission(setup["db"])
    monkeypatch.setattr(perm, "_open_permissions_for_makeup_day", lambda *a: 1 / 0)
    assert checkout("EMP001", 20, 0) == []


def test_missing_018_columns_fall_back_to_old_columns(setup, monkeypatch):
    row = add_permission(setup["db"])
    calls = []
    real = perm.update_record

    def picky(entity, rid, payload):
        calls.append(dict(payload))
        if "crc6f_compensatedhours" in payload:
            raise RuntimeError("column crc6f_compensatedhours does not exist")
        return real(entity, rid, payload)

    monkeypatch.setattr(perm, "update_record", picky)
    monkeypatch.setitem(perm._COMP_SCHEMA, "missing", False)
    checkout("EMP001", 20, 30)
    assert fresh(setup["db"], row)["crc6f_compensated"] is True
    monkeypatch.setitem(perm._COMP_SCHEMA, "missing", False)
