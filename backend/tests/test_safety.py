"""Phases A and B on the real server: who may do what, and what can no longer be done without signing in."""
import jwt
import pytest

import callers
import roles
import unified_server as server
from conftest import PASSWORD, token

ANYONE = {}


def login(client, who="asha", password=PASSWORD):
    return client.post("/api/login", json={"username": f"{who}@test.local", "password": password})


def row(db, table, **match):
    return next(r for r in db.rows(table) if all(r.get(k) == v for k, v in match.items()))


def account(db, who):
    return row(db, "crc6f_hr_login_detailses", crc6f_hr_login_detailsid=f"login-{who}")


# ------------------------------------------------------------------ passwords
def test_a_username_alone_cannot_set_a_password(client, db):
    before = account(db, "EMP003")["crc6f_password"]
    res = client.post("/api/reset-password", json={"username": "meena@test.local", "new_password": "Taken@1"})
    assert res.status_code == 401 and account(db, "EMP003")["crc6f_password"] == before


def test_first_login_pass_works_once_and_only_with_the_temporary_password(client, db):
    account(db, "EMP001")["crc6f_password"] = server._hash_password("Temp@123")
    assert "reset_token" not in login(client, password="wrong").get_json()
    given = login(client, password="Temp@123").get_json()
    assert given["status"] == "first_login" and given["reset_token"]
    body = {"token": given["reset_token"], "new_password": "Mine@456"}
    assert client.post("/api/reset-password", json=body).status_code == 200
    assert client.post("/api/reset-password", json={**body, "new_password": "Again@1"}).status_code == 401
    assert login(client, password="Mine@456").get_json()["status"] == "success"


def test_emailed_link_works_once(client, db, mail):
    assert client.post("/api/forgot-password", json={"email": "asha@test.local"}).status_code == 200
    link = mail[-1]["body"].split("token=")[1].split()[0]
    assert client.post("/api/reset-password", json={"token": link, "new_password": "New@789"}).status_code == 200
    assert client.post("/api/reset-password", json={"token": link, "new_password": "New@790"}).status_code == 401


def test_a_sign_in_is_not_a_password_link_and_a_link_is_not_a_sign_in(client, db):
    signed_in = token("EMP003")["Authorization"][7:]
    assert client.post("/api/reset-password", json={"token": signed_in, "new_password": "X@12345"}).status_code == 401
    link = server.generate_reset_token("meena@test.local", "h")
    res = client.post("/api/shift-settings", headers={"Authorization": f"Bearer {link}"}, json={})
    assert res.status_code in (401, 405)
    assert client.put("/api/shift-settings", headers={"Authorization": f"Bearer {link}"}, json={}).status_code == 401


def test_the_temporary_password_cannot_be_chosen_again(client, db):
    link = server.generate_reset_token("asha@test.local", account(db, "EMP001")["crc6f_password"])
    assert client.post("/api/reset-password", json={"token": link, "new_password": "Temp@123"}).status_code == 400


# ------------------------------------------------------------------ face check
def test_an_employee_id_alone_gives_no_sign_in(client, db):
    assert client.post("/api/auth/face-verified", json={"employee_id": "EMP003"}).status_code == 401
    assert client.post("/api/auth/face-verified", json={"employee_id": "EMP003"}, headers=token("EMP001")).status_code == 403
    ok = client.post("/api/auth/face-verified", json={"employee_id": "EMP001"}, headers=token("EMP001"))
    assert ok.status_code == 200 and ok.get_json()["token"]
    body = {"token": token("EMP001")["Authorization"][7:]}
    assert client.post("/api/auth/face-verified", json=body).status_code == 200


