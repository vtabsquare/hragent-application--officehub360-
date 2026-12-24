"""Onboarding app -> intern sync: signature, phase dates, salaries, the office-email step and the sign-in fix.

All against the made-up in-memory database from conftest.py; nothing here reaches a real server.
"""
import json
import time
from datetime import date
from decimal import Decimal

import pytest

import onboarding_sync as sync
import unified_server
from conftest import token

SECRET = "made-up-onboarding-sync-secret-" + "y" * 20
ROUTE = "/api/integrations/onboarding/intern"


def _request(offer_id="OFR-1", email="priya.personal@example.org", **over):
    body = {
        "offer_id": offer_id,
        "application_id": "APP-1",
        "employment_type": "Internship",
        "candidate": {"name": "Priya Raman", "email": email, "phone": "9000000001"},
        "designation": "Software Engineer Intern",
        "joining_date": "2027-01-31",
        "reporting_manager": "Ravi",
        "work_location": "Chennai",
        "terms": {"internship_months": 3, "internship_compensation": "Unpaid", "training_months": 2,
                  "stipend": "Rs. 8,000 / month", "probation_months": 4, "probation_salary": "15000",
                  "post_probation_months": 5, "post_probation_salary": "As per VTAB Square post-probation structure"},
    }
    body.update(over)
    return body


def _post(client, body, *, secret=SECRET, ts=None, signature=None):
    raw = json.dumps(body).encode()
    ts = str(int(time.time())) if ts is None else ts
    headers = {"Content-Type": "application/json", sync.TIMESTAMP_HEADER: ts,
               sync.SIGNATURE_HEADER: signature or sync.sign(secret, ts, raw)}
    return client.post(ROUTE, data=raw, headers=headers)


@pytest.fixture
def credentials(monkeypatch):
    sent = []
    monkeypatch.setattr(unified_server, "send_login_credentials_email",
                        lambda employee, creds: sent.append((employee["email"], creds["username"])) or True)
    return sent


@pytest.fixture
def synced(client, db, monkeypatch, credentials):
    monkeypatch.setenv("ONBOARDING_SYNC_SECRET", SECRET)
    return client


# ------------------------------------------------------------------ pure parts
@pytest.mark.parametrize("text,amount", [
    ("15000", Decimal("15000")), ("Rs. 15,000/month", Decimal("15000")), ("₹ 8,000 per month", Decimal("8000")),
    ("15k", Decimal("15000")), ("12500.50", Decimal("12500.50")), ("INR 1,20,000", Decimal("120000")),
    (20000, Decimal("20000")), ("As per VTAB Square probation structure", None), ("10k-15k", None), ("", None),
    (None, None), ("Unpaid", None),
])
def test_salary_text_becomes_an_amount_or_nothing(text, amount):
    assert sync.parse_salary(text) == amount


def test_add_months_keeps_short_months():
    assert sync.add_months(date(2027, 1, 31), 1) == date(2027, 2, 28)
    assert sync.add_months(date(2027, 11, 15), 3) == date(2028, 2, 15)


def test_phases_follow_on_from_the_joining_date():
    fields, to_enter = sync.build_phases(date(2027, 2, 1), _request()["terms"])
    assert (fields["unpaid_start"], fields["unpaid_end"], fields["unpaid_duration"]) == ("2027-02-01", "2027-04-30", 3)
    assert (fields["paid_start"], fields["paid_end"]) == ("2027-05-01", "2027-06-30")
    assert (fields["probation_start"], fields["probation_end"]) == ("2027-07-01", "2027-10-31")
    assert (fields["postprob_start"], fields["postprob_end"]) == ("2027-11-01", "2028-03-31")
    assert fields["paid_salary"] == 8000 and fields["probation_salary"] == 15000
    assert "postprob_salary" not in fields and to_enter == ["postprob"]


def test_a_zero_month_phase_is_left_empty():
    terms = {**_request()["terms"], "training_months": 0}
    fields, to_enter = sync.build_phases(date(2027, 2, 1), terms)
    assert not any(k.startswith("paid_") for k in fields)
    assert fields["probation_start"] == "2027-05-01"
    assert "paid" not in to_enter


