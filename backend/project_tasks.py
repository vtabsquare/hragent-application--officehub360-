
from flask import Blueprint, request, jsonify, current_app
import requests, os, re
from dotenv import load_dotenv
from dataverse_helper import get_access_token, get_dataverse_session, get_supabase
import project_rules
from callers import NotAllowed

tasks_bp = Blueprint("project_tasks", __name__, url_prefix="/api")

load_dotenv()

# ======================
# Dataverse Config
# ======================
DATAVERSE_BASE = os.getenv("RESOURCE")
DATAVERSE_API = os.getenv("DATAVERSE_API", "/api/data/v9.2")
ENTITY_SET_TASKS = "crc6f_hr_taskdetailses"

# Phase-status fields (additive; crc6f_taskstatus is untouched and keeps
# driving My Tasks / timer / timesheet exactly as it does today).
PHASE_FIELDS = {
    "phase_plan": "crc6f_phaseplan",
    "development": "crc6f_development",
    "testing": "crc6f_testing",
    "deployment": "crc6f_deployment",
}

# ======================
# Helper Functions
# ======================
def _is_missing_column_error(response_obj, column_name):
    """Detect PostgREST missing-column errors for graceful fallback.

    The OData->Supabase adapter (supabase_helper._MockResponse) only ever
    populates .text on error, not a JSON body, so check the raw text first.
    """
    try:
        if not response_obj:
            return False
        text = getattr(response_obj, "text", "") or ""
        if column_name in text and ("PGRST204" in text or "Could not find" in text):
            return True
        body = response_obj.json() if hasattr(response_obj, "json") else {}
        code = str(body.get("code") or "")
        message = str(body.get("message") or "")
        return code == "PGRST204" and column_name in message
    except Exception:
        return False

def dv_url(path):
    return f"{DATAVERSE_BASE}{DATAVERSE_API}{path}"

def headers():
    token = get_access_token()
    return {
        "Authorization": f"Bearer {token}",
        "Accept": "application/json",
        "OData-Version": "4.0",
        "Content-Type": "application/json",
    }

# ======================
# Auto-generate Task ID
# ======================
def generate_task_id(task_type="Task"):
    """Generate next work-item ID (TASK001 / BUG001, etc.).

    Uses Supabase natively - fetches ALL existing IDs with the prefix and
    computes the true numeric max. Avoids relying on $orderby which can
    silently fail in the OData adapter and produce colliding IDs.
    """
    prefix = "BUG" if str(task_type or "Task").strip().lower() == "bug" else "TASK"
    try:
        sb = get_supabase()
        rows = []
        page_size = 1000
        offset = 0
        while True:
            resp = (
                sb.table(ENTITY_SET_TASKS)
                  .select("crc6f_taskid")
                  .ilike("crc6f_taskid", f"{prefix}%")
                  .range(offset, offset + page_size - 1)
                  .execute()
            )
            batch = resp.data or []
            rows.extend(batch)
            if len(batch) < page_size:
                break
            offset += page_size

        max_num = 0
        pattern = re.compile(rf"^{prefix}(\d+)$", re.IGNORECASE)
        for r in rows:
            val = str(r.get("crc6f_taskid") or "").strip().upper()
            m = pattern.match(val)
            if m:
                try:
                    num = int(m.group(1))
                    if num > max_num:
                        max_num = num
                except ValueError:
                    continue

        next_num = max_num + 1
        new_id = f"{prefix}{next_num:03d}"
        print(f"[generate_task_id] Prefix: {prefix}, existing={len(rows)}, max={max_num}, new={new_id}")
        return new_id
    except Exception as e:
        print(f"⚠️ Error generating task id: {e}")
        # Fallback: use timestamp-based suffix to minimise collision risk
        import time
        return f"{prefix}{int(time.time()) % 100000:05d}"


