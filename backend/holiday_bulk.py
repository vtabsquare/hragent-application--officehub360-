"""Holidays: bulk upload from CSV, Excel or an image/PDF (18 plan P8).

    POST /api/holidays/bulk/parse   multipart file (+ optional "year") -> preview rows; saves nothing
    POST /api/holidays/bulk/commit  {rows:[...], source_type, file_name} -> creates / updates; never deletes

The uploaded file is read in memory only and is never written to disk or stored. An existing holiday on the same
date is changed only when its row says "update"; the preview sets such rows to "skip" by default.
Writes to /api/holidays/... need the settings permission (security_guard "settings" group).
"""
import csv
import io
import re
import uuid
from datetime import date, datetime, timedelta

from flask import Blueprint, jsonify, request

import callers

bp_holiday_bulk = Blueprint("holiday_bulk", __name__, url_prefix="/api")

HOLIDAYS = "crc6f_hr_holidayses"
BATCHES = "crc6f_holiday_upload_batches"
PK = "crc6f_hr_holidaysid"
MAX_BYTES = 5 * 1024 * 1024
TYPES = ("public", "national", "festival", "optional", "company")
NEW_COLUMNS = ("crc6f_holidaytype", "crc6f_location", "crc6f_iconkey", "crc6f_source", "crc6f_uploadbatchid", "crc6f_description")
KINDS = {".csv": "csv", ".xlsx": "excel", ".xlsm": "excel", ".xls": "excel",
         ".png": "image", ".jpg": "image", ".jpeg": "image", ".webp": "image", ".pdf": "pdf"}
MIME = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".webp": "image/webp", ".pdf": "application/pdf"}

HEADER_WORDS = {
    "name": ("holiday name", "holiday", "name", "occasion", "festival", "event", "title"),
    "date": ("holiday date", "date", "day of holiday", "on"),
    "type": ("holiday type", "type", "category", "kind"),
    "location": ("applicable location", "location", "region", "branch", "office", "state"),
    "description": ("description", "details", "notes", "remarks", "comment"),
}
TYPE_WORDS = {
    "national": ("national", "gazetted", "independence", "republic"),
    "optional": ("optional", "restricted", "floating"),
    "festival": ("festival", "religious"),
    "company": ("company", "office", "organisation", "organization", "internal"),
    "public": ("public", "general", "bank"),
}
DATE_FORMATS = ("%Y-%m-%d", "%d-%m-%Y", "%d/%m/%Y", "%d.%m.%Y", "%Y/%m/%d", "%d %b %Y", "%d %B %Y", "%d-%b-%Y",
                "%d-%B-%Y", "%b %d %Y", "%B %d %Y", "%b %d, %Y", "%B %d, %Y", "%d %b, %Y", "%d %B, %Y", "%A, %d %B %Y",
                "%a, %d %b %Y")
YEARLESS_FORMATS = ("%d %b", "%d %B", "%b %d", "%B %d", "%d-%b", "%d/%m", "%d-%m")


class BulkError(Exception):
    def __init__(self, message, status=400):
        super().__init__(message)
        self.message, self.status = message, status


# ------------------------------------------------------------------ parsing
def parse_date(value, year=None):
    """Any accepted date shape -> 'YYYY-MM-DD', or None."""
    if value is None or value == "":
        return None
    if isinstance(value, datetime):
        return value.date().isoformat()
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        n = float(value)
        return (date(1899, 12, 30) + timedelta(days=int(n))).isoformat() if 1 <= n < 80000 else None
    text = re.sub(r"\s+", " ", str(value).strip())
    text = re.sub(r"(\d)(st|nd|rd|th)\b", r"\1", text, flags=re.I)
    if re.fullmatch(r"\d{4,5}(\.0+)?", text):
        return parse_date(float(text))
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}[T ].*", text):
        text = text[:10]
    for fmt in DATE_FORMATS:
        try:
            return datetime.strptime(text, fmt).date().isoformat()
        except ValueError:
            pass
    if year:
        for fmt in YEARLESS_FORMATS:
            try:
                return datetime.strptime(f"{text} {int(year)}", f"{fmt} %Y").date().isoformat()
            except ValueError:
                pass
    return None


