"""Letter and email drafts for HR (catalogue Y6). Templates only (11 plan decision 6); a language model
may tidy the wording when AGENTS_LLM_DRAFTS is on, and never adds facts. Nothing is sent or saved:
HR copies the draft into their own mail or document."""
from __future__ import annotations

from datetime import date
from typing import Any, Dict

LETTERS: Dict[str, Dict[str, str]] = {
    "experience": {"title": "Experience letter",
                   "body": "Date: {today}\n\nTO WHOM IT MAY CONCERN\n\nThis is to certify that {name} ({employee_id}) "
                           "worked with us as {designation} in the {department} department from {doj} to {last_day}.\n\n"
                           "We wish {first_name} every success.\n\nFor {company}\n\n{signatory}"},
    "relieving": {"title": "Relieving letter",
                  "body": "Date: {today}\n\nDear {first_name},\n\nThis is to confirm that you are relieved from your "
                          "duties as {designation} with effect from the close of business on {last_day}. Your dues will "
                          "be settled as per company policy.\n\nThank you for your contributions.\n\nFor {company}\n\n{signatory}"},
    "probation_confirmation": {"title": "Probation confirmation",
                               "body": "Date: {today}\n\nDear {first_name},\n\nWe are pleased to confirm your employment as "
                                       "{designation} with effect from {effective}, following the successful completion of "
                                       "your probation.\n\nFor {company}\n\n{signatory}"},
    "internship_completion": {"title": "Internship completion certificate",
                              "body": "Date: {today}\n\nThis is to certify that {name} completed an internship with the "
                                      "{department} department from {doj} to {last_day}.\n\nFor {company}\n\n{signatory}"},
    "leave_decision": {"title": "Leave decision email",
                       "body": "Hi {first_name},\n\nYour leave request for {period} has been {decision}.{reason_line}\n\n"
                               "Regards,\n{signatory}"},
}


def draft(rt, kind: str, employee_id: str, fields: Dict[str, Any], by: str) -> Dict[str, Any]:
    tpl = LETTERS.get(kind)
    fields = fields if isinstance(fields, dict) else {}
    if not tpl:
        return {"ok": False, "error": f"kind must be one of {', '.join(sorted(LETTERS))}"}
    p = rt.supervisor.ask("employee", "get_profile", {"employee_id": employee_id}) or {}
    if not p:
        return {"ok": False, "error": "no such employee"}
    emp = next((e for e in rt.repo.employees() if e["employee_id"] == p.get("employee_id")), {})
    doj = emp.get("doj") or (rt.repo.join_dates() or {}).get(p.get("employee_id"))
    vals = {"today": date.today().strftime("%d %B %Y"), "name": p.get("name"), "first_name": p.get("first_name") or p.get("name"),
            "employee_id": p.get("employee_id"), "designation": emp.get("designation") or "[designation]",
            "department": emp.get("department") or "[department]", "doj": doj.strftime("%d %B %Y") if doj else "[joining date]",
            "last_day": "[last working day]", "effective": "[date]", "company": "[company name]",
            "signatory": "[name and title]", "period": "[dates]", "decision": "[approved / rejected]", "reason_line": ""}
    for k, v in fields.items():
        if k in vals and v not in (None, ""):
            vals[k] = str(v)[:200]
    if str(fields.get("reason") or "").strip():
        vals["reason_line"] = f" Reason: {str(fields['reason']).strip()[:200]}"
    text = tpl["body"].format(**vals)
    text = rt.llm.reword(kind, text) if getattr(rt, "llm", None) else text
    rt.store.audit(by, "draft.letter", p.get("employee_id"), {"kind": kind})
    return {"ok": True, "title": tpl["title"], "draft": text,
            "note": "A draft only. Check every bracketed field; nothing has been sent or saved."}
