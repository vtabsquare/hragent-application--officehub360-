"""Runtime configuration for the OfficeHub360 agent layer.

Everything is driven by environment variables (loaded from agents/.env when
present) so the service can be switched off, put in shadow mode or pointed at
demo data without a code change.
"""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from datetime import timedelta, timezone
from typing import Optional

try:
    from dotenv import load_dotenv

    _here = os.path.dirname(os.path.abspath(__file__))
    for _name in (".env.local", ".env"):
        _p = os.path.join(_here, _name)
        if os.path.exists(_p):
            load_dotenv(_p, override=False)
except Exception:  # pragma: no cover - dotenv is optional
    pass


def _model(name: str, default: str) -> str:
    """Google switched the 1.x and 2.0 models off (2.0 on 1 June 2026). An old name left in .env would make every call fail."""
    v = os.getenv(name, "").strip().replace("models/", "")
    return default if not v or v.startswith(("gemini-1", "gemini-2.0", "gemini-pro")) else v


def _bool(name: str, default: bool) -> bool:
    raw = os.getenv(name)
    if raw is None:
        return default
    return raw.strip().lower() in ("1", "true", "yes", "on")


def _int(name: str, default: int) -> int:
    try:
        return int(os.getenv(name, default))
    except (TypeError, ValueError):
        return default