# ======================
# 1️⃣ GET ALL TASKS BY PROJECT
# ======================
@tasks_bp.route("/projects/<project_code>/tasks", methods=["GET"])
def get_tasks(project_code):
    """Fetch all tasks for a specific project, grouped by correct board ID"""
    try:
        token = get_access_token()
        hdrs = headers()

        # 🔹 Fetch all tasks for the given project (optionally scoped to a board)
        board_id = (request.args.get("board_id") or "").strip()
        filter_q = f"crc6f_projectid eq '{project_code}'"
        if board_id:
            filter_q += f" and crc6f_boardid eq '{board_id}'"

        url = f"{DATAVERSE_BASE}{DATAVERSE_API}/{ENTITY_SET_TASKS}?$filter={filter_q}"
        res = get_dataverse_session().get(url, headers=hdrs, timeout=15)

        if not res.ok:
            current_app.logger.error(f"❌ Failed to fetch tasks for {project_code}: {res.text}")
            return jsonify({"success": False, "error": res.text}), res.status_code

        data = res.json().get("value", [])
        tasks = []
        for idx, t in enumerate(data, start=1):
            task = {
                "guid": t.get("crc6f_hr_taskdetailsid"),
                "task_id": t.get("crc6f_taskid"),
                "task_name": t.get("crc6f_taskname"),
                "task_priority": t.get("crc6f_taskpriority"),
                "task_status": t.get("crc6f_taskstatus"),
                "assigned_to": t.get("crc6f_assignedto"),
                "start_time": t.get("crc6f_starttime"),
                "due_date": t.get("crc6f_duedate"),
                "due_time": t.get("crc6f_duetime"),
                "board_id": t.get("crc6f_boardid"),
                "project_id": project_code,
                "display_index": idx,  # ✅ for 1, 2, 3 numbering
                # 18 plan P6/P7
                "assigned_date": t.get("crc6f_assigneddate"),
                "start_date": t.get("crc6f_startdate") or t.get("crc6f_assigneddate"),
                "completed_on": t.get("crc6f_completedon"),
                "category": t.get("crc6f_projectcategory") or None,
                "version_id": t.get("crc6f_versionid"),
                "created_at": t.get("created_at") or t.get("createdon"),
                "updated_at": t.get("updated_at") or t.get("modifiedon"),
                "is_overdue": project_rules.is_overdue(t),
            }
            for key, column in PHASE_FIELDS.items():
                task[key] = t.get(column) or "Open"
            tasks.append(task)

        current_app.logger.info(f"✅ Loaded {len(tasks)} tasks for project {project_code}")
        return jsonify({"success": True, "tasks": tasks}), 200

    except Exception as e:
        current_app.logger.exception("Error fetching tasks")
        return jsonify({"success": False, "error": str(e)}), 500