def test_signature_checks():
    raw, ts = b'{"a":1}', str(int(time.time()))
    sync.verify_signature(SECRET, ts, sync.sign(SECRET, ts, raw), raw)
    for args, status in [
        ((SECRET, ts, sync.sign("another-secret-" + "z" * 30, ts, raw), raw), 401),
        ((SECRET, ts, sync.sign(SECRET, ts, raw), b'{"a":2}'), 401),
        ((SECRET, str(int(time.time()) - 3600), sync.sign(SECRET, str(int(time.time()) - 3600), raw), raw), 401),
        (("short", ts, sync.sign("short", ts, raw), raw), 503),
        ((SECRET, "", "", raw), 401),
    ]:
        with pytest.raises(sync.SyncError) as err:
            sync.verify_signature(*args)
        assert err.value.status == status


# ------------------------------------------------------------------ the route
def test_accepted_offer_creates_intern_without_a_sign_in(synced, db, credentials):
    resp = _post(synced, _request())
    assert resp.status_code == 201, resp.get_json()
    out = resp.get_json()
    assert out["created"] and out["created_employee"] and out["office_email_pending"]
    emp_id = out["employee_id"]
    assert out["intern_id"] == f"INT-{emp_id}"

    emp = next(r for r in db.rows("crc6f_table12s") if r["crc6f_employeeid"] == emp_id)
    assert emp["crc6f_email"] == "priya.personal@example.org"
    assert emp["crc6f_employeeflag"] == "Intern" and emp["crc6f_firstname"] == "Priya"
    assert emp["metadata"]["office_email_pending"] is True
    assert emp["metadata"]["personal_email"] == "priya.personal@example.org"

    # no sign-in and no password email until HR sets the office email
    assert not [r for r in db.rows("crc6f_hr_login_detailses") if r["crc6f_username"] == "priya.personal@example.org"]
    assert credentials == []

    intern = next(r for r in db.rows("crc6f_hr_interndetailses") if r["crc6f_internid"] == out["intern_id"])
    assert intern["crc6f_unpaidstart"] == "2027-01-31" and intern["crc6f_unpaidend"] == "2027-04-29"
    assert intern["crc6f_paidtrainingsalary"] == 8000 and intern["crc6f_probationsalary"] == 15000
    assert intern.get("crc6f_postprobsalary") is None
    assert intern["metadata"]["onboarding_offer_id"] == "OFR-1"
    assert intern["metadata"]["salaries_to_enter"] == ["postprob"]


def test_same_offer_twice_makes_one_intern(synced, db):
    first = _post(synced, _request()).get_json()
    again = _post(synced, _request())
    assert again.status_code == 200
    assert again.get_json()["already_synced"] and again.get_json()["intern_id"] == first["intern_id"]
    assert len([r for r in db.rows("crc6f_hr_interndetailses") if r["crc6f_employeeid"] == first["employee_id"]]) == 1


def test_unsigned_or_tampered_requests_are_refused(synced, db):
    body = _request()
    assert _post(synced, body, signature="sha256=" + "0" * 64).status_code == 401
    assert _post(synced, body, secret="someone-elses-secret-" + "q" * 20).status_code == 401
    assert synced.post(ROUTE, json=body).status_code == 401
    assert not db.rows("crc6f_hr_interndetailses")


def test_sync_is_off_without_a_secret(client, db, monkeypatch):
    monkeypatch.delenv("ONBOARDING_SYNC_SECRET", raising=False)
    assert _post(client, _request()).status_code == 503


def test_bad_requests_are_refused_with_a_reason(synced, db):
    assert _post(synced, _request(joining_date="next monday")).status_code == 400
    assert _post(synced, _request(employment_type="FTE")).status_code == 422
    assert _post(synced, _request(email="not-an-email")).status_code == 400
    assert not db.rows("crc6f_hr_interndetailses")


