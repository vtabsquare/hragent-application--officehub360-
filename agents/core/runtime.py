"""Wires settings, data access, agents and scenarios together and runs the tick loop."""
from __future__ import annotations

import threading
import traceback
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from typing import Any, Callable, Dict, Optional

from ..config import Settings, settings as default_settings
from ..db.readonly_repo import CachedRepo
from ..db.store import MemoryStore, PostgresStore, Store
from ..db import change_store  # noqa: F401  (prepared changes, prompts and own scenarios, on every store)
from ..llm.provider import LLM
from .bus import Router
from .supervisor import SupervisorAgent


class Runtime:
    def __init__(self, settings: Optional[Settings] = None, repo=None, store: Optional[Store] = None,
                 clock: Optional[Callable[[], datetime]] = None, feed=None):
        self.settings = settings or default_settings
        self._clock = clock
        self.started_at = self.now()
        if repo is None or store is None:
            repo, store = self._build_backends(repo, store)
        self.raw_repo = repo
        self.repo = CachedRepo(repo, ttl_seconds=min(20, max(2, self.settings.tick_seconds - 5)))
        self.store = store
        self.router = Router(self)
        self.llm = LLM(self.settings, self.store)
        self._pool = ThreadPoolExecutor(max_workers=3, thread_name_prefix="agents-bg")
        self._stop = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self.read_only_verified: Optional[bool] = None
        # 11 plan: the application's read-only feed (None = not configured) and the agents' daily snapshots
        from ..db.app_feed import build_feed
        from ..db.snapshots import Snapshots

        self.feed = feed if feed is not None else build_feed(self.settings)
        self.snapshots = Snapshots(self.store)

        from ..specialists.attendance import AttendanceAgent
        from ..specialists.communication import CommunicationAgent
        from ..specialists.employee import EmployeeAgent
        from ..specialists.leave import LeaveAgent
        from ..specialists.learning import LearningAgent
        from ..specialists.permission import PermissionAgent
        from ..specialists.policy import PolicyAgent
        from ..specialists.settings import SettingsAgent
        from ..specialists.work import AnalyticsAgent, ProjectAgent, TimesheetAgent
        from ..scenarios.catalog import ALL_SCENARIOS

        self.supervisor = SupervisorAgent(self)
        for agent in (self.supervisor, AttendanceAgent(self), LeaveAgent(self), PermissionAgent(self),
                      EmployeeAgent(self), PolicyAgent(self), TimesheetAgent(self), ProjectAgent(self),
                      AnalyticsAgent(self), CommunicationAgent(self), LearningAgent(self), SettingsAgent(self)):
            self.router.register(agent)
        for sc in ALL_SCENARIOS:
            self.supervisor.add_scenario(sc)
        self.has_extended = bool(getattr(self.raw_repo, "extended", False))
        if self.has_extended:  # catalogue checks need the extra reads only the real-data repo has
            from ..scenarios.extended import install

            install(self)
        # learning from corrections: the shared loop (experience, assists, playbook)
        from ..learning.experience import LearningLoop

        self.loop = LearningLoop(self)
        from .digest import DigestService

        self.digest = DigestService(self)
        from .requests_desk import RequestDesk

        self.desk = RequestDesk(self)
        from .actions import ActionEngine

        from .prompts import PromptBox

        self.prompts = PromptBox(self)
        self.actions = ActionEngine(self)  # 16 plan: the only way an agent changes anything in the portal
        from .watch import Watch

        self.watch = Watch(self)
        if self.has_extended:
            from ..scenarios.critical import install as install_critical

            install_critical(self)
        self._seed_scenarios()
        from ..scenarios.custom import Customs

        self.customs = Customs(self)
        self.customs.load()  # the ones admins added from the page
        self._migrate_shadow_off()
        if self.settings.is_demo and isinstance(self.store, MemoryStore) and hasattr(self.raw_repo, "att_history"):
            from ..db.demo_repo import seed_agent_history

            seed_agent_history(self.store, self.started_at.date(), self.settings.tz)

    # ----------------------------------------------------------- backends
    def _build_backends(self, repo, store):
        tz = self.settings.tz
        if self.settings.data_source == "supabase":
            from ..db.supabase_repo import RestReader, SupabaseReadOnlyRepo

            # the read-only credential when one is configured, else the service key (see db/readonly_guard.py)
            reader = RestReader(self.settings.supabase_url, self.settings.read_key)
            return repo or SupabaseReadOnlyRepo(reader, tz), store or self._build_store(None)
        if self.settings.data_source == "postgres":
            from ..db.pg import Pg
            from ..db.readonly_repo import PostgresReadOnlyRepo

            pg = Pg(self.settings.db_url)
            return repo or PostgresReadOnlyRepo(pg, tz), store or self._build_store(pg)
        from ..db.demo_repo import DemoReadOnlyRepo

        return repo or DemoReadOnlyRepo(tz, self.now(), clock=self.now), store or self._build_store(None)

    def _build_store(self, pg) -> Store:
        """The agents' own memory (06 plan, section 4): a setting, not a rewrite."""
        kind = self.settings.resolved_store_kind
        if kind == "postgres":
            if pg is None:
                from ..db.pg import Pg

                pg = Pg(self.settings.db_url)
            return PostgresStore(pg)
        if kind == "sqlite":
            from ..db.sqlite_store import SqliteStore

            print(f"[AGENTS] agent memory kept in {self.settings.store_path}")
            return SqliteStore(self.settings.store_path)
        return MemoryStore()

    def _seed_scenarios(self):
        demo = self.settings.is_demo
        overrides = self._demo_overrides() if demo else {}
        if not demo and self.settings.run_now:
            overrides = {sid: {k: v for k, v in (("run_at", "00:00"), ("weekday", self.started_at.weekday()))
                               if k in sc.defaults} for sid, sc in self.supervisor.scenarios.items() if sid != "LRN-01"}
        for sid, sc in self.supervisor.scenarios.items():
            cfg = {**sc.defaults, **overrides.get(sid, {})}
            # existing admin choices are kept (overwrite=False) in production.
            # A new scenario starts LIVE (shadow_mode False): production does not hide new checks in shadow mode.
            # A scenario may start switched off: one whose data does not exist in Supabase (sc.unavailable).
            on = bool(getattr(sc, "default_enabled", True)) and not getattr(sc, "unavailable", None)
            self.store.upsert_scenario(sid, sc.name, on, False, cfg, "system", overwrite=demo)

    def _migrate_shadow_off(self) -> None:
        """One time, production only: scenarios an earlier version stored with shadow_mode=true go live.
        Done once (a marker is kept), so a later admin choice to put a scenario back in shadow is respected."""
        if self.settings.is_demo or self.store.get_policy("migration.shadow_off_v1", None):
            return
        switched = 0
        for sid, row in self.store.scenarios().items():
            if row.get("shadow_mode"):
                self.store.upsert_scenario(sid, row.get("name") or sid, bool(row.get("enabled", True)), False,
                                           row.get("settings") or {}, "migration:shadow_off", overwrite=True)
                switched += 1
        self.store.set_policy("migration.shadow_off_v1", {"at": self.now().isoformat(), "switched": switched}, "system")
        self.store.audit("system", "migration.shadow_off", None, {"scenarios_switched": switched})

    def _demo_overrides(self) -> Dict[str, Dict[str, Any]]:
        t0 = self.started_at
        hhmm = lambda dt: f"{dt.hour:02d}:{dt.minute:02d}"
        # demo: every daily/weekly pattern scenario runs on the first cycle
        run_now = hhmm(max(t0 - timedelta(minutes=1), t0.replace(hour=0, minute=0)))
        out: Dict[str, Dict[str, Any]] = {}
        for sid, sc in self.supervisor.scenarios.items():
            o = {}
            if "run_at" in sc.defaults:
                o["run_at"] = run_now
            if "weekday" in sc.defaults:
                o["weekday"] = t0.weekday()
            if o:
                out[sid] = o
        out.setdefault("FACEAUTH-01", {})["persist_minutes"] = 3
        out.setdefault("TS-05", {})["escalate_after_hours"] = 0.1
        out.setdefault("COMPOFF-01", {})["validity_days"] = 30  # demo only: the app itself has no expiry rule
        return {**out, **{
            "ATT-01": {"recheck_minutes": 2, "escalate_admin_after_minutes": 2},
            "ATT-02": {"after_shift_end_minutes": 15, "manager_after_minutes": 3},
            "PRM-01": {"after_end_minutes": 15, "recheck_minutes": 3},
            "LEV-01": {"nudge_at": hhmm(t0 - timedelta(minutes=1)), "escalate_at": hhmm(t0 + timedelta(minutes=5))},
            "EOD-01": {"digest_at": hhmm(t0 + timedelta(minutes=9))},
        }}

    # -------------------------------------------------------------- config
    def now(self) -> datetime:
        return self._clock() if self._clock else datetime.now(self.settings.tz)

    def scenario_state(self, sid: str) -> Dict[str, Any]:
        row = self.store.scenarios().get(sid) or {}
        return {"enabled": bool(row.get("enabled", True)), "shadow_mode": bool(row.get("shadow_mode", False))}

    def scenario_settings(self, sid: str, drill: bool = False, rows: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        """rows: the result of store.scenarios() when the caller already has it (one read instead of one per check)."""
        sc = self.supervisor.scenarios.get(sid)
        row = (rows if rows is not None else self.store.scenarios()).get(sid) or {}
        cfg = {**(sc.defaults if sc else {}), **(row.get("settings") or {})}
        if drill:  # drills walk the whole ladder in a few minutes
            cfg = {k: (1 if k.endswith("_minutes") and not k.startswith("window") else v) for k, v in cfg.items()}
        return cfg

    def fresh_reads(self) -> None:
        """Make the next reads go to Supabase: drops the repository cache and the REST reader's cache.
        Used before a correction is verified, so "fixed it" is checked against the data as it is now."""
        self.repo.invalidate()

    def read_only_status(self) -> Dict[str, Any]:
        """What the health check shows about the agents' database access (never the key itself)."""
        if self.settings.data_source != "supabase":
            return {"source": self.settings.data_source, "writes_possible_from_agents": False}
        from ..db.readonly_guard import describe

        info = describe(self.settings.read_key, bool(self.settings.supabase_read_key))
        reader = getattr(self.raw_repo, "api", None)
        return {"source": "supabase", "request_methods": "GET only", **info,
                "reads_made": getattr(reader, "fetches", None),
                "memory_store": self.settings.resolved_store_kind}

    def background(self, fn, *args):
        self._pool.submit(_safe, fn, *args)

    # ---------------------------------------------------------------- loop
    def tick_once(self) -> Dict[str, Any]:
        self.repo.invalidate()
        if not self.watch.check():
            return {"skipped": "the database can't be reached"}
        if not self.store.try_tick_lock():
            return {"skipped": "another instance holds the tick lock"}
        try:
            result = self.supervisor.tick(self.now())
            # requests nobody answered, previews that ran out; never breaks the round
            for what in (self.desk.chase, self.actions.tidy, self.prompts.tidy):
                _safe(what)
            return result
        finally:
            self.store.release_tick_lock()

    def start(self):
        if self._thread and self._thread.is_alive():
            return
        if self.settings.data_source == "supabase":
            from ..db.readonly_guard import describe, refusal

            why = refusal(self.settings)
            if why:
                print(f"[AGENTS] refusing to start the engine: {why}")
                return
            info = describe(self.settings.read_key, bool(self.settings.supabase_read_key))
            print(f"[AGENTS] database access: {info['boundary']} (key role: {info['role']})")
            if info["privileged"]:
                print("[AGENTS] WARNING: this key is a privileged one. Create the read-only role "
                      "(agents/db/migrations/006_supabase_readonly_role.sql) and set AGENTS_SUPABASE_READ_KEY.")
        if self.settings.data_source == "postgres":
            try:
                self.read_only_verified = self.raw_repo.assert_read_only()
                print(f"[AGENTS] read-only role check: {'OK' if self.read_only_verified else 'FAILED - role can write!'}")
                if not self.read_only_verified:
                    print("[AGENTS] refusing to start the engine: fix grants (agents/db/migrations/002_agent_role.sql)")
                    return
            except Exception as exc:
                print(f"[AGENTS] read-only check error: {exc}")
                return
        else:
            self.read_only_verified = True
        self._thread = threading.Thread(target=self._loop, name="agents-engine", daemon=True)
        self._thread.start()

    def stop(self):
        self._stop.set()

    def _loop(self):
        print(f"[AGENTS] engine started (source={self.settings.data_source}, tick={self.settings.tick_seconds}s, "
              f"shadow={self.settings.global_shadow})")
        while not self._stop.is_set():
            if self.settings.enabled:
                try:
                    self.tick_once()
                except Exception:
                    traceback.print_exc()
                self._backup_memory()
            self._stop.wait(self.settings.tick_seconds)

    def _backup_memory(self) -> None:
        """A checked copy of the agents' memory file every AGENTS_BACKUP_HOURS (SQLite store only)."""
        if self.settings.resolved_store_kind != "sqlite" or self.settings.backup_hours <= 0:
            return
        try:
            from ..db import backup

            if backup.due(self.settings.backup_dir, self.settings.backup_hours):
                res = backup.make_backup(self.settings.store_path, self.settings.backup_dir, self.settings.backup_keep)
                print(f"[AGENTS] memory backup: {'ok ' + str(res.get('file')) if res['ok'] else res.get('error')}")
        except Exception:
            traceback.print_exc()


def _safe(fn, *args):
    try:
        fn(*args)
    except Exception:
        traceback.print_exc()
