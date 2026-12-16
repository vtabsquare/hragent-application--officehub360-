"""Tests for the caller check. Uses a stand-in app: no database, no real server.

    python -m pytest backend/test_security_guard.py
"""

import json
from datetime import datetime, timedelta, timezone

import jwt
import pytest
from flask import Flask, jsonify, request

import security_guard as guard

SECRET = "test-only-secret-" + "x" * 64


def token(secret=SECRET, hours=1, **claims):
    claims["exp"] = datetime.now(timezone.utc) + timedelta(hours=hours)
    return {"Authorization": "Bearer " + jwt.encode(claims, secret, algorithm="HS512")}


L1 = dict(employee_id="EMP001", access_level="L1")
L2 = dict(employee_id="EMP002", access_level="L2")
L3 = dict(employee_id="EMP003", access_level="L3", is_admin=True)

ROUTES = ["/api/login", "/api/checkin", "/api/employees/<employee_id>", "/api/admin/purge-old-data",
          "/api/leaves/approve/<leave_id>", "/api/projects", "/api/tasks/<guid>", "/chat/send-text"]


def build(monkeypatch, tmp_path, mode="log", name="guard.log"):
    monkeypatch.setenv("JWT_SECRET", SECRET)
    monkeypatch.delenv("AUTH_LOG_FILE", raising=False)
    monkeypatch.delenv("JWT_ALGORITHM", raising=False)
    monkeypatch.delenv("AUTH_ENFORCE_GROUPS", raising=False)
    monkeypatch.setattr(guard.callers, "manages", lambda boss, emp: (boss, emp) == ("EMP002", "EMP009"))
    monkeypatch.delenv("AUTH_MODE", raising=False) if mode is None else monkeypatch.setenv("AUTH_MODE", mode)
    app = Flask(__name__)

    def echo(**_):
        return jsonify({"got": request.get_json(silent=True)}), 201

    for i, rule in enumerate(ROUTES):
        app.add_url_rule(rule, f"r{i}", echo, methods=["GET", "POST", "DELETE"])
    log = tmp_path / name
    guard.install(app, log)
    return app.test_client(), log


def rows(log):
    return [json.loads(x) for x in log.read_text(encoding="utf-8").splitlines()] if log.exists() else []


@pytest.mark.parametrize("mode", [None, "enforce", "nonsense"])
def test_refuses_unless_told_otherwise(monkeypatch, tmp_path, mode):
    client, log = build(monkeypatch, tmp_path, mode)
    assert client.post("/api/checkin", json={}).status_code == 401
    assert client.post("/api/admin/purge-old-data", headers=token(**L2)).status_code == 403
    assert client.post("/api/admin/purge-old-data", headers=token(**L3)).status_code == 201
    assert client.post("/api/admin/purge-old-data", headers=token(employee_id="EMP005", access_level="L5")).status_code == 201
    assert client.post("/api/login").status_code == 201
    assert client.get("/api/admin/purge-old-data").status_code == 201  # reads are not checked
    assert [r["status"] for r in rows(log)] == [401, 403]


def test_one_group_at_a_time(monkeypatch, tmp_path):
    client, log = build(monkeypatch, tmp_path, "enforce")
    monkeypatch.setenv("AUTH_ENFORCE_GROUPS", "admin, approve")
    app = Flask("second")
    app.add_url_rule("/api/projects", "a", lambda: ("", 201), methods=["POST"])
    app.add_url_rule("/api/admin/x", "b", lambda: ("", 201), methods=["POST"])
    guard.install(app, log)
    assert app.test_client().post("/api/projects").status_code == 201
    assert app.test_client().post("/api/admin/x").status_code == 401
    assert [r["status"] for r in rows(log)] == ["allowed", 401]