# ------------------------------------------------------------------ locking
def test_three_wrong_passwords_lock_then_an_admin_unlocks(client, db):
    assert "message" not in login(client, password="no1").get_json()
    second = login(client, password="no2").get_json()
    assert second["attempts_left"] == 1 and "1 attempt left" in second["message"]
    third = login(client, password="no3")
    assert third.status_code == 403
    assert third.get_json()["message"] == "Your account is locked. Contact HR or your admin to get your account back."
    assert login(client).status_code == 403  # the right password doesn't help while locked
    before = account(db, "EMP001")["crc6f_password"]
    url = "/api/login-accounts/login-EMP001/unlock"
    assert client.post(url).status_code == 401
    for who in ("EMP001", "EMP004", "EMP002"):
        assert client.post(url, headers=token(who)).status_code == 403
    db.writes.clear()
    assert client.post(url, headers=token("EMP003")).get_json()["success"]
    assert client.post(url, headers=token("EMP007")).get_json()["already"]
    assert len(db.writes) == 1 and set(db.writes[0][2]) == {"crc6f_loginattempts", "crc6f_user_status"}
    assert account(db, "EMP001")["crc6f_password"] == before
    assert login(client).get_json()["status"] == "success"


def test_unlocking_the_old_way_also_needs_an_admin(client, db):
    assert client.post("/api/reset-attempts", json={"username": "asha@test.local"}).status_code == 401
    assert client.post("/api/reset-attempts", json={"username": "asha@test.local"}, headers=token("EMP002")).status_code == 403
    assert client.post("/api/reset-attempts", json={"username": "asha@test.local"}, headers=token("EMP003")).status_code == 200


def test_a_switched_off_account_cannot_sign_in(client, db):
    account(db, "EMP001")["crc6f_user_status"] = "Inactive"
    assert login(client).status_code == 403


# ------------------------------------------------------------------ rule groups
CASES = [  # method, address, who may
    ("put", "/api/login-accounts/login-EMP001", {"EMP003", "EMP005"}),
    ("put", "/api/role-permissions", {"EMP003", "EMP005"}),
    ("post", "/api/team-management/hierarchy", {"EMP003", "EMP005"}),
    ("post", "/api/auth/force-logout", {"EMP003", "EMP005"}),
    ("post", "/api/leaves/approve/X", {"EMP002", "EMP003", "EMP005"}),
    ("put", "/api/shift-settings", {"EMP002", "EMP003", "EMP005"}),
    ("post", "/api/holidays", {"EMP002", "EMP003", "EMP005"}),
    ("put", "/api/employees/EMP001", {"EMP002", "EMP003", "EMP005"}),
    ("post", "/api/projects", {"EMP002", "EMP003", "EMP005"}),
]


@pytest.mark.parametrize("method, url, allowed", CASES)
def test_each_rule_group(client, db, method, url, allowed):
    send = getattr(client, method)
    body = {"employee_id": "EMP999"} if "force-logout" in url else {}
    assert send(url, json=body).status_code == 401
    assert send(url, json=body, headers={"Authorization": "Bearer junk"}).status_code == 401
    assert send(url, json=body, headers=token("EMP003", exp=1)).status_code == 401
    for who in ("EMP001", "EMP002", "EMP003", "EMP004", "EMP005"):
        res = send(url, json=body, headers=token(who))
        code = (res.get_json(silent=True) or {}).get("code")
        assert (code != "NOT_ALLOWED") == (who in allowed), (who, res.status_code, res.get_json(silent=True))


def test_own_records_only(client, db):
    ask = lambda who, about: client.post("/api/checkin", json={"employee_id": about}, headers=token(who)).get_json().get("code")  # noqa: E731
    assert ask("EMP001", "EMP001") is None
    assert ask("EMP001", "EMP006") == ask("EMP001", "6") == "NOT_ALLOWED"
    assert ask("EMP002", "EMP001") is None
    assert ask("EMP002", "EMP006") == "NOT_ALLOWED"


def test_corrections_are_for_the_own_team_and_never_for_yourself(client, db):
    fix = lambda who, about: client.post("/api/attendance/manual-edit", headers=token(who), json={  # noqa: E731
        "employee_id": about, "year": 2026, "month": 12, "day": 1, "code": "P"}).status_code
    assert (fix("EMP002", "EMP001"), fix("EMP002", "EMP006"), fix("EMP002", "EMP002"), fix("EMP001", "EMP001")) == (200, 403, 403, 403)


