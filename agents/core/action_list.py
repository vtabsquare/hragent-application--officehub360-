"""Everything the agents can change (16 plan, 4.2 and D3). What isn't in this list doesn't exist for them.

There is no action that deletes a record, changes a password, touches audit history or reads a private chat.
Each action: who may confirm it, how the current value is read, what it becomes and which portal function saves it.
The portal checks the caller again on every one of these calls.
"""
from __future__ import annotations

import re
from datetime import date, datetime, timedelta, timezone
from typing import Any, Dict, List, Optional

from .requests_desk import CLOSED, Refused, _nice, norm

ADMIN, TEAM = "admin", "team"
LEVELS = {"L1": "Employee", "L4": "Team Lead", "L2": "Manager", "L3": "Admin", "L5": "Admin (full access)"}
WEEKS = {"mon-fri": "Monday to Friday", "mon-sat": "Monday to Saturday"}
DAYS = {"P": "Present", "HL": "Half day", "A": "Absent"}
PROJECT_STATES = ("Active", "Inactive", "Cancelled", "Completed")
TASK_STATES = ("New", "In Progress", "Hold", "Completed")
TASK_PHASES = {"phase_plan": ("crc6f_phaseplan", "Phase plan"), "development": ("crc6f_development", "Development"),
               "testing": ("crc6f_testing", "Testing"), "deployment": ("crc6f_deployment", "Deployment")}
PHASES = {"unpaid": ("Unpaid internship", "unpaid", None), "paid": ("Paid internship", "paidtraining", "paidtraining"),
          "probation": ("Probation", "probation", "probation"), "postprob": ("After probation", "postprob", "postprob")}
EMAIL = re.compile(r"[^@\s]+@[^@\s]+\.[^@\s]+")


def path(*parts: Any) -> str:
    from urllib.parse import quote

    return "/" + "/".join(quote(str(p), safe="") for p in parts)


def _d(v: Any) -> str:
    return str(v or "")[:10]


def _hm(v: Any) -> str:
    m = re.match(r"(\d{1,2}):(\d{2})", str(v or ""))
    return f"{int(m[1]):02d}:{m[2]}" if m else ""


def _minutes(hhmm: str) -> int:
    return int(hhmm[:2]) * 60 + int(hhmm[3:5])


def _n(v: Any) -> float:
    try:
        return round(float(v or 0), 2)
    except (TypeError, ValueError):
        return 0.0


def _days(start: str, end: str) -> int:
    """Sundays are not counted, like the portal's own calculation."""
    a, b = date.fromisoformat(start), date.fromisoformat(end)
    return sum(1 for i in range((b - a).days + 1) if (a + timedelta(days=i)).weekday() != 6)


class Action:
    agent, title, who = "settings", "", TEAM
    creates, tracked, own_ok, asks, agents_only = False, False, True, True, False
    own_refusal = "You can’t do this for yourself. Someone else has to."
    #: (name, label, type, required). Types: employee, date, time, text, number, yes, choice:A|B
    fields: List[tuple] = []
    labels: Dict[str, str] = {}

    # ---- what was asked, checked and put in one shape
    def clean(self, eng, raw: Dict[str, Any], user) -> Dict[str, Any]:
        out = {}
        for name, label, kind, required in self.fields:
            v = raw.get(name)
            v = v.strip() if isinstance(v, str) else v
            if v in (None, "", []):
                if required:
                    raise Refused(f"Please give the {label.lower()}.")
                continue
            out[name] = self._value(eng, label, kind, v)
        if not any(k for k in out if k not in ("reason",)):
            raise Refused("Please say what should change.")
        self.rules(eng, out, user)
        return out

    @staticmethod
    def _value(eng, label, kind, v):
        if kind == "employee":
            p = eng.people().get(norm(v))
            if not p:
                raise Refused(f"I can’t find {str(v)[:60]} in the employee list.")
            return p["employee_id"]
        if kind == "date":
            try:
                return date.fromisoformat(str(v)[:10]).isoformat()
            except ValueError:
                raise Refused(f"The {label.lower()} isn’t a valid date.")
        if kind == "time":
            t = _hm(v)
            if not t or not re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", t):
                raise Refused(f"The {label.lower()} isn’t a valid time.")
            return t
        if kind == "number":
            try:
                n = float(v)
            except (TypeError, ValueError):
                n = -1
            if not 0 <= n < 1e9:
                raise Refused(f"The {label.lower()} has to be a number, 0 or more.")
            return int(n) if n == int(n) else n
        if kind == "yes":
            return v if isinstance(v, bool) else str(v).strip().lower() in ("1", "true", "yes", "on")
        if kind.startswith("choice:"):
            options = kind[7:].split("|")
            hit = next((o for o in options if o.casefold() == str(v).casefold()), None)
            if not hit:
                raise Refused(f"The {label.lower()} has to be one of: {', '.join(options)}.")
            return hit
        return str(v)[:2000]

    def rules(self, eng, f, user):
        pass

    # ---- who it is about
    def people(self, eng, f) -> List[str]:
        return [f["employee"]] if f.get("employee") else []

    def managed(self, eng, user, f, about) -> bool:
        """For a manager: is everyone this is about in their team?"""
        if not self.asks and self.who == ADMIN:
            raise Refused("Only an admin or full-access admin can do this.", 403)
        return bool(about) and all(eng.in_team(user["employee_id"], e) for e in about)

    # ---- reading, deciding, saving
    def look(self, eng, portal, f, act: Optional[str]) -> Dict[str, Any]:
        raise NotImplementedError

    def want(self, eng, f, old) -> Dict[str, Any]:
        raise NotImplementedError

    def save(self, eng, portal, f, old, new, act, my_name, me) -> None:
        raise NotImplementedError

    def after(self, eng, row) -> None:
        pass

    # ---- words
    def target(self, eng, f, old) -> str:
        return eng.label(f["employee"]) if f.get("employee") else self.title

    def hint(self, eng, raw) -> str:
        return eng.label(str(raw.get("employee"))) if raw.get("employee") else self.title

    def exists(self, eng, f, old) -> str:
        return f"{self.target(eng, f, old)}: this already exists, so nothing was added."

    def show(self, key, v) -> str:
        if v in (None, ""):
            return "Nothing"
        if isinstance(v, bool):
            return "On" if v else "Off"
        if re.fullmatch(r"\d{4}-\d{2}-\d{2}", str(v)):
            return _nice(v)
        if isinstance(v, float) and v == int(v):
            return str(int(v))
        return str(v)

    def warning(self, eng, row) -> str:
        return ""


def one(rows, what: str) -> Dict[str, Any]:
    if not rows:
        raise Refused(f"I can’t find {what}. It may have been removed.", 404)
    return rows[0]


EMP = ("employee", "Employee", "employee", True)
WHY = ("reason", "Reason", "text", False)


# ------------------------------------------------------------------------------------------ login accounts
class _Login(Action):
    who, own_refusal = ADMIN, "You can’t change your own account. Another admin has to."
    own_ok = False

    def look(self, eng, portal, f, act):
        r = one(portal.records("login", employee_id=f["employee"]), f"a login account for {eng.label(f['employee'])}")
        return {"_id": r.get("crc6f_hr_login_detailsid"), "status": str(r.get("crc6f_user_status") or "Active").capitalize(),
                "attempts": int(_n(r.get("crc6f_loginattempts"))),
                "role": str(r.get("crc6f_accesslevel") or "L1").upper().replace(" ", ""), "_mail": r.get("crc6f_username")}

    labels = {"status": "Account", "attempts": "Failed attempts", "role": "Role", "sign_in": "Signed in"}

    def show(self, key, v):
        return f"{LEVELS.get(v, v)} ({v})" if key == "role" else super().show(key, v)


class Unlock(_Login):
    title = "Unlock an account"
    fields = [EMP]

    def want(self, eng, f, old):
        if old["status"] == "Inactive":
            raise Refused(f"{eng.label(f['employee'])}: this account was switched off on purpose, it isn’t locked. Use “Switch an account on or off”.", 409)
        return {"status": "Active", "attempts": 0}

    def save(self, eng, portal, f, old, new, act, my_name, me):
        portal.send("POST", path("login-accounts", old["_id"], "unlock"), {})

    def warning(self, eng, row):
        return "The password stays the same. If it was forgotten, the person uses “Forgot password”."


class ChangeRole(_Login):
    title = "Change a role"
    fields = [EMP, ("role", "New role", "choice:" + "|".join(LEVELS), True), WHY]

    def rules(self, eng, f, user):
        if user.get("level") != "L5":
            if eng.level(f["employee"]) == "L5":
                raise Refused("Only a full-access admin can change a full-access admin's role.", 403)
            if f["role"] == "L5" and any(a.get("level") == "L5" for a in eng.rt.repo.access_levels().values()):
                raise Refused("There is already a full-access admin. Only a full-access admin can add another.", 403)

    def want(self, eng, f, old):
        return {"role": f["role"]}

    def save(self, eng, portal, f, old, new, act, my_name, me):
        portal.send("PUT", path("login-accounts", old["_id"]), {"access_level": new["role"]})

    def warning(self, eng, row):
        new = (row.get("new_value") or {}).get("role")
        return ("They will be able to open and change everyone’s records and settings."
                if new in ("L3", "L5") else "Their pages change the next time they sign in.")


