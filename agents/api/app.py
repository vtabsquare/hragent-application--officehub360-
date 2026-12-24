"""HTTP API for the agent layer (served at /agents-api behind nginx, port 5100).

Auth: the same JWT the OfficeHub360 app issues at login (verify-only, shared
JWT_SECRET). L1 users only see their own notifications; the Operations Room
needs L2/L3 (read) and L3/admin for controls.
"""
from __future__ import annotations

import threading
import time
from collections import defaultdict, deque
from datetime import date, datetime, timedelta, timezone
from functools import wraps
from typing import Any, Dict, Optional

from flask import Flask, Response, g, jsonify, request

from ..core.bus import jsonable
from ..delivery.templates import email_html
from ..llm import intent as intent_llm

PREFIX = "/agents-api"


def create_app(rt) -> Flask:
    app = Flask(__name__)
    s = rt.settings

    @app.after_request
    def _cors(resp):
        resp.headers["Access-Control-Allow-Origin"] = s.cors_origins
        resp.headers["Access-Control-Allow-Methods"] = "GET, POST, PUT, OPTIONS"
        resp.headers["Access-Control-Allow-Headers"] = "Content-Type, Authorization"
        return resp

    @app.before_request
    def _preflight():
        if request.method == "OPTIONS":
            return Response(status=204)

    # ----------------------------------------------------------------- auth
    def _user() -> Optional[Dict[str, Any]]:
        header = request.headers.get("Authorization", "")
        token = header[7:].strip() if header.startswith("Bearer ") else request.args.get("token", "")
        if token and s.jwt_secret:
            try:
                import jwt
                claims = jwt.decode(token, s.jwt_secret, algorithms=[s.jwt_algorithm])
            except Exception:
                return None
            # The public demo login (backend/demo_mode.py) carries an L3 token but must never reach real data.
            if claims.get("is_demo") or str(claims.get("employee_id") or "").strip().upper() == "DEMO001":
                return None
            emp = str(claims.get("employee_id") or "").strip().upper()
            if not emp:
                return None
            level = str(claims.get("access_level") or claims.get("role") or "L1").upper().replace(" ", "")
            admin = bool(claims.get("is_admin")) or level in ("L3", "L5")
            return {"employee_id": emp, "name": claims.get("name") or emp, "email": claims.get("email"),
                    "level": level, "is_admin": admin, "is_manager": admin or level == "L2" or bool(claims.get("is_manager"))}
        if s.auth_bypass:
            emp = (request.headers.get("X-Demo-User") or "EMP001").upper()
            return {"employee_id": emp, "name": "Demo Admin", "email": None, "level": "L3", "is_admin": True, "is_manager": True}
        return None

    def require(level: str = "any"):
        def deco(fn):
            @wraps(fn)
            def inner(*a, **kw):
                u = _user()
                if not u:
                    return jsonify({"success": False, "error": "unauthorized"}), 401
                if level == "ops" and not (u["is_manager"] or u["level"] in ("L2", "L3", "L4", "L5")):
                    return jsonify({"success": False, "error": "forbidden"}), 403
                if level == "admin" and not u["is_admin"]:
                    return jsonify({"success": False, "error": "forbidden"}), 403
                # Learned thresholds and rulebook decisions: L3 only. L4 is a read-only
                # viewer and is refused here even if a token also carries is_admin.
                if level == "l3" and not (u["is_admin"] and u["level"] != "L4"):
                    return jsonify({"success": False, "error": "forbidden: L3 only"}), 403
                g.user = u
                return fn(*a, **kw)
            return inner
        return deco

    def ok(data: Any = None, **extra):
        return jsonify({"success": True, **({"data": jsonable(data)} if data is not None else {}), **jsonable(extra)})

    def _backup_status():
        if s.resolved_store_kind != "sqlite":
            return None
        from ..db import backup

        return {**backup.status(s.backup_dir), "every_hours": s.backup_hours, "keep": s.backup_keep}

    # --------------------------------------------------------------- public
    @app.get(f"{PREFIX}/health")
    def health():
        sup = rt.supervisor
        return ok({"status": "ok", "engine_enabled": s.enabled, "data_source": s.data_source,
                   "read_only_verified": rt.read_only_verified, "last_tick": sup.last_tick, "ticks": sup.ticks,
                   "last_error": sup.last_error, "shadow": s.global_shadow, "database_access": rt.read_only_status(),
                   "digest": {"enabled": rt.digest.enabled, "first_start": rt.digest.baseline().get("state"),
                              "critical_batch_seconds": s.critical_batch_seconds, "emergency": sorted(s.emergency_set)},
                   "memory_backup": _backup_status()})

    # --------------------------------------------------- my notifications
    @app.get(f"{PREFIX}/me/notifications")
    @require()
    def my_notifications():
        unread = request.args.get("unread") in ("1", "true")
        away = rt.watch.rows(g.user)
        try:
            rows = rt.store.notifications_for(g.user["employee_id"], limit=int(request.args.get("limit", 30)), unread_only=unread)
        except Exception:
            if not away:
                raise
            return ok(away, unread=len(away))  # the memory is in the database that is away
        loop = getattr(rt, "loop", None)
        for r in rows:  # buttons, link and hint for cases still being followed up (learning from corrections)
            live = loop.assist_for_notification(r) if loop else None
            if live:
                r["assist"] = live
            elif r.get("assist"):
                r["assist"] = {**r["assist"], "open": False}
            if not r.get("draft") and r.get("workflow_id"):  # E4 drafts, also on stores that keep no extra fields
                wf = rt.store.get_workflow(r["workflow_id"])
                d = ((wf or {}).get("context") or {}).get("draft")
                if d:
                    r["draft"] = d
        from ..core.alert_actions import offers

        for r in [x for x in rows if not x.get("read_at")][:20]:  # 16 plan, D5: the buttons, from the data as it is now
            try:
                r["offers"] = offers(rt, g.user, r)
            except Exception as exc:  # a button that can't be worked out never hides the alert itself
                print(f"[ACTIONS] no buttons for notification {r['id']}: {type(exc).__name__}: {exc}")
        return ok(away + rows, unread=len(away) + sum(1 for r in rows if not r.get("read_at")))

    @app.post(f"{PREFIX}/me/alerts/<wf_id>/answer")
    @require()
    def answer_alert(wf_id):
        """"Keep locked", "It was me": the alert is answered for everyone. Nothing in the portal changes."""
        wf = rt.store.get_workflow(wf_id)
        sc = rt.supervisor.scenarios.get((wf or {}).get("scenario_id"))
        if not wf or not hasattr(sc, "answer") or not sc.answer(rt.supervisor, wf, g.user, str(_body().get("answer") or "")):
            return jsonify({"success": False, "error": "This was already answered or solved."}), 409
        return ok({"answered": True})

    FEEDBACK = ("opened", "used_assist", "fixed_it", "not_applicable", "later", "approved_overtime")

    @app.post(f"{PREFIX}/me/notifications/<int:notif_id>/feedback")
    @require()
    def feedback(notif_id):
        """Fixed it / Not applicable / Remind me later. Recorded for learning; nothing in the app changes."""
        n = _own(notif_id)
        if not n:
            return jsonify({"success": False, "error": "not found"}), 404
        action = str((request.get_json(silent=True) or {}).get("action") or "")
        if action not in FEEDBACK:
            return jsonify({"success": False, "error": f"action must be one of {', '.join(FEEDBACK)}"}), 400
        if action != "opened" and not n.get("read_at"):
            rt.store.update_notification(notif_id, read_at=datetime.now(timezone.utc))
        res = rt.loop.on_feedback(n, g.user["employee_id"], action)
        return ok(res)

    @app.post(f"{PREFIX}/me/notifications/<int:notif_id>/recheck")
    @require()
    def recheck_notification(notif_id):
        """"I'm done, check it" for any alert: the agent re-runs its own detection for this one case."""
        from ..core.recheck import close_fixed, recheck

        n = _own(notif_id)
        if not n:
            return jsonify({"success": False, "error": "not found"}), 404
        wf = rt.store.get_workflow(n["workflow_id"]) if n.get("workflow_id") else None
        if not wf:
            return ok({"result": "unknown"})
        loop = getattr(rt, "loop", None)
        if wf.get("status") == "open" and wf.get("state") == "WATCHING" and loop:
            loop.on_feedback(n, g.user["employee_id"], "fixed_it")  # followed by the learning loop: it checks itself
            return ok({"result": "watching"})
        try:
            result = recheck(rt, wf)
        except Exception as exc:
            print(f"[RECHECK] {n['workflow_id']}: {type(exc).__name__}: {exc}")
            return jsonify({"success": False, "error": "The data could not be read just now."}), 503
        if result == "gone":
            if wf.get("status") == "open":
                close_fixed(rt, wf, g.user["employee_id"])
            now = datetime.now(timezone.utc)
            rt.store.update_notification(notif_id, read_at=n.get("read_at") or now, acked_at=now)
        return ok({"result": result})

    def _own(notif_id: int):
        n = rt.store.get_notification(notif_id)
        return n if n and n["recipient_id"] == g.user["employee_id"] else None

    @app.post(f"{PREFIX}/me/notifications/<int:notif_id>/read")
    @require()
    def mark_read(notif_id):
        if not _own(notif_id):
            return jsonify({"success": False, "error": "not found"}), 404
        rt.store.update_notification(notif_id, read_at=datetime.now(timezone.utc))
        return ok()

    @app.post(f"{PREFIX}/me/notifications/<int:notif_id>/ack")
    @require()
    def ack(notif_id):
        n = _own(notif_id)
        if not n:
            return jsonify({"success": False, "error": "not found"}), 404
        now = datetime.now(timezone.utc)
        rt.store.update_notification(notif_id, read_at=n.get("read_at") or now, acked_at=now)
        if n.get("workflow_id"):
            rt.store.add_step(n["workflow_id"], "communication", None, None,
                              f"{g.user['employee_id']} acknowledged “{n['title']}”", {"notification_id": notif_id})
        return ok()

    @app.post(f"{PREFIX}/me/notifications/read-all")
    @require()
    def read_all():
        now = datetime.now(timezone.utc)
        for n in rt.store.notifications_for(g.user["employee_id"], limit=200, unread_only=True):
            rt.store.update_notification(n["id"], read_at=now)
        return ok()

    @app.post(f"{PREFIX}/me/events")
    @require()
    def companion_event():
        """What the in-app Supervisor did for a user, shown live in the Operations Room."""
        body = request.get_json(silent=True) or {}
        agent = str(body.get("agent") or "")
        summary = str(body.get("summary") or "").strip()[:160]
        if agent not in rt.router.agents or not summary:
            return jsonify({"success": False, "error": "bad event"}), 400
        rt.router.report(agent, "supervisor", summary, {"user": g.user["employee_id"]}, None)
        return ok()

    @app.post(f"{PREFIX}/me/checked-out")
    @require()
    def checked_out():
        """The app tells the agents that this signed-in user just checked out (A6, at the moment it happens).
        Only the caller's own id is used; the check itself runs in the background so the app never waits."""
        emp = g.user["employee_id"]

        def run():
            from ..scenarios.extended import on_checkout
            try:
                res = on_checkout(rt, emp)
                print(f"[AGENTS] check-out {emp}: {res}")
            except Exception as exc:  # never break the app's check-out
                print(f"[AGENTS] check-out {emp} failed: {exc}")

        threading.Thread(target=run, daemon=True).start()
        return ok({"accepted": True})

    # ------------------------------------------------------- chat assistant
    asked: Dict[str, deque] = defaultdict(deque)  # per-user request times (protects the free quota)

    @app.post(f"{PREFIX}/me/interpret")
    @require()
    def interpret():
        """What does this sentence ask for? Returns an intent name only, never data."""
        if not (s.assistant_llm and s.gemini_api_key):
            return jsonify({"success": False, "error": "assistant disabled"}), 503
        body = request.get_json(silent=True)
        body = body if isinstance(body, dict) else {}
        text = str(body.get("text") or "").strip()
        if not text or len(text) > intent_llm.MAX_CHARS:
            return jsonify({"success": False, "error": "bad text"}), 400
        recent = asked[g.user["employee_id"]]
        moment = time.monotonic()
        while recent and moment - recent[0] > 60:
            recent.popleft()
        if len(recent) >= s.assistant_per_minute:
            return jsonify({"success": False, "error": "too many requests"}), 429
        recent.append(moment)
        try:
            found = intent_llm.interpret(s, text, rt.now().strftime("%Y-%m-%d (%A)"),
                                         intent_llm.clean_previous(body.get("previous")), g.user)
        except Exception as exc:
            status = getattr(getattr(exc, "response", None), "status_code", "")
            print(f"[AGENTS] interpret failed: {type(exc).__name__} {status}")
            return jsonify({"success": False, "error": "interpreter unavailable"}), 502
        return ok(found)

    # ---------------------------------------------- requests and approvals
    def _desk(fn):
        """Runs one desk action and turns a refusal into its message. The caller's own sign-in goes to the portal."""
        from ..core.requests_desk import Refused

        try:
            return ok(fn(request.headers.get("Authorization", "")))
        except Refused as exc:
            return jsonify({"success": False, "error": str(exc)}), exc.status
        except RuntimeError as exc:
            return jsonify({"success": False, "error": f"The portal couldn't do that: {exc}"}), 502

    def _body():
        b = request.get_json(silent=True)
        return b if isinstance(b, dict) else {}

    # --------------------------------------------- changes the agents prepare (16 plan, section 4)
    changes: Dict[str, deque] = defaultdict(deque)

    def _busy(book, who: str, most: int) -> bool:
        """True when this person asked more than `most` times in the last minute."""
        times, now = book[who], time.monotonic()
        while times and now - times[0] > 60:
            times.popleft()
        times.append(now)
        return len(times) > most

    @app.get(f"{PREFIX}/me/actions")
    @require()
    def my_actions():
        return _desk(lambda _: {**rt.actions.for_user(g.user), "catalog": rt.actions.catalog(g.user), "off": rt.actions.off()})

    @app.post(f"{PREFIX}/me/actions")
    @require()
    def prepare_action():
        """Shows what would change. Nothing is saved."""
        if _busy(changes, g.user["employee_id"], 30):
            return jsonify({"success": False, "error": "That was a lot at once. Please wait a minute."}), 429
        return _desk(lambda auth: rt.actions.prepare(g.user, _body(), auth))

    @app.get(f"{PREFIX}/me/actions/choices")
    @require()
    def action_choices():
        return _desk(lambda _: rt.actions.choices(g.user))

    @app.get(f"{PREFIX}/me/actions/<ref>")
    @require()
    def one_action(ref):
        return _desk(lambda _: rt.actions.card(g.user, ref))

    @app.post(f"{PREFIX}/me/actions/<ref>/confirm")
    @require()
    def confirm_action(ref):
        return _desk(lambda auth: rt.actions.confirm(g.user, ref, _body(), auth))

    @app.post(f"{PREFIX}/me/actions/<ref>/cancel")
    @require()
    def cancel_action(ref):
        return _desk(lambda _: rt.actions.cancel(g.user, ref, str(_body().get("reason") or "")))

    # --------------------------------------------- scenarios added from the page (16 plan, Phase G)
    @app.get(f"{PREFIX}/ops/custom-scenarios")
    @require("l3")
    def custom_list():
        return _desk(lambda _: rt.customs.info())

    @app.post(f"{PREFIX}/ops/custom-scenarios/draft")
    @require("l3")
    def custom_draft():
        if _busy(asked, g.user["employee_id"], 20):
            return jsonify({"success": False, "error": "That was a lot at once. Please wait a minute."}), 429
        return _desk(lambda _: rt.customs.draft(_body().get("text")))

    @app.post(f"{PREFIX}/ops/custom-scenarios/preview")
    @require("l3")
    def custom_preview():
        """What it would find today and the exact popup. Nothing is sent or stored."""
        from ..scenarios.custom import preview

        return _desk(lambda _: preview(rt, _body().get("rule") or {}))

    @app.post(f"{PREFIX}/ops/custom-scenarios")
    @require("l3")
    def custom_save():
        return _desk(lambda _: rt.customs.save(g.user, _body()))

    @app.post(f"{PREFIX}/ops/custom-scenarios/<sid>/state")
    @require("l3")
    def custom_state(sid):
        return _desk(lambda _: rt.customs.state(g.user, sid, str(_body().get("state") or "")))

    @app.post(f"{PREFIX}/ops/custom-suggestions/<key>")
    @require("l3")
    def custom_suggestion(key):
        return _desk(lambda _: rt.customs.decide(g.user, key, _body().get("approve") is True))

    asked: Dict[str, deque] = defaultdict(deque)

    @app.get(f"{PREFIX}/me/prompt")
    @require()
    def prompt_info():
        return _desk(lambda _: rt.prompts.info(g.user))

    @app.post(f"{PREFIX}/me/prompt")
    @require()
    def ask_prompt():
        """Sent as POST, so the sentence never shows up in an address or an access log. Changes nothing by itself."""
        if _busy(asked, g.user["employee_id"], 20):
            return jsonify({"success": False, "error": "That was a lot at once. Please wait a minute."}), 429
        return _desk(lambda auth: rt.prompts.ask(g.user, _body().get("text"), auth))

    @app.get(f"{PREFIX}/ops/prompts")
    @require("ops")
    def prompt_history():
        return _desk(lambda _: rt.prompts.history(g.user, max(1, min(500, int(request.args.get("limit", 100))))))

    @app.get(f"{PREFIX}/ops/actions")
    @require("ops")
    def action_history():
        return _desk(lambda _: rt.actions.history(g.user, max(1, min(500, int(request.args.get("limit", 100))))))

    @app.get(f"{PREFIX}/me/requests")
    @require()
    def my_requests():
        return _desk(lambda _: rt.desk.for_user(g.user))

    @app.get(f"{PREFIX}/me/requests/options")
    @require()
    def request_options():
        return _desk(lambda _: rt.desk.options(g.user["employee_id"]))

    @app.get(f"{PREFIX}/me/requests/boards")
    @require()
    def request_boards():
        return _desk(lambda auth: rt.desk.boards(g.user, request.args.get("project", ""), auth))

    @app.post(f"{PREFIX}/me/requests")
    @require()
    def new_request():
        return _desk(lambda auth: rt.desk.create(g.user, _body(), auth))

    @app.post(f"{PREFIX}/me/requests/<wf_id>/decide")
    @require()
    def decide_request(wf_id):
        return _desk(lambda auth: rt.desk.decide(g.user, wf_id, _body(), auth))

    @app.post(f"{PREFIX}/me/requests/<wf_id>/cancel")
    @require()
    def cancel_request(wf_id):
        return _desk(lambda _: rt.desk.cancel(g.user, wf_id))

    @app.post(f"{PREFIX}/me/requests/<wf_id>/seen")
    @require()
    def request_seen(wf_id):
        return _desk(lambda _: rt.desk.seen(g.user, wf_id))

    # -------------------------------------------------- questions to answer
    def _private(rows):
        if not getattr(rt, "has_extended", False):
            return rows
        from ..scenarios.extended import hide_private_notes

        return hide_private_notes(rows, g.user, rt.repo.managers())

    @app.get(f"{PREFIX}/me/questions")
    @require()
    def my_questions():
        if not getattr(rt, "has_extended", False):
            return ok([])
        from ..scenarios.extended import open_questions

        return ok(open_questions(rt, g.user["employee_id"]))

    @app.post(f"{PREFIX}/me/questions/<wf_id>/answer")
    @require()
    def answer(wf_id):
        if not getattr(rt, "has_extended", False):
            return jsonify({"success": False, "error": "not found"}), 404
        from ..scenarios.extended import answer_question

        body = request.get_json(silent=True) or {}
        res = answer_question(rt, wf_id, g.user, str(body.get("choice") or ""), body.get("note"), body.get("about"))
        if not res["ok"]:
            return jsonify({"success": False, "error": res["error"]}), res["status"]
        return ok()

    # ------------------------------------------------------ operations room
    @app.get(f"{PREFIX}/ops/overview")
    @require("ops")
    def overview():
        now = rt.now()
        day = now.date()
        since = datetime.combine(day, datetime.min.time(), s.tz)
        scen = rt.store.scenarios()
        scenarios = []
        for sid, sc in rt.supervisor.scenarios.items():
            row = scen.get(sid) or {}
            scenarios.append({"id": sid, "name": sc.name, "description": sc.description,
                              "enabled": row.get("enabled", True), "shadow_mode": row.get("shadow_mode", False),
                              "unavailable": getattr(sc, "unavailable", None), "agent": getattr(sc, "agent", None),
                              "custom": bool(getattr(sc, "custom", False)), "critical": bool(getattr(sc, "critical", False)),
                              "replaced_by": getattr(sc, "replaced_by", None), "settings": rt.scenario_settings(sid, rows=scen)})
        agents = [a.describe() for a in rt.router.agents.values()]
        return ok({
            "now": now, "mode": "shadow" if s.global_shadow else "live", "data_source": s.data_source,
            "engine_enabled": s.enabled, "tick_seconds": s.tick_seconds, "email_enabled": s.email_enabled,
            "llm_enabled": rt.llm.enabled, "read_only_verified": rt.read_only_verified,
            "last_tick": rt.supervisor.last_tick, "last_error": rt.supervisor.last_error,
            "agents": agents, "scenarios": scenarios, "stats": rt.store.day_stats(day, since),
            "open_workflows": rt.store.list_workflows(status="open", limit=100),
            "pending_suggestions": len(rt.store.pending_suggestions()) if g.user["is_admin"] and g.user["level"] != "L4" else None,
            "user": g.user,
        })

    @app.get(f"{PREFIX}/ops/feed")
    @require("ops")
    def feed():
        msg_since = int(request.args.get("msg_since", 0))
        step_since = int(request.args.get("step_since", 0))
        return ok({"messages": rt.store.messages_since(msg_since, 150), "steps": rt.store.steps_since(step_since, 100),
                   "agents": [{"key": a.key, "status": a.status, "current_task": a.current_task, "handled": a.handled}
                              for a in rt.router.agents.values()]})

    @app.get(f"{PREFIX}/ops/workflows")
    @require("ops")
    def workflows():
        d = request.args.get("date")
        day = date.fromisoformat(d) if d else rt.now().date()
        return ok(_private(rt.store.list_workflows(day=day, status=request.args.get("status") or None, limit=300)))

    @app.get(f"{PREFIX}/ops/workflows/<wf_id>")
    @require("ops")
    def workflow(wf_id):
        wf = rt.store.get_workflow(wf_id)
        if not wf:
            return jsonify({"success": False, "error": "not found"}), 404
        notifs = [n for n in rt.store.recent_notifications(500) if n.get("workflow_id") == wf_id]
        return ok({"workflow": _private([wf])[0], "steps": rt.store.steps(wf_id), "messages": rt.store.messages_for(wf_id),
                   "notifications": notifs})

    @app.get(f"{PREFIX}/ops/notifications")
    @require("ops")
    def all_notifications():
        return ok(rt.store.recent_notifications(int(request.args.get("limit", 60))))

    @app.get(f"{PREFIX}/ops/notifications/<int:notif_id>/email-preview")
    @require("ops")
    def email_preview(notif_id):
        n = rt.store.get_notification(notif_id)
        if not n:
            return Response("not found", status=404)
        return Response(email_html(n["title"], n["body"], n.get("facts") or [], n.get("severity", "info"),
                                   s.portal_url, n["title"].startswith("[Drill]")), mimetype="text/html")

    @app.get(f"{PREFIX}/ops/audit")
    @require("admin")
    def audit():
        return ok(rt.store.audit_recent(100))

    # ------------------------------------------------------------- controls
    @app.put(f"{PREFIX}/ops/scenarios/<sid>")
    @require("admin")
    def update_scenario(sid):
        sc = rt.supervisor.scenarios.get(sid)
        if not sc:
            return jsonify({"success": False, "error": "unknown scenario"}), 404
        body = request.get_json(silent=True) or {}
        if getattr(sc, "custom", False):
            return _desk(lambda _: rt.customs.state(g.user, sid, "on" if body.get("enabled") else "off"))
        row = rt.store.scenarios().get(sid) or {}
        enabled = bool(body.get("enabled", row.get("enabled", True)))
        shadow = bool(body.get("shadow_mode", row.get("shadow_mode", False)))
        cfg = {**rt.scenario_settings(sid)}
        for k, v in (body.get("settings") or {}).items():
            if k in sc.defaults:
                cfg[k] = type(sc.defaults[k])(v)
        rt.store.upsert_scenario(sid, sc.name, enabled, shadow, cfg, g.user["employee_id"], overwrite=True)
        rt.store.audit(g.user["employee_id"], "scenario.update", sid, {"enabled": enabled, "shadow_mode": shadow, "settings": cfg})
        return ok({"id": sid, "enabled": enabled, "shadow_mode": shadow, "settings": cfg})

    @app.post(f"{PREFIX}/ops/drill")
    @require("admin")
    def drill():
        body = request.get_json(silent=True) or {}
        emp = str(body.get("employee_id") or "").strip().upper()
        sc = rt.supervisor.scenarios["ATT-01"]
        target = rt.supervisor.ask("employee", "get_profile", {"employee_id": emp}) if emp else None
        if not target:
            target = {"employee_id": emp or "DRILL-001", "name": body.get("name") or "Drill Employee"}
        me = rt.supervisor.ask("employee", "get_profile", {"employee_id": g.user["employee_id"]}) or {
            "employee_id": g.user["employee_id"], "name": g.user["name"], "email": g.user.get("email")}
        rt.router.report("console", "supervisor", f"Drill requested by {me.get('name')} for {target['name']}", {}, None)
        wf_id = sc.start_drill(rt.supervisor, rt.now().date(), rt.now(), target, me)
        rt.store.audit(g.user["employee_id"], "drill.start", wf_id, {"employee_id": target["employee_id"]})
        rt.background(rt.tick_once)
        return ok({"workflow_id": wf_id})

    @app.post(f"{PREFIX}/ops/tick")
    @require("admin")
    def tick():
        return ok(rt.tick_once())

    @app.post(f"{PREFIX}/ops/workflows/<wf_id>/excuse")
    @require("l3")
    def excuse(wf_id):
        """An L3 exception: close an open case as excused. Reused exceptions feed POL-02."""
        wf = rt.store.get_workflow(wf_id)
        if not wf:
            return jsonify({"success": False, "error": "not found"}), 404
        if wf["status"] != "open":
            return jsonify({"success": False, "error": "case is already closed"}), 409
        body = request.get_json(silent=True) or {}
        code = str(body.get("reason_code") or "").strip().lower().replace(" ", "_")[:40]
        if not code:
            return jsonify({"success": False, "error": "reason_code is required"}), 400
        note = str(body.get("note") or "").strip()[:200]
        rt.supervisor.transition(wf, "EXCUSED", f"Excused by {g.user['name']}: {code}" + (f" - {note}" if note else ""),
                                 agent="policy", outcome="EXCUSED", ctx={"excused_by": g.user["employee_id"], "reason_code": code})
        rt.store.audit(g.user["employee_id"], "exception.grant", wf_id,
                       {"scenario_id": wf["scenario_id"], "employee_id": wf.get("employee_id"), "reason_code": code, "note": note})
        return ok({"workflow_id": wf_id, "outcome": "EXCUSED"})

    # ------------------------------------------------------------ learning
    def _learning(cap: str, payload: Dict[str, Any]):
        return rt.router.call("console", "learning", cap, payload, None)

    @app.get(f"{PREFIX}/learning/suggestions")
    @require("l3")
    def learning_suggestions():
        status = request.args.get("status", "pending")
        rows = rt.store.pending_suggestions() if status == "pending" else rt.store.suggestions(limit=200)
        names = {e["employee_id"]: e["name"] for e in rt.repo.employees()}
        for r in rows:
            r["scope_name"] = names.get(r.get("scope_id")) if r.get("scope_id") else "Whole organisation"
            sc = rt.supervisor.scenarios.get(r["scenario_id"])
            r["scenario_name"] = sc.name if sc else r["scenario_id"]
        return ok(rows)

    @app.post(f"{PREFIX}/learning/suggestions/<int:sid>/decide")
    @require("l3")
    def learning_decide(sid):
        body = request.get_json(silent=True) or {}
        if "approve" not in body:
            return jsonify({"success": False, "error": "approve (true/false) is required"}), 400
        res = _learning("decide", {"suggestion_id": sid, "approve": bool(body["approve"]), "by": g.user["employee_id"]})
        if not res.get("ok"):
            return jsonify({"success": False, "error": res.get("error")}), 409
        return ok(res["suggestion"])

    @app.get(f"{PREFIX}/learning/overrides")
    @require("l3")
    def learning_overrides():
        names = {e["employee_id"]: e["name"] for e in rt.repo.employees()}
        rows = []
        scen = rt.store.scenarios()
        for sid in rt.supervisor.scenarios:
            for param, scopes in (rt.scenario_settings(sid, rows=scen).get("learned_overrides") or {}).items():
                for scope_id, value in scopes.items():
                    rows.append({"scenario_id": sid, "param": param, "scope_id": scope_id,
                                 "scope_name": names.get(scope_id, scope_id), "value": value})
        return ok(rows)

    @app.post(f"{PREFIX}/learning/overrides/revert")
    @require("l3")
    def learning_revert():
        body = request.get_json(silent=True) or {}
        res = _learning("revert_override", {"scenario_id": str(body.get("scenario_id") or ""), "param": str(body.get("param") or ""),
                                            "scope_id": str(body.get("scope_id") or "").upper(), "by": g.user["employee_id"]})
        if not res.get("ok"):
            return jsonify({"success": False, "error": res.get("error")}), 404
        return ok(res)

    @app.post(f"{PREFIX}/learning/recompute")
    @require("l3")
    def learning_recompute():
        derived = _learning("derive_outcomes", {})
        rec = _learning("recompute", {})
        rt.store.audit(g.user["employee_id"], "learning.recompute", None, {"derived": derived, "suggested": rec["suggested"]})
        return ok({"derive": derived, "recompute": rec})

    # ------------------------------------------- learning from corrections
    def _team_name(scope_id, names):
        mgr = str(scope_id or "")[len("team:"):] if str(scope_id or "").lower().startswith("team:") else str(scope_id or "")
        return f"Team reporting to {names.get(mgr, mgr)}"

    def _team_key(raw):
        """A team is "team:<manager id>". Accept either form in the query string."""
        raw = (raw or "").strip()
        if not raw:
            return None
        raw = raw[len("team:"):] if raw.lower().startswith("team:") else raw
        return "team:" + raw.upper()

    def _exp_rows():
        days = max(1, min(365, int(request.args.get("days", 30))))
        rows = rt.store.experiences(since=rt.now() - timedelta(days=days),
                                    module=request.args.get("module") or None,
                                    team_id=_team_key(request.args.get("team")))
        return rows, days

    # --------------------------------------------------- administrators' daily digest
    def _digest_flows():
        today = rt.now().date()
        rows = rt.store.workflows_in_range(today - timedelta(days=30), today, scenario_id="DIG-01", limit=100)
        return sorted([w for w in rows if (w.get("context") or {}).get("digests")],
                      key=lambda w: (str(w["business_date"]), w["workflow_id"]), reverse=True)

    @app.get(f"{PREFIX}/digest")
    @require("l3")
    def digest_latest():
        """The caller's latest digest, with each case's live state next to its review and assignment.
        Being in a digest never changes a case: its state is read from the workflow."""
        flows, me = _digest_flows(), g.user["employee_id"]
        digest, source = None, None
        for w in flows:
            ds = w["context"]["digests"]
            if me in ds or (digest is None and ds):
                digest, source = ds.get(me) or next(iter(ds.values())), w
                if me in ds:
                    break
        states, cases = rt.digest.case_states(), {}
        today = rt.now().date()
        batches = []
        for w in sorted(rt.store.workflows_in_range(today - timedelta(days=7), today, scenario_id="DIG-01", limit=300),
                        key=lambda w: (str(w["business_date"]), w["workflow_id"]), reverse=True):
            b = ((w.get("context") or {}).get("batches") or {}).get(me)
            if b:
                batches.append({**b, "workflow_id": w["workflow_id"]})
        batches = batches[:20]
        wids = [wid for grp in (digest["groups"] if digest else []) for wid in grp["workflow_ids"]]
        wids += [i["workflow_id"] for b in batches for i in b["items"]]
        for wid in wids:
            wf = rt.store.get_workflow(wid) or {}
            c = states.get(wid) or {}
            cases[wid] = {"state": wf.get("state"), "status": wf.get("status"), "outcome": wf.get("outcome"),
                          "reviewed_by": c.get("reviewed_by"), "reviewed_at": c.get("reviewed_at"),
                          "assigned_to": c.get("assigned_to"), "assigned_at": c.get("assigned_at")}
        names = {e["employee_id"]: e["name"] for e in rt.repo.employees()}
        admins = rt.router.call("console", "employee", "hr_admins", {}, None)
        return ok({"digest": digest, "workflow_id": source["workflow_id"] if source else None, "cases": cases,
                   "critical_batches": batches, "critical_waiting": rt.digest.waiting() if rt.digest.enabled else 0,
                   "unreviewed": sum(1 for c in cases.values() if not c["reviewed_by"]),
                   "waiting_for_next_digest": len(rt.digest.held()) if rt.digest.enabled else 0,
                   "baseline": rt.digest.baseline(), "enabled": rt.digest.enabled,
                   "assignees": [{"employee_id": a["employee_id"], "name": a["name"]} for a in admins],
                   "names": {k: v for k, v in names.items() if k in {c["assigned_to"] for c in cases.values() if c["assigned_to"]}
                             | {c["reviewed_by"] for c in cases.values() if c["reviewed_by"]}},
                   "history": [{"workflow_id": w["workflow_id"], "date": w["business_date"],
                                "first_start": bool(w["context"].get("first_start"))} for w in flows[:14]]})

    def _case_ids():
        body = request.get_json(silent=True) or {}
        ids = [str(i) for i in (body.get("workflow_ids") or []) if i]
        return body, ids[:500]

    @app.post(f"{PREFIX}/digest/review")
    @require("l3")
    def digest_review():
        body, ids = _case_ids()
        if not ids:
            return jsonify({"success": False, "error": "workflow_ids is required"}), 400
        return ok(rt.digest.review(ids, g.user["employee_id"], reviewed=body.get("reviewed", True) is not False))

    @app.post(f"{PREFIX}/digest/assign")
    @require("l3")
    def digest_assign():
        body, ids = _case_ids()
        who = str(body.get("assignee_id") or "").strip().upper()
        if not ids or not who:
            return jsonify({"success": False, "error": "workflow_ids and assignee_id are required"}), 400
        admins = {a["employee_id"] for a in rt.router.call("console", "employee", "hr_admins", {}, None)}
        if who not in admins:
            return jsonify({"success": False, "error": "assignee must be an active L2 or L3 administrator"}), 400
        return ok(rt.digest.assign(ids, who, g.user["employee_id"]))

    @app.get(f"{PREFIX}/learning/experience")
    @require("ops")
    def learning_funnel():
        """raised -> delivered -> opened -> helped -> fixed -> recurred. Aggregates only, no names."""
        from ..learning.experience import funnel, measures

        rows, days = _exp_rows()
        people = len([e for e in rt.repo.employees() if e.get("active", True)])
        return ok({"days": days, "funnel": funnel(rows), "measures": measures(rows, people, days / 7),
                   "capture": rt.settings.learning_capture, "apply": rt.settings.learning_apply})

    @app.get(f"{PREFIX}/learning/quality")
    @require("ops")
    def learning_quality():
        from ..learning.experience import quality

        rows, days = _exp_rows()
        return ok({"days": days, "alerts": quality(rows)})

    @app.get(f"{PREFIX}/learning/playbook")
    @require("l3")
    def learning_playbook():
        status = request.args.get("status") or None
        names = {e["employee_id"]: e["name"] for e in rt.repo.employees()}
        rows = rt.store.playbook_entries(status=status, limit=300)
        for r in rows:
            r["scope_name"] = "Whole organisation" if r["scope_type"] == "global" else \
                (_team_name(r["scope_id"], names) if r["scope_type"] == "team" else names.get(r["scope_id"], r["scope_id"]))
        return ok(rows, version=rt.store.active_playbook_version())

    def _pb_result(res):
        if not res.get("ok"):
            return jsonify({"success": False, "error": res.get("error")}), 409
        return ok(res)

    @app.post(f"{PREFIX}/learning/playbook/<int:entry_id>/decide")
    @require("l3")
    def learning_playbook_decide(entry_id):
        body = request.get_json(silent=True) or {}
        if "approve" not in body:
            return jsonify({"success": False, "error": "approve (true/false) is required"}), 400
        return _pb_result(_learning("decide_playbook", {"entry_id": entry_id, "approve": bool(body["approve"]),
                                                        "by": g.user["employee_id"]}))

    @app.post(f"{PREFIX}/learning/playbook/<int:entry_id>/retire")
    @require("l3")
    def learning_playbook_retire(entry_id):
        return _pb_result(_learning("retire_playbook", {"entry_id": entry_id, "by": g.user["employee_id"]}))

    @app.post(f"{PREFIX}/learning/playbook/learn")
    @require("l3")
    def learning_playbook_learn():
        exp = _learning("derive_experiences", {})
        res = _learning("learn_from_experiences", {})
        rt.store.audit(g.user["employee_id"], "learning.learn", None, {"experiences": exp, "proposed": res["proposed"]})
        return ok({"experiences": exp, "learn": res})

    @app.get(f"{PREFIX}/learning/settings")
    @require("l3")
    def learning_settings():
        from ..learning.adapters import all_adapters

        return ok({"capture": rt.settings.learning_capture, "apply": rt.settings.learning_apply,
                   "modules": rt.loop.module_settings(),
                   "variant_tests": rt.store.get_policy("learning.variant_tests", {}) or {},
                   "issue_types": sorted({(a.module, a.issue_type) for a in all_adapters()}),
                   "playbook_version": rt.store.active_playbook_version()})

    @app.put(f"{PREFIX}/learning/settings")
    @require("l3")
    def learning_settings_save():
        """Per module capture / apply switches, and variant tests (off by default, low-risk assists only)."""
        from ..learning.adapters import MODULES, all_adapters

        body = request.get_json(silent=True) or {}
        if "modules" in body:
            mods = rt.loop.module_settings()
            for m, flags in (body.get("modules") or {}).items():
                if m in MODULES and isinstance(flags, dict):
                    mods[m] = {k: bool(flags.get(k, mods[m][k])) for k in ("capture", "apply")}
            rt.store.set_policy("learning.modules", mods, g.user["employee_id"])
        if "variant_tests" in body:
            known = {a.issue_type for a in all_adapters() if len(a.assists) > 1}
            tests = {k: max(0.0, min(0.5, float(v))) for k, v in (body.get("variant_tests") or {}).items()
                     if k in known and float(v or 0) > 0}
            rt.store.set_policy("learning.variant_tests", tests, g.user["employee_id"])
        rt.store.audit(g.user["employee_id"], "learning.settings", None,
                       {k: body.get(k) for k in ("modules", "variant_tests") if k in body})
        return learning_settings()

    # ------------------------------------------- 13 plan: the Learning tab
    @app.get(f"{PREFIX}/learning/coverage")
    @require("ops")
    def learning_coverage():
        """Per scenario: adapter, learning ready, cases, experiences, people, weeks to the gate. No names."""
        from ..learning.ready import coverage

        days = max(7, min(365, int(request.args.get("days", 90))))
        return ok({"days": days, "rows": coverage(rt, days)})

    @app.get(f"{PREFIX}/learning/runs")
    @require("ops")
    def learning_runs():
        """Each recompute: how many experiences, what was proposed, and which gate held each issue type back."""
        return ok(rt.store.learning_runs(max(1, min(200, int(request.args.get("limit", 30))))))

    @app.get(f"{PREFIX}/learning/effect")
    @require("ops")
    def learning_effect():
        from ..learning.ready import effect

        rows, days = _exp_rows()
        return ok({"days": days, "rows": effect(rows)})

    @app.get(f"{PREFIX}/learning/safety")
    @require("l3")
    def learning_safety():
        from ..learning.ready import safety

        return ok(safety(rt))

    @app.put(f"{PREFIX}/learning/freeze")
    @require("l3")
    def learning_freeze():
        """Freeze: recording continues; recompute and apply stop until unfrozen (13 plan, section 10.3)."""
        body = request.get_json(silent=True) or {}
        if "on" not in body:
            return jsonify({"success": False, "error": "on (true/false) is required"}), 400
        reason = str(body.get("reason") or "").strip()[:300]
        if body["on"] and not reason:
            return jsonify({"success": False, "error": "say why learning is being frozen"}), 400
        val = {"on": bool(body["on"]), "reason": reason, "by": g.user["employee_id"], "at": rt.now().isoformat()}
        rt.store.set_policy("learning.freeze", val, g.user["employee_id"])
        rt.store.audit(g.user["employee_id"], "learning.freeze" if val["on"] else "learning.unfreeze", None, val)
        return ok({"frozen": rt.loop.frozen(), **val})

    @app.put(f"{PREFIX}/learning/gates")
    @require("l3")
    def learning_gates():
        """Tune the evidence gates for one issue type. Never below the floor (5 cases from 5 people, 3 per team)."""
        from ..learning.ready import GATE_FLOOR

        body = request.get_json(silent=True) or {}
        issue = str(body.get("issue_type") or "").strip()
        if not issue:
            return jsonify({"success": False, "error": "issue_type is required"}), 400
        gates = rt.store.get_policy("learning.gates", {}) or {}
        cur = dict(gates.get(issue) or {})
        for k, floor in GATE_FLOOR.items():
            if k in body and body[k] is not None:
                try:
                    v = int(body[k])
                except (TypeError, ValueError):
                    return jsonify({"success": False, "error": f"{k} must be a whole number"}), 400
                if v < floor:
                    return jsonify({"success": False, "error": f"{k} cannot go below {floor}"}), 400
                cur[k] = v
        if body.get("reset"):
            cur = {}
        gates[issue] = cur
        if not cur:
            gates.pop(issue, None)
        rt.store.set_policy("learning.gates", gates, g.user["employee_id"])
        rt.store.audit(g.user["employee_id"], "learning.gates", issue, cur)
        return ok({"issue_type": issue, "gates": cur})

    @app.post(f"{PREFIX}/learning/erase")
    @require("l3")
    def learning_erase():
        """Remove one person from the agents' learning records (erasure request). The app is not touched."""
        from ..learning.upkeep import erase

        body = request.get_json(silent=True) or {}
        res = erase(rt, str(body.get("employee_id") or ""), g.user["employee_id"])
        if not res.get("ok"):
            return jsonify({"success": False, "error": res.get("error")}), 400
        return ok(res)

    # ------------------------------------------- 11 plan: register, knowledge, drafts
    def _is_hr(u) -> bool:
        return u["level"] in ("L2", "L3", "L5") and u["level"] != "L4" or (u["is_admin"] and u["level"] != "L4")

    @app.get(f"{PREFIX}/ops/register")
    @require("ops")
    def scenario_register():
        """E5: every catalogue scenario with its code, owner agent, on/off, why it cannot run, last run, cases."""
        from ..scenarios.register import build

        return ok(build(rt))

    @app.get(f"{PREFIX}/knowledge/documents")
    @require("ops")
    def kb_documents():
        from ..knowledge.policy_kb import PolicyKB

        return ok([PolicyKB._public(d) for d in PolicyKB(rt).documents(include_retired=True)])

    @app.post(f"{PREFIX}/knowledge/documents")
    @require()
    def kb_add():
        """HR (L2/L3) adds a policy document as text. A newer version with the same name retires the old one."""
        if not _is_hr(g.user):
            return jsonify({"success": False, "error": "forbidden: HR (L2/L3) only"}), 403
        from ..knowledge.policy_kb import PolicyKB

        body = request.get_json(silent=True) or {}
        res = PolicyKB(rt).add(body.get("name"), body.get("text"), body.get("effective"), g.user["employee_id"])
        return ok(res["document"]) if res["ok"] else (jsonify({"success": False, "error": res["error"]}), 400)

    @app.post(f"{PREFIX}/knowledge/documents/<int:doc_id>/retire")
    @require()
    def kb_retire(doc_id):
        if not _is_hr(g.user):
            return jsonify({"success": False, "error": "forbidden: HR (L2/L3) only"}), 403
        from ..knowledge.policy_kb import PolicyKB

        res = PolicyKB(rt).retire(doc_id, g.user["employee_id"])
        return ok(res) if res["ok"] else (jsonify({"success": False, "error": res["error"]}), 404)

    @app.post(f"{PREFIX}/me/policy-answer")
    @require()
    def policy_answer():
        """Y4: answer from the HR policy documents with the source quoted. Sent as POST so the question
        never appears in a URL or an access log."""
        from ..knowledge.policy_kb import PolicyKB

        q = str((request.get_json(silent=True) or {}).get("question") or "").strip()
        if len(q) < 3:
            return jsonify({"success": False, "error": "question is required"}), 400
        return ok(PolicyKB(rt).answer(q))

    @app.post(f"{PREFIX}/drafts/letter")
    @require()
    def draft_letter():
        """Y6: a letter or email drafted from a template for HR to check and send themselves."""
        if not _is_hr(g.user):
            return jsonify({"success": False, "error": "forbidden: HR (L2/L3) only"}), 403
        from ..knowledge.letters import draft

        body = request.get_json(silent=True) or {}
        res = draft(rt, str(body.get("kind") or ""), str(body.get("employee_id") or "").upper(),
                    body.get("fields") or {}, g.user["employee_id"])
        return ok(res) if res["ok"] else (jsonify({"success": False, "error": res["error"]}), 400)

    FAULTS = {"no_power": "Does not power on", "broken": "Physically broken", "slow": "Very slow or freezing",
              "accessory": "Charger or accessory problem", "other": "Something else"}

    @app.post(f"{PREFIX}/me/asset-fault")
    @require()
    def asset_fault():
        """S9: report a fault on an asset you hold. Admins are told; nothing in the asset register changes."""
        body = request.get_json(silent=True) or {}
        emp, asset_id, problem = g.user["employee_id"], str(body.get("asset_id") or ""), str(body.get("problem") or "")
        mine = {a["asset_id"]: a for a in rt.repo.assets_for(emp)}
        if asset_id not in mine:
            return jsonify({"success": False, "error": "that asset is not recorded against you"}), 404
        if problem not in FAULTS:
            return jsonify({"success": False, "error": f"problem must be one of {', '.join(FAULTS)}"}), 400
        now = rt.now()
        a = mine[asset_id]
        who = rt.supervisor.ask("employee", "get_profile", {"employee_id": emp}) or {}
        note = str(body.get("note") or "").strip()[:300]
        ctx = {"title": f"Fault reported: {a.get('name') or asset_id}",
               "body": f"{who.get('name') or emp} reports: {FAULTS[problem]}.",
               "facts": [{"label": "Asset", "value": f"{asset_id} {a.get('name') or ''}".strip()},
                         {"label": "Serial", "value": a.get("serial") or "-"}]
               + ([{"label": "Note", "value": note}] if note else []),
               "employee_name": who.get("name") or emp, "case_key": f"{emp}:{asset_id}:{now:%Y%m%d%H%M}"}
        if "S9" not in rt.supervisor.scenarios:
            return jsonify({"success": False, "error": "fault reports need the real-data checks"}), 503
        wid = rt.supervisor.start_workflow("S9", now.date(), emp, ctx["case_key"], ctx, now)
        rt.store.audit(emp, "asset.fault", asset_id, {"problem": problem})
        return ok({"workflow_id": wid, "reported": bool(wid)})

    # ------------------------------------------------- L4 read-only trends
    @app.get(f"{PREFIX}/ops/trends")
    @require("ops")
    def trends():
        """Exceptions and trends only - aggregate numbers, no names, no controls."""
        day = rt.now().date()
        weekly = rt.router.call("console", "analytics", "weekly_trends", {"day": day}, None)
        health = rt.router.call("console", "analytics", "org_health", {"day": day}, None)
        return ok({"weekly": weekly, "health": health})

    return app