def test_login_accounts_are_only_listed_for_admins(client, db):
    assert client.get("/api/login-accounts").status_code == 401
    assert client.get("/api/login-accounts", headers=token("EMP001")).status_code == 403
    assert client.get("/api/login-accounts", headers=token("EMP003")).status_code == 200


def test_chat_still_works_for_the_socket_server(client, db):
    assert client.post("/chat/typing", json={}).status_code == 401
    inside = client.post("/chat/typing", json={}, headers={"X-Portal-Service": callers.service_key()})
    assert inside.status_code not in (401, 403)
    assert client.post("/api/checkin", json={"employee_id": "EMP001"}, headers={"X-Portal-Service": callers.service_key()}).status_code == 401


# ------------------------------------------------------------------ approvals
@pytest.fixture(params=["leave", "permission", "comp-off", "attendance", "timesheet"])
def waiting(request, db):
    """One waiting request of each kind: (approve address, reject address, who decided it)."""
    import time_tracking

    def make(who):
        kind = request.param
        if kind == "leave":
            r = db.add("crc6f_table14s", crc6f_leaveid=f"L-{who}", crc6f_employeeid=who, crc6f_status="Pending",
                       crc6f_leavetype="Casual Leave", crc6f_totaldays=1, crc6f_paidunpaid="Unpaid")
            return f"/api/leaves/approve/L-{who}", f"/api/leaves/reject/L-{who}", lambda: (r["crc6f_status"], r.get("crc6f_approvedby"))
        if kind == "permission":
            r = db.add("crc6f_permissions", crc6f_permissionid=f"P-{who}", crc6f_employeeid=who, crc6f_status="Pending")
            return f"/api/permissions/P-{who}/approve", f"/api/permissions/P-{who}/reject", lambda: (r["crc6f_status"], r.get("crc6f_approvedby"))
        if kind == "comp-off":
            r = db.add("crc6f_compensatoryrequests", crc6f_compensatoryrequestid=f"C-{who}", crc6f_employeeid=who, crc6f_status="Pending", crc6f_totaldays=1)
            return f"/api/comp-off/requests/C-{who}/approve", f"/api/comp-off/requests/C-{who}/reject", lambda: (r["crc6f_status"], r.get("crc6f_approvedby"))
        if kind == "attendance":
            mark = f"SUBMIT-{who}-2026-11"
            r = db.add("crc6f_table13s", **{server.FIELD_ATTENDANCE_ID_CUSTOM: mark, server.FIELD_EMPLOYEE_ID: who, server.FIELD_DURATION_INTEXT: "pending"})
            return (f"/api/attendance/submissions/{mark}/approve", f"/api/attendance/submissions/{mark}/reject",
                    lambda: (r[server.FIELD_DURATION_INTEXT], None))
        entries = time_tracking._read_ts_entries()
        entries.append({"id": f"T-{who}", "employee_id": who, "date": "2026-12-07", "status": "Pending"})
        time_tracking._write_ts_entries(entries)

        def now():
            e = next(x for x in time_tracking._read_ts_entries() if x["id"] == f"T-{who}")
            return e["status"], e.get("decided_by")
        return f"/api/time-tracker/timesheet/T-{who}/approve", f"/api/time-tracker/timesheet/T-{who}/reject", now
    return make


LIE = {"approved_by": "EMP003", "rejected_by": "EMP003", "decided_by": "EMP003", "reason": "x"}


def test_who_may_decide(client, waiting):
    yes, no, now = waiting("EMP001")
    start = now()
    for url in (yes, no):
        assert client.post(url, json=LIE).status_code == 401
        for who in ("EMP001", "EMP004", "EMP006"):
            assert client.post(url, json=LIE, headers=token(who)).status_code == 403
    assert now() == start
    assert client.post(yes, json=LIE, headers=token("EMP002")).status_code in (200, 500)
    assert now()[0] != start[0] and now()[1] in (None, "EMP002")  # the real approver, not the name that was sent


