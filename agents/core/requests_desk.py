"""Request and approval desk (15 plan, 4.4): new tasks and more time.

An employee asks, their reporting manager decides, and only an approval changes anything. The change is made by
the portal's own task functions, called over HTTP with the approver's sign-in; the agents' database access stays
read-only. Requests live in the agents' own memory as workflows, so no portal table is added or altered.

PENDING -> SAVING -> DONE | back to PENDING (nothing was saved, try again)
PENDING -> REJECTED | CANCELLED
TOLD: "I'm blocked" on a task. Nothing to decide; the manager is told.

No answer within one working day: one reminder, and after another working day the admins are asked too.

Once only: one caller can move a request to SAVING, and every task carries the request's reference in its
description, so a second attempt after a lost reply finds the task instead of creating another.
"""
from __future__ import annotations

import re
import threading
import uuid
from datetime import date, datetime, timedelta
from typing import Any, Dict, List, Optional

import requests as http

SID = "REQ-01"
PREFIX = "WF-REQ-"
PRIORITIES = ("Low", "Medium", "High")
TYPES = ("Task", "Bug")
CLOSED = {"done", "completed", "closed", "cancelled", "canceled", "inactive", "deleted"}
GONE_PROJECT = re.compile(r"^(cancel|complet|closed|inactive|deleted)", re.I)
SAVING_LIMIT = timedelta(minutes=3)  # a save that never reported back (service restarted) may be tried again
KEEP_DAYS = 14
MAX_ITEMS = 10
ADMIN_LEVELS = ("L3", "L5")
EDITABLE = {"new": ("name", "description", "type", "priority", "start_date", "start_time", "due_date", "due_time"),
            "time": ("due_date",)}


class Refused(Exception):
    """A reason the person can act on. status is the HTTP status."""

    def __init__(self, message: str, status: int = 400):
        super().__init__(message)
        self.status = status


def norm(v: Any) -> str:
    return re.sub(r"^EMP-(\d+)$", r"EMP\1", str(v or "").strip().upper())


def _day(v: Any, what: str) -> date:
    try:
        return date.fromisoformat(str(v or "")[:10])
    except ValueError:
        raise Refused(f"Please choose a valid {what}.")


def _time(v: Any, what: str) -> str:
    s = str(v or "").strip()[:5]
    if s and not re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", s):
        raise Refused(f"Please choose a valid {what}.")
    return s


def _nice(v: Any) -> str:
    d = date.fromisoformat(str(v)[:10])
    return f"{d:%a} {d.day} {d:%b %Y}"