# ======================
# 2️⃣ ADD TASK
# ======================
@tasks_bp.route("/projects/<project_code>/tasks", methods=["POST"])
def add_task(project_code):
    """Add new task to project"""
    try:
        body = request.get_json(force=True) or {}
        current_app.logger.info(f"📥 Add Task for {project_code}: {body}")

        token = get_access_token()
        hdrs = headers()

        task_type = str(body.get("task_type") or "Task").strip().lower()
        task_prefix = "BUG" if task_type == "bug" else "TASK"

        # ✅ Generate unique Task ID via Supabase scan (already finds true max, no collision loop needed)
        generated_id = generate_task_id(task_type)
        current_app.logger.info(f"[add_task] Generated task ID: {generated_id}")

        # Resolve board identifier (accept both legacy board_name and new board_id field)
        board_identifier = body.get("board_id") or body.get("board_name")

        # 18 plan P6: assignees must be active contributors; the task carries the project's category
        try:
            project_rules.check_assignees(project_code, body.get("assigned_to"))
        except project_rules.RuleError as rule:
            return jsonify(rule.body()), rule.status
        category = project_rules.project_category(project_code)

        # ✅ Continue if no duplicate found
        dv_payload = {
            "crc6f_taskid": generated_id,
            "crc6f_taskname": body.get("task_name"),
            "crc6f_taskdescription": body.get("task_description"),
            "crc6f_tasktype": body.get("task_type"),
            "crc6f_taskpriority": body.get("task_priority"),
            "crc6f_taskstatus": body.get("task_status", "New"),
            "crc6f_assignedto": body.get("assigned_to"),
            "crc6f_assigneddate": body.get("assigned_date"),
            "crc6f_starttime": body.get("start_time"),
            "crc6f_duedate": body.get("due_date"),
            "crc6f_duetime": body.get("due_time"),
            "crc6f_projectid": project_code,
            "crc6f_boardid": board_identifier,
            # 18 plan P6 columns (dropped below when sql/018 hasn't been run)
            "crc6f_projectcategory": category,
            "crc6f_startdate": body.get("start_date") or body.get("assigned_date"),
            "crc6f_versionid": body.get("version_id"),
        }
        if project_rules.is_done(dv_payload.get("crc6f_taskstatus")):
            dv_payload["crc6f_completedon"] = project_rules.task_status_payload("done")["crc6f_completedon"]
        if category == "realtime":
            for key, column in PHASE_FIELDS.items():
                dv_payload[column] = body.get(key) or "Open"

        dv_payload = {k: v for k, v in dv_payload.items() if v not in (None, "", [])}
        url = f"{DATAVERSE_BASE}{DATAVERSE_API}/{ENTITY_SET_TASKS}"
        phase_fields_saved = True

        # Retry on duplicate key conflict in case another process inserted the same ID
        for retry in range(50):
            res = get_dataverse_session().post(url, headers=hdrs, json=dv_payload, timeout=15)
            current_app.logger.info(f"Dataverse response {res.status_code} (attempt {retry+1}): {res.text[:200]}")

            if res.status_code in (200, 201, 204):
                response = {"success": True, "message": "Task created successfully", "phase_fields_saved": phase_fields_saved}
                if not phase_fields_saved:
                    response["warning"] = "Task created, but phase statuses were not saved because the phase columns are not installed yet."
                return jsonify(response), 201

            # 018 task columns not migrated yet: drop them and retry
            new_cols_present = [c for c in project_rules.NEW_TASK_COLUMNS if c in dv_payload]
            if new_cols_present and any(_is_missing_column_error(res, c) for c in new_cols_present):
                for c in new_cols_present:
                    dv_payload.pop(c, None)
                current_app.logger.warning("[add_task] 018 task columns missing; retrying without them")
                continue

            # Phase columns not migrated yet in this environment: drop them all and retry once
            phase_cols_present = [c for c in PHASE_FIELDS.values() if c in dv_payload]
            if phase_cols_present and any(_is_missing_column_error(res, c) for c in phase_cols_present):
                phase_fields_saved = False
                for c in phase_cols_present:
                    dv_payload.pop(c, None)
                current_app.logger.warning("[add_task] phase columns missing in schema cache; retrying without them")
                continue

            # Check for duplicate key error (Supabase returns 400 with code 23505)
            resp_text = res.text or ""
            if "23505" in resp_text or "already exists" in resp_text:
                # Increment the task ID and retry
                match = re.search(rf"({task_prefix})(\d+)", generated_id)
                if match:
                    generated_id = f"{match.group(1)}{int(match.group(2)) + 1:03d}"
                    dv_payload["crc6f_taskid"] = generated_id
                    current_app.logger.warning(f"[add_task] Duplicate key, retrying with {generated_id}")
                    continue
            break

        if res.status_code not in (200, 201, 204):
            return jsonify({"success": False, "error": res.text}), res.status_code

    except Exception as e:
        current_app.logger.exception("Error in add_task")
        return jsonify({"success": False, "error": str(e)}), 500



