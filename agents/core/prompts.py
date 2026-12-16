"""The prompt box: one sentence from a manager or admin, answered with a table or a change card (16 plan, Phase F).

    sentence -> planner (fixed patterns, then Gemini) -> names and IDs matched here -> table or change card

The planner only proposes. Here everything is checked: the query runs on a copy with the rows this person may see
(core/safe_query.py), a change goes to the action engine (core/actions.py), which checks the rights again and waits for
Confirm. Nothing is ever changed by a sentence alone.
"""
from __future__ import annotations

import difflib
import re
import time
from datetime import timedelta
from typing import Any, Dict, List, Optional

from ..llm import planner
from . import safe_query as sq
from .actions import MAX_LINES
from .requests_desk import Refused, norm

MAX_CHARS = 500
PEOPLE_FIELDS = ("employee", "manager")
HINT = "I couldn’t understand that. Try one of these, or say it in another way."


class Choose(Exception):
    """Two people share the name, or something is missing: the person picks, and the sentence is asked again."""

    def __init__(self, text: str, options: List[Dict[str, str]]):
        super().__init__(text)
        self.text, self.options = text, options


class PromptBox:
    def __init__(self, rt):
        self.rt = rt

    # --------------------------------------------------------------- switches
    def off(self) -> str:
        if not self.rt.settings.prompt_enabled or self.rt.store.get_policy("switch.prompt", True) is False:
            return "The prompt box is switched off."
        if not self.rt.store.changes_ready:
            return "The prompt box needs database migration 008 first."
        return ""

    @property
    def gemini(self) -> bool:
        s = self.rt.settings
        return bool(s.prompt_llm and s.gemini_api_key)

    def info(self, user) -> Dict[str, Any]:
        """What the page needs to draw the box."""
        eng = self.rt.actions
        if not eng.is_manager(user):
            raise Refused("The prompt box is for managers and admins.", 403)
        mine = []
        if self.rt.store.changes_ready:
            for r in self.rt.store.prompts(norm(user["employee_id"]), 60):
                if r["prompt"] not in mine and r["kind"] != "refused":
                    mine.append(r["prompt"])
        return {"off": self.off(), "gemini": self.gemini, "examples": planner.EXAMPLES["admin" if eng.is_admin(user) else "manager"], "last": mine[:5]}

    # ------------------------------------------------------------------- asking
    def ask(self, user, text: str, auth: str) -> Dict[str, Any]:
        eng, started = self.rt.actions, time.perf_counter()
        if not eng.is_manager(user):
            raise Refused("The prompt box is for managers and admins.", 403)
        if why := self.off():
            raise Refused(why, 503)
        text = " ".join(str(text or "").split())
        if len(text) < 3:
            raise Refused("Please type what you want to see or change.")
        if len(text) > MAX_CHARS:
            raise Refused(f"Please keep it under {MAX_CHARS} characters.")
        log: Dict[str, Any] = {"query": None, "row_count": None, "action_id": None}
        kept = text
        try:
            plan = planner.refusal(text)
            if plan:
                if "password" in plan["text"]:
                    kept = "(a request about a password, not stored)"
                out, kind = {"kind": "text", "text": plan["text"], "page": plan["page"], "label": plan["label"], "refused": True}, "refused"
            else:
                out, kind = self._answer(user, text, auth, log)
        except Choose as c:
            out, kind = {"kind": "choose", "text": c.text, "options": c.options}, "unclear"
        except Refused as exc:
            out, kind = {"kind": "text", "text": str(exc), "refused": True}, "refused"
        agent = out.get("agent") or "supervisor"
        out["agent"], out["agent_name"] = agent, self.rt.router.agents[agent].name if agent in self.rt.router.agents else "Agents"
        ms = int((time.perf_counter() - started) * 1000)
        try:
            self.rt.store.add_prompt({"employee_id": norm(user["employee_id"]), "prompt": kept, "kind": kind, "ms": ms, "created_at": self.rt.now(), **log})
        except Exception as exc:
            print(f"[PROMPT] history not saved: {type(exc).__name__}: {exc}")
        return out

    def _answer(self, user, text, auth, log):
        scope = sq.Scope(self.rt, user)
        plan = planner.patterns(text, scope.today)
        problem = ""
        for attempt in (1, 2):
            if plan is None or problem:
                if not self.gemini:
                    return self._unclear(user), "unclear"
                try:
                    plan = planner.ask_gemini(self.rt.settings, text, scope.today, sq.schema(scope.all), self.rt.actions.catalog(user), problem)
                except planner.PlannerDown as exc:
                    print(f"[PROMPT] language planner unavailable: {exc.reason}")
                    return self._unclear(user, f"I couldn’t reach the language service ({exc.reason}). The common requests still work; please retry this request in a moment. "), "unclear"
            try:
                return self._carry_out(user, scope, text, plan, auth, log)
            except Refused as exc:
                problem = getattr(exc, "detail", "")
                if not problem or attempt == 2 or not self.gemini:
                    raise
        raise Refused(HINT)

    def _unclear(self, user, why: str = "") -> Dict[str, Any]:
        admin = self.rt.actions.is_admin(user)
        return {"kind": "choose", "text": why + HINT, "options": [{"label": e, "prompt": e} for e in planner.EXAMPLES["admin" if admin else "manager"]]}

    def _carry_out(self, user, scope, text, plan, auth, log):
        if plan["kind"] == "help":
            from ..knowledge.scenario_kb import explain

            found = explain(self.rt, plan["topic"])
            return ({"kind": "text", **found}, "question") if found else (self._unclear(user, "I don’t watch for that. "), "unclear")
        if plan["kind"] == "ask":
            return ({"kind": "ask", "text": plan["text"]}, "unclear") if plan.get("text") else (self._unclear(user), "unclear")
        if plan["kind"] == "query":
            return self._query(scope, text, plan, log), "question"
        if plan["kind"] == "change":
            return self._change(user, scope, text, plan, auth, log), "action"
        return self._unclear(user), "unclear"

    # ---------------------------------------------------------------- questions
    def _params(self, scope, text, plan) -> Dict[str, Any]:
        out = {"me": scope.me, **(plan.get("values") or {})}
        for key, name in (plan.get("people") or {}).items():
            e = self.person(scope, name, text)
            if e not in scope.seen:
                raise Refused(f"{scope.name(e)} isn’t in your team, so I can’t show that.", 403)
            out[key] = e
        return out

    def _query(self, scope, text, plan, log) -> Dict[str, Any]:
        params = self._params(scope, text, plan)
        log["query"] = plan["sql"]
        res = sq.run(scope, plan["sql"], params)
        log["row_count"] = len(res["rows"])

        def fill(s: str) -> str:
            for k in plan.get("people") or {}:
                s = s.replace("{" + k + "}", self.rt.actions.label(params[k]))
            return s
        shown = re.sub(r":([a-z]\w*)", lambda m: (str(params[m[1]]) if isinstance(params.get(m[1]), (int, float)) else f"'{params[m[1]]}'") if m[1] in params else m[0], plan["sql"])
        agent = plan.get("agent") or (sq.TABLES[res["tables"][0]][1] if res["tables"] else "supervisor")
        whose = "All employees." if scope.all else f"Only you and your team ({len(scope.team)} {'person' if len(scope.team) == 1 else 'people'}) were looked at."
        if scope.all and "in_my_team" in plan["sql"] and not scope.team:
            whose = "Nobody reports to you, so “my team” means all employees."
        self.rt.router.report(agent, "supervisor", f"answered a question with {len(res['rows'])} rows", {}, None)
        return {"kind": "table", "agent": agent, "title": fill(plan.get("title") or "Result"), **sq.table(res),
                "how": " ".join(x for x in (fill(plan.get("how") or ""), whose) if x), "read": sq.read_in_words(res["tables"]), "sql": shown}

    # ------------------------------------------------------------------ changes
    def _change(self, user, scope, text, plan, auth, log) -> Dict[str, Any]:
        eng = self.rt.actions
        a = eng.actions.get(plan["action"])
        if not a:
            raise Refused("The agents don’t have an action for that.")
        known = {n for n, *_ in a.fields}
        items = plan.get("items") or []
        if plan.get("rows"):
            log["query"] = plan["rows"]
            got = sq.run(scope, plan["rows"], self._params(scope, text, plan), limit=MAX_LINES)
            if got["more"]:
                raise Refused(f"That is about more than {MAX_LINES} people or records. At most {MAX_LINES} can be changed at a time. Please ask for a smaller group.")
            if not got["rows"]:
                raise Refused(plan.get("none") or "Nobody fits that, so there is nothing to change.")
            items = [{**(plan.get("common") or {}), **{k: v for k, v in r.items() if v is not None}} for r in got["rows"]]
        if len(items) > MAX_LINES:
            raise Refused(f"At most {MAX_LINES} people or records can be changed at a time. This would be {len(items)}.")
        clean = []
        for it in items:
            extra = [k for k in it if k not in known]
            if extra and not plan.get("rows"):  # the planner made up a field: never a guess
                raise Refused(HINT)
            it = {k: v for k, v in it.items() if k in known}
            for k in PEOPLE_FIELDS:
                if it.get(k):
                    it[k] = self.person(scope, it[k], text)
            clean.append(self._complete(scope, plan["action"], it, text))
        if not clean:
            raise Refused(HINT)
        card = eng.prepare(user, {"action": plan["action"], "items": clean, "reason": plan.get("reason"), "source": "prompt"}, auth)
        log["action_id"], log["row_count"] = card["id"], len(card["lines"])
        return {"kind": "card", "agent": a.agent, "title": card["title"], "card": card}

    def _complete(self, scope, action: str, it: Dict[str, Any], text: str) -> Dict[str, Any]:
        """Fills what the sentence left out, when there is only one possibility. Otherwise it asks."""
        if action == "task.new" and not it.get("project") and it.get("employee"):
            e = it["employee"]
            works = {str(c["project_id"]) for c in scope.repo.contributors() if norm(c["employee_id"]) == e} | \
                {str(t["project_id"]) for t in scope.repo.all_open_tasks() if e in [norm(x) for x in t.get("assignee_ids") or []]}
            mine = [p for k, p in scope.projects.items() if scope.manages(k) and p["status"] not in ("inactive", "completed", "cancelled", "canceled", "closed")]
            fit = [p for p in mine if str(p["project_id"]) in works] or mine
            if len(fit) != 1:
                if not fit:
                    raise Refused("You don’t manage a project, so you can’t create a task. An admin can do it.")
                raise Choose("In which project?", [{"label": p["name"], "prompt": f"{text.rstrip(' .')} in {p['name']}"} for p in fit[:8]])
            it["project"] = str(fit[0]["project_id"])
        if action == "intern.change" and not it.get("phase"):
            keys = {"unpaid internship": "unpaid", "paid internship": "paid", "probation": "probation", "post probation": "postprob"}
            phases = next((i["phases"] for i in scope.repo.intern_records() if norm(i["employee_id"]) == it.get("employee")), [])
            now = [p for p in phases if p["start"] and p["start"] <= scope.today and (not p["end"] or scope.today <= p["end"])] or \
                [p for p in phases if p["end"]][-1:]
            if not now:
                raise Refused(f"{scope.name(it.get('employee'))} has no internship phase with dates. Please fill it in on the Interns page first.")
            it["phase"] = keys[now[-1]["name"].lower()]
        return it

    # ------------------------------------------------------------------ people
    def person(self, scope, text: Any, sentence: str) -> str:
        """The employee ID for "emp14", "EMP014", "Priya" or "me". Two people with that name: ask which one."""
        raw = re.sub(r"(?:'s|’s)$", "", str(text or "").strip())
        raw = re.sub(r"^(?:the )?(?:employee|intern|manager|mr|ms|mrs)\.?\s+", "", raw, flags=re.I)
        if raw.lower() in planner.ME:
            return scope.me
        if m := re.fullmatch(r"(?:emp)[\s\-]*0*(\d+)", raw, re.I):
            hit = [e for e in scope.people if re.fullmatch(rf"EMP-?0*{m[1]}", e)]
            if not hit:
                raise Refused(f"There is no employee {raw.upper()}.")
            return hit[0]
        if norm(raw) in scope.people:
            return norm(raw)
        key = raw.casefold()
        words = key.split()

        def look(ids):
            names = {e: str(scope.people[e].get("name") or "").casefold() for e in ids}
            for fits in (lambda n: n == key, lambda n: bool(words) and all(w in n.split() for w in words),
                         lambda n: len(key) >= 3 and any(p.startswith(key) for p in n.split())):
                hit = [e for e, n in names.items() if fits(n)]
                if hit:
                    active = [e for e in hit if scope.people[e].get("active", True)]
                    return hit if len(hit) == 1 else active if len(active) == 1 else hit
            return []
        hits = look(scope.seen) or look(scope.people)  # somebody else's team: the rights check says so, in plain words
        if len(hits) == 1:
            return hits[0]

        def again(e):
            return re.sub(rf"(?<!\w){re.escape(raw)}(?!\w)", e, sentence, count=1, flags=re.I)
        if len(hits) > 1:
            raise Choose(f"Which {raw} do you mean?", [{"label": f"{scope.name(e)} ({e})", "sub": scope.people[e].get("department") or "", "prompt": again(e)} for e in sorted(hits)[:8]])
        pool = {str(scope.people[e].get("name") or "").casefold(): e for e in scope.seen}
        pool.update({n.split()[0]: e for n, e in list(pool.items()) if n})
        near = list(dict.fromkeys(pool[n] for n in difflib.get_close_matches(key, pool, 3, 0.75)))
        if near:
            raise Choose(f"I can’t find “{raw}”. Did you mean one of these?", [{"label": f"{scope.name(e)} ({e})", "sub": scope.people[e].get("department") or "", "prompt": again(e)} for e in near])
        raise Refused(f"I can’t find “{raw[:60]}” in the employee list.")

    # ----------------------------------------------------------------- history
    def history(self, user, limit: int = 100) -> List[Dict[str, Any]]:
        """Admins see everyone's; a manager only their own, because sentences can hold private things."""
        eng = self.rt.actions
        if not eng.is_manager(user) or not self.rt.store.changes_ready:
            return []
        rows = self.rt.store.prompts(None if eng.is_admin(user) else norm(user["employee_id"]), limit)
        return [{**r, "name": eng.name(r["employee_id"])} for r in rows]

    def tidy(self) -> int:
        """Once a day: prompts older than 180 days are removed."""
        day = self.rt.now().date().isoformat()
        if not self.rt.store.changes_ready or self.__dict__.get("_tidied") == day:
            return 0
        self._tidied = day
        return self.rt.store.purge_prompts(self.rt.now() - timedelta(days=self.rt.settings.prompt_days)) or 0
