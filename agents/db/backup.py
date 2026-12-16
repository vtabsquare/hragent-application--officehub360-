"""Backups of the agents' own memory (the SQLite file). The app's database is never involved.

The memory holds cases, experiences, button presses, playbook entries and the audit trail, so losing it
means losing what the agents have learned. A backup is a consistent copy made with SQLite's own online
backup (safe while the service runs), checked with an integrity test, kept as the newest N files.

    python -m agents.db.backup               make a backup now
    python -m agents.db.backup --list        show the backups
    python -m agents.db.backup --verify FILE integrity-check a backup

Restore: stop the service, copy the chosen backup over agents/data/agents_memory.sqlite3 (delete any
-wal / -shm files next to it), start the service.
"""
from __future__ import annotations

import glob
import os
import sqlite3
import sys
import time
from datetime import datetime
from typing import Any, Dict, List, Optional

PREFIX = "agents_memory-"
SUFFIX = ".sqlite3"


def list_backups(dest_dir: str) -> List[str]:
    return sorted(glob.glob(os.path.join(dest_dir, f"{PREFIX}*{SUFFIX}")))


def verify(path: str) -> bool:
    """True when SQLite finds nothing wrong with the file."""
    db = sqlite3.connect(path)
    try:
        return db.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
    finally:
        db.close()


def make_backup(src: str, dest_dir: str, keep: int = 14, now: Optional[datetime] = None) -> Dict[str, Any]:
    """Copy `src` into `dest_dir`, verify the copy, keep the newest `keep` files. Never touches `src`."""
    if not os.path.exists(src):
        return {"ok": False, "error": "no memory file yet"}
    os.makedirs(dest_dir, exist_ok=True)
    stamp = (now or datetime.now()).strftime("%Y%m%d-%H%M%S")
    dest = os.path.join(dest_dir, f"{PREFIX}{stamp}{SUFFIX}")
    tmp = dest + ".partial"
    source, target = sqlite3.connect(src), sqlite3.connect(tmp)
    try:
        source.backup(target)
    finally:
        target.close()
        source.close()
    if not verify(tmp):
        os.remove(tmp)
        return {"ok": False, "error": "the copy failed its integrity check and was discarded"}
    os.replace(tmp, dest)
    for old in list_backups(dest_dir)[:-max(1, int(keep))]:
        try:
            os.remove(old)
        except OSError:
            pass
    return {"ok": True, "file": dest, "bytes": os.path.getsize(dest), "kept": len(list_backups(dest_dir))}


def due(dest_dir: str, every_hours: float) -> bool:
    """No backup yet, or the newest one is older than `every_hours`."""
    files = list_backups(dest_dir)
    return not files or time.time() - os.path.getmtime(files[-1]) >= every_hours * 3600


def status(dest_dir: str) -> Dict[str, Any]:
    files = list_backups(dest_dir)
    return {"count": len(files), "newest": os.path.basename(files[-1]) if files else None,
            "newest_age_hours": round((time.time() - os.path.getmtime(files[-1])) / 3600, 1) if files else None}


def _main(argv: List[str]) -> int:
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
    from ..config import Settings

    s = Settings()
    if "--list" in argv:
        for f in list_backups(s.backup_dir):
            print(f"{os.path.basename(f)}  {os.path.getsize(f)} bytes")
        return 0
    if "--verify" in argv:
        f = argv[argv.index("--verify") + 1]
        ok = verify(f)
        print(f"{f}: {'OK' if ok else 'DAMAGED'}")
        return 0 if ok else 1
    res = make_backup(s.store_path, s.backup_dir, s.backup_keep)
    print(res)
    return 0 if res["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(_main(sys.argv[1:]))