def test_not_your_own_and_not_another_team(client, waiting, mail):
    for who, decider in (("EMP002", "EMP002"), ("EMP003", "EMP003"), ("EMP006", "EMP002")):
        yes, no, now = waiting(who)
        start = now()
        mail.clear()
        for url in (yes, no):
            assert client.post(url, json=LIE, headers=token(decider)).status_code == 403
        assert now() == start and not mail  # nothing saved and nobody told it was decided


def test_a_super_admin_decides_one_of_each(client, waiting):
    yes, _, now = waiting("EMP003")
    start = now()
    client.post(yes, json={}, headers=token("EMP005"))
    assert now()[0] != start[0] and now()[1] in (None, "EMP005")
    _, no, now = waiting("EMP006")
    start = now()
    assert client.post(no, json={"reason": "no"}, headers=token("EMP005")).status_code == 200
    assert now()[0] != start[0]


def test_another_persons_leave_cannot_be_changed(client, db):
    db.add("crc6f_table14s", crc6f_leaveid="L1", crc6f_employeeid="EMP006", crc6f_status="Pending", crc6f_totaldays=1)
    for who, code in (("EMP001", 403), ("EMP002", 403), ("EMP006", 200)):
        assert client.patch("/api/leaves/update/L1", json={"total_days": 2}, headers=token(who)).status_code == code
        assert client.patch("/api/leaves/cancel/L1", headers=token(who)).status_code == code


# ------------------------------------------------------------------ roles
def set_role(client, actor, target, level):
    return client.put(f"/api/login-accounts/login-{target}", json={"access_level": level}, headers=token(actor)).status_code


def test_giving_the_super_admin_role(client, db):
    account(db, "EMP005")["crc6f_accesslevel"] = "L1"
    assert set_role(client, "EMP002", "EMP001", "L5") == 403
    assert set_role(client, "EMP003", "EMP003", "L5") == 403  # nobody raises themselves
    assert set_role(client, "EMP003", "EMP005", "L5") == 200  # an admin makes the first one
    assert set_role(client, "EMP007", "EMP001", "L5") == 403  # after that, only a super admin
    assert set_role(client, "EMP007", "EMP005", "L3") == 403  # and an admin can't take it away
    assert set_role(client, "EMP005", "EMP005", "L3") == 403  # the last one can't step down
    assert set_role(client, "EMP005", "EMP001", "L5") == 200
    assert set_role(client, "EMP005", "EMP005", "L3") == 200


def test_the_last_super_admin_cannot_be_switched_off_or_deleted(client, db):
    url = "/api/login-accounts/login-EMP005"
    for who in ("EMP003", "EMP005"):
        assert client.put(url, json={"user_status": "Inactive"}, headers=token(who)).status_code == 403
        assert client.delete(url, headers=token(who)).status_code == 403
    new = client.post("/api/login-accounts", json={"username": "x@test.local", "access_level": "L5"}, headers=token("EMP003"))
    assert new.status_code == 403


def test_rights_come_from_the_level_not_the_job_title():
    assert roles.flags("L1", "Admin Assistant")["is_admin"] is False
    assert roles.flags("L4", "Team Lead") == {"is_admin": False, "is_super_admin": False, "is_manager": False}
    assert roles.flags("L5") == {"is_admin": True, "is_super_admin": True, "is_manager": True}
    assert sorted(roles.LEVELS, key=roles.rank) == ["L1", "L4", "L2", "L3", "L5"]


def test_sign_in_carries_the_super_admin_role(client, db):
    claims = jwt.decode(login(client, "suresh").get_json()["token"], options={"verify_signature": False})
    assert claims["access_level"] == "L5" and claims["is_admin"] and claims["is_super_admin"]
    plain = jwt.decode(login(client, "outsider").get_json()["token"], options={"verify_signature": False})
    assert plain["is_admin"] is False  # "Admin Assistant" is a job title


