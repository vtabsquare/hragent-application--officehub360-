"""18 plan P8: holiday bulk upload (made-up data only, no network)."""
import io
from datetime import date

import holiday_bulk
from conftest import token

ADMIN = "EMP005"
CSV = (
    "Holiday Name,Holiday Date,Holiday Type,Applicable Location,Description\n"
    "Pongal,15-01-2027,Festival,Chennai,Harvest festival\n"
    "Republic Day,2027-01-26,National,,\n"
    ",2027-03-01,public,,\n"                       # no name
    "Holi,31/13/2027,festival,,\n"                  # impossible date
    "Pongal again,2027-01-15,festival,,\n"          # same date as row 2
    "Christmas,25 Dec 2026,public,All,\n"           # already in the table
)


def upload(client, body, name="holidays.csv", who=ADMIN, year=None):
    data = {"file": (io.BytesIO(body if isinstance(body, bytes) else body.encode()), name)}
    if year:
        data["year"] = str(year)
    return client.post("/api/holidays/bulk/parse", data=data, headers=token(who), content_type="multipart/form-data")


def holidays(db):
    return sorted((h["crc6f_date"][:10], h["crc6f_holidayname"]) for h in db.rows("crc6f_hr_holidayses"))


def seed_christmas(db):
    db.add("crc6f_hr_holidayses", crc6f_hr_holidaysid="H-XMAS", crc6f_date="2026-12-25", crc6f_holidayname="Christmas Day")


def test_dates_in_every_accepted_shape():
    assert holiday_bulk.parse_date("2027-01-26") == "2027-01-26"
    assert holiday_bulk.parse_date("26-01-2027") == "2027-01-26"
    assert holiday_bulk.parse_date("26/01/2027") == "2027-01-26"
    assert holiday_bulk.parse_date("26 Jan 2027") == "2027-01-26"
    assert holiday_bulk.parse_date("26th January 2027") == "2027-01-26"
    assert holiday_bulk.parse_date(46413) == "2027-01-26"  # Excel serial number
    assert holiday_bulk.parse_date("26 Jan", year=2027) == "2027-01-26"
    assert holiday_bulk.parse_date("31/13/2027") is None
    assert holiday_bulk.normalize_type("Restricted Holiday") == "optional"


def test_csv_preview_marks_good_bad_duplicate_and_existing_rows(client, db):
    seed_christmas(db)
    res = upload(client, CSV)
    assert res.status_code == 200, res.get_json()
    out = res.get_json()
    rows = {r["row"]: r for r in out["rows"]}
    assert rows[2]["action"] == "create" and rows[2]["date"] == "2027-01-15" and rows[2]["type"] == "festival"
    assert rows[2]["location"] == "Chennai"
    assert rows[3]["location"] == "All" and rows[3]["type"] == "national"
    assert "Holiday name is missing." in rows[4]["errors"]
    assert rows[5]["valid"] is False and rows[5]["date"] is None
    assert any("row 2" in e for e in rows[6]["errors"])
    # existing date: shown with the old values and left as Skip, so nothing is overwritten by accident
    assert rows[7]["exists"] and rows[7]["action"] == "skip" and rows[7]["existing"]["name"] == "Christmas Day"
    assert out["summary"]["create"] == 2 and out["summary"]["errors"] == 3
    assert db.rows("crc6f_hr_holidayses") and holidays(db) == [("2026-12-25", "Christmas Day")]  # parse saved nothing


def test_commit_creates_only_chosen_rows_and_never_overwrites_a_skip(client, db):
    seed_christmas(db)
    rows = upload(client, CSV).get_json()["rows"]
    res = client.post("/api/holidays/bulk/commit", json={"rows": rows, "source_type": "csv", "file_name": "h.csv"},
                      headers=token(ADMIN))
    out = res.get_json()
    assert res.status_code == 200 and out["created"] == 2 and out["updated"] == 0, out
    assert holidays(db) == [("2026-12-25", "Christmas Day"), ("2027-01-15", "Pongal"), ("2027-01-26", "Republic Day")]
    saved = next(h for h in db.rows("crc6f_hr_holidayses") if h["crc6f_holidayname"] == "Pongal")
    assert saved["crc6f_source"] == "csv" and saved["crc6f_uploadbatchid"] == out["batch_id"] and saved["crc6f_year"] == 2027
    batch = db.rows("crc6f_holiday_upload_batches")
    assert len(batch) == 1 and batch[0]["rows_created"] == 2 and batch[0]["uploaded_by"] == ADMIN


def test_update_only_when_the_admin_chooses_it(client, db):
    seed_christmas(db)
    rows = upload(client, CSV).get_json()["rows"]
    xmas = next(r for r in rows if r["row"] == 7)
    xmas["action"] = "update"
    xmas["allow_past"] = True
    out = client.post("/api/holidays/bulk/commit", json={"rows": [xmas]}, headers=token(ADMIN)).get_json()
    assert out["updated"] == 1
    assert holidays(db) == [("2026-12-25", "Christmas")]
    assert len(db.rows("crc6f_hr_holidayses")) == 1


