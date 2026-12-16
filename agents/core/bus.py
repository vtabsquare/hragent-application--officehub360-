"""Agent base class, registry and the message router.

Agents never call each other's methods directly: every request goes through
Router.call(), which validates the capability, times it, and records the full
envelope in agents.agent_messages. That log is what the Operations Room
animates, and what makes every decision traceable.
"""
from __future__ import annotations

import threading
import time
from datetime import date, datetime
from decimal import Decimal
from typing import Any, Callable, Dict, List, Optional


def jsonable(v: Any) -> Any:
    if isinstance(v, datetime):
        return v.isoformat()
    if isinstance(v, date):
        return v.isoformat()
    if isinstance(v, Decimal):
        return float(v)
    if isinstance(v, dict):
        return {str(k): jsonable(x) for k, x in v.items()}
    if isinstance(v, (list, tuple, set)):
        return [jsonable(x) for x in v]
    return v


class AgentError(RuntimeError):
    pass


class Capability:
    def __init__(self, fn: Callable, description: str):
        self.fn = fn
        self.description = description


def capability(description: str):
    """Decorator marking an agent method as callable by other agents."""
    def wrap(fn):
        fn.__agent_capability__ = description
        return fn
    return wrap


class BaseAgent:
    key = "base"
    name = "Agent"
    role = ""
    icon = "fa-robot"
    color = "#6366f1"
    watches: List[str] = []

    def __init__(self, runtime: "Runtime"):
        self.rt = runtime
        self.caps: Dict[str, Capability] = {}
        for attr in dir(self):
            fn = getattr(self, attr, None)
            desc = getattr(fn, "__agent_capability__", None)
            if desc:
                self.caps[attr] = Capability(fn, desc)
        self._lock = threading.Lock()
        self.status = "idle"
        self.current_task: Optional[str] = None
        self.last_task: Optional[str] = None
        self.last_active: Optional[datetime] = None
        self.handled = 0
        self.errors = 0
        self.total_ms = 0
        self._depth = 0

    # ------------------------------------------------------------ messaging
    def ask(self, to: str, cap: str, payload: Optional[Dict[str, Any]] = None,
            workflow_id: Optional[str] = None, kind: str = "request") -> Any:
        return self.rt.router.call(self.key, to, cap, payload or {}, workflow_id, kind)

    def report(self, summary: str, payload: Optional[Dict[str, Any]] = None,
               workflow_id: Optional[str] = None, to: str = "supervisor") -> None:
        self.rt.router.report(self.key, to, summary, payload or {}, workflow_id)

    # ------------------------------------------------------------- runtime
    def _begin(self, task: str):
        with self._lock:
            self._depth += 1
            self.status = "working"
            self.current_task = task
            self.last_active = datetime.now(self.rt.settings.tz)

    def _end(self, ms: int, ok: bool):
        with self._lock:
            self._depth = max(0, self._depth - 1)
            self.handled += 1
            self.total_ms += ms
            if not ok:
                self.errors += 1
            self.last_task = self.current_task
            if self._depth == 0:
                self.status = "idle"
                self.current_task = None

    def describe(self) -> Dict[str, Any]:
        return {
            "key": self.key, "name": self.name, "role": self.role, "icon": self.icon, "color": self.color,
            "watches": self.watches,
            "capabilities": [{"name": n, "description": c.description} for n, c in sorted(self.caps.items())],
            "status": self.status, "current_task": self.current_task, "last_task": self.last_task,
            "last_active": self.last_active.isoformat() if self.last_active else None,
            "handled": self.handled, "errors": self.errors,
            "avg_ms": round(self.total_ms / self.handled, 1) if self.handled else 0,
        }


class Router:
    def __init__(self, runtime: "Runtime"):
        self.rt = runtime
        self.agents: Dict[str, BaseAgent] = {}

    def register(self, agent: BaseAgent):
        self.agents[agent.key] = agent

    def call(self, from_key: str, to_key: str, cap: str, payload: Dict[str, Any],
             workflow_id: Optional[str], kind: str = "request") -> Any:
        target = self.agents.get(to_key)
        if target is None or cap not in target.caps:
            raise AgentError(f"{to_key}.{cap} is not a registered capability")
        label = f"{cap}({_short(payload)})"
        target._begin(label)
        started = time.perf_counter()
        ok, err, reply = True, None, None
        try:
            reply = target.caps[cap].fn(workflow_id=workflow_id, **payload)
            return reply
        except Exception as exc:
            ok, err = False, f"{type(exc).__name__}: {exc}"
            raise
        finally:
            ms = int((time.perf_counter() - started) * 1000)
            target._end(ms, ok)
            try:
                self.rt.store.log_message({
                    "workflow_id": workflow_id, "from_agent": from_key, "to_agent": to_key, "kind": kind,
                    "capability": cap, "payload": jsonable(payload), "reply": jsonable(_trim(reply)),
                    "ok": ok, "error": err, "latency_ms": ms,
                })
            except Exception as log_exc:  # logging must never break a workflow
                print(f"[AGENTS] failed to log message: {log_exc}")

    def report(self, from_key: str, to_key: str, summary: str, payload: Dict[str, Any], workflow_id: Optional[str]):
        try:
            self.rt.store.log_message({
                "workflow_id": workflow_id, "from_agent": from_key, "to_agent": to_key, "kind": "report",
                "capability": summary, "payload": jsonable(payload), "reply": None, "ok": True, "latency_ms": 0,
            })
        except Exception as log_exc:
            print(f"[AGENTS] failed to log report: {log_exc}")


def _short(payload: Dict[str, Any]) -> str:
    parts = []
    for k, v in list(payload.items())[:2]:
        s = v.isoformat() if isinstance(v, (date, datetime)) else str(v)
        parts.append(s if len(s) < 24 else s[:21] + "...")
    return ", ".join(parts)


def _trim(reply: Any, max_items: int = 25) -> Any:
    if isinstance(reply, list) and len(reply) > max_items:
        return reply[:max_items] + [f"... {len(reply) - max_items} more"]
    return reply
