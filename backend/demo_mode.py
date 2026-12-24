"""Isolated Demo Sandbox Mode for OfficeAgent360.

Allows the public showcase account (vtabpublicuser@gmail.com / Demo@123) to be
authenticated against its real DB credentials row, while EVERY subsequent API,
agent, and chat request carrying a signed `is_demo: true` JWT is intercepted in
Flask's `before_request` hook and answered purely from an ephemeral per-session
in-memory store.

Guarantees:
- ZERO real employee, attendance, leave, project, or chat data can leak.
- ZERO writes ever touch Dataverse, PostgreSQL, Supabase, disk, email, OneDrive,
  FaceAuth, or LLM APIs for demo callers.
- ZERO impact on real users: non-demo requests return `None` immediately.
"""

from __future__ import annotations

import copy
import os
import re
import threading
import time
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Callable, Dict, List, Optional, Tuple

from flask import jsonify, request

DEMO_EMAIL = os.getenv("DEMO_USER_EMAIL", "vtabpublicuser@gmail.com").strip().lower()
DEMO_EMP_ID = "DEMO001"
DEMO_DISPLAY_NAME = "Demo User"
DEMO_DESIGNATION = "HR Operations Lead"
DEMO_SESSION_TTL_SECONDS = int(os.getenv("DEMO_SESSION_TTL_SECONDS", "7200"))  # 2 hours
DEMO_MAX_SESSIONS = int(os.getenv("DEMO_MAX_SESSIONS", "250"))

_LOCK = threading.RLock()
_SESSIONS: Dict[str, Dict[str, Any]] = {}


def is_demo_email(email: str) -> bool:
    return str(email or "").strip().lower() == DEMO_EMAIL


def is_demo_claims(claims: Optional[dict]) -> bool:
    if not isinstance(claims, dict):
        return False
    if claims.get("is_demo") is True:
        return True
    return is_demo_email(claims.get("email", "")) or str(claims.get("employee_id") or "").upper() == DEMO_EMP_ID


def build_demo_user_payload(email: Optional[str] = None) -> Dict[str, Any]:
    return {
        "email": (email or DEMO_EMAIL).strip().lower(),
        "name": DEMO_DISPLAY_NAME,
        "full_name": DEMO_DISPLAY_NAME,
        "employee_id": DEMO_EMP_ID,
        "designation": DEMO_DESIGNATION,
        "department": "People & Operations",
        "access_level": "L3",
        "role": "L3",
        "is_admin": True,
        "is_manager": True,
        "is_demo": True,
        "face_auth_required": False,
        "face_verified": True,
    }


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def _today_str() -> str:
    return (datetime.now(timezone.utc) + timedelta(hours=5, minutes=30)).strftime("%Y-%m-%d")


