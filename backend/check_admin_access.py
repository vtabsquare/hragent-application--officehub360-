"""Who has admin rights after the 16 plan update? Run this BEFORE you deploy. It only reads.

    cd backend
    python check_admin_access.py

Until now some people were admins because of their job title, their employee ID or their email address. Now only the
access level in Login Settings counts (L3 admin, L5 super admin). This lists the people who would lose admin rights, so
you can give them the right level first, and the roles that can open Attendance today. No password column is read.
"""
import os
import sys

import requests
from dotenv import load_dotenv

import roles

#: the employee ID and the mailbox the old code treated as admin
OLD_IDS = {"EMP001"}
OLD_MAILS = {"bala.t@vtab.com"}


def rows(table: str, columns: str):
    url, key = os.getenv("SUPABASE_URL", "").rstrip("/"), os.getenv("SUPABASE_SERVICE_KEY") or os.getenv("SUPABASE_ANON_KEY")
    if not url or not key:
        sys.exit("SUPABASE_URL and SUPABASE_SERVICE_KEY are needed, as in backend/.env.")
    out, page = [], 1000
    while True:
        r = requests.get(f"{url}/rest/v1/{table}", params={"select": columns, "limit": page, "offset": len(out)},
                         headers={"apikey": key, "Authorization": f"Bearer {key}"}, timeout=30)
        if r.status_code != 200:
            sys.exit(f"{table} could not be read ({r.status_code}): {r.text[:200]}")
        got = r.json()
        out += got
        if len(got) < page:
            return out


def check(people, logins):
    """(has admin rights now, would lose them). People and logins are joined by email."""
    level = {str(x.get("crc6f_username") or "").strip().lower(): roles.normalize_level(x.get("crc6f_accesslevel")) for x in logins}
    admins, losing = [], []
    for p in people:
        mail, emp = str(p.get("crc6f_email") or "").strip().lower(), str(p.get("crc6f_employeeid") or "").strip().upper()
        title, lv = str(p.get("crc6f_designation") or ""), level.get(mail)
        line = (emp, f"{p.get('crc6f_firstname') or ''} {p.get('crc6f_lastname') or ''}".strip(), title, lv or "no login")
        if lv and roles.is_admin(lv):
            admins.append(line)
        elif "admin" in title.lower() or emp in OLD_IDS or mail in OLD_MAILS:
            losing.append(line)
    return admins, losing


def show(title, lines):
    print(f"\n{title} ({len(lines)})")
    for line in sorted(lines):
        print("  " + "  |  ".join(line))


def main():
    load_dotenv()
    admins, losing = check(rows("crc6f_table12s", "crc6f_employeeid,crc6f_firstname,crc6f_lastname,crc6f_email,crc6f_designation"),
                           rows("crc6f_hr_login_detailses", "crc6f_username,crc6f_accesslevel"))
    show("Admins and super admins after the update", admins)
    show("Would LOSE admin rights: check these before you deploy", losing)
    if not any(x[3] == roles.SUPER_ADMIN for x in admins):
        print("\nNobody is a super admin yet. An admin can give the first one that role in Login Settings.")
    perms = rows("role_permissions", "role_key,permission_key,enabled")
    seen = sorted({str(r["role_key"]) for r in perms if r.get("enabled") and r.get("permission_key") in ("attendance_monitor", "admin_dashboard")})
    print(f"\nRoles that can open Attendance today and Login activity: {', '.join(seen) or 'none are stored; the built-in roles apply'}")


if __name__ == "__main__":
    main()