class AccountStatus(_Login):
    title = "Switch an account on or off"
    fields = [EMP, ("status", "Account", "choice:Active|Inactive", True), WHY]

    def rules(self, eng, f, user):
        if user.get("level") != "L5" and eng.level(f["employee"]) == "L5":
            raise Refused("Only a full-access admin can switch a full-access admin's account on or off.", 403)

    def want(self, eng, f, old):
        if old["status"] == "Locked" and f["status"] == "Active":
            return {"status": "Active", "attempts": 0}
        return {"status": f["status"]}

    def save(self, eng, portal, f, old, new, act, my_name, me):
        portal.send("PUT", path("login-accounts", old["_id"]),
                    {"user_status": new["status"], **({"login_attempts": 0} if "attempts" in new else {})})

    def warning(self, eng, row):
        return "They can’t sign in until the account is switched on again." if (row["new_value"] or {}).get("status") == "Inactive" else ""


class SignOut(_Login):
    title, own_ok = "Sign someone out everywhere", True
    fields = [EMP, WHY]

    def look(self, eng, portal, f, act):
        from urllib.parse import urlencode

        from .actions import PortalError

        try:
            r = super().look(eng, portal, f, act)
        except PortalError as exc:  # signing yourself out ends this very sign-in too, so the portal no longer answers it
            if act and exc.status == 401 and norm((eng.rt.store.get_action(act) or {}).get("confirmed_by")) == norm(f["employee"]):
                return {"sign_in": "Has to sign in again"}
            raise
        got = portal.send("GET", "/auth/session-policy?" + urlencode({"employee_id": f["employee"], "username": r["_mail"] or ""}))
        p = got.get("policy") or {}
        stamps = [s for s in (p.get("target_force_logout_at"), p.get("target_force_logout_by_email"), p.get("global_force_logout_at")) if s]
        since = (eng.rt.store.get_action(act) or {}).get("started_at") if act else None
        done = bool(since) and any(datetime.fromisoformat(str(s).replace("Z", "+00:00")) >= _aware(since) - timedelta(seconds=5) for s in stamps)
        return {"_mail": r["_mail"], "sign_in": "Has to sign in again" if done else "As it is now"}

    def want(self, eng, f, old):
        return {"sign_in": "Has to sign in again"}

    def save(self, eng, portal, f, old, new, act, my_name, me):
        portal.send("POST", "/auth/force-logout", {"employee_id": f["employee"], "username": old["_mail"] or "",
                                                   "reason": f.get("reason") or "Asked for by an admin"})

    def warning(self, eng, row):
        return "If they are checked in, they are checked out as well, as the portal always does."


def _aware(v):
    d = v if isinstance(v, datetime) else datetime.fromisoformat(str(v))
    return d if d.tzinfo else d.replace(tzinfo=timezone.utc)


# ------------------------------------------------------------------------------------------ shifts and settings
def shift_rules(f):
    a, b = f.get("start"), f.get("end")
    if bool(a) != bool(b):
        raise Refused("Please give both the start and the end of the shift.")
    if a and b and _minutes(b) - _minutes(a) < 120:
        raise Refused("A shift has to be at least 2 hours long and end on the same day it starts. A shift past midnight isn’t possible in the portal.")


WEEK = ("work_week", "Working week", "choice:mon-fri|mon-sat", False)


class _Shift(Action):
    labels = {"start": "Start", "end": "End", "work_week": "Working week", "tolerance": "Tolerance (minutes)", "name": "Name", "preset": "Preset"}

    def show(self, key, v):
        return WEEKS.get(v, super().show(key, v)) if key == "work_week" else super().show(key, v)

    def warning(self, eng, row):
        return "The grace time is always 15 minutes. The change counts from now on, not from a later date."


class ChangeShift(_Shift):
    title = "Change a person’s shift"
    tracked, own_ok = True, False
    fields = [EMP, ("preset", "Shift preset", "text", False), ("start", "Start", "time", False), ("end", "End", "time", False), WEEK,
              ("from_date", "From", "date", False), WHY]

    def rules(self, eng, f, user):
        shift_rules(f)
        if f.get("from_date") and f["from_date"] > eng.rt.now().date().isoformat():
            raise Refused("The portal has no shifts that start later: a change counts at once. Please ask again on that day.")
        f.pop("from_date", None)
        if not (f.get("preset") or f.get("start") or f.get("work_week")):
            raise Refused("Please say the new shift: a preset, or a start and an end time.")

    def look(self, eng, portal, f, act):
        presets = {str(p.get("id")): p for p in portal.records("preset")}
        if f.get("preset") and not f.get("_preset"):
            hit = [i for i, p in presets.items() if f["preset"].casefold() in (i.casefold(), str(p.get("name") or "").strip().casefold())]
            if not hit:
                raise Refused(f"There is no shift preset “{f['preset']}”. There are: {', '.join(str(p.get('name')) for p in presets.values()) or 'none'}.")
            f["_preset"] = hit[0]
            f["_values"] = {k: presets[hit[0]].get(k) for k in ("name", "shift_start", "shift_end", "work_week")}
        r = (portal.records("shift", employee_id=f["employee"]) or [{}])[0]
        p = presets.get(str(r.get("preset_id"))) if r.get("preset_id") else None
        src = p or r
        return {"preset": (p or {}).get("name") or "Own times", "start": _hm(src.get("shift_start")) or "09:00",
                "end": _hm(src.get("shift_end")) or "18:00", "work_week": src.get("work_week") or "mon-sat",
                "_tolerance": src.get("tolerance_minutes", 15)}

    def want(self, eng, f, old):
        if f.get("_preset"):
            v = f["_values"]
            return {"preset": v["name"], "start": _hm(v["shift_start"]), "end": _hm(v["shift_end"]), "work_week": v["work_week"]}
        return {"preset": "Own times", "start": f.get("start") or old["start"], "end": f.get("end") or old["end"],
                "work_week": f.get("work_week") or old["work_week"]}

    def save(self, eng, portal, f, old, new, act, my_name, me):
        body = {"employee_id": f["employee"], "shift_start": new["start"], "shift_end": new["end"], "work_week": new["work_week"],
                "grace_minutes": 15, "tolerance_minutes": old["_tolerance"] if old["_tolerance"] is not None else 15}
        body.update({"preset_id": f["_preset"], "use_custom": False} if f.get("_preset") else {"use_custom": True, "preset_id": None})
        portal.send("PUT", "/shift-settings", body)


class _Preset(_Shift):
    who, asks = ADMIN, False

    def target(self, eng, f, old):
        return f"Shift preset {f.get('name')}"

    @staticmethod
    def _row(p):
        return {"_id": str(p.get("id")), "name": p.get("name"), "start": _hm(p.get("shift_start")), "end": _hm(p.get("shift_end")),
                "work_week": p.get("work_week") or "mon-sat", "tolerance": int(_n(p.get("tolerance_minutes") if p.get("tolerance_minutes") is not None else 15))}

    @staticmethod
    def _body(n):
        return {"name": n["name"], "shift_start": n["start"], "shift_end": n["end"], "work_week": n["work_week"], "tolerance_minutes": n["tolerance"]}

    def look(self, eng, portal, f, act):
        want = f["name"].casefold()
        hit = next((p for p in portal.records("preset") if want == str(p.get("name") or "").strip().casefold()
                    or (f.get("_ref") and str(p.get("id")) == f["_ref"])), None)
        if hit or self.creates:
            return self._row(hit) if hit else {}
        raise Refused(f"There is no shift preset “{f['name']}”.", 404)


class AddPreset(_Preset):
    title, creates = "Add a shift preset", True
    fields = [("name", "Name", "text", True), ("start", "Start", "time", True), ("end", "End", "time", True), WEEK,
              ("tolerance", "Tolerance in minutes", "number", False)]

    def rules(self, eng, f, user):
        shift_rules(f)

    def want(self, eng, f, old):
        return {"name": f["name"], "start": f["start"], "end": f["end"], "work_week": f.get("work_week") or "mon-sat",
                "tolerance": min(int(f.get("tolerance", 15)), 120)}

    def save(self, eng, portal, f, old, new, act, my_name, me):
        portal.send("POST", "/shift-presets", self._body(new))


class ChangePreset(_Preset):
    title = "Change a shift preset"
    fields = [("name", "Preset", "text", True), ("start", "Start", "time", False), ("end", "End", "time", False), WEEK,
              ("tolerance", "Tolerance in minutes", "number", False)]

    def want(self, eng, f, old):
        new = {"name": old["name"], **{k: f.get(k, old[k]) for k in ("start", "end", "work_week", "tolerance")}}
        shift_rules(new)
        return new

    def save(self, eng, portal, f, old, new, act, my_name, me):
        portal.send("PUT", path("shift-presets", old["_id"]), self._body(new))

    def warning(self, eng, row):
        return "Everyone on this preset gets the new times. " + super().warning(eng, row)


class FaceSwitch(Action):
    title, who, asks = "Switch face verification for a person", ADMIN, False
    fields = [EMP, ("on", "Face verification", "yes", True), WHY]
    labels = {"on": "Face verification"}

    def look(self, eng, portal, f, act):
        r = one(portal.records("employee", employee_id=f["employee"]), eng.label(f["employee"]))
        return {"on": str(r.get("crc6f_faceauthrequired") or "Yes").strip().lower() not in ("no", "false", "0")}

    def want(self, eng, f, old):
        return {"on": f["on"]}

    def save(self, eng, portal, f, old, new, act, my_name, me):
        portal.send("PUT", path("faceauth-settings", f["employee"]), {"face_auth_required": new["on"]})


class _Company(Action):
    """Company-wide settings: admins and full-access admins only."""
    who, asks = ADMIN, False