@dataclass
class Settings:
    # master switch: when false the engine does not tick (API still serves)
    enabled: bool = field(default_factory=lambda: _bool("AGENTS_ENABLED", True))
    # "supabase" = real Supabase data over the web API, GET only (the production source)
    # "postgres" = real Supabase over a read-only database role | "demo" = synthetic org, development only.
    # The service entry points (start_agents.py, agents.main) refuse to start unless this is set on purpose.
    data_source: str = field(default_factory=lambda: os.getenv("AGENTS_DATA_SOURCE", "demo").strip().lower())
    # global shadow mode: decide + log, deliver nothing. OFF by default: the service is meant to run live
    # (in-app only). Set AGENTS_SHADOW_MODE=true to watch without delivering.
    global_shadow: bool = field(default_factory=lambda: _bool("AGENTS_SHADOW_MODE", False))

    db_url: str = field(default_factory=lambda: os.getenv("AGENT_DB_URL", ""))
    supabase_url: str = field(default_factory=lambda: os.getenv("SUPABASE_URL", ""))
    supabase_key: str = field(default_factory=lambda: os.getenv("SUPABASE_SERVICE_KEY", ""), repr=False)
    # a database-enforced READ-ONLY credential for the agents (a Supabase key whose role has SELECT only; see
    # db/migrations/006_supabase_readonly_role.sql). When set it is used instead of the privileged service key.
    supabase_read_key: str = field(default_factory=lambda: os.getenv("AGENTS_SUPABASE_READ_KEY", ""), repr=False)
    # true = refuse to start when the key in use is a privileged one (service_role / postgres). Turn this on once
    # the read-only role exists: a privileged key is only code-level read-only, not database-level read-only.
    require_readonly_key: bool = field(default_factory=lambda: _bool("AGENTS_REQUIRE_READONLY_KEY", False))
    # where the agents keep their own memory: memory | sqlite | postgres
    # default: postgres for AGENTS_DATA_SOURCE=postgres, sqlite for supabase (survives restarts), memory for the demo
    store_kind: str = field(default_factory=lambda: os.getenv("AGENTS_STORE", "").strip().lower())
    store_path: str = field(default_factory=lambda: os.getenv("AGENTS_STORE_PATH") or os.path.join(
        os.path.dirname(os.path.abspath(__file__)), "data", "agents_memory.sqlite3"))
    # 11 plan, E3: the application's read-only feed (backend/agents_feed.py) for data kept in backend files.
    # Empty = the checks that need it stay switched off and say why.
    app_feed_url: str = field(default_factory=lambda: os.getenv("AGENTS_APP_FEED_URL", "").strip())
    app_feed_token: str = field(default_factory=lambda: os.getenv("AGENTS_APP_FEED_TOKEN", ""), repr=False)
    # 11 plan decision 5: location checks (A10, F7) compare coarse places only and are off until switched on
    location_checks: bool = field(default_factory=lambda: _bool("AGENTS_LOCATION_CHECKS", False))
    # 11 plan decision 6: drafts are templates; a language model may only re-word them when this is on
    llm_drafts: bool = field(default_factory=lambda: _bool("AGENTS_LLM_DRAFTS", False))
    # comp-off validity in days (O1). 0 = the company has no expiry rule, so O1 stays off
    compoff_valid_days: int = field(default_factory=lambda: _int("AGENTS_COMPOFF_VALID_DAYS", 0))
    # kill switches (plan section 6.7): stop recording experiences / ignore the learned playbook
    learning_capture: bool = field(default_factory=lambda: _bool("LEARNING_CAPTURE", True))
    learning_apply: bool = field(default_factory=lambda: _bool("LEARNING_APPLY", True))
    # 13 plan, section 10.3: one switch for an incident. Recording continues; recompute and apply stop.
    # (An L3 can also freeze from the Operations Room; either one freezes.)
    learning_freeze: bool = field(default_factory=lambda: _bool("LEARNING_FREEZE", False))
    # 13 plan, section 7.4 (decision 2): outcomes derived from history. Off until you decide; the command refuses
    learning_backfill: bool = field(default_factory=lambda: _bool("AGENTS_LEARNING_BACKFILL", False))
    # 13 plan, section 9 (decision 5): retention of the agents' learning records, in days; 0 = keep for ever
    retain_experience_days: int = field(default_factory=lambda: _int("AGENTS_RETAIN_EXPERIENCE_DAYS", 730))
    retain_exposure_days: int = field(default_factory=lambda: _int("AGENTS_RETAIN_EXPOSURE_DAYS", 183))
    retain_learning_run_days: int = field(default_factory=lambda: _int("AGENTS_RETAIN_LEARNING_RUN_DAYS", 730))
    # 13 plan, section 9: an employee deleted in the application loses their id from the agents' learning records
    erase_leavers: bool = field(default_factory=lambda: _bool("AGENTS_ERASE_LEAVERS", True))
    # agent memory backups (SQLite store only): a consistent copy every AGENTS_BACKUP_HOURS, newest N kept
    backup_dir: str = field(default_factory=lambda: os.getenv("AGENTS_BACKUP_DIR") or os.path.join(
        os.path.dirname(os.path.abspath(__file__)), "data", "backups"))
    backup_keep: int = field(default_factory=lambda: _int("AGENTS_BACKUP_KEEP", 14))
    backup_hours: int = field(default_factory=lambda: _int("AGENTS_BACKUP_HOURS", 24))
    # L3 daily digest: None = on for real data sources, off for demo; AGENTS_L3_DIGEST=true/false forces it
    l3_digest: Optional[bool] = field(default_factory=lambda: (None if os.getenv("AGENTS_L3_DIGEST", "").strip() == ""
                                                               else _bool("AGENTS_L3_DIGEST", True)))
    digest_baseline_minutes: int = field(default_factory=lambda: _int("AGENTS_DIGEST_BASELINE_MINUTES", 10))
    # critical alerts for administrators wait this long so related ones leave as one message (0 = no wait);
    # the scenarios listed as emergencies are never delayed
    critical_batch_seconds: int = field(default_factory=lambda: _int("AGENTS_CRITICAL_BATCH_SECONDS", 60))
    emergency_scenarios: str = field(default_factory=lambda: os.getenv("AGENTS_EMERGENCY_SCENARIOS", "F4,SEC-01"))
    # testing only: run every once-a-day check on the first cycle instead of at its usual time
    run_now: bool = field(default_factory=lambda: _bool("AGENTS_RUN_NOW", False))
    db_pool_max: int = field(default_factory=lambda: _int("AGENT_DB_POOL_MAX", 4))

    tick_seconds: int = field(default_factory=lambda: _int("AGENTS_TICK_SECONDS", 30))
    # never send a reminder more than this many minutes after it was due
    catchup_minutes: int = field(default_factory=lambda: _int("AGENTS_CATCHUP_MINUTES", 60))
    tz_offset_minutes: int = field(default_factory=lambda: _int("AGENTS_TZ_OFFSET_MINUTES", 330))  # IST

    # 16 plan, section 14: every new part has its own off switch; alerts keep working when one is off
    actions_enabled: bool = field(default_factory=lambda: _bool("AGENTS_ACTIONS", True))
    prompt_enabled: bool = field(default_factory=lambda: _bool("AGENTS_PROMPT_BOX", True))
    custom_enabled: bool = field(default_factory=lambda: _bool("AGENTS_CUSTOM_SCENARIOS", True))
    # sentences the fixed patterns don't know go to Gemini (the sentence only, never a record). False: patterns only
    prompt_llm: bool = field(default_factory=lambda: _bool("AGENTS_PROMPT_LLM", True))
    prompt_model: str = field(default_factory=lambda: _model("AGENTS_PROMPT_MODEL", "gemini-3.8-flash"))
    prompt_fallback_model: str = field(default_factory=lambda: _model("AGENTS_PROMPT_FALLBACK_MODEL", "gemini-3.5-flash-lite"))
    prompt_days: int = field(default_factory=lambda: _int("AGENTS_PROMPT_DAYS", 180))
    # 15 plan: approved requests are saved by the portal's own task functions (agents/core/requests_desk.py)
    portal_api_url: str = field(default_factory=lambda: os.getenv("AGENTS_PORTAL_API_URL", "http://127.0.0.1:5000").rstrip("/"))
    socket_server_url: str = field(default_factory=lambda: os.getenv("SOCKET_SERVER_URL", "http://localhost:4001").rstrip("/"))
    portal_url: str = field(default_factory=lambda: os.getenv("FRONTEND_BASE_URL", "http://localhost:5173").rstrip("/"))

    # email: Brevo API (preferred when key present) or SMTP
    email_enabled: bool = field(default_factory=lambda: _bool("AGENTS_EMAIL_ENABLED", False))
    brevo_api_key: str = field(default_factory=lambda: os.getenv("BREVO_API_KEY", ""))
    mail_from: str = field(default_factory=lambda: os.getenv("AGENTS_MAIL_FROM") or os.getenv("BREVO_FROM_EMAIL") or os.getenv("MAIL_DEFAULT_SENDER") or os.getenv("MAIL_USERNAME") or "")
    mail_from_name: str = field(default_factory=lambda: os.getenv("AGENTS_MAIL_FROM_NAME", "OfficeHub360 Agents"))
    smtp_server: str = field(default_factory=lambda: os.getenv("MAIL_SERVER", "smtp.gmail.com"))
    smtp_port: int = field(default_factory=lambda: _int("MAIL_PORT", 587))
    smtp_username: str = field(default_factory=lambda: os.getenv("MAIL_USERNAME", ""))
    smtp_password: str = field(default_factory=lambda: os.getenv("MAIL_PASSWORD", ""))

    # per-recipient daily cap for agent notifications (anti-spam)
    max_notifications_per_day: int = field(default_factory=lambda: _int("AGENTS_MAX_NOTIFICATIONS_PER_DAY", 6))

    # LLM (optional) - used only for wording and ambiguous-case summaries
    llm_enabled: bool = field(default_factory=lambda: _bool("AGENTS_LLM_ENABLED", False))
    gemini_api_key: str = field(default_factory=lambda: os.getenv("GEMINI_API_KEY", ""))
    gemini_model: str = field(default_factory=lambda: _model("AGENTS_GEMINI_MODEL", "gemini-3.5-flash-lite"))

    # chat assistant: Gemini only works out what a sentence means (agents/llm/intent.py)
    assistant_llm: bool = field(default_factory=lambda: _bool("AGENTS_ASSISTANT_LLM", False))
    assistant_model: str = field(default_factory=lambda: _model("AGENTS_ASSISTANT_MODEL", "gemini-3.5-flash-lite"))
    assistant_per_minute: int = field(default_factory=lambda: _int("AGENTS_ASSISTANT_PER_MINUTE", 10))

    # API
    port: int = field(default_factory=lambda: _int("AGENTS_PORT", 5100))
    jwt_secret: str = field(default_factory=lambda: os.getenv("JWT_SECRET", ""))
    jwt_algorithm: str = field(default_factory=lambda: os.getenv("JWT_ALGORITHM", "HS512"))
    cors_origins: str = field(default_factory=lambda: os.getenv("AGENTS_CORS_ORIGINS", "*"))
    # local development only: allow API calls without a JWT (forced off for postgres)
    dev_auth_bypass: bool = field(default_factory=lambda: _bool("AGENTS_DEV_AUTH_BYPASS", False))

    @property
    def tz(self) -> timezone:
        return timezone(timedelta(minutes=self.tz_offset_minutes))

    @property
    def is_demo(self) -> bool:
        return self.data_source not in ("postgres", "supabase")

    @property
    def resolved_store_kind(self) -> str:
        if self.store_kind in ("memory", "sqlite", "postgres"):
            return self.store_kind
        return {"postgres": "postgres", "supabase": "sqlite"}.get(self.data_source, "memory")

    @property
    def emergency_set(self) -> set:
        return {x.strip().upper() for x in self.emergency_scenarios.split(",") if x.strip()}

    @property
    def digest_on(self) -> bool:
        """The L3 digest: on for real data unless AGENTS_L3_DIGEST=false; demo and tests keep direct delivery."""
        return self.l3_digest if self.l3_digest is not None else self.data_source != "demo"

    @property
    def data_source_explicit(self) -> bool:
        return "AGENTS_DATA_SOURCE" in os.environ

    @property
    def read_key(self) -> str:
        """The credential the agents read with: the read-only one when configured."""
        return self.supabase_read_key or self.supabase_key

    def problems(self) -> list:
        """Reasons the production service must not start (empty list = fine). Demo is never a silent default."""
        out = []
        if not self.data_source_explicit:
            out.append("AGENTS_DATA_SOURCE is not set. Set it to 'supabase' (real data). Demo mode is never "
                       "used unless AGENTS_DATA_SOURCE=demo is set on purpose.")
        elif self.data_source == "supabase":
            if not self.supabase_url:
                out.append("SUPABASE_URL is not set (required when AGENTS_DATA_SOURCE=supabase).")
            if not self.read_key:
                out.append("No Supabase key: set AGENTS_SUPABASE_READ_KEY (read-only role) or SUPABASE_SERVICE_KEY.")
        elif self.data_source == "postgres":
            if not self.db_url:
                out.append("AGENT_DB_URL is not set (required when AGENTS_DATA_SOURCE=postgres).")
        elif self.data_source != "demo":
            out.append(f"Unknown AGENTS_DATA_SOURCE {self.data_source!r}: use 'supabase'.")
        if not self.jwt_secret:
            out.append("JWT_SECRET is not set: the app login would be refused.")
        # 13 plan, section 5.2 step 6: learned values must never silently vanish on a restart
        if not self.is_demo and self.learning_apply and self.resolved_store_kind == "memory":
            out.append("LEARNING_APPLY is on but AGENTS_STORE=memory keeps nothing across a restart. Use "
                       "AGENTS_STORE=postgres (or sqlite), or set LEARNING_APPLY=false.")
        return out

    @property
    def auth_bypass(self) -> bool:
        return self.dev_auth_bypass and self.is_demo


settings = Settings()