# ------------------------------------------------------------------ not tracked
@pytest.mark.parametrize("method, url", [("post", "/api/v2/attendance/checkin"), ("post", "/api/checkin"), ("post", "/api/apply-leave"),
                                         ("post", "/api/permissions"), ("post", "/api/comp-off/requests"), ("post", "/api/time-entries/start"),
                                         ("post", "/api/time-tracker/timesheet/submit"), ("post", "/api/time-tracker/task-log")])
def test_a_super_admin_is_not_tracked(client, db, method, url):
    for body in ({"employee_id": "EMP005"}, {}):
        res = client.post(url, json=body, headers=token("EMP005"))
        assert res.status_code == 403 and "full-access admin" in res.get_json()["error"]
    assert client.post(url, json={"employee_id": "EMP005"}, headers=token("EMP003")).get_json()["code"] == "NOT_TRACKED"
    assert db.writes == []


def test_super_admin_is_missing_from_the_monitor_and_the_leave_reset(client, db):
    import leave_reset_scheduler as reset

    res = client.get("/api/admin/attendance-monitoring/today", headers=token("EMP005")).get_json()
    assert res["success"] and {p["employee_id"] for p in res["people"]} == {"EMP001", "EMP002", "EMP003", "EMP004", "EMP006", "EMP007"}
    assert res["total_employees"] == 6
    for who in ("EMP001", "EMP005"):
        db.add(reset.LEAVE_TABLE, crc6f_employeeid=who, crc6f_cl=0, crc6f_leaveallocationtype="Type 1")
    assert reset.perform_leave_reset(lambda: db)["reset_count"] == 1
    assert row(db, reset.LEAVE_TABLE, crc6f_employeeid="EMP005")["crc6f_cl"] == 0


def test_the_monitor_needs_the_dashboard_not_a_name(client, db):
    url = "/api/admin/attendance-monitoring/today?requester_employee_id=EMP001&requester_email=bala.t@vtab.com"
    assert client.get(url).status_code == 401
    for who in ("EMP001", "EMP002", "EMP004"):
        assert client.get(url, headers=token(who)).status_code == 403
    db.add("role_permissions", role_key="L2", permission_type="application", permission_key="admin_dashboard", enabled=True)
    assert client.get(url, headers=token("EMP002")).status_code == 200


# ------------------------------------------------------------------ older AI chat
def test_older_chat_takes_the_role_from_the_sign_in(client, db, monkeypatch):
    seen = {}
    monkeypatch.setattr(server, "process_automation", lambda q, s, who, name, mail, meta: seen.update(meta) or {"is_automation": False})
    monkeypatch.setattr(server, "ask_gemini", lambda **k: seen.update(sent=k) or {"success": True, "answer": "ok"})
    monkeypatch.setattr(server, "build_ai_context", lambda *a: {"secret": "record"})
    body = {"question": "tell me something", "currentUser": {"employee_id": "EMP003", "role": "L3", "is_admin": True},
            "history": [{"role": "user", "text": "salary of Asha"}]}
    assert client.post("/api/ai/query", json=body).status_code == 401
    assert client.post("/api/ai/query", json=body, headers=token("EMP004")).get_json()["answer"] == "ok"
    assert seen["employee_id"] == "EMP004" and seen["is_admin"] is False
    assert seen["sent"] == {"question": "tell me something"}  # no records, no name, no history


def test_older_chat_cannot_delete_anything(client, db):
    import ai_automation

    assert not any("delete" in k for k in ai_automation.AUTOMATION_INTENTS)
    for kind in ("delete_employee", "delete_project", "delete_client", "search_employee_for_delete"):
        res = ai_automation.execute_automation_action({"type": kind, "employee_id": "EMP001"}, "t")
        assert not (res or {}).get("success")
    assert db.writes == []


def test_the_access_check_names_who_would_lose_admin_rights(db):
    import check_admin_access as caa

    admins, losing = caa.check(db.rows("crc6f_table12s"), db.rows("crc6f_hr_login_detailses"))
    assert {x[0] for x in admins} == {"EMP003", "EMP005", "EMP007"}
    assert {x[0] for x in losing} == {"EMP001", "EMP006"}, "the old fixed ID, and the title Admin Assistant"