class AddHoliday(_Company):
    title, creates = "Add a holiday", True
    fields = [("date", "Date", "date", True), ("name", "Name", "text", True)]
    labels = {"date": "Date", "name": "Name"}

    def look(self, eng, portal, f, act):
        r = next((h for h in portal.records("holiday") if _d(h.get("crc6f_date")) == f["date"]), None)
        return {"_id": r.get("crc6f_hr_holidaysid"), "date": f["date"], "name": r.get("crc6f_holidayname")} if r else {}

    def want(self, eng, f, old):
        return {"date": f["date"], "name": f["name"]}

    def target(self, eng, f, old):
        return f"{f.get('name') or old.get('name')} on {_nice(f['date'])}"

    def exists(self, eng, f, old):
        return f"{_nice(f['date'])} is already a holiday: {old.get('name')}."

    def save(self, eng, portal, f, old, new, act, my_name, me):
        portal.send("POST", "/holidays", {"crc6f_date": new["date"], "crc6f_holidayname": new["name"]})


class ChangeHoliday(AddHoliday):
    title, creates = "Change a holiday", False
    fields = [("date", "Holiday on", "date", True), ("new_date", "New date", "date", False), ("name", "New name", "text", False)]

    def look(self, eng, portal, f, act):
        rows = portal.records("holiday")
        r = next((h for h in rows if (h.get("crc6f_hr_holidaysid") == f["_ref"] if f.get("_ref") else _d(h.get("crc6f_date")) == f["date"])), None)
        if not r:
            raise Refused(f"There is no holiday on {_nice(f['date'])}.", 404)
        if f.get("new_date") and any(_d(h.get("crc6f_date")) == f["new_date"] and h is not r for h in rows):
            raise Refused(f"{_nice(f['new_date'])} is already a holiday.", 409)
        return {"_id": r.get("crc6f_hr_holidaysid"), "date": _d(r.get("crc6f_date")), "name": r.get("crc6f_holidayname")}

    def want(self, eng, f, old):
        return {"date": f.get("new_date") or old["date"], "name": f.get("name") or old["name"]}

    def target(self, eng, f, old):
        return f"{old.get('name') or 'Holiday'} on {_nice(f['date'])}"

    def save(self, eng, portal, f, old, new, act, my_name, me):
        portal.send("PATCH", path("holidays", old["_id"]), {"crc6f_date": new["date"], "crc6f_holidayname": new["name"]})


class AddLeaveType(_Company):
    title, creates = "Add a leave type", True
    agent = "settings"
    fields = [("name", "Name", "text", True), ("experience", "From years of experience", "number", False),
              ("casual", "Casual leave days", "number", True), ("sick", "Sick leave days", "number", True)]
    labels = {"name": "Name", "experience": "From years of experience", "casual": "Casual leave", "sick": "Sick leave", "total": "Total"}

    def look(self, eng, portal, f, act):
        r = next((t for t in portal.records("leave_type") if str(t.get("type")).casefold() == f["name"].casefold()), None)
        if not r and not self.creates:
            raise Refused(f"There is no leave type “{f['name']}”.", 404)
        return {"name": r["type"], "experience": r.get("experience"), "casual": r.get("casualLeave"), "sick": r.get("sickLeave"),
                "total": r.get("totalQuota")} if r else {}

    def want(self, eng, f, old):
        new = {"name": old.get("name") or f["name"], **{k: int(f.get(k, old.get(k) or 0)) for k in ("experience", "casual", "sick")}}
        return {**new, "total": new["casual"] + new["sick"]}

    def target(self, eng, f, old):
        return f"Leave type {f['name']}"

    @staticmethod
    def _body(n):
        return {"type": n["name"], "experience": n["experience"], "casualLeave": n["casual"], "sickLeave": n["sick"], "totalQuota": n["total"]}

    def save(self, eng, portal, f, old, new, act, my_name, me):
        portal.send("POST", "/leave-allocation-types", self._body(new))


class ChangeLeaveType(AddLeaveType):
    title, creates = "Change a leave type", False
    fields = [("name", "Leave type", "text", True), ("experience", "From years of experience", "number", False),
              ("casual", "Casual leave days", "number", False), ("sick", "Sick leave days", "number", False)]

    def save(self, eng, portal, f, old, new, act, my_name, me):
        portal.send("PUT", path("leave-allocation-types", new["name"]), self._body(new))


class RolePermission(_Company):
    title = "Change what a role can open"
    fields = [("role", "Role", "text", True), ("type", "Kind", "choice:applications|functions", False),
              ("key", "Page or function", "text", True), ("on", "Allowed", "yes", True), WHY]
    labels = {"on": "Allowed"}

    def rules(self, eng, f, user):
        typed = f["role"].casefold()
        f["role"] = next((k for k, v in LEVELS.items() if typed in (k.casefold(), v.casefold())),
                         "L5" if typed.replace(" ", "").replace("-", "") in ("superadmin", "fullaccessadmin") else f["role"])
        f["key"] = re.sub(r"\s+", "_", f["key"].strip().lower())
        f.setdefault("type", "applications")

    def look(self, eng, portal, f, act):
        rows = portal.records("role_permission")
        kind = {"applications": ("applications", "application", "app"), "functions": ("functions", "function")}[f["type"]]
        mine = next((r for r in rows if str(r.get("role_key")) == f["role"] and r.get("permission_key") == f["key"]
                     and str(r.get("permission_type")).lower() in kind), None)
        if not mine and not any(r.get("permission_key") == f["key"] for r in rows):
            raise Refused(f"I don’t know a page or function “{f['key']}”. Please use Role Settings.", 404)
        f["_type"] = (mine or {}).get("permission_type") or next(
            (r["permission_type"] for r in rows if str(r.get("permission_type")).lower() in kind), f["type"])
        return {"on": bool((mine or {}).get("enabled"))}

    def want(self, eng, f, old):
        return {"on": f["on"]}

    def target(self, eng, f, old):
        return f"{LEVELS.get(f['role'], f['role'])}: {f['key'].replace('_', ' ')}"

    def save(self, eng, portal, f, old, new, act, my_name, me):
        portal.send("PUT", "/role-permissions", {"role_key": f["role"], "permission_type": f["_type"], "permission_key": f["key"], "enabled": new["on"]})

    def warning(self, eng, row):
        return "This counts for everyone with this role. They see it after they reload the portal."


# ------------------------------------------------------------------------------------------ employees
class ChangeEmployee(Action):
    agent, title, who = "employee", "Change employee details", ADMIN
    MAP = {"first_name": ("crc6f_firstname", "First name"), "last_name": ("crc6f_lastname", "Last name"), "email": ("crc6f_email", "Email"),
           "contact_number": ("crc6f_contactnumber", "Phone"), "address": ("crc6f_address", "Address"),
           "department": ("crc6f_department", "Department"), "designation": ("crc6f_designation", "Designation"),
           "doj": ("crc6f_doj", "Date of joining"), "employee_flag": ("crc6f_employeeflag", "Type")}
    fields = [EMP, *[(k, lb, "date" if k == "doj" else "choice:Employee|Intern" if k == "employee_flag" else "text", False)
                     for k, (_, lb) in MAP.items()], ("active", "Employee is active", "yes", False), WHY]
    labels = {**{k: lb for k, (_, lb) in MAP.items()}, "active": "Active"}

    def rules(self, eng, f, user):
        if not set(f) - {"employee", "reason"}:
            raise Refused("Please say what should change.")
        if f.get("email") and not EMAIL.fullmatch(f["email"]):
            raise Refused("That isn’t a valid email address.")

    def look(self, eng, portal, f, act):
        r = one(portal.records("employee", employee_id=f["employee"]), eng.label(f["employee"]))
        out = {k: (_d(r.get(c)) if k == "doj" else r.get(c)) for k, (c, _) in self.MAP.items() if k in f}
        if "active" in f:
            out["active"] = str(r.get("crc6f_activeflag")).strip().lower() not in ("false", "inactive", "0", "no")
        return out

    def want(self, eng, f, old):
        return {k: f[k] for k in old}

    def save(self, eng, portal, f, old, new, act, my_name, me):
        portal.send("PUT", path("employees", f["employee"]), new)

    def warning(self, eng, row):
        new = row.get("new_value") or {}
        if "email" in new:
            return "The login account is linked by email. Change the user name in Login Settings too, or they can’t sign in."
        return "Their login account stays as it is. Switch it off as well if they have left." if new.get("active") is False else ""


class SetManager(Action):
    agent, title, who = "employee", "Set or change the reporting manager", ADMIN
    fields = [EMP, ("manager", "New reporting manager", "employee", True), WHY]
    labels = {"manager": "Reporting manager"}

    def rules(self, eng, f, user):
        if norm(f["manager"]) == norm(f["employee"]):
            raise Refused("A person can’t report to themselves.")
        if not eng.people()[norm(f["manager"])].get("active", True):
            raise Refused(f"{eng.label(f['manager'])} is no longer active.")
        if eng.in_team(f["employee"], f["manager"]):
            raise Refused(f"{eng.label(f['manager'])} reports to {eng.label(f['employee'])}, so this would be a circle.")

    def look(self, eng, portal, f, act):
        rows = portal.records("hierarchy", employee_id=f["employee"])
        if len(rows) > 1:
            raise Refused(f"{eng.label(f['employee'])} has {len(rows)} reporting managers on record. Please sort that out in Team Management first.", 409)
        r = rows[0] if rows else {}
        return {"_id": r.get("crc6f_hr_hierarchyid") or r.get("id"), "manager": norm(r.get("crc6f_managerid")) or "", "_": "1"}

    def want(self, eng, f, old):
        return {"manager": norm(f["manager"]), "_name": eng.label(f["manager"])}

    def show(self, key, v):
        return v or "Nobody"

    def save(self, eng, portal, f, old, new, act, my_name, me):
        if old.get("manager"):
            portal.send("PUT", path("team-management", "hierarchy", old["_id"]), {"managerId": f["manager"]})
        else:
            portal.send("POST", "/team-management/hierarchy", {"employeeId": f["employee"], "managerId": f["manager"]})

    def warning(self, eng, row):
        return "The new manager decides their leave, permission and attendance from now on."