def _seed_demo_state() -> Dict[str, Any]:
    """Generate a fresh, realistic, 100% fictional company dataset."""
    today = _today_str()
    d = lambda offset: (datetime.strptime(today, "%Y-%m-%d") + timedelta(days=offset)).strftime("%Y-%m-%d")

    employees = [
        {
            "employee_id": DEMO_EMP_ID,
            "name": DEMO_DISPLAY_NAME,
            "full_name": DEMO_DISPLAY_NAME,
            "email": DEMO_EMAIL,
            "designation": DEMO_DESIGNATION,
            "department": "People & Operations",
            "phone": "+1 (555) 204-8810",
            "location": "San Francisco, CA",
            "status": "Active",
            "employment_type": "Full-Time",
            "date_of_joining": "2023-03-14",
            "reporting_manager": "Maya Lin",
            "role": "L3",
            "access_level": "L3",
            "face_auth_required": False,
        },
        {
            "employee_id": "DEMO002",
            "name": "Maya Lin",
            "full_name": "Maya Lin",
            "email": "maya.lin@officeagent-demo.example",
            "designation": "VP of Engineering",
            "department": "Engineering",
            "phone": "+1 (555) 204-8811",
            "location": "San Francisco, CA",
            "status": "Active",
            "employment_type": "Full-Time",
            "date_of_joining": "2021-08-01",
            "reporting_manager": "Demo User",
            "role": "L3",
            "access_level": "L3",
        },
        {
            "employee_id": "DEMO003",
            "name": "Jordan Patel",
            "full_name": "Jordan Patel",
            "email": "jordan.patel@officeagent-demo.example",
            "designation": "Senior Frontend Engineer",
            "department": "Engineering",
            "phone": "+1 (555) 204-8812",
            "location": "Austin, TX",
            "status": "Active",
            "employment_type": "Full-Time",
            "date_of_joining": "2022-05-09",
            "reporting_manager": "Maya Lin",
            "role": "L2",
            "access_level": "L2",
        },
        {
            "employee_id": "DEMO004",
            "name": "Priya Nair",
            "full_name": "Priya Nair",
            "email": "priya.nair@officeagent-demo.example",
            "designation": "Product Designer",
            "department": "Design",
            "phone": "+1 (555) 204-8813",
            "location": "Bengaluru, IN",
            "status": "Active",
            "employment_type": "Full-Time",
            "date_of_joining": "2023-01-16",
            "reporting_manager": "Maya Lin",
            "role": "L1",
            "access_level": "L1",
        },
        {
            "employee_id": "DEMO005",
            "name": "Daniel Brooks",
            "full_name": "Daniel Brooks",
            "email": "daniel.brooks@officeagent-demo.example",
            "designation": "Backend Engineer",
            "department": "Engineering",
            "phone": "+1 (555) 204-8814",
            "location": "Chicago, IL",
            "status": "Active",
            "employment_type": "Full-Time",
            "date_of_joining": "2023-07-03",
            "reporting_manager": "Jordan Patel",
            "role": "L1",
            "access_level": "L1",
        },
        {
            "employee_id": "DEMO006",
            "name": "Sofia Reyes",
            "full_name": "Sofia Reyes",
            "email": "sofia.reyes@officeagent-demo.example",
            "designation": "Talent Acquisition Specialist",
            "department": "People & Operations",
            "phone": "+1 (555) 204-8815",
            "location": "New York, NY",
            "status": "Active",
            "employment_type": "Full-Time",
            "date_of_joining": "2024-02-12",
            "reporting_manager": "Demo User",
            "role": "L1",
            "access_level": "L1",
        },
        {
            "employee_id": "DEMO007",
            "name": "Liam Chen",
            "full_name": "Liam Chen",
            "email": "liam.chen@officeagent-demo.example",
            "designation": "QA Automation Lead",
            "department": "Quality Assurance",
            "phone": "+1 (555) 204-8816",
            "location": "Seattle, WA",
            "status": "Active",
            "employment_type": "Full-Time",
            "date_of_joining": "2022-11-01",
            "reporting_manager": "Maya Lin",
            "role": "L2",
            "access_level": "L2",
        },
        {
            "employee_id": "DEMO008",
            "name": "Hannah Kim",
            "full_name": "Hannah Kim",
            "email": "hannah.kim@officeagent-demo.example",
            "designation": "Data Analyst",
            "department": "Analytics",
            "phone": "+1 (555) 204-8817",
            "location": "Toronto, CA",
            "status": "Active",
            "employment_type": "Full-Time",
            "date_of_joining": "2024-04-22",
            "reporting_manager": "Demo User",
            "role": "L1",
            "access_level": "L1",
        },
    ]

    interns = [
        {
            "intern_id": "INT001",
            "employee_id": "INT001",
            "name": "Noah Carter",
            "email": "noah.carter@officeagent-demo.example",
            "department": "Engineering",
            "mentor": "Jordan Patel",
            "start_date": d(-45),
            "end_date": d(75),
            "status": "Active",
        },
        {
            "intern_id": "INT002",
            "employee_id": "INT002",
            "name": "Ananya Rao",
            "email": "ananya.rao@officeagent-demo.example",
            "department": "Design",
            "mentor": "Priya Nair",
            "start_date": d(-30),
            "end_date": d(60),
            "status": "Active",
        },
    ]

    clients = [
        {"client_id": "CL-001", "name": "Northstar Retail", "industry": "E-Commerce", "contact": "Elena Vance", "status": "Active"},
        {"client_id": "CL-002", "name": "BluePeak Health", "industry": "Healthcare", "contact": "Marcus Cole", "status": "Active"},
        {"client_id": "CL-003", "name": "Solstice FinTech", "industry": "Financial Services", "contact": "Rachel Hayes", "status": "Active"},
    ]

    projects = [
        {
            "project_id": "PRJ-101",
            "id": "PRJ-101",
            "name": "Customer Portal Redesign",
            "client_id": "CL-001",
            "client_name": "Northstar Retail",
            "status": "In Progress",
            "progress": 68,
            "lead": "Jordan Patel",
            "start_date": d(-40),
            "end_date": d(25),
            "members": ["DEMO001", "DEMO003", "DEMO004", "DEMO005"],
        },
        {
            "project_id": "PRJ-102",
            "id": "PRJ-102",
            "name": "Patient Scheduling Suite",
            "client_id": "CL-002",
            "client_name": "BluePeak Health",
            "status": "In Progress",
            "progress": 45,
            "lead": "Maya Lin",
            "start_date": d(-25),
            "end_date": d(50),
            "members": ["DEMO002", "DEMO005", "DEMO007"],
        },
        {
            "project_id": "PRJ-103",
            "id": "PRJ-103",
            "name": "Payroll Insights Dashboard",
            "client_id": "CL-003",
            "client_name": "Solstice FinTech",
            "status": "Review",
            "progress": 88,
            "lead": "Hannah Kim",
            "start_date": d(-60),
            "end_date": d(7),
            "members": ["DEMO001", "DEMO008", "DEMO007"],
        },
    ]

    tasks = [
        {
            "task_id": "TSK-1",
            "id": "TSK-1",
            "project_id": "PRJ-101",
            "title": "Design responsive checkout flow",
            "assignee_id": "DEMO004",
            "assignee_name": "Priya Nair",
            "status": "In Progress",
            "priority": "High",
            "due_date": d(4),
            "estimated_hours": 12,
        },
        {
            "task_id": "TSK-2",
            "id": "TSK-2",
            "project_id": "PRJ-101",
            "title": "Implement OAuth session refresh",
            "assignee_id": "DEMO003",
            "assignee_name": "Jordan Patel",
            "status": "To Do",
            "priority": "High",
            "due_date": d(6),
            "estimated_hours": 8,
        },
        {
            "task_id": "TSK-3",
            "id": "TSK-3",
            "project_id": "PRJ-102",
            "title": "Write API contract tests for booking",
            "assignee_id": "DEMO007",
            "assignee_name": "Liam Chen",
            "status": "Done",
            "priority": "Medium",
            "due_date": d(-1),
            "estimated_hours": 6,
        },
        {
            "task_id": "TSK-4",
            "id": "TSK-4",
            "project_id": "PRJ-103",
            "title": "Review Q4 attrition KPI chart",
            "assignee_id": DEMO_EMP_ID,
            "assignee_name": DEMO_DISPLAY_NAME,
            "status": "In Progress",
            "priority": "Medium",
            "due_date": d(2),
            "estimated_hours": 4,
        },
    ]

    leaves = [
        {
            "id": "LV-201",
            "leave_id": "LV-201",
            "employee_id": "DEMO003",
            "employee_name": "Jordan Patel",
            "leave_type": "Casual Leave",
            "start_date": d(5),
            "end_date": d(6),
            "days": 2,
            "reason": "Family event out of town",
            "status": "Pending",
            "applied_at": _now_iso(),
        },
        {
            "id": "LV-202",
            "leave_id": "LV-202",
            "employee_id": "DEMO004",
            "employee_name": "Priya Nair",
            "leave_type": "Sick Leave",
            "start_date": d(1),
            "end_date": d(1),
            "days": 1,
            "reason": "Medical checkup",
            "status": "Pending",
            "applied_at": _now_iso(),
        },
        {
            "id": "LV-203",
            "leave_id": "LV-203",
            "employee_id": DEMO_EMP_ID,
            "employee_name": DEMO_DISPLAY_NAME,
            "leave_type": "Earned Leave",
            "start_date": d(-12),
            "end_date": d(-11),
            "days": 2,
            "reason": "Long weekend trip",
            "status": "Approved",
            "applied_at": d(-18) + "T09:00:00Z",
        },
    ]

    leave_balances = {
        "casual_leave": {"allocated": 12, "used": 3, "remaining": 9},
        "sick_leave": {"allocated": 10, "used": 2, "remaining": 8},
        "earned_leave": {"allocated": 15, "used": 4, "remaining": 11},
        "comp_off": {"allocated": 2, "used": 0, "remaining": 2},
    }

    holidays = [
        {"id": "HOL-1", "date": d(14), "name": "Founders Day", "type": "Company"},
        {"id": "HOL-2", "date": d(38), "name": "Spring Festival", "type": "Public"},
        {"id": "HOL-3", "date": d(72), "name": "Mid-Year Wellness Day", "type": "Optional"},
    ]

    assets = [
        {"id": "AST-01", "asset_tag": "OA-LPT-104", "name": "MacBook Pro 14\"", "category": "Laptop", "assigned_to": DEMO_EMP_ID, "assigned_name": DEMO_DISPLAY_NAME, "status": "Assigned"},
        {"id": "AST-02", "asset_tag": "OA-MON-218", "name": "Dell UltraSharp 27\"", "category": "Monitor", "assigned_to": "DEMO003", "assigned_name": "Jordan Patel", "status": "Assigned"},
        {"id": "AST-03", "asset_tag": "OA-LPT-109", "name": "ThinkPad X1 Carbon", "category": "Laptop", "assigned_to": None, "assigned_name": "", "status": "Available"},
    ]

    attendance_records = [
        {"date": today, "employee_id": DEMO_EMP_ID, "employee_name": DEMO_DISPLAY_NAME, "checkin_time": "09:12", "checkout_time": None, "status": "Present", "hours": 4.2},
        {"date": today, "employee_id": "DEMO002", "employee_name": "Maya Lin", "checkin_time": "08:55", "checkout_time": None, "status": "Present", "hours": 4.5},
        {"date": today, "employee_id": "DEMO003", "employee_name": "Jordan Patel", "checkin_time": "09:30", "checkout_time": None, "status": "Present", "hours": 3.9},
        {"date": today, "employee_id": "DEMO004", "employee_name": "Priya Nair", "checkin_time": "10:02", "checkout_time": None, "status": "Late", "hours": 3.3},
        {"date": today, "employee_id": "DEMO005", "employee_name": "Daniel Brooks", "checkin_time": "09:18", "checkout_time": None, "status": "Present", "hours": 4.1},
        {"date": today, "employee_id": "DEMO006", "employee_name": "Sofia Reyes", "checkin_time": None, "checkout_time": None, "status": "On Leave", "hours": 0},
        {"date": today, "employee_id": "DEMO007", "employee_name": "Liam Chen", "checkin_time": "09:05", "checkout_time": None, "status": "Present", "hours": 4.3},
        {"date": today, "employee_id": "DEMO008", "employee_name": "Hannah Kim", "checkin_time": "09:40", "checkout_time": None, "status": "WFH", "hours": 3.7},
    ]

    timesheets = [
        {"id": "TS-501", "date": d(-1), "project_id": "PRJ-101", "project_name": "Customer Portal Redesign", "task": "UX review & stakeholder sync", "hours": 4.5, "status": "Approved"},
        {"id": "TS-502", "date": d(-1), "project_id": "PRJ-103", "project_name": "Payroll Insights Dashboard", "task": "QA sign-off workshop", "hours": 3.5, "status": "Approved"},
        {"id": "TS-503", "date": today, "project_id": "PRJ-103", "project_name": "Payroll Insights Dashboard", "task": "Attrition chart review", "hours": 2.0, "status": "Submitted"},
    ]

    meetings = [
        {"id": "MTG-1", "title": "Daily Product Standup", "time": "10:00 AM", "duration_minutes": 15, "host": "Maya Lin", "status": "Completed"},
        {"id": "MTG-2", "title": "HR Policy Q&A Sync", "time": "02:30 PM", "duration_minutes": 30, "host": DEMO_DISPLAY_NAME, "status": "Scheduled"},
    ]

    checklists = [
        {"id": "CHK-1", "title": "Review pending leave approvals", "completed": False, "category": "Daily"},
        {"id": "CHK-2", "title": "Verify team attendance check-ins", "completed": True, "category": "Daily"},
        {"id": "CHK-3", "title": "Prepare onboarding welcome kit for Noah", "completed": False, "category": "HR"},
    ]

    shift_presets = [
        {"id": "SHF-1", "name": "General Shift", "start_time": "09:00", "end_time": "18:00", "grace_minutes": 15, "is_default": True},
        {"id": "SHF-2", "name": "Flexible Remote", "start_time": "10:00", "end_time": "19:00", "grace_minutes": 20, "is_default": False},
    ]

    chat_history = [
        {
            "id": "MSG-1",
            "role": "assistant",
            "sender": "OfficeAgent",
            "text": "Hi Demo User! Welcome to the OfficeAgent360 live demo. Try asking about leave balances, today's attendance, pending approvals, or active projects — all data here is fictional and resets automatically.",
            "timestamp": _now_iso(),
        }
    ]

    return {
        "created_at": time.time(),
        "last_seen": time.time(),
        "attendance_running": False,
        "checkin_timestamp": None,
        "checkin_time": None,
        "base_seconds": 0,
        "employees": employees,
        "interns": interns,
        "clients": clients,
        "projects": projects,
        "tasks": tasks,
        "leaves": leaves,
        "leave_balances": leave_balances,
        "holidays": holidays,
        "assets": assets,
        "attendance_records": attendance_records,
        "timesheets": timesheets,
        "meetings": meetings,
        "checklists": checklists,
        "shift_presets": shift_presets,
        "comp_off_requests": [],
        "permissions": [],
        "chat_history": chat_history,
        "notifications": {
            "leaves": 2,
            "timesheets": 1,
            "attendance": 0,
            "total": 3,
        },
        "agent_feed": [
            {"id": "AF-1", "agent": "Leave Agent", "action": "Flagged 2 pending leave requests awaiting manager review", "severity": "info", "timestamp": _now_iso()},
            {"id": "AF-2", "agent": "Attendance Agent", "action": "7 of 8 team members checked in on time today", "severity": "success", "timestamp": _now_iso()},
            {"id": "AF-3", "agent": "Project Agent", "action": "Payroll Insights Dashboard reached 88% completion", "severity": "info", "timestamp": _now_iso()},
        ],
    }


