"""Start for the agent service: real Supabase data, read only, in-app notifications only.

    python start_agents.py            production: reads the real Supabase data, GETs only, delivers in-app
                                      notifications to the people each check is meant for. Email stays off.
    python start_agents.py --now      same, and run the once-a-day checks immediately
    python start_agents.py --demo     development only: a made-up organisation (never used by default)

To watch without delivering anything, set AGENTS_SHADOW_MODE=true before starting.
The service stops with the reason if Supabase is not configured: it never falls back to demo data.
"""
import os
import runpy
import socket
import sys

from dotenv import dotenv_values

ROOT = os.path.dirname(os.path.abspath(__file__))
PORT = int(os.getenv("AGENTS_PORT", "5100"))
ARGS = sys.argv[1:]
DEMO = "--demo" in ARGS

if not DEMO:
    # Real data over the app's own Supabase web API, using GET requests only.
    os.environ["AGENTS_DATA_SOURCE"] = "supabase"
    os.environ.setdefault("AGENTS_SHADOW_MODE", "false")   # live: people receive the in-app notifications
    os.environ["AGENTS_EMAIL_ENABLED"] = "false"            # in-app only
    os.environ.setdefault("AGENTS_TICK_SECONDS", "60")
    if "--now" in ARGS:
        os.environ["AGENTS_RUN_NOW"] = "true"

for name in ("id.env.local", "id.env", ".env"):
    values = dotenv_values(os.path.join(ROOT, "backend", name))
    for key in ("JWT_SECRET", "JWT_ALGORITHM") + (() if DEMO else ("SUPABASE_URL", "SUPABASE_SERVICE_KEY",
                                                                     "AGENTS_SUPABASE_READ_KEY")):
        if values.get(key):
            os.environ.setdefault(key, values[key])

if not os.getenv("JWT_SECRET"):
    sys.exit("JWT_SECRET not found in the backend env file: the app login would be refused.")

if not DEMO and not (os.getenv("SUPABASE_URL") and (os.getenv("AGENTS_SUPABASE_READ_KEY") or os.getenv("SUPABASE_SERVICE_KEY"))):
    sys.exit("Supabase is not configured: SUPABASE_URL and a key (AGENTS_SUPABASE_READ_KEY, or SUPABASE_SERVICE_KEY) "
             "were not found. The agents do not fall back to demo data.")

# Windows lets a second server bind the same port, so the old one could keep answering.
with socket.socket() as probe:
    if probe.connect_ex(("127.0.0.1", PORT)) == 0:
        sys.exit(f"Port {PORT} is already in use. Stop the running agent service (Ctrl+C in its terminal) first.")

sys.path.insert(0, ROOT)
runpy.run_module("agents.main", run_name="__main__", alter_sys=True)
