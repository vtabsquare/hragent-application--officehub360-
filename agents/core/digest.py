"""L3 daily digest: one consolidated note a day instead of one message per case.

What it does
- Cases meant for an administrator (L2/L3) are classed as critical, high or routine.
  Critical ones are delivered at once, as before. Everything else is held (the
  notification row gets status "held") and goes out in one digest per person per day.
- First start: the agents find everything that is already wrong on day one. For a short
  window (AGENTS_DIGEST_BASELINE_MINUTES) all admin notices are held, then ONE summary
  is sent, with the critical cases at the top. Nothing is discarded. Cases found after
  that follow the normal rules.
- A case that is in a digest is not resolved by that. Whether it is reviewed or assigned
  is kept apart (policy "digest.cases"); the case itself is only closed by the data.
- Nothing here writes to the HRMS data. Individual cases, their experience records and
  their workflows are untouched; the digest only changes how admins are told.
"""
from __future__ import annotations

import hashlib
import json
from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional, Tuple

BASELINE_KEY = "notify.baseline"
CASES_KEY = "digest.cases"
CRIT_KEY = "digest.critical"        # {"pending": {notice id: when it started waiting}, "claims": {notice id: when it was taken}}
FP_KEY = "digest.fingerprints"      # {"workflow|template|person": fingerprint of what was last said}
KEEP_DAYS = 60
CLAIM_TIMEOUT_MIN = 5               # a batch taken by a worker that never finished is given back after this

# Sent at once. Security and unauthorised use of access or approvals.
CRITICAL = {
    "F4": "Repeated failed sign-ins",
    "F5": "Inactive employee can still sign in",
    "Q6": "Request approved by its own requester",
    # 11 plan
    "F8": "Many forced sign-outs",
    "R6": "Role permissions changed",
}
# Data integrity and access reviews: in the digest, listed first.
HIGH = {
    "R5": "Reporting loop",
    "S5": "Asset record conflicts",
    "O4": "Approved comp-off not credited",
    "A9": "Checked in while on approved leave",
    "R7": "Review of admin access",
    "G3": "Sessions left open overnight",
    # 11 plan
    "G2": "Backup failed or is old",
    "G4": "Sharp drop in records",
    "G5": "Sensitive settings changed",
    "V14": "Leave reset did not run",
    "E4": "Records left behind by deleted employees",
    "L1": "Decided by someone other than the reporting manager",
    "I5": "Intern records that disagree",
}
# Time-sensitive escalations and notes that are already digests: always delivered as they are.
DIRECT = {"ATT-01", "ATT-02", "PRM-01", "LEV-01", "EOD-01", "LRN-02", "ANL-02", "ANL-03", "DIG-01"}

# What a batch of critical alerts is grouped by (together with the administrator).
CATEGORY = {"F4": "Security and access", "F5": "Security and access", "Q6": "Approvals and policy",
            "F8": "Security and access", "R6": "Security and access"}


def category(scenario_id: str) -> str:
    return CATEGORY.get(scenario_id, "Escalations")


def is_escalation(template: str) -> bool:
    """The existing rule for a case still unfixed after its window sends "<template>_unfixed"."""
    return str(template or "").endswith("_unfixed")


def fingerprint(title: Any, body: Any, facts: Any) -> str:
    return hashlib.sha1(json.dumps([title, body, facts], sort_keys=True, default=str).encode()).hexdigest()[:10]


TIER_LABEL = {"critical": "Critical", "high": "High priority", "routine": "Routine"}
TIER_ORDER = ("critical", "high", "routine")


def tier(scenario_id: str) -> str:
    if scenario_id in CRITICAL:
        return "critical"
    if scenario_id in HIGH:
        return "high"
    return "routine"


def _iso(d: Optional[datetime]) -> Optional[str]:
    return d.isoformat() if d else None


def _parse(s: Any) -> Optional[datetime]:
    try:
        return datetime.fromisoformat(str(s))
    except (TypeError, ValueError):
        return None