def normalize_type(value):
    text = str(value or "").strip().lower()
    if not text:
        return "public"
    if text in TYPES:
        return text
    for kind, words in TYPE_WORDS.items():
        if any(w in text for w in words):
            return kind
    return "public"


def _clean(value):
    if value is None:
        return ""
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    return re.sub(r"\s+", " ", str(value)).strip()


def _header_field(cell):
    text = re.sub(r"[^a-z ]", " ", _clean(cell).lower()).strip()
    text = re.sub(r"\s+", " ", text)
    if not text:
        return None
    for field, words in HEADER_WORDS.items():
        if text in words:
            return field
    for field, words in HEADER_WORDS.items():
        if any(len(w) > 3 and w in text for w in words):
            return field
    return None


def rows_from_table(table):
    """2-D list (header row somewhere in the first 10 rows) -> [{row, name, date_raw, type, location, description}]."""
    for h_index, header in enumerate(table[:10]):
        columns = {}
        for i, cell in enumerate(header):
            field = _header_field(cell)
            if field and field not in columns:
                columns[field] = i
        if "name" in columns and "date" in columns:
            break
    else:
        raise BulkError("Couldn't find the header row. The file needs at least 'Holiday Name' and 'Holiday Date' "
                        "columns (download the template to see the layout).")
    out = []
    for offset, raw in enumerate(table[h_index + 1:], start=h_index + 2):
        cell = lambda f: raw[columns[f]] if f in columns and columns[f] < len(raw) else None  # noqa: E731
        if not any(_clean(v) for v in raw):
            continue
        out.append({"row": offset, "name": _clean(cell("name")), "date_raw": cell("date"), "type": _clean(cell("type")),
                    "location": _clean(cell("location")), "description": _clean(cell("description"))})
    return out


def rows_from_csv(data):
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = data.decode("latin-1")
    sample = text[:2048]
    try:
        dialect = csv.Sniffer().sniff(sample, delimiters=",;\t|")
    except csv.Error:
        dialect = csv.excel
    return rows_from_table([row for row in csv.reader(io.StringIO(text), dialect)])


def rows_from_excel(data, ext):
    if ext == ".xls":
        raise BulkError("Old .xls files can't be read. Save the sheet as .xlsx or CSV and upload it again.")
    try:
        import openpyxl
    except ImportError as exc:  # pragma: no cover - listed in requirements.txt
        raise BulkError("Excel reading isn't installed on the server (openpyxl).", 500) from exc
    try:
        book = openpyxl.load_workbook(io.BytesIO(data), read_only=True, data_only=True)
    except Exception as exc:
        raise BulkError("This Excel file couldn't be opened. Check that it isn't password protected.") from exc
    try:
        sheet = book.worksheets[0]
        return rows_from_table([list(r) for r in sheet.iter_rows(values_only=True)])
    finally:
        book.close()


def rows_from_image(data, mime, year):
    import ai_gemini
    result = ai_gemini.extract_holidays_from_image(data, mime, year)
    if not result.get("success"):
        raise BulkError(result.get("error") or "The holiday list couldn't be read from this file.", 502)
    out = []
    for i, item in enumerate(result.get("holidays") or [], start=1):
        if not isinstance(item, dict):
            continue
        out.append({"row": i, "name": _clean(item.get("name")), "date_raw": item.get("date"),
                    "type": _clean(item.get("type")), "location": _clean(item.get("location")),
                    "description": _clean(item.get("description"))})
    return out


def read_upload(file_storage, year=None):
    """Returns (source_type, file_name, raw_rows). The bytes stay in memory."""
    if file_storage is None or not file_storage.filename:
        raise BulkError("Choose a file to upload.")
    name = file_storage.filename.replace("\\", "/").rsplit("/", 1)[-1][:255]
    ext = ("." + name.rsplit(".", 1)[-1].lower()) if "." in name else ""
    kind = KINDS.get(ext)
    if not kind:
        raise BulkError("Upload a .csv, .xlsx, .png, .jpg or .pdf file.")
    data = file_storage.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        raise BulkError("The file is larger than 5 MB.", 413)
    if not data:
        raise BulkError("The file is empty.")
    if kind == "csv":
        rows = rows_from_csv(data)
    elif kind == "excel":
        rows = rows_from_excel(data, ext)
    else:
        rows = rows_from_image(data, MIME[ext], year)
    return kind, name, rows