class Portal:
    """The portal's own task functions, called as the signed-in person."""

    def __init__(self, base: str, authorization: str = ""):
        self.base = base.rstrip("/")
        self.headers = {"Authorization": authorization} if authorization else {}

    def _call(self, method: str, path: str, body: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        try:
            r = http.request(method, f"{self.base}/api{path}", json=body, headers=self.headers, timeout=45)
        except http.RequestException:
            raise RuntimeError("the portal didn’t answer. Please try again in a moment")
        try:
            data = r.json()
        except ValueError:
            data = {}
        if not r.ok or data.get("success") is False:
            raise RuntimeError(str(data.get("error") or f"the portal answered {r.status_code}")[:200])
        return data

    def boards(self, project: str) -> List[Dict[str, Any]]:
        return self._call("GET", f"/projects/{http.utils.quote(project, safe='')}/boards").get("boards") or []

    def tasks(self, project: str) -> List[Dict[str, Any]]:
        return self._call("GET", f"/projects/{http.utils.quote(project, safe='')}/tasks").get("tasks") or []

    def task(self, guid: str) -> Dict[str, Any]:
        return self._call("GET", f"/tasks/{http.utils.quote(guid, safe='')}").get("task") or {}

    def create(self, project: str, body: Dict[str, Any]) -> None:
        self._call("POST", f"/projects/{http.utils.quote(project, safe='')}/tasks", body)

    def update(self, guid: str, body: Dict[str, Any]) -> None:
        self._call("PATCH", f"/tasks/{http.utils.quote(guid, safe='')}", body)


class RequestDesk:
    def __init__(self, rt, portal_for=None):
        self.rt = rt
        self.portal_for = portal_for or (lambda auth: Portal(rt.settings.portal_api_url, auth))
        self._lock = threading.Lock()

    # ------------------------------------------------------------- people
    def _people(self) -> Dict[str, Dict[str, Any]]:
        return {norm(p["employee_id"]): p for p in self.rt.repo.employees() if p.get("active", True)}

    def _name(self, emp: str) -> str:
        return (self._people().get(emp) or {}).get("name") or emp

    def _away(self, emp: str, day: date) -> bool:
        return any(norm(lv["employee_id"]) == emp and lv.get("status") == "approved"
                   and "half" not in str(lv.get("day_duration") or "").lower()
                   for lv in self.rt.repo.leaves_overlapping(day, day))

    def _admins(self, people) -> List[str]:
        return sorted(norm(e) for e, a in self.rt.repo.access_levels().items()
                      if a["level"] in ADMIN_LEVELS and a.get("status") != "inactive" and norm(e) in people)

    def _bosses(self, emp: str, people) -> List[str]:
        own = {norm(k): v for k, v in self.rt.repo.managers().items()}.get(emp) or []
        return list(dict.fromkeys(norm(m) for m in own if norm(m) in people and norm(m) != emp))

    def approvers(self, emp: str) -> List[str]:
        """Who is asked now: the reporting manager; when away, the manager above; with nobody left, the admins."""
        people, today = self._people(), self.rt.now().date()
        level, seen = self._bosses(emp, people), {emp}
        while level:
            here = [m for m in level if not self._away(m, today)]
            if here:
                return here
            seen.update(level)
            level = [b for m in level for b in self._bosses(m, people) if b not in seen]
        return [a for a in self._admins(people) if a != emp]

    def may_decide(self, user: Dict[str, Any], emp: str) -> bool:
        """The reporting manager, anyone above them, whoever is standing in, or an L3 admin. Never the person asking."""
        me = norm(user["employee_id"])
        if me == emp:
            return False
        if user.get("is_admin") and user.get("level") != "L4":
            return True
        people, seen, level = self._people(), {emp}, [emp]
        while level:
            level = [b for m in level for b in self._bosses(m, people) if b not in seen]
            if me in level:
                return True
            seen.update(level)
        return False

    # ---------------------------------------------------- choices and facts
    def _works(self, emp: str, day: date) -> bool:
        return (self.rt.repo.shift_book().for_employee(emp).is_working_day(day)
                and not self.rt.repo.holiday_on(day) and not self._away(emp, day))

    def _next_days(self, emp: str, after: date, counts) -> List[date]:
        """The 1st, 3rd ... working day after a date: Sundays, holidays and approved leave are skipped."""
        out, day, n = [], after, 0
        for _ in range(120):
            day += timedelta(days=1)
            if self._works(emp, day):
                n += 1
                if n in counts:
                    out.append(day)
                if n >= max(counts):
                    break
        return out

    def _projects(self, emp: str) -> List[Dict[str, Any]]:
        ids = {str(t.get("project_id")) for t in self._open(emp) if t.get("project_id")}
        reader = getattr(self.rt.repo, "contributors", None)  # the demo data has no contributor table
        ids |= {str(c["project_id"]) for c in (reader() if callable(reader) else []) if norm(c["employee_id"]) == emp}
        return sorted(({"id": p["project_id"], "name": p.get("name") or p["project_id"], "end_date": p.get("end_date")}
                       for p in self.rt.repo.projects()
                       if str(p["project_id"]) in ids and not GONE_PROJECT.match(str(p.get("status") or ""))),
                      key=lambda p: p["name"].lower())

    def _open(self, emp: str) -> List[Dict[str, Any]]:
        return [t for t in self.rt.repo.all_open_tasks()
                if emp in [norm(a) for a in (t.get("assignee_ids") or [t.get("assignee_id")])]]

    def options(self, emp: str) -> Dict[str, Any]:
        emp, now = norm(emp), self.rt.now()
        shift = self.rt.repo.shift_book().for_employee(emp)
        today = now.date()
        start = today if self._works(emp, today) and now < shift.end_at(today, self.rt.settings.tz) \
            else (self._next_days(emp, today, (1,)) or [today + timedelta(days=1)])[0]
        soon = (now + timedelta(minutes=30 - now.minute % 30)).strftime("%H:%M")  # the next half hour
        begins = shift.start_at(start, self.rt.settings.tz).strftime("%H:%M")
        who = self.approvers(emp)
        return {"projects": self._projects(emp), "start_date": start,
                "start_time": max(soon, begins) if start == today else begins,
                "due_time": shift.end_at(start, self.rt.settings.tz).strftime("%H:%M"),
                "due_dates": self._next_days(emp, start, (2, 4, 9)),      # about 3 days, a week, two weeks of work
                "more_dates": self._next_days(emp, today, (1, 3, 5)),
                "approvers": [self._name(a) for a in who], "open_tasks": len(self._open(emp))}

    def boards(self, user: Dict[str, Any], project: str, auth: str) -> List[Dict[str, str]]:
        if project not in {p["id"] for p in self._projects(norm(user["employee_id"]))}:
            raise Refused("That project isn’t one of yours.", 403)
        return [{"id": b["board_id"], "name": b.get("board_name") or b["board_id"]}
                for b in self.portal_for(auth).boards(project) if b.get("board_id")]

    def _facts(self, wf: Dict[str, Any]) -> List[Dict[str, str]]:
        """What the manager needs to decide, from the records as they are now."""
        c, emp = wf["context"], norm(wf["employee_id"])
        d, today = c["draft"], self.rt.now().date()
        due = date.fromisoformat(d["due_date"])
        mine = self._open(emp)
        late = sum(1 for t in mine if t.get("due_date") and t["due_date"] < today)
        facts = [{"label": "Their open tasks", "value": f"{len(mine)}" + (f", {late} overdue" if late else "")}]
        if c["kind"] == "time":
            n = self.times_extended(d["task_guid"])
            facts.insert(0, {"label": "Already extended", "value": "Not before" if not n else "Once" if n == 1 else f"{n} times"})
            others = sorted((t for t in mine if t.get("task_id") != d.get("task_id")), key=lambda t: str(t.get("due_date") or "9999"))
            if others:
                facts.append({"label": "Other open tasks", "value": "; ".join(
                    self.label(t) + (f" (due {_nice(t['due_date'])})" if t.get("due_date") else "") for t in others[:4])
                    + (f" and {len(others) - 4} more" if len(others) > 4 else "")})
        away = [lv for lv in self.rt.repo.leaves_overlapping(today, due)
                if norm(lv["employee_id"]) == emp and lv.get("status") == "approved"]
        if away:
            facts.append({"label": "On leave before then", "value": ", ".join(_nice(lv["start_date"]) for lv in away[:3])})
        ends = next((p.get("end_date") for p in self.rt.repo.projects() if p["project_id"] == d["project_id"]), None)
        if ends and due > date.fromisoformat(str(ends)[:10]):
            facts.append({"label": "Please check", "value": f"Due after the project ends ({_nice(ends)})"})
        return facts

    # --------------------------------------------------------- validation
    def _checked(self, kind: str, d: Dict[str, Any], *, new: bool) -> Dict[str, Any]:
        today = self.rt.now().date()
        out = dict(d)
        due = _day(d.get("due_date"), "due date")
        if due < today:
            raise Refused("The due date can’t be in the past.")
        out["due_date"] = due.isoformat()
        if kind == "time":
            old = d.get("old_due_date")
            if old and due <= date.fromisoformat(old):
                raise Refused(f"The new date must be later than the current one, {_nice(old)}.")
            return out
        out["name"] = re.sub(r"\s+", " ", str(d.get("name") or "")).strip()
        if not 3 <= len(out["name"]) <= 150:
            raise Refused("Please give the task a name between 3 and 150 characters.")
        out["description"] = str(d.get("description") or "").strip()[:1000]
        for key, allowed, fallback in (("priority", PRIORITIES, "Medium"), ("type", TYPES, "Task")):
            out[key] = d.get(key) or fallback
            if out[key] not in allowed:
                raise Refused(f"The {key} must be one of {', '.join(allowed)}.")
        start = _day(d.get("start_date"), "start date")
        if new and start < today:
            raise Refused("The start date can’t be in the past.")
        if due < start:
            raise Refused("The due date can’t be before the start date.")
        out["start_date"] = start.isoformat()
        out["start_time"], out["due_time"] = _time(d.get("start_time"), "start time"), _time(d.get("due_time"), "end time")
        if due == start and out["start_time"] and out["due_time"] and out["due_time"] <= out["start_time"]:
            raise Refused("The end time must be after the start time.")
        return out

    @staticmethod
    def label(d: Dict[str, Any]) -> str:
        """TASK042 Payroll export. A task without a number shows its name only."""
        tid, name = str(d.get("task_id") or "").strip(), str(d.get("name") or "").strip()
        return f"{tid} {name}" if tid and name and tid != name else name or tid

    def _history(self, days: int = 365) -> List[Dict[str, Any]]:
        today = self.rt.now().date()
        return self.rt.store.workflows_in_range(today - timedelta(days=days), today, scenario_id=SID, limit=2000)

    def times_extended(self, guid: str) -> int:
        return sum(1 for wf in self._history() if wf["state"] == "DONE" and wf["context"].get("kind") == "time"
                   and wf["context"]["draft"].get("task_guid") == guid)

    def _task_of(self, portal, guid: str, emp: str) -> Dict[str, Any]:
        t = portal.task(guid)
        assigned = str(t.get("assigned_to") or "")
        mine = emp in {norm(x) for x in re.findall(r"EMP-?\d+", assigned, re.I)} or (
            not re.search(r"EMP-?\d+", assigned, re.I) and self._name(emp).lower() in assigned.lower())
        if not t or not mine:
            raise Refused("That task isn’t assigned to this person any more.", 409)
        if str(t.get("task_status") or "").strip().lower() in CLOSED:
            raise Refused("That task is already closed.", 409)
        return t

    # -------------------------------------------------------------- asking
    def create(self, user: Dict[str, Any], body: Dict[str, Any], auth: str) -> Dict[str, Any]:
        emp = norm(user["employee_id"])
        kind = body.get("kind")
        if user.get("level") == "L5":
            raise Refused("Full-access admins don't have tasks of their own, so there is nothing to ask for.", 403)
        if kind == "blocked":
            return self._blocked(user, body, auth)
        if kind == "time" and isinstance(body.get("items"), list):
            return self._several(user, body, auth)
        if kind not in EDITABLE:
            raise Refused("Unknown request.")
        portal = self.portal_for(auth)
        reason = str(body.get("reason") or "").strip()[:500]
        if kind == "new":
            d = {k: body.get(k) for k in EDITABLE["new"]}
            project = next((p for p in self._projects(emp) if p["id"] == body.get("project_id")), None)
            if not project:
                raise Refused("Please choose one of your own projects.")
            boards = portal.boards(project["id"])
            board = next((b for b in boards if b.get("board_id") == body.get("board_id")), None)
            if boards and not board:
                raise Refused("Please choose a board in that project.")
            d.update(project_id=project["id"], project_name=project["name"],
                     board_id=(board or {}).get("board_id") or "",
                     board_name=(board or {}).get("board_name") or (board or {}).get("board_id") or "",
                     about=str(body.get("about") or "").strip()[:200])
        else:
            t = self._task_of(portal, str(body.get("task_guid") or ""), emp)
            row = next((x for x in self._open(emp) if x.get("task_id") == t.get("task_id")), {})
            d = {"task_guid": str(body["task_guid"]), "task_id": t.get("task_id"), "name": t.get("task_name") or t.get("task_id"),
                 "project_id": row.get("project_id") or "", "project_name": "",
                 "old_due_date": str(t.get("due_date") or "")[:10], "due_date": body.get("due_date")}
            d["project_name"] = next((p["name"] for p in self._projects(emp) if p["id"] == d["project_id"]), d["project_id"])
            if not reason:
                raise Refused("Please say why you need more time.")
        d = self._checked(kind, d, new=True)
        who = self.approvers(emp)
        if not who:
            raise Refused("There is nobody set up to approve this for you. Please ask an admin to set your reporting manager.", 409)
        same = (kind, d.get("task_guid") or d["project_id"], d["name"].lower() if kind == "new" else "")
        ref = f"REQ-{uuid.uuid4().hex[:8].upper()}"
        wf_id = f"{PREFIX}{ref[4:]}"
        with self._lock:
            for wf in self._waiting():
                o = wf["context"]
                if norm(wf["employee_id"]) == emp and (o["kind"], o["draft"].get("task_guid") or o["draft"]["project_id"],
                                                       o["draft"]["name"].lower() if o["kind"] == "new" else "") == same:
                    raise Refused("You already asked for this, and it is still waiting for a decision.", 409)
            now = self.rt.now()
            self.rt.store.create_workflow({
                "workflow_id": wf_id, "scenario_id": SID, "employee_id": emp, "business_date": now.date(),
                "state": "PENDING", "shadow": False, "drill": False, "next_action_at": None, "idempotency_key": f"{SID}:{ref}",
                "context": {"kind": kind, "ref": ref, "draft": d, "reason": reason, "employee_name": self._name(emp),
                            "approver_ids": who, "asked_at": now.isoformat()}})
        self._step(wf_id, None, "PENDING", f"{self._name(emp)} asked for {'a new task' if kind == 'new' else 'more time'}: {self.label(d)}")
        self._tell(wf_id, who, "asked", "info", f"{self._name(emp)} is asking for {'a new task' if kind == 'new' else 'more time'}",
                   self.label(d))
        return self.view(self.rt.store.get_workflow(wf_id), user)

    def _several(self, user, body, auth) -> Dict[str, Any]:
        """More time for several tasks with one reason. Each becomes its own request, so each is decided separately."""
        items = [i for i in body["items"] if isinstance(i, dict)][:MAX_ITEMS]
        if not items:
            raise Refused("Choose at least one task.")
        sent, failed = [], []
        names = {str(t.get("guid") or ""): self.label(t) for t in self._open(norm(user["employee_id"]))}
        for i in items:
            try:
                sent.append(self.create(user, {"kind": "time", "task_guid": i.get("task_guid"), "due_date": i.get("due_date"),
                                               "reason": body.get("reason")}, auth))
            except (Refused, RuntimeError) as exc:
                failed.append({"task_guid": i.get("task_guid"), "name": names.get(str(i.get("task_guid"))), "error": str(exc)})
        return {"sent": sent, "failed": failed}

    def _blocked(self, user, body, auth) -> Dict[str, Any]:
        emp = norm(user["employee_id"])
        t = self._task_of(self.portal_for(auth), str(body.get("task_guid") or ""), emp)
        colleague, reason = norm(body.get("colleague")), str(body.get("reason") or "").strip()[:500]
        if colleague and (colleague == emp or colleague not in self._people()):
            raise Refused("Please choose a colleague from the list.")
        if not colleague and not reason:
            raise Refused("Choose a colleague or write what is needed.")
        who = self.approvers(emp)
        if not who:
            raise Refused("There is nobody set up to help you with this. Please ask an admin to set your reporting manager.", 409)
        d = {"task_guid": str(body["task_guid"]), "task_id": t.get("task_id"), "name": t.get("task_name") or t.get("task_id"),
             "due_date": str(t.get("due_date") or "")[:10], "project_id": t.get("project_id") or ""}
        now, ref = self.rt.now(), f"REQ-{uuid.uuid4().hex[:8].upper()}"
        wf_id = f"{PREFIX}{ref[4:]}"
        self.rt.store.create_workflow({
            "workflow_id": wf_id, "scenario_id": SID, "employee_id": emp, "business_date": now.date(), "state": "TOLD",
            "shadow": False, "drill": False, "next_action_at": None, "idempotency_key": f"{SID}:{ref}",
            "context": {"kind": "blocked", "ref": ref, "draft": d, "reason": reason, "colleague_id": colleague or None,
                        "employee_name": self._name(emp), "approver_ids": who, "asked_at": now.isoformat(), "seen": True}})
        self.rt.store.update_workflow(wf_id, status="closed", outcome="TOLD", closed_at=now)
        what = " ".join(x for x in (colleague and f"Waiting for {self._name(colleague)} ({colleague}).", reason) if x)
        self._step(wf_id, None, "TOLD", f"{self._name(emp)} is blocked on {self.label(d)}")
        self._tell(wf_id, who, "blocked", "warning", f"{self._name(emp)} is blocked on {self.label(d)}", what)
        return self.view(self.rt.store.get_workflow(wf_id), user)

    # ------------------------------------------------------------ waiting too long
    def chase(self) -> int:
        """Called every round: one reminder after a working day without an answer, then the admins are asked too."""
        done, now = 0, self.rt.now()
        if not self._lock.acquire(blocking=False):
            return 0
        try:
            for wf in self._waiting():
                c, emp = wf["context"], norm(wf["employee_id"])
                if c.get("escalated_at"):
                    continue
                since = datetime.fromisoformat(c.get("reminded_at") or c["asked_at"])
                people = self._people()
                admins = [a for a in self._admins(people) if a != emp]
                who = self.approvers(emp)
                nxt = self._next_days((who or [emp])[0], since.date(), (1,))
                if not nxt or now < datetime.combine(nxt[0], since.timetz()):
                    continue
                title = f"{c['employee_name']} is still waiting for an answer"
                body = f"{'A new task' if c['kind'] == 'new' else 'More time'}: {self.label(c['draft'])}"
                if not c.get("reminded_at") and who and set(who) - set(admins):
                    self._save(wf, wf["state"], {"reminded_at": now.isoformat()}, f"Reminded {', '.join(self._name(a) for a in who)}")
                    self._tell(wf["workflow_id"], who, "reminder", "warning", title, body)
                else:
                    self._save(wf, wf["state"], {"reminded_at": c.get("reminded_at") or now.isoformat(), "escalated_at": now.isoformat()},
                               "No answer yet, so the admins are asked too")
                    self._tell(wf["workflow_id"], admins, "escalated", "warning", title, body)
                done += 1
        finally:
            self._lock.release()
        return done

    def cancel(self, user: Dict[str, Any], wf_id: str) -> Dict[str, Any]:
        with self._lock:
            wf = self._get(wf_id)
            if norm(wf["employee_id"]) != norm(user["employee_id"]):
                raise Refused("Not found.", 404)
            self._must_wait(wf)
            self._close(wf, "CANCELLED", {"decided_at": self.rt.now().isoformat(), "seen": True}, "The request was withdrawn")
        return self.view(wf, user)

    # ------------------------------------------------------------ deciding
    def decide(self, user: Dict[str, Any], wf_id: str, body: Dict[str, Any], auth: str) -> Dict[str, Any]:
        me, approve = norm(user["employee_id"]), body.get("decision") == "approve"
        if body.get("decision") not in ("approve", "reject"):
            raise Refused("The decision must be approve or reject.")
        note = str(body.get("reason") or "").strip()[:500]
        with self._lock:
            wf = self._get(wf_id)
            if not self.may_decide(user, norm(wf["employee_id"])):
                raise Refused("Only this person’s manager can decide that.", 403)
            self._must_wait(wf)
            c = wf["context"]
            by = {"decided_by": me, "decided_by_name": self._name(me), "decided_at": self.rt.now().isoformat(), "note": note}
            if not approve:
                if not note:
                    raise Refused("Please give a reason, so the person knows what to do next.")
                self._close(wf, "REJECTED", by, f"{by['decided_by_name']} rejected it: {note}")
            else:
                changes = {k: v for k, v in (body.get("changes") or {}).items() if k in EDITABLE[c["kind"]]}
                draft = self._checked(c["kind"], {**c["draft"], **changes}, new=False)
                changed = [k for k in changes if draft[k] != c["draft"].get(k)]
                self._save(wf, "SAVING", {"draft": draft, "changed": sorted(set(c.get("changed") or []) | set(changed)),
                                          "saving_at": by["decided_at"], "names": sorted(set(c.get("names") or []) | {draft["name"]})},
                           f"{by['decided_by_name']} approved it")
        if approve:
            # only one caller gets here for a request; the lock is released because the portal may take a while
            try:
                made = (self._make if wf["context"]["kind"] == "new" else self._extend)(wf, by, self.portal_for(auth))
            except Exception as exc:
                why = str(exc) if isinstance(exc, (Refused, RuntimeError)) else "the portal didn’t answer"
                self._save(wf, "PENDING", {"saving_at": None, "last_error": why}, f"Not saved: {why}")
                if isinstance(exc, Refused):
                    raise
                raise Refused(f"It wasn’t saved: {why}. The request is still waiting, so you can try again.", 502)
            self._close(wf, "DONE", {**by, "result": made, "last_error": None},
                        f"The portal saved it{'' if made['verified'] else ', but I could not read it back'}")
            invalidate = getattr(self.rt, "fresh_reads", None)
            if invalidate:
                invalidate()
        self.rt.store.audit(me, f"request.{'approved' if approve else 'rejected'}", wf_id,
                            {"kind": c["kind"], "employee_id": wf["employee_id"], "ref": c["ref"]})
        self._tell(wf_id, [norm(wf["employee_id"])], "decided", "success" if approve else "warning",
                   f"{by['decided_by_name']} {'approved' if approve else 'declined'} your request",
                   self.label(wf["context"]["draft"]) + (f": {note}" if note and not approve else ""))
        return self.view(wf, user)

    def _find(self, wf, portal) -> Optional[Dict[str, Any]]:
        """The task this request already created, if any: recognised by the reference in its description."""
        c = wf["context"]
        names = {n.lower() for n in c.get("names") or [c["draft"]["name"]]}
        for t in portal.tasks(c["draft"]["project_id"]):
            if str(t.get("task_name") or "").strip().lower() in names and t.get("guid"):
                full = portal.task(t["guid"])
                if c["ref"] in str(full.get("task_description") or ""):
                    return {**full, "guid": t["guid"]}
        return None

    def _make(self, wf, by, portal) -> Dict[str, Any]:
        c, emp = wf["context"], norm(wf["employee_id"])
        d = c["draft"]
        found = self._find(wf, portal) if c.get("last_error") or c.get("retried") else None
        if not found:
            today = self.rt.now().date()
            start = max(date.fromisoformat(d["start_date"]), today).isoformat()  # approved later than asked
            lines = [d["description"], d["about"] and f"Follows on from: {d['about']}", "",
                     f"Planned start: {_nice(start)}{' at ' + d['start_time'] if d['start_time'] else ''}",
                     f"Requested by {c['employee_name']} ({emp}), approved by {by['decided_by_name']} ({by['decided_by']}). {c['ref']}"]
            body = {"task_name": d["name"], "task_description": "\n".join(x for x in lines if x or x == "").strip(),
                    "task_type": d["type"], "task_priority": d["priority"], "task_status": "New",
                    "assigned_to": f"{emp}:{c['employee_name']}", "assigned_date": start,
                    "start_time": d["start_time"] or None,
                    "due_date": max(d["due_date"], start), "due_time": d["due_time"] or None,
                    "board_id": d["board_id"], "board_name": d["board_name"]}
            try:
                portal.create(d["project_id"], body)
            except Exception:
                # the reply may have been lost after the task was saved: look before saying it failed
                try:
                    found = self._find(wf, portal)
                except Exception:
                    found = None
                if not found:
                    raise
        if not found:
            try:
                found = self._find(wf, portal)
            except Exception:
                found = None
        return {"verified": bool(found), "task_guid": (found or {}).get("guid"), "task_id": (found or {}).get("task_id")}

    def _extend(self, wf, by, portal) -> Dict[str, Any]:
        d = wf["context"]["draft"]
        t = self._task_of(portal, d["task_guid"], norm(wf["employee_id"]))
        now_due = str(t.get("due_date") or "")[:10]
        if now_due not in (d["old_due_date"], d["due_date"]):
            wf["context"]["draft"] = {**d, "old_due_date": now_due}
            raise Refused(f"Someone changed the due date to {_nice(now_due) if now_due else 'none'} in the meantime. "
                          "Please check the request and decide again.", 409)
        if now_due != d["due_date"]:
            portal.update(d["task_guid"], {"due_date": d["due_date"]})
        try:
            ok = str(portal.task(d["task_guid"]).get("due_date") or "")[:10] == d["due_date"]
        except Exception:
            ok = False
        return {"verified": ok, "task_guid": d["task_guid"], "task_id": d.get("task_id")}

    # ------------------------------------------------------------- reading
    def view(self, wf: Dict[str, Any], user: Dict[str, Any], facts: bool = False) -> Dict[str, Any]:
        c, me = wf["context"], norm(user["employee_id"])
        emp = norm(wf["employee_id"])
        state = "PENDING" if self._is_waiting(wf) else wf["state"]
        return {"id": wf["workflow_id"], "kind": c["kind"], "ref": c["ref"], "state": state, "draft": c["draft"],
                "reason": c.get("reason"), "employee_id": emp, "employee_name": c["employee_name"], "asked_at": c["asked_at"],
                "approvers": [self._name(a) for a in (self.approvers(emp) if state == "PENDING" else c["approver_ids"])],
                "decided_by": c.get("decided_by_name"), "decided_at": c.get("decided_at"), "note": c.get("note"),
                "changed": c.get("changed") or [], "result": c.get("result"), "last_error": c.get("last_error"),
                "task": self.label(c["draft"]),
                "times_extended": self.times_extended(c["draft"]["task_guid"]) if facts and c["kind"] == "time" else None,
                "mine": emp == me, **({"facts": self._facts(wf)} if facts else {})}

    def for_user(self, user: Dict[str, Any]) -> Dict[str, Any]:
        """to_decide: waiting for this person. mine: their own, open or decided in the last days."""
        me, now = norm(user["employee_id"]), self.rt.now()
        decide = []
        for wf in self._waiting():
            emp = norm(wf["employee_id"])
            if self.may_decide(user, emp):
                decide.append({**self.view(wf, user, facts=True), "asked_me": me in self.approvers(emp) or (
                    bool(wf["context"].get("escalated_at")) and user.get("level") in ADMIN_LEVELS)})
        mine = [wf for wf in self.rt.store.list_workflows(employee_id=me, limit=1000)
                if wf["scenario_id"] == SID and datetime.fromisoformat(wf["context"]["asked_at"]) > now - timedelta(days=KEEP_DAYS)]
        sees_all = user.get("is_admin") and user.get("level") != "L4"
        decided = [wf for wf in self._history(KEEP_DAYS + 30) if wf["state"] in ("DONE", "REJECTED") and norm(wf["employee_id"]) != me
                   and (sees_all or norm(wf["context"].get("decided_by")) == me)]
        return {"decided": [self.view(wf, user) for wf in sorted(decided, key=lambda w: w["context"]["asked_at"], reverse=True)[:100]],
                "to_decide": sorted(decide, key=lambda r: r["asked_at"]),
                "mine": [{**self.view(wf, user), "seen": bool(wf["context"].get("seen"))}
                         for wf in sorted(mine, key=lambda w: w["context"]["asked_at"], reverse=True)]}

    def seen(self, user: Dict[str, Any], wf_id: str) -> None:
        with self._lock:
            wf = self._get(wf_id)
            if norm(wf["employee_id"]) != norm(user["employee_id"]):
                raise Refused("Not found.", 404)
            if wf["state"] in ("DONE", "REJECTED"):
                self.rt.store.update_workflow(wf_id, context={**wf["context"], "seen": True})

    # ------------------------------------------------------------- storage
    def _get(self, wf_id: str) -> Dict[str, Any]:
        wf = self.rt.store.get_workflow(wf_id) if str(wf_id).startswith(PREFIX) else None
        if not wf:
            raise Refused("Not found.", 404)
        return wf

    def _is_waiting(self, wf) -> bool:
        if wf["state"] != "SAVING":
            return wf["state"] == "PENDING"
        at = wf["context"].get("saving_at")
        return not at or self.rt.now() - datetime.fromisoformat(at) > SAVING_LIMIT

    def _waiting(self) -> List[Dict[str, Any]]:
        return [wf for wf in self.rt.store.open_workflows(SID) if self._is_waiting(wf)]

    def _must_wait(self, wf) -> None:
        if not self._is_waiting(wf):
            by = wf["context"].get("decided_by_name")
            done = {"DONE": "approved", "REJECTED": "declined", "CANCELLED": "withdrawn", "SAVING": "being saved", "TOLD": "closed"}[wf["state"]]
            raise Refused(f"This request is already {done}{f' by {by}' if by else ''}.", 409)
        if wf["state"] == "SAVING":  # an earlier save never reported back: look for its task before creating one
            wf["context"]["retried"] = True

    def _save(self, wf, state: str, ctx: Dict[str, Any], summary: str, **fields) -> None:
        context = {**wf["context"], **ctx}
        self.rt.store.update_workflow(wf["workflow_id"], state=state, context=context, **fields)
        self._step(wf["workflow_id"], wf["state"], state, summary)
        wf.update(state=state, context=context, **fields)

    def _close(self, wf, state: str, ctx: Dict[str, Any], summary: str) -> None:
        self._save(wf, state, ctx, summary, status="closed", outcome=state, closed_at=self.rt.now())

    def _step(self, wf_id, before, after, summary) -> None:
        self.rt.store.add_step(wf_id, "project", before, after, summary, {})

    def _tell(self, wf_id: str, ids: List[str], tag: str, severity: str, title: str, body: str) -> None:
        """In-app message through the Communication agent. The request is saved already, so a failure here never undoes it."""
        people = self._people()
        try:
            self.rt.router.call("project", "communication", "notify", {
                "recipients": [{"employee_id": e, "name": self._name(e), "email": (people.get(e) or {}).get("email"),
                                "audience": "request"} for e in ids],
                "template": "request", "context": {"severity": severity, "title": title, "body": body}, "via": ["in_app"],
                "tag": tag}, wf_id)
        except Exception as exc:
            print(f"[AGENTS] request message failed: {type(exc).__name__}: {exc}")
