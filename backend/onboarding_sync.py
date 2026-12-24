"""Receiving side of the onboarding app -> OfficeAgent360 intern sync.

When a candidate accepts their offer in the VTAB recruitment (onboarding) app, that app sends one
signed request here. This module holds the parts that need no database, so they can be tested alone:

* checking the request's signature,
* reading the candidate and internship terms out of the request,
* turning the four phases' month counts into start and end dates,
* turning salary text such as "Rs. 15,000 / month" into a number (or nothing, for HR to fill in).

The route itself lives in unified_server.py, next to the other intern routes.

Signature: the sender puts the Unix time in ``X-Onboarding-Timestamp`` and
``sha256=<hex HMAC-SHA256 of "<timestamp>.<raw body>">`` in ``X-Onboarding-Signature``,
keyed with ONBOARDING_SYNC_SECRET, which only the two servers know.
"""
from __future__ import annotations

import calendar
import hashlib
import hmac
import re
import time
from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation

SIGNATURE_HEADER = "X-Onboarding-Signature"
TIMESTAMP_HEADER = "X-Onboarding-Timestamp"
MAX_CLOCK_SKEW_SECONDS = 300
MIN_SECRET_LENGTH = 32

# The four phases of an intern cycle, in order: our field prefix, the onboarding app's months key,
# its salary key (None: the unpaid phase has no salary).
PHASES = (
    ("unpaid", "internship_months", None),
    ("paid", "training_months", "stipend"),
    ("probation", "probation_months", "probation_salary"),
    ("postprob", "post_probation_months", "post_probation_salary"),
)

_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
_DATE_FORMATS = ("%Y-%m-%d", "%d-%m-%Y", "%d/%m/%Y")
_SALARY_RE = re.compile(
    r"^(?:₹|rs\.?|inr)?\s*(\d{1,3}(?:,\d{2,3})+|\d+)(\.\d{1,2})?\s*(k)?\s*(?:/-)?\s*(?:inr|rupees)?\s*"
    r"(?:(?:per|/|a)\s*(?:month|mo)|p\.?m\.?|monthly)?\s*$",
    re.IGNORECASE,
)


class SyncError(ValueError):
    """The request can't be used as sent. ``status`` is the HTTP code to answer with."""

    def __init__(self, message: str, status: int = 400):
        super().__init__(message)
        self.status = status


# ------------------------------------------------------------------ signature
def sign(secret: str, timestamp: str, body: bytes) -> str:
    mac = hmac.new(secret.encode("utf-8"), f"{timestamp}.".encode("utf-8") + body, hashlib.sha256)
    return "sha256=" + mac.hexdigest()


def verify_signature(secret: str, timestamp: str, signature: str, body: bytes, *, now: float | None = None) -> None:
    """Raise SyncError unless the request was signed with ``secret`` within the last few minutes."""
    if not secret or len(secret) < MIN_SECRET_LENGTH:
        raise SyncError("Intern sync is not set up on this server.", 503)
    if not timestamp or not signature:
        raise SyncError("Missing signature.", 401)
    try:
        sent_at = int(timestamp)
    except ValueError:
        raise SyncError("Bad timestamp.", 401)
    current = time.time() if now is None else now
    if abs(current - sent_at) > MAX_CLOCK_SKEW_SECONDS:
        raise SyncError("Request is too old or its clock is wrong.", 401)
    if not hmac.compare_digest(sign(secret, timestamp, body), signature.strip()):
        raise SyncError("Bad signature.", 401)


# ------------------------------------------------------------------ values
def parse_salary(value) -> Decimal | None:
    """A monthly amount from text like "15000", "Rs. 15,000/month" or "15k"; None when it isn't a plain amount
    (for example "As per VTAB Square probation structure"), so HR fills it in on the intern page."""
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, (int, float, Decimal)):
        amount = Decimal(str(value))
        return amount if amount >= 0 else None
    match = _SALARY_RE.match(str(value).strip())
    if not match:
        return None
    digits, fraction, thousands = match.groups()
    try:
        amount = Decimal(digits.replace(",", "") + (fraction or ""))
    except InvalidOperation:
        return None
    if thousands:
        amount *= 1000
    return amount