def test_log_mode_never_blocks_or_changes_a_response(monkeypatch, tmp_path):
    client, _ = build(monkeypatch, tmp_path, "log")
    for rule in ROUTES:
        url = rule.replace("<employee_id>", "EMP009").replace("<leave_id>", "L1").replace("<guid>", "g1")
        for headers in ({}, {"Authorization": "Bearer junk"}, token(**L1)):
            res = client.post(url, json={"employee_id": "EMP009"}, headers=headers)
            assert res.status_code == 201
            assert res.get_json() == {"got": {"employee_id": "EMP009"}}


def test_off_records_nothing(monkeypatch, tmp_path):
    client, log = build(monkeypatch, tmp_path, "off")
    client.post("/api/admin/purge-old-data")
    assert rows(log) == []


@pytest.mark.parametrize("method, url, who, body, reasons", [
    ("post", "/api/checkin", None, {}, ["no_token"]),
    ("post", "/api/checkin", L1, {"employee_id": "emp-001"}, None),
    ("post", "/api/checkin", L1, {"employee_id": "EMP009"}, ["acting_for_someone_else"]),
    ("post", "/api/checkin", L2, {"employee_id": "EMP009"}, None),
    ("post", "/api/checkin", L2, {"employee_id": "EMP008"}, ["not_own_team"]),
    ("post", "/api/admin/purge-old-data", dict(employee_id="EMP001", access_level="L1", is_admin=True), None, ["needs_admin"]),
    ("post", "/chat/send-text", dict(employee_id="EMP001", access_level="L3", purpose="first_login"), None, ["not_a_login_token"]),
    ("delete", "/api/employees/EMP009", L2, None, ["needs_admin"]),
    ("delete", "/api/employees/EMP009", L3, None, None),
    ("post", "/api/employees/EMP009", L1, None, ["needs_manager_or_admin"]),
    ("post", "/api/admin/purge-old-data", L2, None, ["needs_admin"]),
    ("post", "/api/leaves/approve/L1", L1, None, ["needs_manager"]),
    ("post", "/api/projects", L1, None, ["needs_manager"]),
    ("post", "/api/tasks/g1", L1, None, None),
    ("post", "/chat/send-text", L1, None, None),
    ("post", "/chat/send-text", dict(email="a@b.c"), None, ["not_a_login_token"]),
    ("post", "/api/login", None, {}, None),
    ("get", "/api/admin/purge-old-data", None, None, None),
])
def test_what_gets_recorded(monkeypatch, tmp_path, method, url, who, body, reasons):
    client, log = build(monkeypatch, tmp_path)
    getattr(client, method)(url, json=body, headers=token(**who) if who else {})
    assert [r["reasons"] for r in rows(log)] == ([] if reasons is None else [reasons])


@pytest.mark.parametrize("headers", [token(hours=-1, **L1), token(secret="y" * 80, **L1)])
def test_expired_or_forged_token_is_recorded(monkeypatch, tmp_path, headers):
    client, log = build(monkeypatch, tmp_path)
    client.post("/chat/send-text", headers=headers)
    assert rows(log)[0]["reasons"] == ["bad_or_expired_token"]


def test_log_holds_no_body_query_or_token(monkeypatch, tmp_path):
    client, log = build(monkeypatch, tmp_path)
    headers = token(email="private@example.com", **L1)
    client.post("/api/admin/purge-old-data?q=querysecret", json={"password": "bodysecret"}, headers=headers)
    text = log.read_text(encoding="utf-8")
    assert rows(log)[0]["who"] == "EMP001"
    for secret in ("querysecret", "bodysecret", "private@example.com", headers["Authorization"][7:]):
        assert secret not in text
    assert "/api/admin/purge-old-data" in guard.summarise(log)


def test_a_failure_while_recording_does_not_affect_the_request(monkeypatch, tmp_path):
    client, _ = build(monkeypatch, tmp_path)
    monkeypatch.setattr(guard, "would_refuse", lambda *a: 1 / 0)
    assert client.post("/api/checkin", json={}).status_code == 201