class ChangeIntern(Action):
    agent, title, who = "employee", "Change an intern’s phase or pay", ADMIN
    fields = [EMP, ("phase", "Phase", "choice:" + "|".join(PHASES), True), ("start", "Start", "date", False),
              ("end", "End", "date", False), ("salary", "Pay", "number", False), WHY]
    labels = {"start": "Start", "end": "End", "salary": "Pay"}

    def rules(self, eng, f, user):
        if not {"start", "end", "salary"} & set(f):
            raise Refused("Please say what should change: the start, the end or the pay.")
        if f["phase"] == "unpaid" and "salary" in f:
            raise Refused("The unpaid phase has no pay.")

    def look(self, eng, portal, f, act):
        _, col, pay = PHASES[f["phase"]]
        r = one(portal.records("intern", employee_id=f["employee"]), f"an internship record for {eng.label(f['employee'])}")
        out = {"_id": r.get("crc6f_internid"), "start": _d(r.get(f"crc6f_{col}start")), "end": _d(r.get(f"crc6f_{col}end"))}
        return {**out, **({"salary": r.get(f"crc6f_{pay}salary")} if pay else {})}

    def want(self, eng, f, old):
        new = {k: f[k] for k in ("start", "end", "salary") if k in f}
        a, b = new.get("start", old["start"]), new.get("end", old["end"])
        if a and b and b < a:
            raise Refused(f"The end ({_nice(b)}) would be before the start ({_nice(a)}).")
        return new

    def target(self, eng, f, old):
        return f"{eng.label(f['employee'])}, {PHASES[f['phase']][0].lower()}"

    def save(self, eng, portal, f, old, new, act, my_name, me):
        portal.send("PATCH", path("interns", old["_id"]), {f"{f['phase']}_{k}": v for k, v in new.items()})


class ChangeOnboarding(Action):
    agent, title, who, asks = "employee", "Update onboarding", ADMIN, False
    MAP = {"firstname": ("crc6f_firstname", "First name"), "lastname": ("crc6f_lastname", "Last name"), "email": ("crc6f_email", "Email"),
           "contact": ("crc6f_contactno", "Phone"), "address": ("crc6f_address", "Address"), "department": ("crc6f_department", "Department"),
           "designation": ("crc6f_designation", "Designation"), "doj": ("crc6f_doj", "Date of joining")}
    fields = [("person", "Candidate", "text", True), *[(k, lb, "date" if k == "doj" else "text", False) for k, (_, lb) in MAP.items()], WHY]
    labels = {k: lb for k, (_, lb) in MAP.items()}

    def rules(self, eng, f, user):
        if not set(f) - {"person", "reason"}:
            raise Refused("Please say what should change.")
        if f.get("email") and not EMAIL.fullmatch(f["email"]):
            raise Refused("That isn’t a valid email address.")

    def look(self, eng, portal, f, act):
        rows, want = portal.records("onboarding"), (f.get("_ref") or f["person"]).casefold()
        hit = [r for r in rows if want in (str(r.get("crc6f_hr_onboardingid")).casefold(), str(r.get("crc6f_email") or "").casefold(),
                                           f"{r.get('crc6f_firstname') or ''} {r.get('crc6f_lastname') or ''}".strip().casefold())]
        if len(hit) > 1:
            raise Refused(f"There are {len(hit)} candidates called {f['person']}. Please use their email address.", 409)
        r = one(hit, f"an onboarding record for {f['person']}")
        return {"_id": r.get("crc6f_hr_onboardingid"), "_name": f"{r.get('crc6f_firstname') or ''} {r.get('crc6f_lastname') or ''}".strip(),
                **{k: (_d(r.get(c)) if k == "doj" else r.get(c)) for k, (c, _) in self.MAP.items() if k in f}}

    def want(self, eng, f, old):
        return {k: f[k] for k in self.MAP if k in f}

    def target(self, eng, f, old):
        return f"Onboarding of {old.get('_name') or f['person']}"

    def save(self, eng, portal, f, old, new, act, my_name, me):
        portal.send("PUT", path("onboarding", old["_id"]), new)


class AssignAsset(Action):
    agent, title, who, asks = "employee", "Give an asset to someone", ADMIN, False
    fields = [("asset", "Asset ID", "text", True), EMP, WHY]
    labels = {"status": "State", "holder": "With", "since": "Since"}

    def look(self, eng, portal, f, act):
        r = one(portal.records("asset", id=f["asset"]), f"the asset {f['asset']}")
        emp = norm(r.get("crc6f_employeeid"))
        return {"holder": emp, "status": r.get("crc6f_assetstatus"), "since": _d(r.get("crc6f_assignedon")), "_name": r.get("crc6f_assetname"),
                "_who": eng.label(emp) if emp else ""}

    def want(self, eng, f, old):
        if old["holder"] and old["holder"] != norm(f["employee"]):
            raise Refused(f"{old['_name'] or f['asset']} is with {old['_who']}. It has to be returned first.", 409)
        if str(old["status"]).strip().lower() == "repair":
            raise Refused(f"{old['_name'] or f['asset']} is in repair.", 409)
        return {"status": "In Use", "holder": norm(f["employee"]), "since": old["since"] if old["holder"] else eng.rt.now().date().isoformat()}

    def target(self, eng, f, old):
        return f"{old.get('_name') or 'Asset'} ({f['asset']})" + (f" for {eng.label(f['employee'])}" if not self.returning else "")

    returning = False

    def save(self, eng, portal, f, old, new, act, my_name, me):
        portal.send("PATCH", path("assets", "update", f["asset"]), {
            "crc6f_assetstatus": new["status"], "crc6f_employeeid": new["holder"], "crc6f_assignedto": eng.name(new["holder"]) if new["holder"] else "",
            "crc6f_assignedon": new["since"] or None})


class ReturnAsset(AssignAsset):
    title, returning, asks = "Take an asset back", True, True
    fields = [("asset", "Asset ID", "text", True), ("employee", "Employee", "employee", False), WHY]

    def want(self, eng, f, old):
        if f.get("employee") and old["holder"] and old["holder"] != norm(f["employee"]):
            raise Refused(f"{old['_name'] or f['asset']} is with {old['_who']}, not with {eng.label(f['employee'])}.", 409)
        return {"status": "Not Use", "holder": "", "since": ""}


# ------------------------------------------------------------------------------------------ attendance
class CorrectDay(Action):
    agent, title = "attendance", "Correct a day"
    tracked, own_ok = True, False
    own_refusal = "You can’t correct your own attendance. Please ask your manager or an admin."
    fields = [EMP, ("date", "Day", "date", True), ("check_in", "Check-in", "time", False), ("check_out", "Check-out", "time", False),
              ("status", "Status", "choice:P|HL|A", False), WHY]
    labels = {"status": "Status", "check_in": "Check-in", "check_out": "Check-out"}

    def rules(self, eng, f, user):
        today = eng.rt.now().date().isoformat()
        if f["date"] > today:
            raise Refused(f"{_nice(f['date'])} hasn’t come yet.")
        a, b = f.get("check_in"), f.get("check_out")
        if f.get("status") == "A" and (a or b):
            raise Refused("An absent day has no check-in or check-out.")
        if not (a or b or f.get("status")):
            raise Refused("Please say what should change: the check-in, the check-out or the status.")

    def look(self, eng, portal, f, act):
        rows = portal.records("attendance", employee_id=f["employee"], date=f["date"])
        r = next((x for x in rows if x.get("crc6f_checkin")), rows[0] if rows else None)
        if not r:
            return {"status": "", "check_in": "", "check_out": "", "_": "1"}
        m = re.search(r"\[MANUAL:(\w+)\]", str(r.get("crc6f_duration_intext") or ""))
        return {"status": m[1] if m else "", "check_in": _hm(r.get("crc6f_checkin")), "check_out": _hm(r.get("crc6f_checkout")), "_": "1"}

    def want(self, eng, f, old):
        if f.get("status") == "A":
            return {"status": "A", "check_in": "", "check_out": ""}
        a, b = f.get("check_in") or old["check_in"], f.get("check_out") or old["check_out"]
        if not (f.get("check_in") or f.get("check_out")):  # only a status: the portal's standard times for it
            return {"status": f["status"], "check_in": "09:00", "check_out": "14:00" if f["status"] == "HL" else "18:00"}
        if not a or not b:
            raise Refused(f"There is no {'check-in' if not a else 'check-out'} on {_nice(f['date'])}. Please give that time too.")
        if b <= a:
            raise Refused("The check-out has to be later than the check-in, on the same day.")
        return {"status": f.get("status") or (old["status"] if old["status"] in ("P", "HL") else self._status(eng, f, a, b)), "check_in": a, "check_out": b}

    @staticmethod
    def _status(eng, f, a, b) -> str:
        worked = (_minutes(b) - _minutes(a)) / 60
        try:
            s = eng.rt.repo.shift_book().for_employee(f["employee"])
            full = (_minutes(s.shift_end) - _minutes(s.shift_start) - s.tolerance_minutes) / 60
        except Exception:
            full = 8.75
        return "P" if worked >= full else "HL" if worked >= full / 2 else "A"

    def show(self, key, v):
        return DAYS.get(v, "Worked out from the hours") if key == "status" else super().show(key, v)

    def target(self, eng, f, old):
        return f"{eng.label(f['employee'])}, {_nice(f['date'])}"

    def save(self, eng, portal, f, old, new, act, my_name, me):
        y, m, d = (int(x) for x in f["date"].split("-"))
        times = {k: new[k] for k in ("check_in", "check_out")} if f.get("check_in") or f.get("check_out") else {}
        portal.send("POST", "/attendance/manual-edit", {"employee_id": f["employee"], "year": y, "month": m, "day": d, "code": new["status"], **times})


