"""The action engine (16 plan, section 4 and D1): every change an agent makes goes through here.

    prepare   checks who is asking, reads the record and shows the old and the new value. Nothing is saved.
    confirm   a person clicks. The record is read again; if it changed meanwhile, the new values are shown instead.
              Then the portal's own function saves it, with the sign-in of the person who clicked, and the record is
              read back. "Done" is only said when the record really has the new values.

prepared -> saving -> done | failed (can be tried again; a save that did arrive is found, not repeated)
prepared -> requested (a manager asking for something only an admin may confirm) -> saving ...
prepared -> expired after 10 minutes | cancelled | refused (the portal said no)

Only actions in action_list.py exist. Nothing here can delete a record, change a password or write to the database:
the agents' own database access stays read-only, and the portal checks the caller again.
"""
from __future__ import annotations

import threading
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional
from urllib.parse import quote, urlencode

import requests as http

from .requests_desk import Refused, norm

EXPIRES = timedelta(minutes=10)
REQUEST_DAYS = 7
MAX_LINES = 25
STUCK = timedelta(minutes=3)  # a save that never reported back (service restarted) may be tried again
SOURCES = ("popup", "prompt", "scenario", "page")
ADMIN, TEAM = "admin", "team"
CAN_CONFIRM = ("prepared", "requested", "failed")


class PortalError(RuntimeError):
    def __init__(self, message: str, status: int = 502):
        super().__init__(message)
        self.status = status


class Portal:
    """The portal's own functions, called as the person who clicked."""

    def __init__(self, base: str, authorization: str = ""):
        self.base, self.headers = base.rstrip("/"), {"Authorization": authorization} if authorization else {}

    def send(self, method: str, path: str, body: Optional[Dict[str, Any]] = None) -> Any:
        try:
            r = http.request(method, f"{self.base}/api{path}", json=body, headers=self.headers, timeout=45)
        except http.RequestException:
            raise PortalError("the portal didn’t answer")
        try:
            data = r.json()
        except ValueError:
            data = {}
        return self.answer(r.status_code, data)

    @staticmethod
    def answer(status: int, data: Any) -> Any:
        if status >= 400 or (isinstance(data, dict) and (data.get("success") is False or data.get("status") == "error")):
            said = (data.get("error") or data.get("message")) if isinstance(data, dict) else None
            raise PortalError(str(said or f"the portal answered {status}")[:200], status if status >= 400 else 400)
        return data

    def records(self, kind: str, **args) -> List[Dict[str, Any]]:
        """Current rows, straight from the portal's database (backend/agent_records.py)."""
        q = urlencode({k: v for k, v in args.items() if v not in (None, "")})
        return self.send("GET", f"/agent-records/{kind}" + (f"?{q}" if q else "")).get("records") or []


def path(*parts: Any) -> str:
    return "/" + "/".join(quote(str(p), safe="") for p in parts)


def same(a: Any, b: Any) -> bool:
    """"" and None are both "nothing"; 1, 1.0 and "1" are one number."""
    if a in (None, "") or b in (None, ""):
        return a in (None, "") and b in (None, "")
    try:
        return abs(float(a) - float(b)) < 0.005 if not isinstance(a, bool) and not isinstance(b, bool) else a == b
    except (TypeError, ValueError):
        return str(a).strip().casefold() == str(b).strip().casefold()


def shown(values: Dict[str, Any]) -> Dict[str, Any]:
    return {k: v for k, v in values.items() if not k.startswith("_")}


def agrees(now: Dict[str, Any], new: Dict[str, Any]) -> bool:
    return bool(now) and all(same(now.get(k), v) for k, v in shown(new).items())