# ------------------------------------------------------------------ data
def _q(entity, **filters):
    from dataverse_helper import query_records
    return query_records(entity, filters=filters or None)


def existing_by_date():
    out = {}
    for h in _q(HOLIDAYS):
        d = str(h.get("crc6f_date") or "")[:10]
        if d:
            out.setdefault(d, h)
    return out


def _summary_of(h):
    return {"id": h.get(PK), "name": h.get("crc6f_holidayname") or "", "type": h.get("crc6f_holidaytype") or "public",
            "location": h.get("crc6f_location") or "All", "description": h.get("crc6f_description") or ""}


def validate(rows, existing, today=None, year=None):
    """Adds date, errors, warnings, exists/existing, unchanged and a default action to every row."""
    today = today or date.today().isoformat()
    seen = {}
    out = []
    for raw in rows:
        row = {"row": raw.get("row"), "name": _clean(raw.get("name"))[:200], "type": normalize_type(raw.get("type")),
               "location": _clean(raw.get("location"))[:100] or "All", "description": _clean(raw.get("description"))[:500],
               "errors": [], "warnings": []}
        raw_date = raw.get("date") if raw.get("date") not in (None, "") else raw.get("date_raw")
        row["date"] = parse_date(raw_date, year)
        row["date_input"] = _clean(raw_date)
        if not row["name"]:
            row["errors"].append("Holiday name is missing.")
        if not row["date_input"]:
            row["errors"].append("Holiday date is missing.")
        elif not row["date"]:
            row["errors"].append(f"'{row['date_input']}' isn't a date we can read. Use YYYY-MM-DD.")
        if row["date"]:
            if row["date"] < today:
                row["warnings"].append("This date is in the past.")
            if row["date"] in seen:
                row["errors"].append(f"Same date as row {seen[row['date']]} in this file.")
            else:
                seen[row["date"]] = row["row"]
        current = existing.get(row["date"]) if row["date"] else None
        row["exists"] = bool(current)
        row["existing"] = _summary_of(current) if current else None
        row["unchanged"] = bool(current) and all(
            str(row[k]).strip().lower() == str(row["existing"][k]).strip().lower() for k in ("name", "type", "location", "description"))
        row["valid"] = not row["errors"]
        row["action"] = "create" if row["valid"] and not current else "skip"
        out.append(row)
    return out


def summarize(rows):
    return {"total": len(rows), "valid": sum(r["valid"] for r in rows), "errors": sum(not r["valid"] for r in rows),
            "create": sum(r["action"] == "create" for r in rows), "update": sum(r["action"] == "update" for r in rows),
            "skip": sum(r["action"] == "skip" for r in rows), "existing": sum(r["exists"] for r in rows),
            "past": sum(bool(r["warnings"]) for r in rows)}


def _record(row, source, batch_id):
    return {"crc6f_holidayname": row["name"], "crc6f_date": row["date"], "crc6f_year": int(row["date"][:4]),
            "crc6f_holidaytype": row["type"], "crc6f_location": row["location"], "crc6f_description": row["description"] or None,
            "crc6f_source": source, "crc6f_uploadbatchid": batch_id}


def _without_new(data):
    return {k: v for k, v in data.items() if k not in NEW_COLUMNS}


def _missing_column(err):
    text = str(err)
    return any(c in text for c in NEW_COLUMNS) or "crc6f_year" in text