class _Decide(Action):
    """Approve or reject. Nobody decides about themselves, not even an admin."""
    tracked, own_ok = True, False
    own_refusal = "You can’t decide about your own request."
    labels = {"status": "Decision"}
    DECISION = ("decision", "Decision", "choice:approve|reject", True)
    YES, NO = "Approved", "Rejected"

    def rules(self, eng, f, user):
        if f["decision"] == "reject" and not f.get("reason"):
            raise Refused("Please give a reason for rejecting. The person sees it.")

    def want(self, eng, f, old):
        now = str(old.get("status") or "").strip().lower()
        if now not in ("pending", ""):
            raise Refused(f"{self.target(eng, f, old)}: already {now}. There is nothing left to decide.", 409)
        return {"status": self.YES if f["decision"] == "approve" else self.NO}


class DecideMonth(_Decide):
    agent, title = "attendance", "Approve or reject a month"
    fields = [EMP, ("month", "Month (2026-12)", "text", True), _Decide.DECISION, WHY]

    def rules(self, eng, f, user):
        super().rules(eng, f, user)
        if not re.fullmatch(r"\d{4}-(0[1-9]|1[0-2])", f["month"]):
            raise Refused("Please give the month like 2026-12.")

    def _id(self, f):
        return f"SUBMIT-{f['employee']}-{f['month']}"

    def look(self, eng, portal, f, act):
        r = one(portal.records("attendance_month", id=self._id(f)), f"a submitted attendance report for {f['month']}")
        m = re.match(r"sub:(\w+)", str(r.get("crc6f_duration_intext") or ""))
        return {"status": (m[1] if m else "pending").capitalize()}

    def target(self, eng, f, old):
        return f"{eng.label(f['employee'])}, attendance {date.fromisoformat(f['month'] + '-01'):%B %Y}"

    def save(self, eng, portal, f, old, new, act, my_name, me):
        portal.send("POST", path("attendance", "submissions", self._id(f), f["decision"]), {"reason": f.get("reason") or ""})


# ------------------------------------------------------------------------------------------ leave
LEAVE_TYPES = {"casual": "Casual Leave", "sick": "Sick Leave", "casual leave": "Casual Leave", "sick leave": "Sick Leave",
               "comp off": "Comp Off", "compoff": "Comp Off"}


class ApplyLeave(Action):
    agent, title, creates = "leave", "Apply for leave for someone", True
    tracked, own_ok = True, False
    own_refusal = "Please apply for your own leave on the leave page."
    fields = [EMP, ("leave_type", "Leave type", "text", True), ("start", "First day", "date", True), ("end", "Last day", "date", False),
              ("half", "Half day", "yes", False), ("reason", "Reason", "text", True)]
    labels = {"leave_type": "Type", "start": "First day", "end": "Last day", "days": "Days"}

    def rules(self, eng, f, user):
        f["leave_type"] = LEAVE_TYPES.get(f["leave_type"].casefold(), f["leave_type"])
        f.setdefault("end", f["start"])
        if f["end"] < f["start"]:
            raise Refused("The last day is before the first day.")
        if f.get("half") and f["end"] != f["start"]:
            raise Refused("A half day is for one date only.")
        if not _days(f["start"], f["end"]):
            raise Refused("That is only a Sunday, which is a day off anyway.")

    def look(self, eng, portal, f, act):
        rows = [r for r in portal.records("leave", employee_id=f["employee"])
                if str(r.get("crc6f_status") or "").strip().lower() in ("pending", "approved")
                and _d(r.get("crc6f_startdate")) <= f["end"] and (_d(r.get("crc6f_enddate")) or _d(r.get("crc6f_startdate"))) >= f["start"]]
        if not rows:
            return {}
        return {"leave_type": rows[0].get("crc6f_leavetype"), "start": min(_d(r.get("crc6f_startdate")) for r in rows),
                "end": max(_d(r.get("crc6f_enddate")) or _d(r.get("crc6f_startdate")) for r in rows),
                "days": sum(_n(r.get("crc6f_totaldays")) for r in rows), "_status": rows[0].get("crc6f_status")}

    def want(self, eng, f, old):
        return {"leave_type": f["leave_type"], "start": f["start"], "end": f["end"], "days": 0.5 if f.get("half") else float(_days(f["start"], f["end"]))}

    def target(self, eng, f, old):
        return f"{eng.label(f['employee'])}, {_nice(f['start'])}" + (f" to {_nice(f['end'])}" if f.get("end") != f["start"] else "")

    def exists(self, eng, f, old):
        return f"{eng.label(f['employee'])} already has {old['leave_type']} from {_nice(old['start'])} to {_nice(old['end'])} ({str(old['_status']).lower()})."

    def save(self, eng, portal, f, old, new, act, my_name, me):
        portal.send("POST", "/apply-leave", {"leave_type": new["leave_type"], "start_date": new["start"], "end_date": new["end"], "applied_by": f["employee"],
                                             "paid_unpaid": "Unpaid" if f.get("half") else "Paid", "reason": f["reason"],
                                             "day_duration": "half" if f.get("half") else "full"})

    def warning(self, eng, row):
        return "It is saved as a request and still has to be approved. Days above the balance become unpaid."


class _OneLeave(Action):
    agent, tracked, own_ok = "leave", True, False
    LEAVE = ("leave", "Leave ID", "text", False)

    def _row(self, eng, portal, f):
        """The leave with this ID; without an ID, the only pending one. Pinned once found, so a second read gets the same."""
        rows, ref = portal.records("leave", employee_id=f["employee"]), f.get("_ref") or f.get("leave")
        if ref:
            return one([r for r in rows if str(r.get("crc6f_leaveid")).casefold() == ref.casefold()], f"the leave {ref}")
        rows = [r for r in rows if str(r.get("crc6f_status") or "pending").strip().lower() == "pending"
                and (not f.get("date") or _d(r.get("crc6f_startdate")) <= f["date"] <= (_d(r.get("crc6f_enddate")) or _d(r.get("crc6f_startdate"))))]
        if len(rows) > 1:
            raise Refused(f"{eng.label(f['employee'])} has {len(rows)} pending leave requests. Please say the first day.", 409)
        return one(rows, f"a pending leave request of {eng.label(f['employee'])}")

    def look(self, eng, portal, f, act):
        r = self._row(eng, portal, f)
        a, b = _d(r.get("crc6f_startdate")), _d(r.get("crc6f_enddate")) or _d(r.get("crc6f_startdate"))
        return {"_id": r.get("crc6f_leaveid"), "status": str(r.get("crc6f_status") or "Pending").capitalize(), "leave_type": r.get("crc6f_leavetype"),
                "start": a, "end": b, "days": _n(r.get("crc6f_totaldays"))}

    def target(self, eng, f, old):
        when = f"{_nice(old['start'])}" + (f" to {_nice(old['end'])}" if old["end"] != old["start"] else "") if old.get("start") else ""
        return f"{eng.label(f['employee'])}, {old.get('leave_type') or 'leave'} {when}".strip()


class DecideLeave(_OneLeave, _Decide):
    title = "Approve or reject leave"
    own_refusal = _Decide.own_refusal
    labels = {"status": "Decision"}
    fields = [EMP, _OneLeave.LEAVE, ("date", "First day", "date", False), _Decide.DECISION, WHY]

    def save(self, eng, portal, f, old, new, act, my_name, me):
        portal.send("POST", path("leaves", f["decision"], old["_id"]), {"reason": f.get("reason") or "", "comments": f.get("reason") or ""})


class ChangeLeave(_OneLeave):
    title = "Change a pending leave request"
    labels = {"leave_type": "Type", "start": "First day", "end": "Last day", "days": "Days"}
    fields = [EMP, _OneLeave.LEAVE, ("start", "New first day", "date", False), ("end", "New last day", "date", False), ("leave_type", "New type", "text", False), WHY]

    def want(self, eng, f, old):
        if old["status"] != "Pending":
            raise Refused(f"{self.target(eng, f, old)}: already {old['status'].lower()}. Only a pending request can be changed.", 409)
        a, b = f.get("start") or old["start"], f.get("end") or (max(f["start"], old["end"]) if f.get("start") else old["end"])
        if b < a:
            raise Refused("The last day is before the first day.")
        days = 0.5 if old["days"] == 0.5 and a == b else float(_days(a, b))
        if not days:
            raise Refused("That is only a Sunday, which is a day off anyway.")
        t = f.get("leave_type") or old["leave_type"]
        return {"leave_type": LEAVE_TYPES.get(str(t).casefold(), t), "start": a, "end": b, "days": days}

    def save(self, eng, portal, f, old, new, act, my_name, me):
        portal.send("PATCH", path("leaves", "update", old["_id"]), {"leave_type": new["leave_type"], "start_date": new["start"],
                                                                    "end_date": new["end"], "total_days": new["days"]})

    def warning(self, eng, row):
        old, new = row.get("old_value") or {}, row.get("new_value") or {}
        return "The leave balance isn’t changed by this. Please check it." if _n(old.get("days")) != _n(new.get("days")) else ""