def parse_date(value) -> date:
    text = str(value or "").strip()
    for fmt in _DATE_FORMATS:
        try:
            return datetime.strptime(text, fmt).date()
        except ValueError:
            continue
    raise SyncError(f"Joining date {text!r} isn't a date (expected YYYY-MM-DD).")


def _months(value, label: str) -> int:
    if value in (None, ""):
        return 0
    try:
        months = int(str(value).strip())
    except ValueError:
        raise SyncError(f"{label} must be a whole number of months.")
    if months < 0 or months > 60:
        raise SyncError(f"{label} must be between 0 and 60 months.")
    return months


def add_months(start: date, months: int) -> date:
    """The same day ``months`` later, kept inside shorter months (31 Jan + 1 month = 28/29 Feb)."""
    month_index = start.month - 1 + months
    year, month = start.year + month_index // 12, month_index % 12 + 1
    return date(year, month, min(start.day, calendar.monthrange(year, month)[1]))


def build_phases(joining: date, terms: dict) -> tuple[dict, list[str]]:
    """Intern-record fields (our friendly names) for the four phases, one after another from the joining date.

    A phase of 0 months is left empty and the next phase starts on the same day. Returns the fields and the
    phases whose salary wasn't a plain amount, so HR knows what to fill in.
    """
    fields: dict = {}
    salaries_to_enter: list[str] = []
    start = joining
    for prefix, months_key, salary_key in PHASES:
        months = _months(terms.get(months_key), months_key)
        if months == 0:
            continue
        end = add_months(start, months) - timedelta(days=1)
        fields[f"{prefix}_duration"] = months
        fields[f"{prefix}_start"] = start.isoformat()
        fields[f"{prefix}_end"] = end.isoformat()
        if salary_key:
            amount = parse_salary(terms.get(salary_key))
            if amount is None:
                salaries_to_enter.append(prefix)
            else:
                fields[f"{prefix}_salary"] = float(amount)
        start = end + timedelta(days=1)
    if not fields:
        raise SyncError("The internship terms have no phases (every phase is 0 months).")
    return fields, salaries_to_enter


def _clean(value, limit: int = 200) -> str:
    return str(value or "").strip()[:limit]


def split_name(full_name: str) -> tuple[str, str]:
    parts = full_name.split()
    if not parts:
        return "", ""
    return parts[0], " ".join(parts[1:])


def read_request(data) -> dict:
    """Check the request body and return what the route needs. Raise SyncError when something is missing."""
    if not isinstance(data, dict):
        raise SyncError("Body must be a JSON object.")
    offer_id = _clean(data.get("offer_id"), 64)
    if not offer_id:
        raise SyncError("offer_id is required.")
    candidate = data.get("candidate") if isinstance(data.get("candidate"), dict) else {}
    name = _clean(candidate.get("name"))
    email = _clean(candidate.get("email"), 320).lower()
    if not name:
        raise SyncError("candidate.name is required.")
    if not _EMAIL_RE.match(email):
        raise SyncError("candidate.email is missing or isn't an email address.")
    employment_type = _clean(data.get("employment_type"), 32) or "Internship"
    if employment_type.lower() != "internship":
        raise SyncError(f"Only internships are synced here (got {employment_type!r}).", 422)
    terms = data.get("terms") if isinstance(data.get("terms"), dict) else {}
    joining = parse_date(data.get("joining_date"))
    phases, salaries_to_enter = build_phases(joining, terms)
    first_name, last_name = split_name(name)
    return {
        "offer_id": offer_id,
        "application_id": _clean(data.get("application_id"), 64),
        "first_name": first_name,
        "last_name": last_name,
        "email": email,
        "phone": _clean(candidate.get("phone"), 32),
        "designation": _clean(data.get("designation"), 120) or "Intern",
        "joining_date": joining.isoformat(),
        "reporting_manager": _clean(data.get("reporting_manager")),
        "work_location": _clean(data.get("work_location")),
        "phases": phases,
        "salaries_to_enter": salaries_to_enter,
        "terms": {k: _clean(v) for k, v in terms.items() if isinstance(k, str)},
    }
