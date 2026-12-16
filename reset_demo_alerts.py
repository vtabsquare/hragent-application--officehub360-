"""Clean slate for a demo: clears the alerts and cases the agents remember, so every check raises its alerts again.

    python reset_demo_alerts.py     (stop the agents service first, start it again afterwards)

Only the agents' own local memory file is touched, and it is copied to agents/data/backups first. The portal's
data and the live agents database are never opened. Switches, settings, learned rules and the audit history stay.
"""
import os
import socket
import sqlite3
import sys
from datetime import datetime

ROOT = os.path.dirname(os.path.abspath(__file__))
FILE = os.path.abspath(sys.argv[1]) if len(sys.argv) > 1 else os.path.join(ROOT, "agents", "data", "agents_memory.sqlite3")
CLEAR = ("wf", "step", "notif", "msg", "expo", "outcome")


def main():
    if len(sys.argv) < 2:
        with socket.socket() as s:
            s.settimeout(1)
            if s.connect_ex(("127.0.0.1", int(os.getenv("AGENTS_PORT", "5100")))) == 0:
                sys.exit("The agents service is still running. Stop it first, then run this again. Nothing was changed.")
    if not os.path.isfile(FILE):
        sys.exit(f"No memory file at {FILE}. Nothing was changed.")
    folder = os.path.join(os.path.dirname(FILE), "backups")
    os.makedirs(folder, exist_ok=True)
    copy = os.path.join(folder, f"agents_memory-before-demo-{datetime.now():%Y%m%d-%H%M%S}.sqlite3")
    db, out = sqlite3.connect(FILE), sqlite3.connect(copy)
    try:
        db.backup(out)
        if out.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
            sys.exit("The backup could not be verified. Nothing was changed.")
        with db:
            marks = ",".join("?" * len(CLEAR))
            alerts = db.execute("SELECT count(*) FROM docs WHERE kind='notif'").fetchone()[0]
            cases = db.execute("SELECT count(*) FROM docs WHERE kind='wf'").fetchone()[0]
            db.execute(f"DELETE FROM docs WHERE kind IN ({marks})", CLEAR)
            db.execute("DELETE FROM docs WHERE kind='policy' AND key IN ('digest.cases','digest.fingerprints')")
            db.execute("DELETE FROM experiences WHERE workflow_id LIKE 'WF-%'")  # learned history ("BF-") stays
    finally:
        out.close()
        db.close()
    print(f"Cleared {alerts} alerts and {cases} cases. Backup: {copy}")
    print("Now start the agents service. The first alerts appear within a minute or two.")


if __name__ == "__main__":
    main()