class CancelLeave(_OneLeave):
    title = "Cancel a pending leave request"
    labels = {"status": "Request"}
    fields = [EMP, _OneLeave.LEAVE, ("date", "First day", "date", False), WHY]

    def want(self, eng, f, old):
        if old["status"] != "Pending":
            raise Refused(f"{self.target(eng, f, old)}: already {old['status'].lower()}. Only a pending request can be cancelled.", 409)
        return {"status": "Canceled"}

    def save(self, eng, portal, f, old, new, act, my_name, me):
        portal.send("PATCH", path("leaves", "cancel", old["_id"]), {})


class LeaveBalance(Action):
    agent, title = "leave", "Change a leave balance"
    tracked, own_ok = True, False
    own_refusal = "You can’t change your own leave balance."
    fields = [EMP, ("casual", "Casual leave days", "number", False), ("sick", "Sick leave days", "number", False),
              ("add_casual", "Casual days to add", "number", False), ("add_sick", "Sick days to add", "number", False), WHY]
    labels = {"casual": "Casual leave", "sick": "Sick leave", "total": "Total"}

    def rules(self, eng, f, user):
        if not set(f) - {"employee", "reason"}:
            raise Refused("Please say the new balance.")

    def look(self, eng, portal, f, act):
        rows = portal.records("leave_balance", employee_id=f["employee"])
        r = rows[0] if rows else {}
        return {"casual": _n(r.get("crc6f_cl")), "sick": _n(r.get("crc6f_sl")), "total": _n(r.get("crc6f_cl")) + _n(r.get("crc6f_sl"))}

    def want(self, eng, f, old):
        # "add 2 days" counts from the balance that was shown. The sum is saved, so a second save can't add them again.
        casual, sick = (_n(f[k]) if k in f else old[k] + _n(f.get(f"add_{k}")) for k in ("casual", "sick"))
        if casual > 365 or sick > 365:
            raise Refused("A balance can’t be more than 365 days.")
        return {"casual": casual, "sick": sick, "total": casual + sick}

    def save(self, eng, portal, f, old, new, act, my_name, me):
        portal.send("PUT", path("employee-leave-allocation", f["employee"]), {"casualLeave": new["casual"], "sickLeave": new["sick"]})


# ------------------------------------------------------------------------------------------ permission and comp-off
class DecidePermission(_Decide):
    agent, title, KIND, PK = "permission", "Approve or reject a permission", "permission", "crc6f_permissionid"
    ROUTE, WORD = ("permissions",), "permission"
    fields = [EMP, ("date", "Day", "date", False), ("request", "Request ID", "text", False), _Decide.DECISION, WHY]

    def look(self, eng, portal, f, act):
        rows, ref = portal.records(self.KIND, employee_id=f["employee"]), f.get("_ref") or f.get("request")
        pk = lambda r: str(r.get(self.PK) or r.get("id"))  # noqa: E731
        day = lambda r: _d(r.get("crc6f_date") or r.get("crc6f_workdate") or r.get("crc6f_dateworked"))  # noqa: E731
        if ref:
            rows = [r for r in rows if ref in (pk(r), str(r.get("crc6f_permission_code")))]
        else:
            rows = [r for r in rows if str(r.get("crc6f_status") or "pending").strip().lower() == "pending" and (not f.get("date") or day(r) == f["date"])]
            if len(rows) > 1:
                raise Refused(f"{eng.label(f['employee'])} has {len(rows)} pending {self.WORD} requests. Please say the day.", 409)
        r = one(rows, f"a pending {self.WORD} request of {eng.label(f['employee'])}")
        return {"_id": pk(r), "_day": day(r), "_time": f"{_hm(r.get('crc6f_starttime'))} to {_hm(r.get('crc6f_endtime'))}" if r.get("crc6f_starttime") else "",
                "status": str(r.get("crc6f_status") or "Pending").capitalize()}

    def target(self, eng, f, old):
        return f"{eng.label(f['employee'])}, {self.WORD}" + (f" {_nice(old['_day'])}" if old.get("_day") else "") + (f" {old['_time']}" if old.get("_time") else "")

    def save(self, eng, portal, f, old, new, act, my_name, me):
        portal.send("POST", path(*self.ROUTE, old["_id"], f["decision"]), {"reason": f.get("reason") or "", "rejection_reason": f.get("reason") or ""})


class DecideCompoff(DecidePermission):
    title, KIND, PK = "Approve or reject comp-off", "compoff", "crc6f_compensatoryrequestid"
    ROUTE, WORD = ("comp-off", "requests"), "comp-off"


# ------------------------------------------------------------------------------------------ time
def find_task(eng, ref: str) -> Dict[str, Any]:
    tasks = getattr(eng.rt.repo, "all_tasks", eng.rt.repo.all_open_tasks)
    for _ in range(2):
        rows = tasks()
        hit = [t for t in rows if str(t.get("task_id")).casefold() == ref.casefold()] or \
              [t for t in rows if str(t.get("name") or "").strip().casefold() == ref.casefold() and t["status"] not in CLOSED]
        if len(hit) > 1:
            raise Refused(f"There are {len(hit)} open tasks called “{ref}”. Please use the task ID: {', '.join(str(t['task_id']) for t in hit[:6])}.", 409)
        if hit:
            return hit[0]
        eng.rt.fresh_reads()
    raise Refused(f"I can’t find the task “{ref}”.", 404)


def manages_project(eng, user, code) -> bool:
    return any(str(p["project_id"]) == str(code) and norm(p.get("manager_id")) == norm(user["employee_id"]) for p in eng.rt.repo.projects())


class SetTime(Action):
    agent, title = "timesheet", "Add or correct logged time"
    tracked, own_ok = True, False
    own_refusal = "Please log your own time on your timesheet."
    fields = [EMP, ("task", "Task ID", "text", True), ("date", "Day", "date", True), ("hours", "Hours in total that day", "number", True), WHY]
    labels = {"hours": "Hours that day"}

    def rules(self, eng, f, user):
        if f["date"] > eng.rt.now().date().isoformat():
            raise Refused(f"{_nice(f['date'])} hasn’t come yet.")
        if not 0 < f["hours"] <= 24:
            raise Refused("The hours have to be more than 0 and at most 24.")
        t = find_task(eng, f["task"])
        f.update(task=t["task_id"], _project=t["project_id"], _name=t["name"])

    def look(self, eng, portal, f, act):
        rows = [r for r in portal.records("time_log", employee_id=f["employee"], date=f["date"]) if str(r.get("crc6f_taskid")) == f["task"]]
        if len(rows) > 1:
            raise Refused(f"{f['task']} has {len(rows)} time entries that day. Please correct them on the team timesheet.", 409)
        return {"hours": _n(rows[0].get("crc6f_hoursworked")) if rows else 0.0, "_": "1"}

    def want(self, eng, f, old):
        return {"hours": _n(f["hours"])}

    def target(self, eng, f, old):
        return f"{eng.label(f['employee'])}, {f.get('_name') or f['task']} ({f['task']}), {_nice(f['date'])}"

    def save(self, eng, portal, f, old, new, act, my_name, me):
        guid = one(portal.records("task", task_id=f["task"]), f["task"]).get("crc6f_hr_taskdetailsid")
        portal.send("PUT", "/time-tracker/logs/exact", {
            "employee_id": f["employee"], "project_id": f["_project"], "task_id": f["task"], "task_guid": guid, "task_name": f["_name"],
            "work_date": f["date"], "seconds": round(new["hours"] * 3600), "role": "l3", "editor_id": me,
            "description": f.get("reason") or f"Corrected by {my_name}"})


class DecideTimesheet(_Decide):
    agent, title, YES = "timesheet", "Approve or reject a timesheet", "Accepted"
    fields = [EMP, ("week", "Any day of the week", "date", False), _Decide.DECISION, WHY]

    def look(self, eng, portal, f, act):
        monday = lambda v: (lambda d: (d - timedelta(days=d.weekday())).isoformat())(date.fromisoformat(_d(v)))  # noqa: E731
        rows = [r for r in portal.records("timesheet", employee_id=f["employee"]) if _d(r.get("date"))]
        if not f.get("_week"):
            weeks = sorted({monday(r["date"]) for r in rows if str(r.get("status")).lower() == "pending"})
            if f.get("week"):
                f["_week"] = monday(f["week"])
            elif len(weeks) == 1:
                f["_week"] = weeks[0]
            else:
                raise Refused(f"{eng.label(f['employee'])} has {len(weeks)} timesheets waiting." + (" Please say which week." if weeks else ""), 409 if weeks else 404)
        rows = [r for r in rows if monday(r["date"]) == f["_week"]]
        r = one(rows, f"a timesheet of {eng.label(f['employee'])} for the week of {_nice(f['_week'])}")
        states = {str(x.get("status")).capitalize() for x in rows}
        return {"_id": r.get("id"), "_hours": round(sum(_n(x.get("hours_worked")) for x in rows), 2),
                "status": states.pop() if len(states) == 1 else "Pending" if "Pending" in states else "Mixed"}

    def target(self, eng, f, old):
        return f"{eng.label(f['employee'])}, timesheet week of {_nice(f.get('_week') or f.get('week'))}" + (f", {old['_hours']:g} h" if old.get("_hours") else "")

    def save(self, eng, portal, f, old, new, act, my_name, me):
        portal.send("POST", path("time-tracker", "timesheet", old["_id"], f["decision"]), {"comment": f.get("reason") or ""})


