"""18 plan, P3 / D5: inactive employees are hidden everywhere except Login Activity and Employees -> Inactive/All."""
import pytest

import callers
import employee_scope
from conftest import token


@pytest.fixture
def scope(db):
    next(r for r in db.rows("crc6f_table12s") if r["crc6f_employeeid"] == "EMP006")["crc6f_activeflag"] = False
    employee_scope.clear_cache()
    yield db
    employee_scope.clear_cache()


def test_helpers(scope):
    assert employee_scope.is_inactive("EMP006") and not employee_scope.is_active("emp-6")
    assert employee_scope.is_active("EMP001")
    assert employee_scope.is_active("EMP999")  # unknown IDs are not hidden
    rows = [{"crc6f_employeeid": "EMP001"}, {"crc6f_employeeid": "EMP006"}]
    assert employee_scope.filter_active(rows) == [{"crc6f_employeeid": "EMP001"}]
    assert callers.is_counted("EMP001") and not callers.is_counted("EMP006")
    assert callers.is_tracked("EMP006")  # Login Activity still sees them


def test_a_failed_read_hides_nobody(scope, monkeypatch):
    employee_scope.clear_cache()
    import dataverse_helper
    monkeypatch.setattr(dataverse_helper, "query_records", lambda *a, **k: 1 / 0)
    assert employee_scope.is_active("EMP006") and not employee_scope.is_inactive("EMP006")


def test_org_wide_permission_list_leaves_inactive_out(scope, client):
    for emp in ("EMP001", "EMP006"):
        scope.add("crc6f_permissions", crc6f_permission_code=f"P-{emp}", crc6f_employeeid=emp, crc6f_date="2026-12-17",
                  crc6f_starttime="10:00:00", crc6f_endtime="11:00:00", crc6f_status="Pending",
                  crc6f_compensationmode="none", crc6f_compensationhours=0, created_at="2026-12-17T08:00:00")
    admin = token("EMP005")
    people = {r["employee_id"] for r in client.get("/api/permissions", headers=admin).get_json()["requests"]}
    assert people == {"EMP001"}
    everyone = client.get("/api/permissions?include_inactive=true", headers=admin).get_json()["requests"]
    assert {r["employee_id"] for r in everyone} == {"EMP001", "EMP006"}
    own = client.get("/api/permissions?employee_id=EMP006", headers=admin).get_json()["requests"]
    assert [r["employee_id"] for r in own] == ["EMP006"]


def test_filter_payload_fixes_count():
    employee_scope._CACHE.update(at=10 ** 12, active=frozenset({"EMP001"}), known=frozenset({"EMP001", "EMP006"}))
    try:
        body, removed = employee_scope.filter_payload(
            {"count": 2, "items": [{"employee_id": "EMP001"}, {"employee_id": "EMP006"}], "other": [1, 2]})
        assert removed == 1 and body["count"] == 1 and body["other"] == [1, 2]
    finally:
        employee_scope.clear_cache()