# ======================
# 3️⃣ UPDATE TASK
# ======================
@tasks_bp.route("/tasks/<guid>", methods=["PATCH"])
def update_task(guid):
    """Update task fields"""
    try:
        body = request.get_json(force=True)
        current_app.logger.info(f"✏️ Update Task {guid} with {body}")

        token = get_access_token()
        hdrs = headers()

        allowed_fields = {
            "task_name": "crc6f_taskname",
            "task_description": "crc6f_taskdescription",
            "task_priority": "crc6f_taskpriority",
            "task_status": "crc6f_taskstatus",
            "assigned_to": "crc6f_assignedto",
            "assigned_date": "crc6f_assigneddate",
            "start_time": "crc6f_starttime",
            "due_date": "crc6f_duedate",
            "due_time": "crc6f_duetime",
            "version_id": "crc6f_versionid",  # 18 plan P7
            "board_id": "crc6f_boardid",
            **PHASE_FIELDS,
        }

        payload = {v: body[k] for k, v in allowed_fields.items() if k in body}
        if "start_date" in body:
            payload["crc6f_startdate"] = body.get("start_date") or None

        # 18 plan P6: new assignees must be active contributors; done/reopened keeps completedon right
        if "assigned_to" in body or "task_status" in body or "task_name" in body:
            current = {}
            try:
                from dataverse_helper import get_record
                current = get_record(ENTITY_SET_TASKS, guid) or {}
            except Exception:
                current = {}
            # 22 plan, step 0: only a team lead, manager or admin gives a task to someone else or renames it
            if any(k in body and str(body.get(k) or "").strip() != str(current.get(allowed_fields[k]) or "").strip()
                   for k in ("assigned_to", "task_name")):
                import callers
                import roles
                who = callers.require_caller()
                if not (who["is_admin"] or who["is_manager"] or who.get("level") == roles.TEAM_LEAD):
                    raise callers.NotAllowed("Only a team lead, manager or admin can reassign or rename a task.")
            if "assigned_to" in body and current.get("crc6f_projectid"):
                try:
                    project_rules.check_assignees(current.get("crc6f_projectid"), body.get("assigned_to"),
                                                  previous=current.get("crc6f_assignedto"))
                except project_rules.RuleError as rule:
                    return jsonify(rule.body()), rule.status
            if "task_status" in body:
                payload.update(project_rules.task_status_payload(body.get("task_status"), current))

        url = f"{DATAVERSE_BASE}{DATAVERSE_API}/{ENTITY_SET_TASKS}({guid})"
        res = get_dataverse_session().patch(url, headers=hdrs, json=payload, timeout=15)
        new_cols_present = [c for c in project_rules.NEW_TASK_COLUMNS if c in payload]
        if res.status_code not in (200, 204) and new_cols_present and any(_is_missing_column_error(res, c) for c in new_cols_present):
            for c in new_cols_present:
                payload.pop(c, None)
            res = get_dataverse_session().patch(url, headers=hdrs, json=payload, timeout=15)

        if res.status_code not in (200, 204):
            phase_cols_present = [c for c in PHASE_FIELDS.values() if c in payload]
            if phase_cols_present and any(_is_missing_column_error(res, c) for c in phase_cols_present):
                current_app.logger.warning("[update_task] phase columns missing in schema cache")
                return jsonify({
                    "success": False,
                    "error": "Phase-status columns are not set up on the database yet. Run backend/add_project_phase_columns.sql in Supabase first.",
                }), 409

        if res.status_code in (200, 204):
            return jsonify({"success": True, "message": "Task updated successfully"}), 200
        else:
            return jsonify({"success": False, "error": res.text}), res.status_code

    except NotAllowed as no:
        return no.response()
    except Exception as e:
        current_app.logger.exception("Error updating task")
        return jsonify({"success": False, "error": str(e)}), 500


MAX_BULK_TASKS = 200


@tasks_bp.route("/projects/<project_code>/tasks/assign", methods=["POST"])
def assign_tasks_bulk(project_code):
    """22 plan (feature A): {task_guids, employee_ids, mode: 'add' | 'replace'}. 'add' keeps whoever is on the task in
    the database now, not what the browser loaded earlier. Every task gets its own result."""
    try:
        import callers
        import roles
        from dataverse_helper import query_records
        who = callers.require_caller()
        if not (who["is_admin"] or who["is_manager"] or who.get("level") == roles.TEAM_LEAD):
            raise NotAllowed("Only a team lead, manager or admin can assign tasks.")
        body = request.get_json(silent=True) or {}
        guids, people, mode = body.get("task_guids"), body.get("employee_ids"), body.get("mode") or "add"
        if not isinstance(guids, list) or not guids or len(guids) > MAX_BULK_TASKS:
            return jsonify({"success": False, "error": f"Choose between 1 and {MAX_BULK_TASKS} tasks."}), 400
        if not isinstance(people, list) or not people or len(people) > 100:
            return jsonify({"success": False, "error": "Choose at least one person."}), 400
        if mode not in ("add", "replace"):
            return jsonify({"success": False, "error": "mode must be add or replace."}), 400
        people = list(dict.fromkeys(callers.emp_id(p) for p in people))
        if not project_rules.project_row(project_code):
            return jsonify({"success": False, "error": "Project not found."}), 404

        names = {callers.emp_id(e.get("crc6f_employeeid")):
                 f"{e.get('crc6f_firstname') or ''} {e.get('crc6f_lastname') or ''}".replace(",", " ").strip()
                 for e in query_records("crc6f_table12s", select="crc6f_employeeid,crc6f_firstname,crc6f_lastname")}
        problems = project_rules.assignee_problems(project_code, people)
        problems.update({p: project_rules.RuleError(f"{p} was not found.") for p in people if p not in names})
        url = f"{DATAVERSE_BASE}{DATAVERSE_API}/{ENTITY_SET_TASKS}?$filter=crc6f_projectid eq '{project_code}'"
        res = get_dataverse_session().get(url, headers=headers(), timeout=30)  # no $top: the adapter reads every page
        if not res.ok:
            return jsonify({"success": False, "error": res.text}), res.status_code
        tasks = {str(t.get("crc6f_hr_taskdetailsid")): t for t in res.json().get("value", [])}

        updated, skipped, errors = [], [], []
        for guid in dict.fromkeys(str(g) for g in guids):
            task = tasks.get(guid)
            if not task:
                errors.append({"guid": guid, "task_id": "", "reason": "This task isn't in this project."})
                continue
            note = {"guid": guid, "task_id": task.get("crc6f_taskid"), "task_name": task.get("crc6f_taskname")}
            stored = str(task.get("crc6f_assignedto") or "").strip()
            on_task = project_rules.parse_assignees(stored)
            new = [p for p in people if p not in on_task]
            bad = next((problems[p] for p in new if p in problems), None)
            if bad:
                errors.append({**note, "reason": bad.message})
                continue
            if not new and (mode == "add" or set(on_task) == set(people)):
                skipped.append({**note, "reason": "Already assigned"})
                continue
            tokens = [f"{p}:{names[p]}" if names.get(p) else p for p in (new if mode == "add" else people)]
            value = ", ".join(([stored.rstrip(", ")] if mode == "add" and stored else []) + tokens)
            change = {"crc6f_assignedto": value}
            if not task.get("crc6f_assigneddate"):
                from time_tracking import ist_today
                change["crc6f_assigneddate"] = ist_today().isoformat()
            try:
                project_rules.save_task(guid, change)
                updated.append({**note, "assigned_to": value})
            except Exception as err:
                current_app.logger.error("Bulk assign failed for %s: %s", guid, err)
                long = "22001" in str(err) or "too long" in str(err)
                errors.append({**note, "reason": "Too many people for this task until the 019 database update is run."
                               if long else "Could not be saved."})
        return jsonify({"success": True, "updated": updated, "skipped": skipped, "errors": errors}), 200
    except NotAllowed as no:
        return no.response()
    except Exception as e:
        current_app.logger.exception("Error in assign_tasks_bulk")
        return jsonify({"success": False, "error": str(e)}), 500