# ------------------------------------------------------------------------------------------ work
class _Work(Action):
    agent, who = "project", TEAM

    def people(self, eng, f):
        return f.get("_assignees") or []

    def managed(self, eng, user, f, about):
        return (bool(f.get("_project")) and manages_project(eng, user, f["_project"])) or super().managed(eng, user, f, about)

    @staticmethod
    def assignee_ok(eng, user, emp, project):
        if not eng.people()[norm(emp)].get("active", True):
            raise Refused(f"{eng.label(emp)} is no longer active.")
        if eng.level(emp) == "L5":
            raise Refused("A full-access admin doesn’t get tasks.")
        if not eng.is_admin(user) and norm(emp) != norm(user["employee_id"]) and not eng.in_team(user["employee_id"], emp) and not manages_project(eng, user, project):
            raise Refused(f"{eng.label(emp)} isn’t in your team.", 403)


def project_of(eng, ref: str) -> Dict[str, Any]:
    hit = [p for p in eng.rt.repo.projects() if ref.casefold() in (str(p["project_id"]).casefold(), str(p.get("name") or "").casefold())]
    if len(hit) != 1:
        raise Refused(f"I can’t find the project “{ref}”." if not hit else f"There are {len(hit)} projects called “{ref}”. Please use the project ID.", 404)
    return hit[0]


class NewTask(_Work):
    title, creates = "Create a task", True
    fields = [("project", "Project", "text", True), ("name", "Task", "text", True), ("employee", "Assigned to", "employee", True),
              ("description", "Description", "text", False), ("type", "Type", "choice:Task|Bug", False),
              ("priority", "Priority", "choice:Low|Medium|High", False), ("due_date", "Due date", "date", True), ("due_time", "Due time", "time", False)]
    labels = {"name": "Task", "project": "Project", "assignee": "Assigned to", "priority": "Priority", "due_date": "Due date"}

    def rules(self, eng, f, user):
        p = project_of(eng, f["project"])
        if str(p.get("status") or "").lower() in CLOSED:
            raise Refused(f"The project {p['name']} is {p['status']}, so nothing can be added.", 409)
        f.update(_project=p["project_id"], project=p["project_id"], _title=p["name"], _assignees=[f["employee"]])
        if f["due_date"] < eng.rt.now().date().isoformat():
            raise Refused("The due date is in the past.")
        self.assignee_ok(eng, user, f["employee"], p["project_id"])

    def look(self, eng, portal, f, act):
        rows = [r for r in portal.records("task", project=f["_project"]) if str(r.get("crc6f_taskstatus") or "").strip().lower() not in CLOSED]
        mark = f"[{act}]" if act else None
        r = next((x for x in rows if (mark in str(x.get("crc6f_taskdescription") or "")) if mark), None) if mark else \
            next((x for x in rows if str(x.get("crc6f_taskname") or "").strip().casefold() == f["name"].casefold()
                  and norm(f["employee"]) in str(x.get("crc6f_assignedto") or "").upper()), None)
        if not r:
            return {}
        return {"_id": r.get("crc6f_taskid"), "name": r.get("crc6f_taskname"), "project": r.get("crc6f_projectid"),
                "assignee": norm(str(r.get("crc6f_assignedto") or "").split(":")[0]), "priority": r.get("crc6f_taskpriority"), "due_date": _d(r.get("crc6f_duedate"))}

    def want(self, eng, f, old):
        return {"name": f["name"], "project": f["_project"], "assignee": norm(f["employee"]), "priority": f.get("priority") or "Medium", "due_date": f["due_date"]}

    def target(self, eng, f, old):
        return f"{f['name']} for {eng.label(f['employee'])} in {f.get('_title') or f['_project']}"

    def exists(self, eng, f, old):
        return f"{eng.label(f['employee'])} already has an open task “{old['name']}” in this project ({old['_id']})."

    def save(self, eng, portal, f, old, new, act, my_name, me):
        boards = portal.send("GET", path("projects", f["_project"], "boards")).get("boards") or []
        if not boards:
            raise Refused(f"The project {f['_title']} has no board yet, so a task can’t be added. Please add a board first.", 409)
        now = eng.rt.now()
        text = f.get("description") or ""
        portal.send("POST", path("projects", f["_project"], "tasks"), {
            "task_name": new["name"], "task_description": f"{text}\n\nCreated by {my_name} with the agents [{act}]".strip(), "task_type": f.get("type") or "Task",
            "task_priority": new["priority"], "task_status": "New", "assigned_to": f"{f['employee']}:{eng.name(f['employee'])}",
            "assigned_date": now.date().isoformat(), "due_date": new["due_date"], "due_time": f.get("due_time") or "", "board_id": boards[0].get("board_id")})

    def after(self, eng, row):
        f = row["fields"]
        if norm(f["employee"]) != row["confirmed_by"]:
            eng.tell([f["employee"]], f"act-{row['id']}-new", "info", f"New task: {f['name']}",
                     f"{eng.name(row['confirmed_by'])} gave you this task, due {_nice(f['due_date'])}.", "project")


class ChangeTask(_Work):
    title = "Extend, reassign or change a task"
    fields = [("task", "Task ID", "text", True), ("due_date", "Due date", "date", False), ("due_time", "Due time", "time", False),
              ("status", "Status", "text", False), ("priority", "Priority", "choice:Low|Medium|High", False),
              ("employee", "Assigned to", "employee", False), ("extend_days", "Days to add to the due date", "number", False),
              *[(k, lb, "choice:Open|In Progress|Pending|Done", False) for k, (_, lb) in TASK_PHASES.items()], WHY]
    labels = {**{k: lb for k, (_, lb) in TASK_PHASES.items()}, "due_date": "Due date", "due_time": "Due time", "status": "Status", "priority": "Priority", "assignee": "Assigned to"}

    def rules(self, eng, f, user):
        if not set(f) - {"task", "reason"}:
            raise Refused("Please say what should change.")
        t = find_task(eng, f["task"])
        f.update(task=t["task_id"], _project=t["project_id"], _name=t["name"], _assignees=t.get("assignee_ids") or ([t["assignee_id"]] if t.get("assignee_id") else []))
        if f.get("employee"):
            self.assignee_ok(eng, user, f["employee"], t["project_id"])
        if f.get("due_date") and f["due_date"] < eng.rt.now().date().isoformat():
            raise Refused("The new due date is in the past.")

    def look(self, eng, portal, f, act):
        r = one(portal.records("task", task_id=f["task"]), f"the task {f['task']}")
        if f.get("status") and not f.get("_status_ok"):
            cols = []
            if r.get("crc6f_boardid"):
                from urllib.parse import urlencode

                cols = [c["name"] for c in portal.send("GET", path("projects", f["_project"], "columns") + "?" + urlencode({"board": r["crc6f_boardid"]})).get("columns") or [] if c.get("name")]
            cols = cols or list(TASK_STATES)
            f["status"], f["_status_ok"] = self._value(eng, "Status", "choice:" + "|".join(cols), f["status"]), True
        return {"_id": r.get("crc6f_hr_taskdetailsid"), "due_date": _d(r.get("crc6f_duedate")), "due_time": _hm(r.get("crc6f_duetime")),
                "status": r.get("crc6f_taskstatus"), "priority": r.get("crc6f_taskpriority"), "assignee": r.get("crc6f_assignedto"),
                **{k: r.get(c) or "Open" for k, (c, _) in TASK_PHASES.items() if k in f}}

    def want(self, eng, f, old):
        new = {k: f[k] for k in ("due_date", "due_time", "status", "priority", *TASK_PHASES) if k in f}
        if f.get("extend_days"):
            start = max(old["due_date"] or "", eng.rt.now().date().isoformat())
            new["due_date"] = (date.fromisoformat(start) + timedelta(days=int(f["extend_days"]))).isoformat()
        if f.get("employee"):
            new["assignee"] = f"{f['employee']}:{eng.name(f['employee'])}"
        return new

    def show(self, key, v):
        if key == "assignee" and v:
            return ", ".join(p.split(":")[1].strip() + f" ({p.split(':')[0].strip()})" if ":" in p else p.strip() for p in str(v).split(","))
        return super().show(key, v)

    def target(self, eng, f, old):
        return f"{f.get('_name') or f['task']} ({f['task']})"

    def hint(self, eng, raw):
        return str(raw.get("task") or self.title)

    def save(self, eng, portal, f, old, new, act, my_name, me):
        names = {"due_date": "due_date", "due_time": "due_time", "status": "task_status", "priority": "task_priority", "assignee": "assigned_to", **{k: k for k in TASK_PHASES}}
        portal.send("PATCH", path("tasks", old["_id"]), {names[k]: v for k, v in new.items()})

    def after(self, eng, row):
        f, me = row["fields"], row["confirmed_by"]
        told = {norm(e) for e in [*(f.get("_assignees") or []), f.get("employee")] if e} - {me}
        changes = "; ".join(f"{c['label']}: {c['old']} → {c['new']}" for c in eng.view(row, {"employee_id": me})["changes"])
        if told:
            eng.tell(sorted(told), f"act-{row['id']}-chg", "info", f"{f['_name']} was changed", f"{eng.name(me)}: {changes}", "project")


