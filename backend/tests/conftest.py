"""Runs the real portal server against made-up data in memory.

Nothing here can reach a real database, mail server or the internet: .env files are not read, the Supabase client is
the fake one, the background jobs never start and every outgoing request fails.

    python -m pytest backend/tests
"""
import os
import sys
import tempfile
import types
from datetime import datetime, timedelta, timezone
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(BACKEND), str(BACKEND / "tests")]

for key in list(os.environ):
    if key.startswith(("SUPABASE", "GEMINI", "MAIL", "AUTH_", "ADMIN_", "BREVO", "AGENTS", "AGENT_", "INTERNAL_", "SMTP")):
        del os.environ[key]
os.environ.update(JWT_SECRET="made-up-test-secret-" + "x" * 64, JWT_ALGORITHM="HS512", SUPABASE_URL="http://fake.invalid",
                  SUPABASE_SERVICE_KEY="fake", RESOURCE="http://fake.invalid", SKIP_FACE_AUTH="false",
                  AUTH_LOG_FILE=os.path.join(tempfile.mkdtemp(), "guard.log"))

import dotenv  # noqa: E402

dotenv.load_dotenv = lambda *a, **k: False

from fake_supabase import FakeSupabase  # noqa: E402

DB = FakeSupabase()
fake_module = types.ModuleType("supabase")
fake_module.create_client = lambda *a, **k: DB
fake_module.Client = FakeSupabase
sys.modules["supabase"] = fake_module

import requests  # noqa: E402


def _no_network(*a, **k):
    raise requests.ConnectionError("no network in tests")


requests.sessions.Session.request = _no_network

import threading  # noqa: E402

_start = threading.Thread.start
threading.Thread.start = lambda self: None  # no background job starts while the server is imported
try:
    import backup_scheduler
    import leave_reset_scheduler

    for mod in (backup_scheduler, leave_reset_scheduler):
        for name in dir(mod):
            if name.startswith("init_"):
                setattr(mod, name, lambda *a, **k: None)
    _cwd = os.getcwd()
    os.chdir(tempfile.mkdtemp())
    import unified_server
finally:
    threading.Thread.start = _start
    os.chdir(_cwd)

import callers  # noqa: E402
import jwt  # noqa: E402
import pytest  # noqa: E402

unified_server.app.testing = True
unified_server.HIERARCHY_ENTITY_RESOLVED = "crc6f_hierarchies"  # the made-up database answers for any table name
MAIL = []


def _mail(*a, **k):
    MAIL.append({**k, "subject": k.get("subject") or (a[0] if a else "")})
    return True


for module in list(sys.modules.values()):
    if getattr(module, "send_email", None) and str(getattr(module, "__file__", "")).startswith(str(BACKEND)):
        module.send_email = _mail

# employee, team lead, manager, admin, super admin; EMP002 manages EMP001 and EMP004, EMP006 belongs to another team
PEOPLE = [("EMP001", "Asha", "L1", "Developer"), ("EMP002", "Ravi", "L2", "Manager"), ("EMP003", "Meena", "L3", "Head"),
          ("EMP004", "Tara", "L4", "Team Lead"), ("EMP005", "Suresh", "L5", "Director"),
          ("EMP006", "Outsider", "L1", "Admin Assistant"), ("EMP007", "Nila", "L3", "Head")]
PASSWORD = "Right@123"


def token(who, **over):
    person = next(p for p in PEOPLE if p[0] == who)
    import roles

    claims = {"employee_id": who, "email": f"{person[1].lower()}@test.local", "name": person[1], "access_level": person[2],
              "role": person[2], **roles.flags(person[2], person[3]), "face_verified": True,
              "iat": datetime.now(timezone.utc), "exp": datetime.now(timezone.utc) + timedelta(hours=1), **over}
    return {"Authorization": "Bearer " + jwt.encode(claims, os.environ["JWT_SECRET"], algorithm="HS512")}


@pytest.fixture
def db(tmp_path, monkeypatch):
    callers._super_admins.update(at=0.0, ids=frozenset())
    DB.tables.clear()
    DB.writes.clear()
    MAIL.clear()
    for who, name, level, title in PEOPLE:
        mail = f"{name.lower()}@test.local"
        DB.add("crc6f_table12s", crc6f_employeeid=who, crc6f_firstname=name, crc6f_lastname="Test", crc6f_email=mail,
               crc6f_designation=title, crc6f_activeflag=True, crc6f_faceauthrequired="No")
        DB.add("crc6f_hr_login_detailses", crc6f_hr_login_detailsid=f"login-{who}", crc6f_username=mail,
               crc6f_password=unified_server._hash_password(PASSWORD), crc6f_accesslevel=level,
               crc6f_userid=f"USER-{who[3:]}", crc6f_employeename=name, crc6f_user_status="Active", crc6f_loginattempts=0)
    DB.add("crc6f_hierarchies", crc6f_employeeid="EMP001", crc6f_managerid="EMP002")
    DB.add("crc6f_hierarchies", crc6f_employeeid="EMP004", crc6f_managerid="EMP002")
    DB.add("crc6f_hierarchies", crc6f_employeeid="EMP002", crc6f_managerid="EMP003")
    import time_tracking

    for name in dir(time_tracking):
        if name.endswith("_FILE") and isinstance(getattr(time_tracking, name), str):
            monkeypatch.setattr(time_tracking, name, str(tmp_path / os.path.basename(getattr(time_tracking, name))))
    for name in dir(unified_server):
        if (name.endswith("_FILE") or name == "TEAM_HIERARCHY_STORAGE") and isinstance(getattr(unified_server, name), str):
            monkeypatch.setattr(unified_server, name, str(tmp_path / os.path.basename(getattr(unified_server, name))))
    return DB


@pytest.fixture
def client(db):
    return unified_server.app.test_client()


@pytest.fixture
def mail():
    return MAIL
