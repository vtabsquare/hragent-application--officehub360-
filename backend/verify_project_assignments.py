"""Read-only check of project assignments in the real database (18 plan, P6.4 item 7). It writes nothing.

    cd backend && python verify_project_assignments.py [--json report.json]

Reports: tasks whose assignee is not a contributor, contributor rows that point to missing or inactive employees,
duplicate task IDs, tasks without a project (or with a project that no longer exists), and duplicate contributors.
Problems are listed for review only; a fix-up script is a separate step after the report has been read.
"""
import json
import sys
from collections import Counter

from dotenv import load_dotenv

load_dotenv("id.env")
load_dotenv()

import callers  # noqa: E402
import project_rules  # noqa: E402
from supabase_helper import query_records  # noqa: E402


def _active(v):
    return v is None or v == "" or str(v).strip().lower() in ("true", "1", "yes", "active", "t")


def build_report():
    employees = {callers.emp_id(e.get("crc6f_employeeid")): e for e in query_records("crc6f_table12s")}
    projects = {str(p.get("crc6f_projectid")): p for p in query_records("crc6f_hr_projectheaders")}
    contributors = query_records("crc6f_hr_projectcontributorses")
    tasks = query_records("crc6f_hr_taskdetailses")

    members = {}
    for c in contributors:
        members.setdefault(str(c.get("crc6f_projectid")), set()).add(callers.emp_id(c.get("crc6f_employeeid")))

    report = {"counts": {"employees": len(employees), "projects": len(projects), "contributors": len(contributors),
                         "tasks": len(tasks)},
              "task_assignee_not_contributor": [], "contributor_missing_employee": [],
              "contributor_inactive_employee": [], "duplicate_contributors": [], "duplicate_task_ids": [],
              "task_without_project": [], "task_project_missing": []}

    for t in tasks:
        pid = str(t.get("crc6f_projectid") or "")
        row = {"task_id": t.get("crc6f_taskid"), "name": t.get("crc6f_taskname"), "project_id": pid or None,
               "assigned_to": t.get("crc6f_assignedto"), "status": t.get("crc6f_taskstatus")}
        if not pid:
            report["task_without_project"].append(row)
            continue
        if pid not in projects:
            report["task_project_missing"].append(row)
        for emp in project_rules.parse_assignees(t.get("crc6f_assignedto")):
            if emp not in members.get(pid, set()):
                report["task_assignee_not_contributor"].append({**row, "employee": emp})

    for c in contributors:
        emp = callers.emp_id(c.get("crc6f_employeeid"))
        row = {"project_id": c.get("crc6f_projectid"), "employee": emp, "record_id": c.get("crc6f_recordid")}
        if emp not in employees:
            report["contributor_missing_employee"].append(row)
        elif not _active(employees[emp].get("crc6f_activeflag")):
            report["contributor_inactive_employee"].append(row)

    pairs = Counter((str(c.get("crc6f_projectid")), callers.emp_id(c.get("crc6f_employeeid"))) for c in contributors)
    report["duplicate_contributors"] = [{"project_id": p, "employee": e, "rows": n} for (p, e), n in pairs.items() if n > 1]
    ids = Counter(str(t.get("crc6f_taskid") or "") for t in tasks if t.get("crc6f_taskid"))
    report["duplicate_task_ids"] = [{"task_id": k, "rows": n} for k, n in ids.items() if n > 1]
    return report


def main(argv):
    report = build_report()
    print("Project assignment check (read-only)")
    for key, value in report["counts"].items():
        print(f"  {key}: {value}")
    for key, rows in report.items():
        if key == "counts":
            continue
        print(f"\n{key.replace('_', ' ')}: {len(rows)}")
        for r in rows[:25]:
            print(f"  - {r}")
        if len(rows) > 25:
            print(f"  ... and {len(rows) - 25} more")
    if "--json" in argv:
        path = argv[argv.index("--json") + 1]
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(report, fh, indent=2, default=str)
        print(f"\nSaved {path}")


if __name__ == "__main__":
    main(sys.argv[1:])