class ChangeProject(_Work):
    title = "Change a project"
    MAP = {"name": ("crc6f_projectname", "Name"), "client": ("crc6f_client", "Client"), "manager": ("crc6f_manager", "Project manager"),
           "status": ("crc6f_projectstatus", "Status"), "start_date": ("crc6f_startdate", "Start"), "end_date": ("crc6f_enddate", "End"),
           "description": ("crc6f_projectdescription", "Description")}
    fields = [("project", "Project", "text", True), ("name", "New name", "text", False), ("client", "Client", "text", False),
              ("manager", "Project manager", "employee", False), ("status", "Status", "choice:" + "|".join(PROJECT_STATES), False),
              ("start_date", "Start", "date", False), ("end_date", "End", "date", False), ("description", "Description", "text", False), WHY]
    labels = {k: lb for k, (_, lb) in MAP.items()}

    def rules(self, eng, f, user):
        if not set(f) - {"project", "reason"}:
            raise Refused("Please say what should change.")
        p = project_of(eng, f["project"])
        f.update(project=p["project_id"], _project=p["project_id"], _title=p["name"])
        if f.get("manager"):
            f["manager"] = eng.name(f["manager"])  # the portal keeps the manager's name on the project

    def look(self, eng, portal, f, act):
        r = one(portal.records("project", project=f["_project"]), f["_title"])
        return {"_id": r.get("crc6f_hr_projectheaderid"), "_start": _d(r.get("crc6f_startdate")), "_end": _d(r.get("crc6f_enddate")),
                **{k: (_d(r.get(c)) if k.endswith("_date") else r.get(c)) for k, (c, _) in self.MAP.items() if k in f}}

    def want(self, eng, f, old):
        new = {k: f[k] for k in self.MAP if k in f}
        a, b = new.get("start_date") or old["_start"], new.get("end_date") or old["_end"]
        if a and b and b < a:
            raise Refused("The project would end before it starts.")
        return new

    def target(self, eng, f, old):
        return f"{f['_title']} ({f['_project']})"

    def save(self, eng, portal, f, old, new, act, my_name, me):
        portal.send("PATCH", path("projects", old["_id"]), {self.MAP[k][0]: v for k, v in new.items()})

    def warning(self, eng, row):
        if (row.get("new_value") or {}).get("status") in ("Completed", "Cancelled", "Inactive"):
            n = sum(1 for t in eng.rt.repo.all_open_tasks() if str(t.get("project_id")) == str(row["fields"].get("_project")))
            return f"{n} task{'s are' if n != 1 else ' is'} still open in this project." if n else ""
        return ""


class ChangeClient(_Work):
    title = "Change a client"
    MAP = {"name": ("crc6f_clientname", "Name"), "company": ("crc6f_companyname", "Company"), "email": ("crc6f_email", "Email"),
           "phone": ("crc6f_phone", "Phone"), "address": ("crc6f_address", "Address"), "country": ("crc6f_country", "Country")}
    fields = [("client", "Client", "text", True), *[(k, lb, "text", False) for k, (_, lb) in MAP.items()], WHY]
    labels = {k: lb for k, (_, lb) in MAP.items()}

    def rules(self, eng, f, user):
        if not set(f) - {"client", "reason"}:
            raise Refused("Please say what should change.")
        if f.get("email") and not EMAIL.fullmatch(f["email"]):
            raise Refused("That isn’t a valid email address.")

    def managed(self, eng, user, f, about):
        want = f["client"].casefold()
        mine = {str(p.get("client") or "").casefold() for p in eng.rt.repo.projects() if norm(p.get("manager_id")) == norm(user["employee_id"])}
        known = next(({str(c.get(k) or "").casefold() for k in ("client_id", "name", "company")} for c in
                      (eng.rt.repo.clients() if hasattr(eng.rt.repo, "clients") else [])
                      if want in {str(c.get(k) or "").casefold() for k in ("client_id", "name", "company")}), {want})
        return bool((known - {""}) & mine)

    def look(self, eng, portal, f, act):
        want = (f.get("_ref") or f["client"]).casefold()
        hit = [r for r in portal.records("client") if want in {str(r.get(c) or "").casefold() for c in
                                                               ("crc6f_hr_clientsid", "crc6f_clientid", "crc6f_clientname", "crc6f_companyname")}]
        if len(hit) > 1:
            raise Refused(f"There are {len(hit)} clients called “{f['client']}”. Please use the client ID.", 409)
        r = one(hit, f"the client “{f['client']}”")
        return {"_id": r.get("crc6f_hr_clientsid"), "_name": r.get("crc6f_clientname"), **{k: r.get(c) for k, (c, _) in self.MAP.items() if k in f}}

    def want(self, eng, f, old):
        return {k: f[k] for k in self.MAP if k in f}

    def target(self, eng, f, old):
        return f"Client {old.get('_name') or f['client']}"

    def save(self, eng, portal, f, old, new, act, my_name, me):
        portal.send("PATCH", path("clients", old["_id"]), {self.MAP[k][0]: v for k, v in new.items()})


class AddContributor(_Work):
    title, creates = "Add someone to a project", True
    fields = [("project", "Project", "text", True), EMP, ("billing", "Billing", "choice:Billable|Non-billable", False)]
    labels = {"member": "Added", "billing": "Billing"}

    def rules(self, eng, f, user):
        p = project_of(eng, f["project"])
        f.update(project=p["project_id"], _project=p["project_id"], _title=p["name"], _assignees=[f["employee"]])
        self.assignee_ok(eng, user, f["employee"], p["project_id"])

    def look(self, eng, portal, f, act):
        r = next((x for x in portal.records("contributor", project=f["_project"]) if norm(x.get("crc6f_employeeid")) == norm(f["employee"])), None)
        return {"member": eng.label(f["employee"]), "billing": r.get("crc6f_billingtype")} if r else {}

    def want(self, eng, f, old):
        return {"member": eng.label(f["employee"]), "billing": f.get("billing") or "Non-billable"}

    def target(self, eng, f, old):
        return f"{eng.label(f['employee'])} in {f['_title']}"

    def exists(self, eng, f, old):
        return f"{eng.label(f['employee'])} is already in {f['_title']}."

    def save(self, eng, portal, f, old, new, act, my_name, me):
        portal.send("POST", path("projects", f["_project"], "contributors"), {
            "employeeId": f["employee"], "employeeName": eng.name(f["employee"]), "billingType": new["billing"], "assignedDate": eng.rt.now().date().isoformat()})


# ------------------------------------------------------------------------------------------ messages
class SendMessage(Action):
    agent, title, creates, agents_only = "communication", "Send a message", True, True
    own_ok = False
    own_refusal = "That message would go to yourself."
    fields = [EMP, ("text", "Message", "text", True)]
    labels = {"text": "Message"}

    def rules(self, eng, f, user):
        f["text"] = f["text"][:600]

    def look(self, eng, portal, f, act):
        if not act:
            return {}
        n = next((n for n in eng.rt.store.notifications_for(f["employee"], limit=200) if str(n.get("dedupe_key") or "").endswith(f":act-{act}")), None)
        return {"text": n["body"]} if n else {}

    def want(self, eng, f, old):
        return {"text": f["text"]}

    def save(self, eng, portal, f, old, new, act, my_name, me):
        p = eng.people().get(norm(f["employee"])) or {}
        eng.rt.router.call("supervisor", "communication", "notify", {
            "recipients": [{"employee_id": f["employee"], "name": eng.name(f["employee"]), "email": p.get("email"), "audience": "request"}],
            "template": "request", "context": {"severity": "info", "title": f"Message from {my_name}", "body": new["text"]},
            "via": ["in_app"], "tag": f"act-{act}"}, None)

    def warning(self, eng, row):
        return "They get it as a popup in the portal, with your name."


ACTIONS: Dict[str, Action] = {
    "account.unlock": Unlock(), "account.role": ChangeRole(), "account.status": AccountStatus(), "account.signout": SignOut(),
    "shift.change": ChangeShift(), "shift.preset_add": AddPreset(), "shift.preset_change": ChangePreset(), "face.switch": FaceSwitch(),
    "holiday.add": AddHoliday(), "holiday.change": ChangeHoliday(), "leave_type.add": AddLeaveType(), "leave_type.change": ChangeLeaveType(),
    "role.permission": RolePermission(),
    "employee.change": ChangeEmployee(), "manager.set": SetManager(), "intern.change": ChangeIntern(), "onboarding.change": ChangeOnboarding(),
    "asset.assign": AssignAsset(), "asset.return": ReturnAsset(),
    "attendance.correct": CorrectDay(), "attendance.month": DecideMonth(),
    "leave.apply": ApplyLeave(), "leave.decide": DecideLeave(), "leave.change": ChangeLeave(), "leave.cancel": CancelLeave(), "leave.balance": LeaveBalance(),
    "permission.decide": DecidePermission(), "compoff.decide": DecideCompoff(),
    "time.set": SetTime(), "timesheet.decide": DecideTimesheet(),
    "task.new": NewTask(), "task.change": ChangeTask(), "project.change": ChangeProject(), "client.change": ChangeClient(), "contributor.add": AddContributor(),
    "message.send": SendMessage(),
}
for _id, _a in ACTIONS.items():
    _a.id = _id