# ======================
# 4️⃣ DELETE TASK
# ======================
@tasks_bp.route("/tasks/<guid>", methods=["DELETE"])
def delete_task(guid):
    """Delete a task by GUID"""
    try:
        token = get_access_token()
        hdrs = {"Authorization": f"Bearer {token}", "Accept": "application/json"}

        del_url = f"{DATAVERSE_BASE}{DATAVERSE_API}/{ENTITY_SET_TASKS}({guid})"
        res = get_dataverse_session().delete(del_url, headers=hdrs, timeout=15)

        if res.status_code in (200, 204):
            current_app.logger.info(f"🗑️ Task {guid} deleted")
            return jsonify({"success": True, "message": "Task deleted successfully"}), 200
        else:
            return jsonify({"success": False, "error": res.text}), res.status_code

    except Exception as e:
        current_app.logger.exception("Error deleting task")
        return jsonify({"success": False, "error": str(e)}), 500


# ======================
# 5️⃣ GET SINGLE TASK BY ID
# ======================
@tasks_bp.route("/tasks/<guid>", methods=["GET"])
def get_task(guid):
    """Fetch single task details by GUID"""
    try:
        token = get_access_token()
        hdrs = {"Authorization": f"Bearer {token}", "Accept": "application/json"}

        url = f"{DATAVERSE_BASE}{DATAVERSE_API}/{ENTITY_SET_TASKS}({guid})"
        res = get_dataverse_session().get(url, headers=hdrs, timeout=15)

        if not res.ok:
            current_app.logger.error(f"Failed fetching task {guid}: {res.status_code} {res.text}")
            return jsonify({"success": False, "error": res.text}), res.status_code

        rec = res.json()
        task = {
            "guid": guid,
            "task_name": rec.get("crc6f_taskname"),
            "task_description": rec.get("crc6f_taskdescription"),
            "task_priority": rec.get("crc6f_taskpriority"),
            "task_status": rec.get("crc6f_taskstatus"),
            "assigned_to": rec.get("crc6f_assignedto"),
            "assigned_date": rec.get("crc6f_assigneddate"),
            "start_time": rec.get("crc6f_starttime"),
            "due_date": rec.get("crc6f_duedate"),
            "due_time": rec.get("crc6f_duetime"),
            "task_id": rec.get("crc6f_taskid"),
        }
        for key, column in PHASE_FIELDS.items():
            task[key] = rec.get(column) or "Open"
        return jsonify({"success": True, "task": task}), 200

    except Exception as e:
        current_app.logger.exception("Error fetching task")
        return jsonify({"success": False, "error": str(e)}), 500

