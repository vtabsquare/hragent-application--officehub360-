from __future__ import annotations

from datetime import datetime, time
from typing import Any, Dict, List, Optional

from ..core.bus import BaseAgent, capability, jsonable
from ..core.digest import fingerprint
from ..delivery import channels
from ..delivery.templates import email_html, render


class CommunicationAgent(BaseAgent):
    """The only agent allowed to contact people.

    Handles shadow mode, drills, per-person daily caps, dedupe, and fans a
    notification out to in-app (stored + real-time popup) and email.
    """

    key = "communication"
    name = "Communication Agent"
    role = "In-app popups, email, dedupe and rate limits"
    icon = "fa-paper-plane"
    color = "#0ea5e9"
    watches = ["agents.notifications"]

    @capability("Send a notification to one or more people (respects shadow mode, drills and rate limits)")
    def notify(self, recipients: List[Dict[str, Any]], template: str, context: Dict[str, Any],
               via: Optional[List[str]] = None, tag: str = "", workflow_id=None) -> Dict[str, Any]:
        rt = self.rt
        wf = rt.store.get_workflow(workflow_id) if workflow_id else None
        shadow = bool(wf and wf.get("shadow"))
        drill = bool(wf and wf.get("drill"))
        requester = ((wf or {}).get("context") or {}).get("drill_requester") if drill else None
        chans = via or ["in_app", "email"]
        severity, title, body, facts = render(template, context)
        if drill:
            title = f"[Drill] {title}"

        gated = not shadow and rt.digest.applies(wf, "admin")
        fp = fingerprint(title, body, facts) if gated else ""
        tz = rt.settings.tz
        day_start = datetime.combine(datetime.now(tz).date(), time.min, tz)
        result = {"sent": 0, "suppressed": 0, "rate_limited": 0, "recipients": []}
        seen = set()
        for r in recipients:
            original = r
            target = requester if drill and requester else r
            if not target or not target.get("employee_id") or target["employee_id"] in seen and not drill:
                continue
            seen.add(target["employee_id"])
            row_tag = tag
            if gated and original.get("audience") == "admin":
                # the same case with the same words is not sent again; a materially changed one is sent once
                seen_before = rt.digest.gate(workflow_id, template, original.get("employee_id"), fp)
                if seen_before == "same":
                    continue
                if seen_before == "changed":
                    row_tag = f"{tag}-chg{fp}" if tag else f"chg{fp}"
            dedupe = f"{workflow_id or 'adhoc'}:{template}:{original.get('employee_id')}:{row_tag}"
            status = "sent"
            # shadow mode (global or per scenario) delivers nothing to anyone: there is no per-person exception
            hold = None if shadow else rt.digest.hold_reason(wf, original.get("audience", "employee"), template)
            if shadow and not drill:
                status = "suppressed"
            elif hold:
                # "held": goes out in the admin's daily digest. "batching": a critical alert waiting a short window
                status = "batching" if hold == "batch" else "held"
            elif (original.get("audience") == "employee" and not drill
                  and self._delivered_today(target["employee_id"], day_start, template) >= rt.settings.max_notifications_per_day):
                status = "suppressed"
                result["rate_limited"] += 1
            row_chans = chans
            row = {
                "workflow_id": workflow_id, "recipient_id": target["employee_id"], "recipient_name": target.get("name"),
                "recipient_email": target.get("email"), "audience": original.get("audience", "employee"),
                "severity": severity, "title": title, "body": body, "facts": facts,
                "channels": row_chans, "status": status, "dedupe_key": dedupe,
            }
            # learning from corrections: buttons, action link and personal hint (with the playbook
            # version), only for the person the case is about - never a manager or an admin
            assist = (context or {}).get("assist")
            if assist and original.get("audience") == "employee" and wf and                     target["employee_id"] == wf.get("employee_id") and not drill:
                row["assist"] = {**assist, "open": True}  # the case is watched from now on
            if (context or {}).get("draft") and not drill:
                row["draft"] = str(context["draft"])[:4000]  # E4: prepared text for the person told; nothing is sent
            notif_id = rt.store.add_notification(row)
            if notif_id is None:
                continue  # already sent for this step - idempotent
            result["recipients"].append({"employee_id": original.get("employee_id"), "delivered_to": target["employee_id"],
                                         "status": status})
            if status in ("held", "batching"):
                result[status] = result.get(status, 0) + 1
                if status == "batching":
                    rt.digest.mark_pending(notif_id, rt.now())
                continue
            if status != "sent":
                result["suppressed"] += 1
                continue
            result["sent"] += 1
            payload = jsonable({**row, "id": notif_id, "created_at": datetime.now(tz), "drill": drill})
            if "in_app" in row_chans:
                rt.background(channels.push_socket, rt.settings.socket_server_url, target["employee_id"], payload)
            if "email" in row_chans:
                if rt.settings.email_enabled and target.get("email"):
                    rt.store.update_notification(notif_id, email_status="queued")
                    rt.background(self._email, notif_id, target, title, body, facts, severity, drill)
                else:
                    rt.store.update_notification(notif_id, email_status="disabled")
        return result

    def _delivered_today(self, employee_id, since, template) -> int:
        """Today's delivered count against the daily cap. The catalogue checks (templates "x_...")
        have their own allowance, so they can never use up the room for the original reminders."""
        total = self.rt.store.count_delivered_today(employee_id, since)
        if not getattr(self.rt, "has_extended", False):
            return total
        extra = sum(1 for n in self.rt.store.notifications_for(employee_id, limit=500)
                    if n["created_at"] >= since and str(n.get("dedupe_key", "")).split(":")[1].startswith("x_"))
        return extra if template.startswith("x_") else total - extra

    def _email(self, notif_id, target, title, body, facts, severity, drill):
        rt = self.rt
        html = email_html(title, body, facts, severity, rt.settings.portal_url, drill)
        text = body + "\n\n" + "\n".join(f"{f['label']}: {f['value']}" for f in facts)
        err = channels.send_email(rt.settings, target.get("email"), target.get("name"), title, html, text)
        rt.store.update_notification(notif_id, email_status="sent" if err is None else "failed")
        if err:
            print(f"[AGENTS] email to {target.get('employee_id')} failed: {err}")