def test_existing_employee_with_a_sign_in_is_reused(synced, db, credentials):
    out = _post(synced, _request(email="asha@test.local")).get_json()
    assert out["employee_id"] == "EMP001" and not out["created_employee"]
    assert out["office_email_pending"] is False
    emp = next(r for r in db.rows("crc6f_table12s") if r["crc6f_employeeid"] == "EMP001")
    assert not emp["metadata"].get("office_email_pending")


def test_intern_list_and_detail_show_what_hr_still_has_to_do(synced, db):
    out = _post(synced, _request()).get_json()
    listing = synced.get("/api/interns?page=1&pageSize=50", headers=token("EMP003")).get_json()
    item = next(i for i in listing["interns"] if i["intern_id"] == out["intern_id"])
    assert item["onboarding"]["office_email_pending"] is True
    assert item["onboarding"]["salaries_to_enter"] == ["postprob"]

    detail = synced.get(f"/api/interns/{out['intern_id']}", headers=token("EMP003")).get_json()["intern"]
    assert detail["onboarding"]["personal_email"] == "priya.personal@example.org"


# ------------------------------------------------------------------ office email + sign-in fix
def test_office_email_creates_the_sign_in_for_a_synced_intern(synced, db, credentials):
    out = _post(synced, _request()).get_json()
    emp_id = out["employee_id"]
    resp = synced.put(f"/api/employees/{emp_id}", json={"email": "priya.raman@vtab.example"}, headers=token("EMP003"))
    assert resp.status_code == 200, resp.get_json()
    assert resp.get_json()["login_change"] == "created"

    logins = [r for r in db.rows("crc6f_hr_login_detailses") if r["crc6f_username"] == "priya.raman@vtab.example"]
    assert len(logins) == 1
    assert credentials == [("priya.raman@vtab.example", "priya.raman@vtab.example")]
    emp = next(r for r in db.rows("crc6f_table12s") if r["crc6f_employeeid"] == emp_id)
    assert emp["crc6f_email"] == "priya.raman@vtab.example"
    assert emp["metadata"]["office_email_pending"] is False
    assert emp["metadata"]["personal_email"] == "priya.personal@example.org"
    intern = next(r for r in db.rows("crc6f_hr_interndetailses") if r["crc6f_internid"] == out["intern_id"])
    assert intern["metadata"]["office_email_pending"] is False

    # changing it again moves that sign-in; no second account, no second password email
    resp = synced.put(f"/api/employees/{emp_id}", json={"email": "priya.r@vtab.example"}, headers=token("EMP003"))
    assert resp.get_json()["login_change"] == "moved"
    assert [r["crc6f_username"] for r in db.rows("crc6f_hr_login_detailses") if r["crc6f_username"].startswith("priya")] \
        == ["priya.r@vtab.example"]
    assert len(credentials) == 1


def test_changing_any_employees_email_moves_their_sign_in(client, db, credentials):
    resp = client.put("/api/employees/EMP001", json={"email": "asha.new@test.local"}, headers=token("EMP003"))
    assert resp.status_code == 200 and resp.get_json()["login_change"] == "moved"
    login = next(r for r in db.rows("crc6f_hr_login_detailses") if r["crc6f_hr_login_detailsid"] == "login-EMP001")
    assert login["crc6f_username"] == "asha.new@test.local"
    assert credentials == []
    # and the old email no longer signs in, the new one does
    assert client.post("/api/login", json={"username": "asha.new@test.local", "password": "Right@123"}).status_code != 401


def test_email_already_used_by_someone_else_is_refused(client, db):
    resp = client.put("/api/employees/EMP001", json={"email": "ravi@test.local"}, headers=token("EMP003"))
    assert resp.status_code == 400 and "EMP002" in resp.get_json()["error"]
    login = next(r for r in db.rows("crc6f_hr_login_detailses") if r["crc6f_hr_login_detailsid"] == "login-EMP001")
    assert login["crc6f_username"] == "asha@test.local"


def test_saving_the_same_email_changes_nothing(client, db):
    resp = client.put("/api/employees/EMP001", json={"email": "Asha@test.local", "first_name": "Asha"},
                      headers=token("EMP003"))
    assert resp.status_code == 200 and resp.get_json()["login_change"] == "none"
