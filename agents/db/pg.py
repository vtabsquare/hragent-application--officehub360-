"""Tiny thread-safe Postgres helper (psycopg 3) with reconnect.

The agent layer runs a handful of small queries per tick, so a lock-guarded
pair of connections is plenty and avoids an extra pool dependency.
"""
from __future__ import annotations

import threading
from typing import Any, Dict, List, Optional, Sequence


class Pg:
    def __init__(self, dsn: str, application_name: str = "officehub-agents"):
        if not dsn:
            raise RuntimeError("AGENT_DB_URL is not set (required when AGENTS_DATA_SOURCE=postgres)")
        self._dsn = dsn
        self._app = application_name
        self._lock = threading.RLock()
        self._conn = None

    def _connect(self):
        import psycopg
        from psycopg.rows import dict_row

        self._conn = psycopg.connect(self._dsn, autocommit=True, row_factory=dict_row,
                                     application_name=self._app, connect_timeout=10)

    def _run(self, sql: str, params: Optional[Sequence[Any]] = None, fetch: bool = True):
        with self._lock:
            for attempt in (1, 2):
                try:
                    if self._conn is None or self._conn.closed:
                        self._connect()
                    with self._conn.cursor() as cur:
                        cur.execute(sql, params or ())
                        if fetch and cur.description:
                            return cur.fetchall()
                        return cur.rowcount
                except Exception as exc:  # reconnect once on connection-level errors
                    import psycopg

                    if attempt == 1 and isinstance(exc, (psycopg.OperationalError, psycopg.InterfaceError)):
                        try:
                            if self._conn is not None:
                                self._conn.close()
                        except Exception:
                            pass
                        self._conn = None
                        continue
                    raise

    def all(self, sql: str, params: Optional[Sequence[Any]] = None) -> List[Dict[str, Any]]:
        return self._run(sql, params) or []

    def one(self, sql: str, params: Optional[Sequence[Any]] = None) -> Optional[Dict[str, Any]]:
        rows = self._run(sql, params)
        return rows[0] if rows else None

    def execute(self, sql: str, params: Optional[Sequence[Any]] = None) -> int:
        return self._run(sql, params, fetch=False)