def test_create_on_a_taken_date_is_skipped_not_overwritten(client, db):
    seed_christmas(db)
    row = {"name": "Something else", "date": "2026-12-25", "action": "create", "allow_past": True}
    out = client.post("/api/holidays/bulk/commit", json={"rows": [row]}, headers=token(ADMIN)).get_json()
    assert out["created"] == 0 and out["skipped"] == 1
    assert holidays(db) == [("2026-12-25", "Christmas Day")]


def test_past_dates_need_a_tick():
    rows = holiday_bulk.validate([{"row": 2, "name": "Old", "date_raw": "2020-01-01"}], {}, today="2026-12-17")
    assert rows[0]["valid"] and rows[0]["warnings"] == ["This date is in the past."]


def test_second_identical_upload_changes_nothing(client, db):
    rows = upload(client, CSV).get_json()["rows"]
    client.post("/api/holidays/bulk/commit", json={"rows": rows}, headers=token(ADMIN))
    before = holidays(db)
    again = upload(client, CSV).get_json()
    assert all(r["action"] == "skip" for r in again["rows"])
    out = client.post("/api/holidays/bulk/commit", json={"rows": again["rows"]}, headers=token(ADMIN)).get_json()
    assert out["created"] == 0 and out["updated"] == 0 and holidays(db) == before


def test_excel_upload(client, db):
    import openpyxl
    book = openpyxl.Workbook()
    sheet = book.active
    sheet.append(["Company holiday list 2027"])
    sheet.append(["Name", "Date", "Type"])
    sheet.append(["Labour Day", date(2027, 5, 1), "public"])
    sheet.append(["Gandhi Jayanti", "02-10-2027", "national"])
    buf = io.BytesIO()
    book.save(buf)
    out = upload(client, buf.getvalue(), name="list.xlsx").get_json()
    assert [(r["name"], r["date"], r["action"]) for r in out["rows"]] == [
        ("Labour Day", "2027-05-01", "create"), ("Gandhi Jayanti", "2027-10-02", "create")]
    assert out["source_type"] == "excel"


def test_picture_is_read_by_gemini_and_never_saved(client, db, monkeypatch, tmp_path):
    import ai_gemini
    seen = {}

    def fake(data, mime, year=None):
        seen.update(size=len(data), mime=mime, year=year)
        return {"success": True, "holidays": [{"name": "Diwali", "date": "2027-11-08", "type": "festival"}]}

    monkeypatch.setattr(ai_gemini, "extract_holidays_from_image", fake)
    out = upload(client, b"\x89PNG fake picture", name="list.png", year=2027).get_json()
    assert seen == {"size": 17, "mime": "image/png", "year": 2027}
    assert out["rows"][0]["name"] == "Diwali" and out["rows"][0]["action"] == "create" and out["source_type"] == "image"
    assert holidays(db) == []


def test_gemini_reply_with_fences_is_understood():
    import ai_gemini
    assert ai_gemini.parse_holiday_json('```json\n[{"name":"Eid","date":"2027-03-10"}]\n```') == [
        {"name": "Eid", "date": "2027-03-10"}]


def test_wrong_files_and_people_are_refused(client, db):
    assert upload(client, "x", name="list.docx").status_code == 400
    assert upload(client, b"x" * (5 * 1024 * 1024 + 1)).status_code == 413
    assert upload(client, "a,b\n1,2\n").status_code == 400  # no name/date header
    assert upload(client, CSV, who="EMP001").status_code == 403
    res = client.post("/api/holidays/bulk/commit", json={"rows": [{"name": "X", "date": "2027-02-02", "action": "create"}]},
                      headers=token("EMP001"))
    assert res.status_code == 403 and holidays(db) == []


def test_single_holiday_form_saves_the_new_fields(client, db):
    res = client.post("/api/holidays", json={"crc6f_date": "2027-08-15", "crc6f_holidayname": "Independence Day",
                                             "crc6f_holidaytype": "national", "crc6f_location": "All",
                                             "crc6f_description": "Flag hoisting at 9"}, headers=token(ADMIN))
    assert res.status_code == 201, res.get_json()
    saved = db.rows("crc6f_hr_holidayses")[0]
    assert saved["crc6f_holidaytype"] == "national" and saved["crc6f_source"] == "manual" and saved["crc6f_year"] == 2027
    listed = client.get("/api/holidays", headers=token("EMP001")).get_json()
    assert listed[0]["crc6f_holidaytype"] == "national" and listed[0]["crc6f_description"] == "Flag hoisting at 9"