class ActionEngine:
    def __init__(self, rt, portal_for=None):
        from .action_list import ACTIONS

        self.rt, self.actions = rt, ACTIONS
        self.portal_for = portal_for or (lambda auth: Portal(rt.settings.portal_api_url, auth))
        self._lock = threading.Lock()

    # --------------------------------------------------------------- switches
    def off(self) -> str:
        """Why nothing can be changed right now, or "". Alerts keep working either way."""
        if not self.rt.settings.actions_enabled or self.rt.store.get_policy("switch.actions", True) is False:
            return "Changes by the agents are switched off. You can still make the change on its own page."
        if not self.rt.store.changes_ready:
            return "Changes by the agents need database migration 008 first. Please tell your admin."
        return ""

    # ----------------------------------------------------------------- people
    def people(self) -> Dict[str, Dict[str, Any]]:
        return {norm(p["employee_id"]): p for p in self.rt.repo.employees()}

    def name(self, emp: str) -> str:
        return (self.people().get(norm(emp)) or {}).get("name") or emp

    def label(self, emp: str) -> str:
        n = self.name(emp)
        return f"{n} ({emp})" if n != emp else emp

    def level(self, emp: str) -> str:
        return ({norm(k): v for k, v in self.rt.repo.access_levels().items()}.get(norm(emp)) or {}).get("level", "L1")

    def in_team(self, manager: str, emp: str) -> bool:
        above = {norm(k): {norm(m) for m in v} for k, v in self.rt.repo.managers().items()}
        manager, seen, level = norm(manager), {norm(emp)}, {norm(emp)}
        while level:
            level = {b for e in level for b in above.get(e, ())} - seen
            if manager in level:
                return True
            seen |= level
        return False

    @staticmethod
    def is_admin(user) -> bool:
        return bool(user.get("is_admin")) and user.get("level") not in ("L1", "L4")

    def is_manager(self, user) -> bool:
        return self.is_admin(user) or (bool(user.get("is_manager")) and user.get("level") != "L4")

    # ------------------------------------------------------------ who may do it
    def check(self, user, action, f: Dict[str, Any]) -> str:
        """"confirm" or "ask" (an admin has to confirm it). Raises Refused when this person can't even ask."""
        me, about = norm(user["employee_id"]), [norm(e) for e in action.people(self, f) if e]
        if not self.is_manager(user):
            raise Refused("Only a manager, admin or full-access admin can do this.", 403)
        if me in about and not action.own_ok:
            raise Refused(action.own_refusal, 403)
        if action.tracked and any(self.level(e) == "L5" for e in about):
            raise Refused("Full-access admins aren’t tracked, so there is nothing to change here.", 409)
        if self.is_admin(user):
            return "confirm"
        mine = action.managed(self, user, f, about)
        if not mine:
            raise Refused("That isn’t in your team, so you can’t change it.", 403)
        return "confirm" if action.who == TEAM else "ask"

    def _action(self, name: str):
        a = self.actions.get(str(name or ""))
        if not a:
            raise Refused("The agents don’t have an action for that.")
        return a

    # ---------------------------------------------------------------- prepare
    def prepare(self, user, body: Dict[str, Any], auth: str) -> Dict[str, Any]:
        """body: {action, items: [{fields}], source, reason, workflow_id}. One card, one line for each item."""
        why = self.off()
        if why:
            raise Refused(why, 503)
        items = body.get("items") if isinstance(body.get("items"), list) else [body.get("fields") or {}]
        items = [i for i in items if isinstance(i, dict)]
        names = [str(i.get("action") or body.get("action") or "") for i in items]
        if not items:
            raise Refused("There is nothing to change.")
        if len(items) > MAX_LINES:
            raise Refused(f"At most {MAX_LINES} people or records at a time. This would be {len(items)}.")
        portal, card, now = self.portal_for(auth), f"CARD-{uuid.uuid4().hex[:10].upper()}", self.rt.now()
        reason = str(body.get("reason") or "").strip()[:500]
        source = body.get("source") if body.get("source") in SOURCES else "page"
        rows, problems, seen = [], [], set()
        for name, raw in zip(names, items):
            a = self._action(name)
            raw = {k: v for k, v in raw.items() if k != "action"}
            try:
                f = a.clean(self, {**raw, **({"reason": reason} if reason and not raw.get("reason") else {})}, user)
                need = self.check(user, a, f)
                key = (name, tuple(sorted((k, str(v)) for k, v in f.items())))
                if key in seen:
                    continue
                seen.add(key)
                old = a.look(self, portal, f, None)
                if old.get("_id") and not a.creates:
                    f["_ref"] = str(old["_id"])  # this very record, also when a second one appears later
                if a.creates and old:
                    raise Refused(a.exists(self, f, old), 409)
                new = a.want(self, f, old)
                if not a.creates and agrees(old, new):
                    raise Refused(f"{a.target(self, f, old)}: that is already the case, so there is nothing to change.", 409)
                rows.append({"id": f"ACT-{uuid.uuid4().hex[:10].upper()}", "card_id": card, "action": name, "agent": a.agent,
                             "source": source, "workflow_id": body.get("workflow_id"), "target": a.target(self, f, old)[:200],
                             "about": next((norm(e) for e in a.people(self, f) if e), None), "fields": f, "old_value": old,
                             "new_value": new, "reason": f.get("reason") or reason or None, "state": "prepared",
                             "requested_by": norm(user["employee_id"]), "created_at": now, "expires_at": now + EXPIRES,
                             "_need": need})
            except Refused as exc:
                if len(items) == 1:
                    raise
                problems.append({"target": a.hint(self, raw), "error": str(exc)})
            except PortalError as exc:
                if len(items) == 1:
                    raise Refused(f"I couldn’t read the current values: {exc}.", 502)
                problems.append({"target": a.hint(self, raw), "error": str(exc)})
        if not rows:
            raise Refused(problems[0]["error"] if problems else "There is nothing to change.")
        for r in rows:
            self.rt.store.save_action({k: v for k, v in r.items() if k != "_need"})
        self._say(rows, f"prepared {self._action(rows[0]['action']).title.lower()}")
        return {**self.card(user, card), "problems": problems}

    # ---------------------------------------------------------------- confirm
    def confirm(self, user, ref: str, body: Dict[str, Any], auth: str) -> Dict[str, Any]:
        why = self.off()
        if why:
            raise Refused(why, 503)
        rows = [r for r in self._rows(ref) if r["id"] not in set(body.get("remove") or [])]
        if not rows:
            raise Refused("There is nothing left to change on this card.")
        portal, asked = self.portal_for(auth), []
        for r in rows:
            if r["state"] == "done":
                continue
            a = self._action(r["action"])
            mine = r["requested_by"] == norm(user["employee_id"])
            if not mine and not (r["state"] in ("requested", "failed") and self.is_admin(user)):
                raise Refused("Not found.", 404)
            if self.check(user, a, r["fields"]) == "ask":
                if r["state"] == "requested":
                    raise Refused("An admin has to confirm this. They have been asked.", 403)
                if r["state"] == "prepared" and not self._expired(r):
                    got = self.rt.store.claim_action(r["id"], ("prepared",), state="requested",
                                                     expires_at=self.rt.now() + timedelta(days=REQUEST_DAYS))
                    asked += [got] if got else []
                    continue
            self._save_one(user, r, a, portal)
        if asked:
            self._ask_admins(asked)
        for rid in {r["id"] for r in self._rows(ref)} & set(body.get("remove") or []):
            self.rt.store.claim_action(rid, CAN_CONFIRM, state="cancelled", error="Removed from the card", finished_at=self.rt.now())
        self._decided(rows)
        return self.card(user, ref)

    def _expired(self, r) -> bool:
        return r["state"] in ("prepared", "requested") and bool(r.get("expires_at")) and self.rt.now() > _dt(r["expires_at"])

    def _save_one(self, user, r, a, portal) -> None:
        store, now, me = self.rt.store, self.rt.now(), norm(user["employee_id"])
        if self._expired(r):
            store.claim_action(r["id"], ("prepared", "requested"), state="expired", finished_at=now,
                               error="The preview was too old. Please ask again to see the current values.")
            return
        states = CAN_CONFIRM
        if r["state"] == "saving" and r.get("started_at") and now - _dt(r["started_at"]) > STUCK:
            states = CAN_CONFIRM + ("saving",)
        got = store.claim_action(r["id"], states, state="saving", confirmed_by=me, started_at=now, error=None)
        if not got:
            return  # somebody else is saving it, or it is finished: the card shows which
        tried, f = r["state"] in ("failed", "saving"), r["fields"]

        def finish(state, error=None, **more):
            store.claim_action(r["id"], ("saving",), state=state, error=error and str(error)[:400],
                               finished_at=self.rt.now() if state not in ("prepared", "failed") else None, **more)
            store.audit(me, f"action.{state}", r["id"], {"action": r["action"], "target": r["target"], "requested_by": r["requested_by"]})

        try:
            fresh = a.look(self, portal, f, r["id"] if tried else None)
        except (Refused, PortalError) as exc:
            return finish("failed", f"Not saved: {_low(exc)}")
        except Exception as exc:
            print(f"[ACTIONS] {r['action']} could not be read: {type(exc).__name__}: {exc}")
            return finish("failed", "Not saved: the current values couldn’t be read. Please try again.")
        if agrees(fresh, r["new_value"]):
            if a.creates and not tried:
                return finish("refused", a.exists(self, f, fresh))
            return self._finished(user, r, a, finish, already=not tried)
        if a.creates and fresh and not tried:
            return finish("refused", a.exists(self, f, fresh))
        if not a.creates and any(not same(fresh.get(k), v) for k, v in shown(r["old_value"]).items()):
            try:
                new = a.want(self, f, fresh)
            except Refused as exc:
                return finish("refused", exc)
            return finish("prepared", "The record changed in the meantime. Please check the new values and confirm again.",
                          old_value=fresh, new_value=new, confirmed_by=None, expires_at=self.rt.now() + EXPIRES)
        why = None
        try:
            a.save(self, portal, f, fresh, r["new_value"], r["id"], self.name(me), me)
        except (Refused, PortalError) as exc:
            why = exc
        except Exception as exc:
            print(f"[ACTIONS] {r['action']} failed: {type(exc).__name__}: {exc}")
            why = PortalError("something went wrong while saving")
        if isinstance(why, PortalError) and why.status in (400, 401, 403, 404, 409):
            return finish("refused", f"The portal didn’t allow it: {_low(why)}")
        if isinstance(why, Refused):
            return finish("refused", why)
        try:
            after = a.look(self, portal, f, r["id"])
        except Exception:
            after = None
        if after is not None and agrees(after, r["new_value"]):  # also when the answer to a save got lost
            return self._finished(user, r, a, finish)
        if why:
            return finish("failed", f"Not saved: {_low(why)}. You can try again.")
        finish("failed", "The portal accepted it, but I couldn’t read it back. Please check the record before you try again."
               if after is None else "The portal accepted it, but the record still has the old values. You can try again.")

    def _finished(self, user, r, a, finish, already=False) -> None:
        finish("done", "It was already changed, so nothing was saved twice." if already else None)
        self.rt.fresh_reads()
        me = norm(user["employee_id"])
        self._say([r], f"saved and checked: {r['target']}", to=True)
        try:
            a.after(self, {**r, "confirmed_by": me})
        except Exception as exc:  # the change is saved; a message that fails never undoes it
            print(f"[ACTIONS] follow-up of {r['action']} failed: {type(exc).__name__}: {exc}")
        if r["requested_by"] != me:
            self.tell([r["requested_by"]], f"act-{r['id']}-done", "success", f"{self.name(me)} confirmed your request",
                      f"{a.title}: {r['target']}")

    # ----------------------------------------------------------------- cancel
    def cancel(self, user, ref: str, reason: str = "") -> Dict[str, Any]:
        """The person who prepared it withdraws it, or an admin declines a manager's request (with a reason)."""
        me = norm(user["employee_id"])
        for r in self._rows(ref):
            mine = r["requested_by"] == me
            if not mine and not (r["state"] == "requested" and self.is_admin(user)):
                raise Refused("Not found.", 404)
            if not mine and not reason.strip():
                raise Refused("Please give a reason, so the person knows what to do next.")
            got = self.rt.store.claim_action(r["id"], CAN_CONFIRM, state="cancelled", finished_at=self.rt.now(),
                                             error=reason.strip()[:400] or "Withdrawn", **({} if mine else {"confirmed_by": me}))
            if got and not mine:
                self.tell([r["requested_by"]], f"act-{r['id']}-no", "warning", f"{self.name(me)} declined your request",
                          f"{r['target']}: {reason.strip()}")
        self._decided(self._rows(ref))
        return self.card(user, ref)

    # ---------------------------------------------------------------- reading
    def _rows(self, ref: str) -> List[Dict[str, Any]]:
        ref = str(ref or "")
        rows = self.rt.store.actions(card_id=ref) if ref.startswith("CARD-") else [r for r in [self.rt.store.get_action(ref)] if r]
        if not rows:
            raise Refused("Not found.", 404)
        return sorted(rows, key=lambda r: (r["target"].casefold(), r["id"]))

    def view(self, r: Dict[str, Any], user) -> Dict[str, Any]:
        a = self.actions.get(r["action"])
        label = lambda k: (a.labels.get(k) if a else None) or k.replace("_", " ").capitalize()  # noqa: E731
        old, new = shown(r["old_value"] or {}), shown(r["new_value"] or {})
        fmt = a.show if a else (lambda k, v: str(v))
        state = "expired" if self._expired(r) else r["state"]
        return {"id": r["id"], "card_id": r["card_id"], "action": r["action"], "title": a.title if a else r["action"],
                "agent": r["agent"], "source": r["source"], "target": r["target"], "about": r.get("about"), "state": state,
                "changes": [{"key": k, "label": label(k), "old": "" if a and a.creates else fmt(k, old.get(k)), "new": fmt(k, v)}
                            for k, v in new.items() if a is None or a.creates or not same(old.get(k), v)],
                "reason": r.get("reason"), "error": r.get("error"), "warning": a.warning(self, r) if a else "",
                "requested_by": r["requested_by"], "requested_by_name": self.name(r["requested_by"]),
                "confirmed_by": r.get("confirmed_by"), "confirmed_by_name": self.name(r["confirmed_by"]) if r.get("confirmed_by") else None,
                "created_at": r["created_at"], "expires_at": r.get("expires_at"), "finished_at": r.get("finished_at"),
                "creates": bool(a and a.creates), "workflow_id": r.get("workflow_id")}

    def card(self, user, ref: str) -> Dict[str, Any]:
        rows = self._rows(ref)
        me = norm(user["employee_id"])
        if not self.is_admin(user) and any(r["requested_by"] != me for r in rows):
            raise Refused("Not found.", 404)
        need = "confirm"
        for r in rows:
            try:
                need = "ask" if self.check(user, self._action(r["action"]), r["fields"]) == "ask" else need
            except Refused:
                pass
        lines = [self.view(r, user) for r in rows]
        a = self._action(rows[0]["action"])
        count = {s: sum(1 for x in lines if x["state"] == s) for s in {x["state"] for x in lines}}
        kinds = {x["action"] for x in lines}
        return {"id": rows[0]["card_id"], "title": a.title if len(kinds) == 1 else "Several changes", "agent": a.agent,
                "agent_name": self.rt.router.agents[a.agent].name, "lines": lines, "states": count, "needs_admin": need == "ask",
                "expires_at": max((r["expires_at"] for r in rows if r.get("expires_at")), default=None), "mine": rows[0]["requested_by"] == me}

    def for_user(self, user) -> Dict[str, Any]:
        """to_decide: what managers asked the admins for. mine: what this person prepared or asked for lately."""
        me = norm(user["employee_id"])
        if not self.is_manager(user) or not self.rt.store.changes_ready:
            return {"to_decide": [], "mine": []}
        recent = self.rt.store.actions(since=_utc(self.rt.now() - timedelta(days=REQUEST_DAYS)), limit=1000)
        waiting = [r for r in recent if r["state"] == "requested" and not self._expired(r)]
        cards = lambda rows: [self.card(user, c) for c in dict.fromkeys(r["card_id"] for r in rows)]  # noqa: E731
        return {"to_decide": cards([r for r in waiting if r["requested_by"] != me]) if self.is_admin(user) else [],
                "mine": cards([r for r in recent if r["requested_by"] == me and (
                    r["state"] in ("requested", "failed", "refused") or (r["state"] == "prepared" and not self._expired(r)))])}

    def history(self, user, limit: int = 100) -> List[Dict[str, Any]]:
        """Who asked, what changed, who confirmed, when and the result. An admin sees all; a manager their own."""
        if not self.rt.store.changes_ready:
            return []
        me = norm(user["employee_id"])
        rows = [r for r in self.rt.store.actions(limit=2000) if self.is_admin(user) or me in (r["requested_by"], r.get("confirmed_by"))]
        rows = [r for r in rows if r["state"] not in ("prepared", "cancelled", "expired") or r.get("confirmed_by")]
        return [self.view(r, user) for r in rows[:limit]]

    def catalog(self, user) -> List[Dict[str, Any]]:
        if not self.is_manager(user):
            return []
        return [{"action": k, "title": a.title, "agent": a.agent, "confirm": a.who,
                 "fields": [{"name": n, "label": lb, "type": t, "required": req} for n, lb, t, req in a.fields]}
                for k, a in self.actions.items()]

    def choices(self, user) -> Dict[str, List[Dict[str, str]]]:
        """What the forms offer to pick from: for a manager their own team and their own projects."""
        if not self.is_manager(user):
            return {}
        repo, admin, me = self.rt.repo, self.is_admin(user), norm(user["employee_id"])
        out = {"people": sorted(({"id": e, "name": p.get("name") or e} for e, p in self.people().items() if p.get("active", True)
                                 and (admin or e == me or self.in_team(me, e))), key=lambda x: x["name"])}
        out["projects"] = [{"id": str(p["project_id"]), "name": p.get("name") or ""} for p in repo.projects() if admin or norm(p.get("manager_id")) == me]
        for key, read, fid in (("presets", "shift_presets", "name"), ("clients", "clients", "name")):
            out[key] = [{"id": r[fid], "name": r.get("client_id") or f"{str(r.get('start'))[:5]} to {str(r.get('end'))[:5]}"} for r in getattr(repo, read, list)() if r.get(fid)]
        out["leave_types"] = [{"id": t, "name": ""} for t in ("Casual Leave", "Sick Leave", "Comp Off")]
        return out

    # --------------------------------------------------------------- messages
    def tell(self, ids: List[str], tag: str, severity: str, title: str, body: str, agent: str = "supervisor", wf_id=None) -> None:
        people = self.people()
        try:
            self.rt.router.call(agent, "communication", "notify", {
                "recipients": [{"employee_id": e, "name": self.name(e), "email": (people.get(e) or {}).get("email"),
                                "audience": "request"} for e in dict.fromkeys(ids)],
                "template": "request", "context": {"severity": severity, "title": title, "body": body}, "via": ["in_app"],
                "tag": tag}, wf_id)
        except Exception as exc:
            print(f"[ACTIONS] message failed: {type(exc).__name__}: {exc}")

    def admins(self, but: str = "") -> List[str]:
        people = {e: p for e, p in self.people().items() if p.get("active", True)}
        return [a for a in self.rt.desk._admins(people) if a != norm(but)]

    def _ask_admins(self, rows) -> None:
        a, who = self._action(rows[0]["action"]), rows[0]["requested_by"]
        people = ", ".join(r["target"] for r in rows[:4]) + (f" and {len(rows) - 4} more" if len(rows) > 4 else "")
        self.tell(self.admins(who), f"{rows[0]['card_id']}-ask", "warning", f"{self.name(who)} is asking you to confirm a change",
                  f"{a.title}: {people}", wf_id=rows[0]["card_id"])

    def _decided(self, rows) -> None:
        """Once nothing on the card waits for an admin, "is asking you to confirm" leaves every admin's list."""
        card, who = rows[0]["card_id"], rows[0]["requested_by"]
        if any(r["state"] == "requested" for r in self._rows(card)):
            return
        for e in self.admins(who):
            for n in self.rt.store.notifications_for(e, limit=200, unread_only=True):
                if n.get("workflow_id") == card:
                    self.rt.store.update_notification(n["id"], read_at=self.rt.now())

    def _say(self, rows, text: str, to: bool = False) -> None:
        agent = rows[0]["agent"]
        self.rt.router.report(agent, "supervisor", text[:160], {"card": rows[0]["card_id"]}, None)

    # -------------------------------------------------------------- housekeeping
    def tidy(self) -> int:
        """Once a round: previews nobody confirmed become "expired", a save that never reported back becomes "failed"."""
        n = 0
        if not self.rt.store.changes_ready:
            return 0
        for r in self.rt.store.actions(states=("prepared", "requested", "saving")):
            if self._expired(r):
                n += bool(self.rt.store.claim_action(r["id"], ("prepared", "requested"), state="expired", finished_at=self.rt.now()))
            elif r["state"] == "saving" and r.get("started_at") and self.rt.now() - _dt(r["started_at"]) > STUCK:
                n += bool(self.rt.store.claim_action(r["id"], ("saving",), state="failed",
                                                     error="The service stopped while saving. Trying again checks first whether it was saved."))
        return n

    def failed_since(self, since: datetime) -> List[Dict[str, Any]]:
        return [r for r in self.rt.store.actions(states=("failed",), since=_utc(since))] if self.rt.store.changes_ready else []


def _dt(v: Any) -> datetime:
    d = v if isinstance(v, datetime) else datetime.fromisoformat(str(v))
    return d if d.tzinfo else d.replace(tzinfo=timezone.utc)


_utc = _dt


def _low(exc: Any) -> str:
    s = str(exc).rstrip(". ")
    return s