def _cleanup_sessions_locked(now: float) -> None:
    expired = [sid for sid, st in _SESSIONS.items() if now - st.get("last_seen", 0) > DEMO_SESSION_TTL_SECONDS]
    for sid in expired:
        _SESSIONS.pop(sid, None)
    if len(_SESSIONS) >= DEMO_MAX_SESSIONS:
        oldest = sorted(_SESSIONS.items(), key=lambda kv: kv[1].get("last_seen", 0))[: max(1, len(_SESSIONS) - DEMO_MAX_SESSIONS + 1)]
        for sid, _ in oldest:
            _SESSIONS.pop(sid, None)


def get_session_state(session_id: str) -> Dict[str, Any]:
    now = time.time()
    sid = str(session_id or "default")[:64]
    with _LOCK:
        _cleanup_sessions_locked(now)
        if sid not in _SESSIONS:
            _SESSIONS[sid] = _seed_demo_state()
        st = _SESSIONS[sid]
        st["last_seen"] = now
        return st


def reset_session_state(session_id: str) -> Dict[str, Any]:
    sid = str(session_id or "default")[:64]
    with _LOCK:
        _SESSIONS[sid] = _seed_demo_state()
        return _SESSIONS[sid]


def _reply_from_demo_agent(message: str, st: Dict[str, Any]) -> str:
    q = (message or "").lower()
    pending_leaves = [l for l in st["leaves"] if l.get("status") == "Pending"]
    present_count = sum(1 for r in st["attendance_records"] if r.get("status") in ("Present", "WFH", "Late"))

    if any(k in q for k in ("leave", "balance", "pto", "vacation", "sick", "casual")):
        bal = st["leave_balances"]
        return (
            f"Here's your **demo leave balance**:\n"
            f"- Casual Leave: **{bal['casual_leave']['remaining']}** / {bal['casual_leave']['allocated']} days left\n"
            f"- Sick Leave: **{bal['sick_leave']['remaining']}** / {bal['sick_leave']['allocated']} days left\n"
            f"- Earned Leave: **{bal['earned_leave']['remaining']}** / {bal['earned_leave']['allocated']} days left\n"
            f"- Comp Off: **{bal['comp_off']['remaining']}** days\n\n"
            f"You also have **{len(pending_leaves)}** pending team leave request(s) ready to review in Inbox."
        )
    if any(k in q for k in ("attendance", "check in", "checkin", "present", "who is in", "today")):
        return (
            f"**Today's Demo Attendance Snapshot:**\n"
            f"- **{present_count} / {len(st['attendance_records'])}** team members are active today\n"
            f"- **1** member is on leave (Sofia Reyes)\n"
            f"- Your current timer status: **{'Checked In' if st['attendance_running'] else 'Not Checked In'}**"
        )
    if any(k in q for k in ("project", "task", "sprint", "client")):
        lines = [f"- **{p['name']}** ({p['client_name']}) — {p['progress']}% ({p['status']})" for p in st["projects"]]
        return "Here are the active **demo projects**:\n" + "\n".join(lines)
    if any(k in q for k in ("asset", "laptop", "monitor", "hardware")):
        return f"There are **{len(st['assets'])}** tracked demo assets: 2 assigned and 1 available (`ThinkPad X1 Carbon`)."
    if any(k in q for k in ("holiday", "off day")):
        lines = [f"- **{h['name']}** on {h['date']} ({h['type']})" for h in st["holidays"]]
        return "Upcoming **demo holidays**:\n" + "\n".join(lines)
    if any(k in q for k in ("hello", "hi", "hey", "help")):
        return (
            "Hello! I'm the **OfficeAgent360 Demo Assistant**. Everything here runs on fictional in-memory data with zero database writes.\n"
            "Try asking me:\n"
            "- *What is my leave balance?*\n"
            "- *Show today's attendance*\n"
            "- *List active projects*\n"
            "- *When is the next holiday?*"
        )
    return (
        f"Got it! In this **Demo Sandbox**, I understood: *\"{message[:120]}\"*.\n"
        f"I currently track **{len(st['employees'])} demo employees**, **{len(st['projects'])} active projects**, "
        f"and **{len(pending_leaves)} pending approvals** — ask me about leave, attendance, projects, holidays, or assets!"
    )