class DigestService:
    def __init__(self, rt):
        self.rt = rt

    # ------------------------------------------------------------ switches
    @property
    def enabled(self) -> bool:
        return bool(self.rt.settings.digest_on)

    # ---------------------------------------------------- first-start window
    def baseline(self) -> Dict[str, Any]:
        return self.rt.store.get_policy(BASELINE_KEY) or {}

    def baseline_open(self) -> bool:
        return self.enabled and self.baseline().get("state") == "open"

    def ensure_baseline(self, now: datetime) -> None:
        """Called at the start of every tick: the very first one opens the first-start window."""
        if not self.enabled or self.baseline():
            return
        self.rt.store.set_policy(BASELINE_KEY, {"state": "open", "started_at": _iso(now),
                                                "minutes": int(self.rt.settings.digest_baseline_minutes)}, "system")
        self.rt.store.audit("system", "digest.baseline_started", None,
                            {"minutes": int(self.rt.settings.digest_baseline_minutes)})

    def baseline_elapsed(self, now: datetime) -> bool:
        b = self.baseline()
        started = _parse(b.get("started_at"))
        return bool(b.get("state") == "open" and started
                    and now >= started + timedelta(minutes=int(b.get("minutes") or 0)))

    def close_baseline(self, now: datetime, cases: int) -> None:
        b = dict(self.baseline())
        b.update({"state": "done", "closed_at": _iso(now), "cases": cases})
        self.rt.store.set_policy(BASELINE_KEY, b, "system")
        self.rt.store.audit("system", "digest.baseline_done", None, {"cases": cases})

    # -------------------------------------------------------- hold decision
    def hold_reason(self, wf: Optional[Dict[str, Any]], audience: str, template: str = "") -> Optional[str]:
        """None = deliver now. "baseline" and "digest" = hold for the digest. "batch" = a critical alert or
        an escalation, which waits one short window so related ones leave as a single message."""
        if not self.enabled or audience != "admin" or not wf or wf.get("drill"):
            return None
        sid = wf.get("scenario_id") or ""
        if sid in DIRECT:
            return None
        if self.baseline_open():
            return "baseline"
        if sid in self.rt.settings.emergency_set:
            return None  # a security emergency is never delayed
        if tier(sid) == "critical" or is_escalation(template):
            return "batch" if int(self.rt.settings.critical_batch_seconds) > 0 else None
        return "digest"

    def applies(self, wf: Optional[Dict[str, Any]], audience: str) -> bool:
        return bool(self.enabled and audience == "admin" and wf and not wf.get("drill")
                    and (wf.get("scenario_id") or "") not in DIRECT)

    def gate(self, workflow_id: str, template: str, recipient: str, fp: str) -> str:
        """Same case, same words, already told: "same" (send nothing). A case whose message has materially
        changed is "changed" (send again, once per change). First time is "new"."""
        m = dict(self.rt.store.get_policy(FP_KEY) or {})
        key = f"{workflow_id}|{template}|{recipient}"
        old = m.get(key)
        if old == fp:
            return "same"
        m.pop(key, None)
        m[key] = fp
        for k in list(m)[:max(0, len(m) - 5000)]:
            del m[k]
        self.rt.store.set_policy(FP_KEY, m, "system")
        return "new" if old is None else "changed"

    # --------------------------------------------------- critical batching
    def _crit(self) -> Dict[str, Dict[str, str]]:
        s = self.rt.store.get_policy(CRIT_KEY) or {}
        return {"pending": dict(s.get("pending") or {}), "claims": dict(s.get("claims") or {})}

    def mark_pending(self, notif_id: int, now: datetime) -> None:
        s = self._crit()
        s["pending"][str(notif_id)] = _iso(now)
        self.rt.store.set_policy(CRIT_KEY, s, "system")

    def waiting(self) -> int:
        return len(self.rt.store.notifications_with_status("batching")) + len(self.rt.store.notifications_with_status("sending"))

    def flush_critical(self, sup, now: datetime) -> Dict[str, int]:
        """Called every tick. Sends each administrator one message per category for the critical alerts whose
        window is over. A notice is taken with an atomic claim, so two workers cannot send the same batch, and
        the message has a fixed idempotency key, so a retry after a crash cannot send it twice."""
        out = {"batches": 0, "cases": 0}
        if not self.enabled:
            return out
        store, state = self.rt.store, self._crit()
        # give back what a worker took and never finished
        stuck = [r["id"] for r in store.notifications_with_status("sending")
                 if (_parse(state["claims"].get(str(r["id"]))) or datetime.min.replace(tzinfo=now.tzinfo))
                 + timedelta(minutes=CLAIM_TIMEOUT_MIN) <= now]
        if stuck:
            store.claim_notifications(stuck, "sending", "batching")
        rows = store.notifications_with_status("batching", limit=5000)
        if not rows:
            return out
        groups: Dict[Tuple[str, str], List[Dict[str, Any]]] = {}
        for r in rows:
            wf = store.get_workflow(r.get("workflow_id")) if r.get("workflow_id") else None
            sid = (wf or {}).get("scenario_id") or ""
            groups.setdefault((r["recipient_id"], category(sid)), []).append(r)
        window = timedelta(seconds=int(self.rt.settings.critical_batch_seconds))
        for (rid, cat), grp in sorted(groups.items()):
            started = min((_parse(state["pending"].get(str(r["id"]))) or now) for r in grp)
            if now < started + window:
                continue
            won = set(store.claim_notifications([r["id"] for r in grp], "batching", "sending"))
            grp = [r for r in grp if r["id"] in won]
            if not grp:
                continue  # another worker has them
            state = self._crit()
            for r in grp:
                state["claims"][str(r["id"])] = _iso(now)
            store.set_policy(CRIT_KEY, state, "system")
            final = self._send_batch(sup, rid, cat, grp, now)
            for r in grp:
                store.update_notification(r["id"], status=final or "batching")
            if final:
                state = self._crit()
                for r in grp:
                    state["pending"].pop(str(r["id"]), None)
                    state["claims"].pop(str(r["id"]), None)
                store.set_policy(CRIT_KEY, state, "system")
                out["batches"] += 1
                out["cases"] += len(grp)
        return out

    def _send_batch(self, sup, rid: str, cat: str, rows: List[Dict[str, Any]], now: datetime) -> Optional[str]:
        """Returns the final status of the notices ("batched" or "suppressed"), or None to try again later."""
        store = self.rt.store
        person = sup.ask("employee", "get_profile", {"employee_id": rid})
        if not person or not person.get("active", True):
            return "suppressed"  # nobody to tell any more
        items: Dict[str, Dict[str, Any]] = {}
        for r in rows:
            wf = store.get_workflow(r.get("workflow_id")) if r.get("workflow_id") else None
            if not wf or wf["workflow_id"] in items:
                continue  # one entry per workflow, however many notices
            template = str(r.get("dedupe_key", "")).split(":")[1] if ":" in str(r.get("dedupe_key", "")) else ""
            items[wf["workflow_id"]] = {
                "workflow_id": wf["workflow_id"], "scenario_id": wf["scenario_id"], "employee_id": wf.get("employee_id"),
                "severity": r.get("severity") or "critical", "title": r.get("title"), "body": r.get("body"),
                "facts": r.get("facts") or [], "escalation": is_escalation(template),
                "link": f"#/agent-ops?case={wf['workflow_id']}"}
        if not items:
            return "suppressed"
        ids = sorted({i["employee_id"] for i in items.values() if i["employee_id"]})
        names = sup.ask("employee", "names", {"employee_ids": ids}) if ids else {}
        from ..scenarios.catalog import ALL_SCENARIOS

        scen = {s.id: s for s in ALL_SCENARIOS}
        for i in items.values():
            i["employee_name"] = names.get(i["employee_id"]) if i["employee_id"] else None
            i["name"] = getattr(scen.get(i["scenario_id"]), "name", i["scenario_id"])
        # the key comes from the exact notices in the batch: a retry of the same batch gets the same key (so it
        # cannot be sent twice), while a later notice about the same case (an escalation) is a new batch
        key = hashlib.sha1(f"{rid}|{cat}|{'|'.join(str(i) for i in sorted(r['id'] for r in rows))}".encode()).hexdigest()[:12]
        batch = {"key": key, "category": cat, "recipient_id": rid, "generated_at": _iso(now),
                 "window_seconds": int(self.rt.settings.critical_batch_seconds), "cases": len(items),
                 "escalations": sum(1 for i in items.values() if i["escalation"]), "items": list(items.values())}
        day = now.date()
        wid = f"WF-DIG01-{day:%Y%m%d}-crit-{key}"
        sup.start_workflow("DIG-01", day, None, f"crit-{key}", {"employee_name": "Critical alert batch", "batch_key": key}, now)
        res = sup.ask("communication", "notify", {
            "recipients": [{"employee_id": rid, "name": person.get("name"), "first_name": person.get("first_name"),
                            "email": person.get("email"), "level": person.get("level"), "audience": "admin"}],
            "template": "l3_critical_batch", "context": {"batch": batch}, "tag": f"crit-{key}"}, wid, kind="directive")
        # no recipient row at all means this exact batch was already sent: a retry after a crash, or another worker
        if res and (res.get("sent") or not res.get("recipients")):
            wf = store.get_workflow(wid)
            if wf and wf["status"] == "open":
                sup.transition(wf, "SENT", f"{len(items)} critical alert(s) - {cat} - sent as one message", agent="supervisor",
                               outcome="CRITICAL_BATCH_SENT", ctx={"batches": {rid: batch}, "batch_key": key})
            self.record_cases(items.values(), "critical", now)
            return "batched"
        return None

    def record_cases(self, items, tier_name: str, now: datetime) -> None:
        cases = dict(self.case_states())
        for i in items:
            c = dict(cases.get(i["workflow_id"]) or {})
            c.update({"digested_at": c.get("digested_at") or _iso(now), "scenario_id": i["scenario_id"],
                      "tier": tier_name, "employee_id": i["employee_id"]})
            cases[i["workflow_id"]] = c
        self._save_cases(cases, now)

    # ------------------------------------------------------------ case state
    def case_states(self) -> Dict[str, Dict[str, Any]]:
        return self.rt.store.get_policy(CASES_KEY) or {}

    def _save_cases(self, cases: Dict[str, Dict[str, Any]], now: datetime) -> None:
        cutoff = now - timedelta(days=KEEP_DAYS)
        keep = {w: c for w, c in cases.items()
                if not ((_parse(c.get("digested_at")) or now) < cutoff and not c.get("assigned_to"))}
        self.rt.store.set_policy(CASES_KEY, keep, "system")

    def review(self, workflow_ids: List[str], by: str, reviewed: bool = True) -> Dict[str, Any]:
        """Mark cases reviewed (or not). Only this note changes: the case, its state and its experience record do not."""
        now, cases, done, unknown = self.rt.now(), dict(self.case_states()), [], []
        for wid in dict.fromkeys(workflow_ids):
            if not self.rt.store.get_workflow(wid):
                unknown.append(wid)
                continue
            c = dict(cases.get(wid) or {})
            if reviewed:
                c.update({"reviewed_by": by, "reviewed_at": _iso(now)})
            else:
                c.pop("reviewed_by", None)
                c.pop("reviewed_at", None)
            cases[wid] = c
            done.append(wid)
        self._save_cases(cases, now)
        if done:
            self.rt.store.audit(by, "digest.reviewed" if reviewed else "digest.unreviewed", None, {"cases": len(done)})
        return {"updated": done, "unknown": unknown}

    def assign(self, workflow_ids: List[str], assignee: str, by: str) -> Dict[str, Any]:
        now, cases, done, unknown = self.rt.now(), dict(self.case_states()), [], []
        for wid in dict.fromkeys(workflow_ids):
            if not self.rt.store.get_workflow(wid):
                unknown.append(wid)
                continue
            c = dict(cases.get(wid) or {})
            c.update({"assigned_to": assignee, "assigned_by": by, "assigned_at": _iso(now)})
            cases[wid] = c
            done.append(wid)
        self._save_cases(cases, now)
        if done:
            self.rt.store.audit(by, "digest.assigned", None, {"cases": len(done), "to": assignee})
        return {"updated": done, "unknown": unknown}

    # ------------------------------------------------------------- building
    def held(self) -> List[Dict[str, Any]]:
        return self.rt.store.notifications_with_status("held", limit=20000)

    def has_held(self) -> bool:
        return bool(self.rt.store.notifications_with_status("held", limit=1))

    def build(self, sup, rows: List[Dict[str, Any]], now: datetime, first_start: bool) -> Dict[str, Any]:
        """One person's digest from their held notices. Grouped by scenario, person and tier;
        the same case raised in several cycles is one entry with a count."""
        from ..scenarios.catalog import ALL_SCENARIOS

        scen = {s.id: s for s in ALL_SCENARIOS}
        entries: Dict[Tuple[str, str], Dict[str, Any]] = {}
        for row in rows:
            wf = self.rt.store.get_workflow(row.get("workflow_id")) if row.get("workflow_id") else None
            if not wf:
                continue
            sid = wf["scenario_id"]
            subject = wf.get("employee_id") or (wf.get("context") or {}).get("case_key") or wf["workflow_id"]
            e = entries.setdefault((sid, str(subject)), {
                "scenario_id": sid, "name": getattr(scen.get(sid), "name", sid), "tier": tier(sid),
                "employee_id": wf.get("employee_id"), "workflow_ids": [], "occurrences": 0,
                "title": row.get("title"), "severity": row.get("severity")})
            if wf["workflow_id"] not in e["workflow_ids"]:
                e["workflow_ids"].append(wf["workflow_id"])
            e["occurrences"] += 1
        ids = sorted({e["employee_id"] for e in entries.values() if e["employee_id"]})
        names = sup.ask("employee", "names", {"employee_ids": ids}) if ids else {}
        for e in entries.values():
            e["employee_name"] = names.get(e["employee_id"]) if e["employee_id"] else None

        groups: Dict[Tuple[str, str], Dict[str, Any]] = {}
        for e in entries.values():
            g = groups.setdefault((e["tier"], e["scenario_id"]), {
                "tier": e["tier"], "scenario_id": e["scenario_id"], "name": e["name"], "count": 0,
                "people": [], "workflow_ids": [], "items": []})
            g["count"] += 1
            g["workflow_ids"] += e["workflow_ids"]
            g["items"].append({"employee_id": e["employee_id"], "employee_name": e["employee_name"],
                               "workflow_ids": e["workflow_ids"], "occurrences": e["occurrences"]})
            if e["employee_name"] or e["employee_id"]:
                g["people"].append(e["employee_name"] or e["employee_id"])
        for g in groups.values():
            g["people"] = sorted(set(g["people"]))
        order = {t: i for i, t in enumerate(TIER_ORDER)}
        group_list = sorted(groups.values(), key=lambda g: (order[g["tier"]], -g["count"], g["scenario_id"]))

        in_this = {w for g in group_list for w in g["workflow_ids"]}
        # counted as cases (a scenario and a person), the same way as the cases in this digest
        earlier_cases: Dict[Tuple[str, str], Dict[str, Any]] = {}
        for w, c in self.case_states().items():
            if w not in in_this and c.get("digested_at") and not c.get("reviewed_by"):
                earlier_cases[(c.get("scenario_id") or "", str(c.get("employee_id") or w))] = c
        earlier = list(earlier_cases.items())
        crit = sum(1 for e in entries.values() if e["tier"] == "critical")
        return {
            "first_start": first_start, "generated_at": _iso(now),
            "cases": len(entries), "categories": len(groups), "critical": crit,
            "high": sum(1 for e in entries.values() if e["tier"] == "high"),
            "notices": len(rows), "groups": group_list,
            "earlier_unreviewed": len(earlier),
            "earlier_critical_unreviewed": sum(1 for _, c in earlier if c.get("tier") == "critical"),
        }

    def record_sent(self, digest: Dict[str, Any], now: datetime) -> None:
        cases = dict(self.case_states())
        for g in digest["groups"]:
            for item in g["items"]:
                for wid in item["workflow_ids"]:
                    c = dict(cases.get(wid) or {})
                    c.update({"digested_at": c.get("digested_at") or _iso(now), "scenario_id": g["scenario_id"],
                              "tier": g["tier"], "employee_id": item["employee_id"]})
                    cases[wid] = c
        self._save_cases(cases, now)

    # ------------------------------------------------------------- delivery
    def deliver(self, sup, wf: Dict[str, Any], now: datetime, first_start: bool) -> Dict[str, Any]:
        """Send each person their digest, then mark exactly the notices that were included as digested."""
        by_person: Dict[str, List[Dict[str, Any]]] = {}
        for row in self.held():
            by_person.setdefault(row["recipient_id"], []).append(row)
        stored, sent_to, cases = {}, [], set()
        for rid, rows in by_person.items():
            person = sup.ask("employee", "get_profile", {"employee_id": rid}, wf["workflow_id"])
            if not person or not person.get("active", True):
                for r in rows:
                    self.rt.store.update_notification(r["id"], status="suppressed")  # nobody to tell any more
                continue
            digest = self.build(sup, rows, now, first_start)
            if not digest["cases"]:
                continue
            res = sup.ask("communication", "notify", {
                "recipients": [{"employee_id": rid, "name": person.get("name"), "first_name": person.get("first_name"),
                                "email": person.get("email"), "level": person.get("level"), "audience": "admin"}],
                "template": "l3_digest", "context": {"digest": digest},
                "tag": "first" if first_start else now.date().isoformat()}, wf["workflow_id"], kind="directive")
            if res and res.get("sent"):
                for r in rows:
                    self.rt.store.update_notification(r["id"], status="digested")
                self.record_sent(digest, now)
                stored[rid] = digest
                sent_to.append(rid)
                cases |= {w for g in digest["groups"] for w in g["workflow_ids"]}
        return {"digests": stored, "sent_to": sent_to, "cases": len(cases)}
