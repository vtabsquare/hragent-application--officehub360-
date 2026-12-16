"""Real-data dry run for the 11-plan checks (plan section 9, step 2).

    python -m agents.dry_run            every new check, counts only
    python -m agents.dry_run H9 S4      just these

Reads the real Supabase data with GET requests only (and the app feed, if configured), runs each detector
once, and prints how many cases it would open. Nothing is delivered, nothing is stored: the engine runs
on an in-memory store with shadow mode forced on. No names are printed; use --sample to see one
case title per check, which can contain a name, so share that output only with HR or L3.
"""
from __future__ import annotations

import os
import sys
from datetime import datetime


def main(argv) -> int:
    os.environ["AGENTS_DATA_SOURCE"] = "supabase"
    os.environ["AGENTS_SHADOW_MODE"] = "true"
    os.environ["AGENTS_EMAIL_ENABLED"] = "false"
    os.environ["AGENTS_STORE"] = "memory"
    try:  # the same connection settings start_agents.py uses, from the backend's env file
        from dotenv import dotenv_values

        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        for name in ("id.env.local", "id.env", ".env"):
            values = dotenv_values(os.path.join(root, "backend", name))
            for key in ("SUPABASE_URL", "SUPABASE_SERVICE_KEY", "AGENTS_SUPABASE_READ_KEY"):
                if values.get(key):
                    os.environ.setdefault(key, values[key])
    except ImportError:
        pass
    from .config import Settings
    from .core.runtime import Runtime
    from .db.store import MemoryStore
    from .scenarios.coverage import COVERAGE
    from .scenarios.extended import Env

    sample = "--sample" in argv
    wanted = {a.upper() for a in argv if not a.startswith("--")}
    s = Settings()
    s.global_shadow, s.email_enabled, s.socket_server_url = True, False, ""
    rt = Runtime(settings=s, store=MemoryStore())
    now = datetime.now(s.tz)
    env = Env(rt.supervisor, now.date(), now)
    print(f"Dry run {now:%Y-%m-%d %H:%M} - read-only, nothing delivered or stored. App feed: "
          f"{'on' if rt.feed else 'off'}. Location checks: {'on' if s.location_checks else 'off'}.\n")
    print(f"{'ID':6} {'cases':>5}  name / note")
    failures = 0
    for spec in COVERAGE:
        if wanted and spec["id"] not in wanted:
            continue
        sc = rt.supervisor.scenarios.get(spec["id"])
        if sc is not None and sc.unavailable:
            print(f"{spec['id']:6} {'-':>5}  {spec['name']}  [cannot run: {sc.unavailable[:80]}]")
            continue
        try:
            cases = spec["fn"](env, rt.scenario_settings(spec["id"]))
        except Exception as exc:  # report and carry on: one broken check must not hide the rest
            failures += 1
            print(f"{spec['id']:6} {'ERR':>5}  {spec['name']}  [{type(exc).__name__}: {exc}]")
            continue
        line = f"{spec['id']:6} {len(cases):>5}  {spec['name']}"
        if sample and cases:
            line += f"\n{'':14}e.g. {cases[0]['context'].get('title')}"
        print(line)
    print("\nEvery new check is off until an L3 switches it on in the Operations Room.")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