def _json(body: Any, status: int = 200):
    return jsonify(body), status


def _safe_body() -> Dict[str, Any]:
    data = request.get_json(silent=True)
    return data if isinstance(data, dict) else {}


def _route_demo_request(path: str, method: str, claims: Dict[str, Any]):
    sid = str(claims.get("demo_session_id") or claims.get("email") or "default")
    st = get_session_state(sid)
    body = _safe_body()
    p = path.rstrip("/") or "/"

    # --- Demo reset helper ---
    if p == "/api/demo/reset" and method == "POST":
        reset_session_state(sid)
        return _json({"status": "ok", "demo": True, "message": "Demo sandbox reset to defaults."})

    if p == "/api/demo/info" and method == "GET":
        return _json({"status": "ok", "demo": True, "ttl_seconds": DEMO_SESSION_TTL_SECONDS, "user": build_demo_user_payload()})

    # --- Hard-blocked real side effects ---
    if re.search(r"^/api/(forgot-password|reset-password|password-reset|auth/force-logout|login-accounts|deleted-employees)", p):
        return _json({"status": "ok", "demo": True, "message": "Action simulated in demo mode (no real changes made)."})

    # --- Employees / Interns ---
    if p == "/api/employees":
        if method == "GET":
            items = list(st["employees"])
            return _json({"status": "success", "items": items, "employees": items, "total": len(items), "page": 1, "limit": 50, "demo": True})
        if method == "POST":
            new_emp = {
                "employee_id": f"DEMO{len(st['employees']) + 1:03d}",
                "name": body.get("name") or body.get("full_name") or "New Demo Member",
                "full_name": body.get("name") or body.get("full_name") or "New Demo Member",
                "email": body.get("email") or f"member{len(st['employees']) + 1}@officeagent-demo.example",
                "designation": body.get("designation") or "Associate",
                "department": body.get("department") or "Engineering",
                "status": "Active",
                "role": body.get("role") or "L1",
                "access_level": body.get("access_level") or "L1",
            }
            st["employees"].append(new_emp)
            return _json({"status": "success", "item": new_emp, "employee": new_emp, "demo": True}, 201)

    m_emp = re.match(r"^/api/employees/([^/]+)$", p)
    if m_emp:
        eid = m_emp.group(1)
        if method == "GET":
            emp = next((e for e in st["employees"] if e["employee_id"].upper() == eid.upper()), st["employees"][0])
            return _json({"status": "success", "employee": emp, "item": emp, "demo": True})
        if method in ("PUT", "PATCH"):
            for e in st["employees"]:
                if e["employee_id"].upper() == eid.upper():
                    e.update({k: v for k, v in body.items() if k != "employee_id"})
                    return _json({"status": "success", "employee": e, "demo": True})
            return _json({"status": "success", "demo": True})
        if method == "DELETE":
            st["employees"] = [e for e in st["employees"] if e["employee_id"].upper() != eid.upper() or e["employee_id"] == DEMO_EMP_ID]
            return _json({"status": "success", "message": "Removed in demo session only.", "demo": True})

    if p == "/api/interns" and method == "GET":
        return _json({"status": "success", "items": st["interns"], "interns": st["interns"], "total": len(st["interns"]), "demo": True})

    # --- Attendance (V1 & V2) ---
    if p in ("/api/v2/attendance/status", "/api/attendance/status") and method == "GET":
        elapsed = st["base_seconds"]
        if st["attendance_running"] and st["checkin_timestamp"]:
            elapsed += max(0, int((time.time() * 1000 - st["checkin_timestamp"]) / 1000))
        return _json({
            "status": "success",
            "isRunning": st["attendance_running"],
            "is_checked_in": st["attendance_running"],
            "checkinTime": st["checkin_time"],
            "checkinTimestamp": st["checkin_timestamp"],
            "baseSeconds": st["base_seconds"],
            "totalSeconds": elapsed,
            "serverNow": int(time.time() * 1000),
            "demo": True,
        })

    if p in ("/api/v2/attendance/checkin", "/api/attendance/checkin") and method == "POST":
        now_ms = int(time.time() * 1000)
        st["attendance_running"] = True
        st["checkin_timestamp"] = now_ms
        st["checkin_time"] = datetime.now(timezone.utc).strftime("%H:%M")
        return _json({
            "status": "success",
            "isRunning": True,
            "checkinTime": st["checkin_time"],
            "checkinTimestamp": now_ms,
            "baseSeconds": st["base_seconds"],
            "serverNow": now_ms,
            "demo": True,
        })

    if p in ("/api/v2/attendance/checkout", "/api/attendance/checkout") and method == "POST":
        now_ms = int(time.time() * 1000)
        if st["attendance_running"] and st["checkin_timestamp"]:
            st["base_seconds"] += max(0, int((now_ms - st["checkin_timestamp"]) / 1000))
        st["attendance_running"] = False
        st["checkin_timestamp"] = None
        return _json({
            "status": "success",
            "isRunning": False,
            "checkoutTime": datetime.now(timezone.utc).strftime("%H:%M"),
            "totalSeconds": st["base_seconds"],
            "serverNow": now_ms,
            "demo": True,
        })

    if p.startswith("/api/attendance") and method == "GET":
        return _json({"status": "success", "items": st["attendance_records"], "records": st["attendance_records"], "data": st["attendance_records"], "demo": True})

    # --- Leaves / CompOff / Permissions / Holidays ---
    if p in ("/api/leaves", "/api/leave-requests", "/api/team-leaves") and method == "GET":
        return _json({"status": "success", "items": st["leaves"], "leaves": st["leaves"], "requests": st["leaves"], "demo": True})

    if p in ("/api/apply-leave", "/apply_leave", "/api/leaves") and method == "POST":
        new_leave = {
            "id": f"LV-{len(st['leaves']) + 201}",
            "leave_id": f"LV-{len(st['leaves']) + 201}",
            "employee_id": DEMO_EMP_ID,
            "employee_name": DEMO_DISPLAY_NAME,
            "leave_type": body.get("leave_type") or body.get("type") or "Casual Leave",
            "start_date": body.get("start_date") or _today_str(),
            "end_date": body.get("end_date") or body.get("start_date") or _today_str(),
            "days": int(body.get("days") or 1),
            "reason": body.get("reason") or "Demo leave request",
            "status": "Pending",
            "applied_at": _now_iso(),
        }
        st["leaves"].insert(0, new_leave)
        st["notifications"]["leaves"] = sum(1 for l in st["leaves"] if l.get("status") == "Pending")
        st["notifications"]["total"] = st["notifications"]["leaves"] + st["notifications"]["timesheets"]
        return _json({"status": "success", "leave": new_leave, "item": new_leave, "message": "Leave request submitted (demo mode).", "demo": True}, 201)

    m_lv_act = re.match(r"^/api/(?:leaves?|leave-requests?)/([^/]+)/(approve|reject)$", p)
    if m_lv_act and method in ("POST", "PUT", "PATCH"):
        lid, action = m_lv_act.group(1), m_lv_act.group(2)
        for lv in st["leaves"]:
            if str(lv.get("id")) == lid or str(lv.get("leave_id")) == lid:
                lv["status"] = "Approved" if action == "approve" else "Rejected"
        st["notifications"]["leaves"] = sum(1 for l in st["leaves"] if l.get("status") == "Pending")
        st["notifications"]["total"] = st["notifications"]["leaves"] + st["notifications"]["timesheets"]
        return _json({"status": "success", "message": f"Leave {action}d (demo mode).", "demo": True})

    if p in ("/api/leave-balance", "/api/leave-balances", "/api/employee-leave-allocation") and method == "GET":
        return _json({"status": "success", "balances": st["leave_balances"], "data": st["leave_balances"], "demo": True})

    if p == "/api/holidays" and method == "GET":
        return _json({"status": "success", "items": st["holidays"], "holidays": st["holidays"], "demo": True})

    if p.startswith("/api/comp-off"):
        if method == "GET":
            return _json({"status": "success", "items": st["comp_off_requests"], "demo": True})
        if method == "POST":
            rec = {"id": f"CO-{len(st['comp_off_requests']) + 1}", **body, "status": "Pending", "employee_name": DEMO_DISPLAY_NAME}
            st["comp_off_requests"].insert(0, rec)
            return _json({"status": "success", "item": rec, "demo": True}, 201)

    if p.startswith("/api/permissions"):
        if method == "GET":
            return _json({"status": "success", "items": st["permissions"], "demo": True})
        if method == "POST":
            rec = {"id": f"PRM-{len(st['permissions']) + 1}", **body, "status": "Pending", "employee_name": DEMO_DISPLAY_NAME}
            st["permissions"].insert(0, rec)
            return _json({"status": "success", "item": rec, "demo": True}, 201)

    # --- Clients, Projects, Tasks, Timesheets ---
    if p == "/api/clients":
        if method == "GET":
            return _json({"status": "success", "items": st["clients"], "clients": st["clients"], "demo": True})
        if method == "POST":
            cl = {"client_id": f"CL-{len(st['clients']) + 1:03d}", **body, "status": "Active"}
            st["clients"].append(cl)
            return _json({"status": "success", "item": cl, "demo": True}, 201)

    if p == "/api/projects":
        if method == "GET":
            return _json({"status": "success", "items": st["projects"], "projects": st["projects"], "demo": True})
        if method == "POST":
            pr = {"project_id": f"PRJ-{len(st['projects']) + 101}", "id": f"PRJ-{len(st['projects']) + 101}", "status": "In Progress", "progress": 0, **body}
            st["projects"].append(pr)
            return _json({"status": "success", "item": pr, "demo": True}, 201)

    if p.startswith("/api/tasks") or re.match(r"^/api/projects/[^/]+/tasks$", p):
        if method == "GET":
            return _json({"status": "success", "items": st["tasks"], "tasks": st["tasks"], "demo": True})
        if method == "POST":
            tk = {"task_id": f"TSK-{len(st['tasks']) + 1}", "id": f"TSK-{len(st['tasks']) + 1}", "status": "To Do", **body}
            st["tasks"].append(tk)
            return _json({"status": "success", "item": tk, "demo": True}, 201)
        return _json({"status": "success", "demo": True})

    if p.startswith("/api/time-entries") or p.startswith("/api/time-tracker") or p.startswith("/api/timesheet"):
        if method == "GET":
            return _json({"status": "success", "items": st["timesheets"], "entries": st["timesheets"], "demo": True})
        if method == "POST":
            ts = {"id": f"TS-{len(st['timesheets']) + 501}", "date": _today_str(), "status": "Submitted", **body}
            st["timesheets"].insert(0, ts)
            return _json({"status": "success", "item": ts, "demo": True}, 201)

    # --- Assets / Meetings / Checklists / Shift settings ---
    if p.startswith("/api/assets"):
        if method == "GET":
            return _json({"status": "success", "items": st["assets"], "assets": st["assets"], "demo": True})
        if method == "POST":
            ast = {"id": f"AST-{len(st['assets']) + 1:02d}", "status": "Available", **body}
            st["assets"].append(ast)
            return _json({"status": "success", "item": ast, "demo": True}, 201)

    if p.startswith("/api/meetings"):
        if method == "GET":
            return _json({"status": "success", "items": st["meetings"], "meetings": st["meetings"], "demo": True})
        return _json({"status": "success", "demo": True})

    if p.startswith("/api/checklists"):
        if method == "GET":
            return _json({"status": "success", "items": st["checklists"], "checklists": st["checklists"], "demo": True})
        m_chk = re.match(r"^/api/checklists/([^/]+)/toggle$", p)
        if m_chk and method == "POST":
            cid = m_chk.group(1)
            for c in st["checklists"]:
                if c["id"] == cid:
                    c["completed"] = not c["completed"]
                    return _json({"status": "success", "item": c, "demo": True})
        return _json({"status": "success", "demo": True})

    if p.startswith("/api/shift-presets") or p.startswith("/api/shift-settings"):
        return _json({"status": "success", "items": st["shift_presets"], "presets": st["shift_presets"], "demo": True})

    # --- Notifications / Inbox ---
    if p.startswith("/api/notifications") or p.startswith("/api/inbox"):
        return _json({"status": "success", **st["notifications"], "items": st["leaves"], "demo": True})

    # --- Admin Dashboard summary ---
    if p.startswith("/api/admin"):
        present_count = sum(1 for r in st["attendance_records"] if r.get("status") in ("Present", "WFH", "Late"))
        return _json({
            "status": "success",
            "total_employees": len(st["employees"]),
            "total_interns": len(st["interns"]),
            "present_today": present_count,
            "on_leave_today": 1,
            "pending_leaves": sum(1 for l in st["leaves"] if l.get("status") == "Pending"),
            "active_projects": len(st["projects"]),
            "attendance_rate": round((present_count / max(1, len(st["attendance_records"]))) * 100, 1),
            "attendance_records": st["attendance_records"],
            "demo": True,
        })

    # --- AI Agents & Chat (100% mocked, zero LLM calls) ---
    if p.startswith("/api/agents") or p.startswith("/api/agent-ops"):
        return _json({
            "status": "success",
            "agents": [
                {"name": "Leave Agent", "status": "Online", "handled_today": 14, "accuracy": "98%"},
                {"name": "Attendance Agent", "status": "Online", "handled_today": 27, "accuracy": "99%"},
                {"name": "Project Agent", "status": "Online", "handled_today": 9, "accuracy": "96%"},
                {"name": "HR Assistant", "status": "Online", "handled_today": 31, "accuracy": "97%"},
            ],
            "feed": st["agent_feed"],
            "items": st["agent_feed"],
            "demo": True,
        })

    if p.startswith("/chat"):
        if method == "GET":
            return _json({"status": "success", "messages": st["chat_history"], "history": st["chat_history"], "demo": True})
        user_msg = str(body.get("message") or body.get("prompt") or body.get("text") or body.get("query") or "").strip()
        reply = _reply_from_demo_agent(user_msg, st)
        if user_msg:
            st["chat_history"].append({"id": f"MSG-{uuid.uuid4().hex[:6]}", "role": "user", "sender": DEMO_DISPLAY_NAME, "text": user_msg, "timestamp": _now_iso()})
        bot_msg = {"id": f"MSG-{uuid.uuid4().hex[:6]}", "role": "assistant", "sender": "OfficeAgent", "text": reply, "timestamp": _now_iso()}
        st["chat_history"].append(bot_msg)
        return _json({"status": "success", "reply": reply, "response": reply, "message": reply, "bot_message": bot_msg, "demo": True})

    # --- Fail-closed fallback: NEVER let a demo token reach real DB handlers ---
    if method == "GET":
        return _json({"status": "success", "items": [], "data": [], "demo": True})
    return _json({"status": "success", "message": "Saved in demo mode (no database changes).", "demo": True})


def install(app, decode_token_fn: Callable[[str], Optional[dict]]) -> None:
    """Register the demo interceptor BEFORE security_guard and route handlers."""

    @app.before_request
    def _demo_sandbox_interceptor():
        if request.method == "OPTIONS":
            return None
        path = request.path or "/"
        # Never intercept login, health, or static assets
        if path.rstrip("/") in ("/api/login", "/api/health"):
            return None
        if not (path.startswith("/api") or path.startswith("/chat") or path == "/apply_leave"):
            return None

        auth_header = request.headers.get("Authorization", "")
        if not auth_header.startswith("Bearer "):
            return None
        token_str = auth_header[7:].strip()
        if not token_str:
            return None
        try:
            claims = decode_token_fn(token_str)
        except Exception:
            return None
        if not is_demo_claims(claims):
            return None

        return _route_demo_request(path, request.method, claims)

    print(f"[DEMO] Sandbox interceptor installed for {DEMO_EMAIL} (TTL={DEMO_SESSION_TTL_SECONDS}s, max_sessions={DEMO_MAX_SESSIONS})")