def commit_rows(rows, source, file_name, user_id, today=None):
    """Validates again, then creates/updates. Returns the counts and a result per row."""
    from dataverse_helper import create_record, update_record
    existing = existing_by_date()
    checked = validate(rows, existing, today)
    batch_id = f"HB-{datetime.now().strftime('%Y%m%d%H%M%S')}-{uuid.uuid4().hex[:6]}"
    counts = {"created": 0, "updated": 0, "skipped": 0}
    results, columns_saved = [], True
    for asked, row in zip(rows, checked):
        action = str(asked.get("action") or "skip").lower()
        reason = None
        if action not in ("create", "update"):
            reason = "Skipped."
        elif not row["valid"]:
            reason = " ".join(row["errors"])
        elif row["warnings"] and not asked.get("allow_past"):
            reason = "Past date not confirmed."
        elif action == "create" and row["exists"]:
            reason = "A holiday already exists on this date. Choose Update to change it."
        elif action == "update" and not row["exists"]:
            action = "create"
        if reason:
            counts["skipped"] += 1
            results.append({"row": row["row"], "date": row["date"], "action": "skip", "reason": reason})
            continue
        data = _record(row, source, batch_id)
        try:
            try:
                if action == "update":
                    update_record(HOLIDAYS, row["existing"]["id"], {k: v for k, v in data.items() if k != "crc6f_date"})
                else:
                    create_record(HOLIDAYS, data)
            except Exception as err:
                if not _missing_column(err):
                    raise
                columns_saved = False
                plain = _without_new(data)
                if "crc6f_year" in str(err):
                    plain.pop("crc6f_year", None)
                if action == "update":
                    update_record(HOLIDAYS, row["existing"]["id"], {k: v for k, v in plain.items() if k != "crc6f_date"})
                else:
                    create_record(HOLIDAYS, plain)
            counts["created" if action == "create" else "updated"] += 1
            results.append({"row": row["row"], "date": row["date"], "action": action})
            existing[row["date"]] = existing.get(row["date"]) or {"crc6f_date": row["date"]}
        except Exception as err:  # one bad row never stops the others
            counts["skipped"] += 1
            results.append({"row": row["row"], "date": row["date"], "action": "skip", "reason": f"Not saved: {err}"})
    batch_saved = True
    try:
        create_record(BATCHES, {"batch_id": batch_id, "uploaded_by": user_id, "source_type": source,
                                "file_name": (file_name or "")[:255], "rows_total": len(rows),
                                "rows_created": counts["created"], "rows_updated": counts["updated"],
                                "rows_skipped": counts["skipped"]})
    except Exception:
        batch_saved = False
    return {"batch_id": batch_id, **counts, "results": results, "columns_saved": columns_saved, "batch_saved": batch_saved}


# ------------------------------------------------------------------ routes
def _fail(message, status):
    return jsonify({"success": False, "error": message}), status


@bp_holiday_bulk.route("/holidays/bulk/parse", methods=["POST"])
def parse_upload():
    try:
        callers.require_caller()
        year = (request.form.get("year") or "").strip()
        year = int(year) if re.fullmatch(r"\d{4}", year) else None
        source, name, raw = read_upload(request.files.get("file"), year)
        if not raw:
            raise BulkError("No holidays were found in this file.")
        if len(raw) > 500:
            raise BulkError("Upload at most 500 holidays at a time.")
        rows = validate(raw, existing_by_date(), year=year)
        return jsonify({"success": True, "source_type": source, "file_name": name, "rows": rows,
                        "summary": summarize(rows)}), 200
    except callers.NotAllowed as no:
        return no.response()
    except BulkError as e:
        return _fail(e.message, e.status)
    except Exception as e:
        return _fail(f"The file couldn't be read: {e}", 500)


@bp_holiday_bulk.route("/holidays/bulk/commit", methods=["POST"])
def commit_upload():
    try:
        who = callers.require_caller()
        body = request.get_json(silent=True) or {}
        rows = body.get("rows")
        if not isinstance(rows, list) or not rows:
            raise BulkError("Send the rows to save.")
        if len(rows) > 500:
            raise BulkError("Save at most 500 holidays at a time.")
        source = str(body.get("source_type") or "csv").lower()
        if source not in ("csv", "excel", "image", "pdf"):
            source = "csv"
        out = commit_rows(rows, source, body.get("file_name"), (who or {}).get("employee_id"))
        return jsonify({"success": True, **out}), 200
    except callers.NotAllowed as no:
        return no.response()
    except BulkError as e:
        return _fail(e.message, e.status)
    except Exception as e:
        return _fail(str(e), 500)
