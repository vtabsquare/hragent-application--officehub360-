"""One-time helper to seed/update ONLY the public demo account credentials
(vtabpublicuser@gmail.com / Demo@123) in the backend login table (`crc6f_hr_login_detailses`).

Does NOT create any employee master record, attendance, leave, or project rows.
All application data for this account is served purely from `backend/demo_mode.py`.

Usage:
    cd backend
    python seed_demo_account.py
"""

import hashlib
import os
from dotenv import load_dotenv

load_dotenv("id.env.local")
load_dotenv("id.env")
load_dotenv(".env")

from dataverse_helper import create_record, update_record, query_records

DEMO_EMAIL = os.getenv("DEMO_USER_EMAIL", "vtabpublicuser@gmail.com").strip().lower()
DEMO_PASSWORD = os.getenv("DEMO_USER_PASSWORD", "Demo@123")
TABLE = "crc6f_hr_login_detailses"


def hash_password(pw: str) -> str:
    return hashlib.sha256(pw.encode("utf-8")).hexdigest()


def main():
    existing = query_records(TABLE, filters={"crc6f_username": DEMO_EMAIL}) or []

    payload = {
        "crc6f_username": DEMO_EMAIL,
        "crc6f_employeename": "Demo User",
        "crc6f_password": hash_password(DEMO_PASSWORD),
        "crc6f_accesslevel": "L3",
        "crc6f_user_status": "Active",
        "crc6f_loginattempts": 0,
    }

    if existing:
        rid = existing[0].get("crc6f_hr_login_detailsid") or existing[0].get("id")
        update_record(TABLE, rid, payload)
        print(f"[DEMO-SEED] Updated existing demo login record ({rid}) for {DEMO_EMAIL}")
    else:
        res = create_record(TABLE, payload)
        print(f"[DEMO-SEED] Created demo login record for {DEMO_EMAIL}: {res}")


if __name__ == "__main__":
    main()
