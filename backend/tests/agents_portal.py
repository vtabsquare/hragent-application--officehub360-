"""Joins the two real servers in a test: the agents' engine on one side, the portal on the other, made-up data in memory.

The agents read through their own read-only reader, as in production; every save goes through the portal's own route
with the sign-in of the person who clicked."""
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(1, str(ROOT))

from agents.config import Settings  # noqa: E402
from agents.core.actions import Portal, PortalError  # noqa: E402
from agents.core.runtime import Runtime  # noqa: E402
from agents.db.store import MemoryStore  # noqa: E402
from agents.db.supabase_repo import RestReader, SupabaseReadOnlyRepo  # noqa: E402

IST = timezone(timedelta(minutes=330))


class Rest:
    """Answers the agents' GET requests from the same made-up database."""

    def __init__(self, db):
        self.db = db

    def get(self, url, params=(), **_):
        q = self.db.table(url.rsplit("/", 1)[1]).select("*")
        page = dict(p for p in params if p[0] in ("limit", "offset"))
        for col, cond in params:
            if col in ("select", "order", "limit", "offset"):
                continue
            op, value = cond.split(".", 1)
            q = q.ilike(col, value.replace("*", "%")) if op == "like" else getattr(q, op)(col, value)
        rows = q.execute().data[int(page["offset"]):int(page["offset"]) + int(page["limit"])]

        class Reply:
            status_code = 200

            @staticmethod
            def json():
                return rows

        return Reply()


class TestPortal(Portal):
    """Calls the portal's routes in memory. `fail` makes a save break before or after it arrived."""
    __test__ = False
    fail = ""
    calls = []

    def __init__(self, client, authorization):
        super().__init__("http://portal", authorization)
        self.client = client

    def send(self, method, path, body=None):
        save = method != "GET"
        if save:
            TestPortal.calls.append((method, path, body))
            if TestPortal.fail == "before":
                raise PortalError("the portal didn’t answer")
        r = self.client.open(f"/api{path}", method=method, json=body, headers=self.headers)
        if save and TestPortal.fail == "after":
            raise PortalError("the portal didn’t answer")
        return self.answer(r.status_code, r.get_json(silent=True) or {})


class Clock:
    def __init__(self):
        self.t = datetime.now(IST)

    def __call__(self):
        return self.t

    def advance(self, **by):
        self.t += timedelta(**by)


def join(db, client, **settings):
    """A running agents service on the made-up database, joined to the portal."""
    TestPortal.fail, TestPortal.calls = "", []
    s = Settings(enabled=False, data_source="supabase", store_kind="memory", supabase_url="http://fake.invalid", supabase_key="fake", **settings)
    reader = RestReader("http://fake.invalid", "fake", session=Rest(db), ttl_seconds=0)
    clock = Clock()
    rt = Runtime(s, repo=SupabaseReadOnlyRepo(reader, s.tz), store=MemoryStore(), clock=clock)
    rt.repo._ttl = 0
    rt.background = lambda *a, **k: None
    rt.actions.portal_for = lambda auth: TestPortal(client, auth)
    rt.test_clock = clock
    return rt
