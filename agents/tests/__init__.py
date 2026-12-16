"""Tests never touch a real store: agents/.env names the live agents database, so it is overridden here.

This runs before any test module loads agents.config, and load_dotenv does not replace values that are already set.
"""
import os
import sys

if "agents.config" in sys.modules:
    raise RuntimeError("agents.config was loaded before agents.tests, so the tests could reach the live agents database")
os.environ["AGENTS_STORE"] = "memory"
os.environ["AGENT_DB_URL"] = ""
