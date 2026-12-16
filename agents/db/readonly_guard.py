"""What kind of database credential are the agents reading with?

The agents only ever send GET requests (db/supabase_repo.py has no other call), but a privileged key could
write if some other code ever tried. The real boundary is the database: a key whose role has SELECT only.
This module looks at the key (never prints it) and tells which kind it is, so the service can warn about,
or refuse to start with, a privileged key. Nothing here talks to the network.
"""
from __future__ import annotations

import base64
import json
from typing import Any, Dict

#: Supabase / Postgres roles that bypass row-level security or can write everywhere
PRIVILEGED_ROLES = {"service_role", "supabase_admin", "postgres", "authenticator"}


def key_role(key: str) -> str:
    """The `role` claim of a Supabase JWT key ('' when the key is not a JWT). The key itself is never returned."""
    try:
        payload = key.split(".")[1]
        payload += "=" * (-len(payload) % 4)
        return str(json.loads(base64.urlsafe_b64decode(payload)).get("role") or "")
    except Exception:
        return ""


def describe(key: str, using_read_key: bool) -> Dict[str, Any]:
    """Facts for the health endpoint and startup log: role, whether it is privileged, which setting supplied it."""
    role = key_role(key)
    privileged = role in PRIVILEGED_ROLES or not role  # an unreadable key is treated as privileged
    return {
        "role": role or "unknown",
        "privileged": privileged,
        "read_only_key_configured": bool(using_read_key),
        "database_enforced_read_only": bool(using_read_key) and not privileged,
        "boundary": ("database role with SELECT only" if using_read_key and not privileged
                     else "code only: the agents send GET requests, but this key could write if code ever tried"),
    }


def refusal(settings) -> str:
    """A reason to refuse to start, or '' when startup may go on."""
    if settings.data_source != "supabase" or not settings.require_readonly_key:
        return ""
    info = describe(settings.read_key, bool(settings.supabase_read_key))
    if info["privileged"]:
        return ("AGENTS_REQUIRE_READONLY_KEY is on, but the Supabase key in use is a privileged one "
                f"(role: {info['role']}). Create the read-only role (agents/db/migrations/006_supabase_readonly_role.sql) "
                "and set AGENTS_SUPABASE_READ_KEY.")
    return ""
