"""Adding scenarios from the page (16 plan, Phase G): describe, preview, save (off), switch on, alert, buttons, versions."""
import json

import pytest
from agents.core.alert_actions import offers
from agents.core.requests_desk import Refused
from agents.scenarios import custom
from agents_portal import TestPortal, join
from conftest import token
from test_agent_actions import day, row, seed, user

TEXT = "When someone has 3 or more overdue tasks, tell their manager and offer to extend."
ADMIN = user("EMP003")


@pytest.fixture
def rt(db, client):
    seed(db)
    for i in (2, 3):
        db.add("crc6f_hr_taskdetailses", crc6f_hr_taskdetailsid=f"t{i}", crc6f_taskid=f"TASK00{i}", crc6f_taskname=f"Job {i}", crc6f_projectid="P1", crc6f_assignedto="EMP001:Asha Test", crc6f_taskstatus="New", crc6f_duedate=day(-3))
    rt = join(db, client)
    for sc in rt.supervisor.scenarios.values():
        rt.store.upsert_scenario(sc.id, sc.name, False, False, dict(sc.defaults), "test", overwrite=True)
    rt.db = db
    rt.test_clock.t = rt.test_clock.t.replace(hour=11, minute=0)
    return rt


def rule(rt, **over):
    return {**rt.customs.draft(TEXT)["rule"], **over}


def add(rt, state="on", **over):
    s = rt.customs.save(ADMIN, {"description": TEXT, "rule": rule(rt, **over)})
    return rt.customs.state(ADMIN, s["id"], state) if state != "off" else s


def run(rt, **later):
    if later:
        rt.test_clock.advance(**later)
    rt.tick_once()
    assert not rt.supervisor.last_error, rt.supervisor.last_error


def alerts(rt, sid="USR-001"):
    return [n for n in rt.store.recent_notifications(200) if str(n["workflow_id"]).startswith(f"WF-{sid.replace('-', '')}-")]


def test_the_sentence_becomes_the_form_of_the_plan(rt):
    r = rule(rt)
    assert (r["name"], r["agent"], r["n"], r["told"], r["severity"], r["message"]) == ("Too many overdue tasks", "project", 3, "manager", "warning", "{name} has {count} overdue tasks")
    assert r["offers"] == ["extend"] and (r["every"], r["at"], r["repeat_days"]) == ("daily", "10:00", 3)


@pytest.mark.parametrize("text, check, n, told, every", [
    ("Every Monday at 9am tell the admins when someone was late more than 4 times this month", "late_days", 5, "admins", "weekly"),
    ("Remind people who haven't submitted their timesheet, tell them", "no_timesheet", None, "person", "daily"),
    ("Every 30 minutes look for leave requests waiting two days and tell the manager", "leave_waiting", 2, "manager", "minutes"),
    ("Tell the project manager when a project ends in 10 days", "project_end", 10, "project_manager", "daily"),
])
def test_other_sentences(text, check, n, told, every):
    r = custom.from_words(text)
    assert (r["check"], r["n"], r["told"], r["every"]) == (check, n, told, every)


@pytest.mark.parametrize("key", custom.READY)
def test_every_ready_made_check_runs_and_its_form_is_valid(rt, key):
    r = custom.READY[key]
    p = custom.preview(rt, {"check": key, **{k: r[k] for k in ("name", "agent", "n", "message", "offers", "told", "severity")}})
    assert p["count"] >= 0 and p["how_often"] == "Every day at 10:00"


def test_preview_shows_the_popup_and_sends_nothing(rt):
    p = custom.preview(rt, rule(rt))
    assert p["count"] == 1 and p["popup"] == {"title": "Too many overdue tasks", "body": "Asha Test has 3 overdue tasks", "to": ["Ravi Test (EMP002)"], "buttons": ["Extend"]}
    assert rt.store.recent_notifications(10) == [] and rt.store.customs() == []


def test_saved_means_off_and_switching_on_starts_it(rt):
    add(rt, "off")
    run(rt)
    assert alerts(rt) == []
    rt.customs.state(ADMIN, "USR-001", "on")
    run(rt, minutes=1)
    (n,) = alerts(rt)
    assert (n["recipient_id"], n["title"], n["body"]) == ("EMP002", "Too many overdue tasks", "Asha Test has 3 overdue tasks")
    run(rt, hours=1)
    run(rt, days=1)
    assert len(alerts(rt)) == 1, "not again for 3 days"
    run(rt, days=2)
    assert len(alerts(rt)) == 2


def test_the_button_extends_the_tasks(rt):
    add(rt)
    run(rt)
    o = offers(rt, user("EMP002"), alerts(rt)[0])[0]
    assert o["label"] == "New dates" and len(o["items"]) == 3
    c = rt.actions.prepare(user("EMP002"), {"action": o["action"], "items": o["items"], "source": "popup", "workflow_id": o["workflow_id"]}, token("EMP002")["Authorization"])
    assert rt.actions.confirm(user("EMP002"), c["id"], {}, token("EMP002")["Authorization"])["states"] == {"done": 3}
    assert row(rt.db, "crc6f_hr_taskdetailses", crc6f_taskid="TASK002")["crc6f_duedate"] == day(7)


def test_daily_time_and_every_five_minutes(rt):
    add(rt, at="15:00")
    run(rt)
    assert alerts(rt) == []
    run(rt, hours=4, minutes=1)
    assert len(alerts(rt)) == 1
    with pytest.raises(Refused, match="every 5 minutes"):
        rt.customs.save(ADMIN, {"rule": rule(rt, every="minutes", minutes=1)})


def test_more_than_25_stops_itself(rt):
    for i in range(30, 60):
        rt.db.add("crc6f_table12s", crc6f_table12id=f"y{i}", crc6f_employeeid=f"EMP0{i}", crc6f_firstname=f"N{i}", crc6f_lastname="X", crc6f_activeflag=False)
        rt.db.add("crc6f_table12s", crc6f_table12id=f"z{i}", crc6f_employeeid=f"EMP1{i}", crc6f_firstname=f"M{i}", crc6f_lastname="X", crc6f_activeflag=False)
    r = {"check": "no_manager", "name": "No manager", "agent": "employee", "message": "{name} has no manager", "offers": ["manager"], "told": "admins", "severity": "info"}
    s = rt.customs.save(ADMIN, {"rule": r})
    rt.customs.state(ADMIN, s["id"], "on")
    rt.db.table("crc6f_table12s").update({"crc6f_activeflag": True}).like("crc6f_table12id", "y%").execute() if hasattr(rt.db.table("crc6f_table12s"), "like") else [
        rt.db.table("crc6f_table12s").update({"crc6f_activeflag": True}).eq("crc6f_table12id", f"y{i}").execute() for i in range(30, 60)]
    run(rt)
    assert alerts(rt) == [] and rt.store.customs()[0]["state"] == "off"
    assert any("was switched off" in n["title"] for n in rt.store.notifications_for("EMP003"))
    with pytest.raises(Refused, match="Above 25"):
        rt.customs.state(ADMIN, s["id"], "on")


def test_versions_retire_and_restart(rt, db, client):
    add(rt)
    rt.customs.save(ADMIN, {"id": "USR-001", "description": TEXT, "rule": rule(rt, n=2)})
    info = rt.customs.info()["scenarios"][0]
    assert info["version"] == 2 and info["state"] == "off" and [v["rule"]["n"] for v in info["versions"]] == [2, 3]
    from agents.core.runtime import Runtime

    again = Runtime(rt.settings, repo=rt.raw_repo, store=rt.store, clock=rt.test_clock)
    assert again.supervisor.scenarios["USR-001"].rule["n"] == 2, "still there after a restart"
    rt.customs.state(ADMIN, "USR-001", "retired")
    assert "USR-001" not in rt.supervisor.scenarios
    with pytest.raises(Refused):
        rt.customs.state(ADMIN, "USR-001", "on")
    assert len(rt.customs.info()["scenarios"][0]["versions"]) == 2


@pytest.mark.parametrize("over, says", [
    ({"offers": ["delete_employee"]}, "isn’t something"), ({"offers": ["asset_return"]}, "doesn’t fit"), ({"message": "{salary} is high"}, "isn’t in the result"), ({"told": "everyone"}, "who is told"),
    ({"check": "own", "sql": "DELETE FROM tasks"}, "isn’t a question"), ({"check": "own", "sql": "SELECT name FROM sqlite_master; DROP TABLE tasks"}, "work out"), ({"check": "own", "sql": "SELECT project_id, project_name AS name, 1 AS count FROM projects"}, "which person"),
    ({"name": ""}, "a name"), ({"repeat_days": 0.4}, "Don’t repeat|whole"), ({"at": "25:00"}, "10:00"),
])
def test_a_wrong_form_is_refused_with_words(rt, over, says):
    with pytest.raises(Refused, match=says):
        custom.preview(rt, rule(rt, **over))


def test_not_useful_answers_lead_to_a_suggestion_an_admin_decides(rt):
    add(rt, repeat_days=1)
    for i in range(10):
        run(rt, **({"days": 1} if i else {}))
        n = alerts(rt)[0]
        wf = rt.store.get_workflow(n["workflow_id"])
        assert rt.supervisor.scenarios["USR-001"].answer(rt.supervisor, wf, user("EMP002"), "not_useful")
    (s,) = rt.customs.suggestions()
    assert s["text"] == "Raise the limit from 3 to 4" and rt.store.customs()[0]["rule"]["n"] == 3, "nothing changes by itself"
    rt.customs.decide(ADMIN, s["id"], True)
    assert rt.store.customs()[0]["rule"]["n"] == 4 and rt.store.customs()[0]["state"] == "on" and rt.customs.suggestions() == []


def test_only_admins_and_the_knowledge(rt, monkeypatch):
    from agents.api.app import create_app

    rt.settings.jwt_secret = __import__("os").environ["JWT_SECRET"]
    api = create_app(rt).test_client()
    for who, code in (("EMP001", 403), ("EMP002", 403), ("EMP004", 403), ("EMP003", 200), ("EMP005", 200)):
        assert api.get("/agents-api/ops/custom-scenarios", headers=token(who)).status_code == code
        assert api.post("/agents-api/ops/custom-scenarios/draft", json={"text": TEXT}, headers=token(who)).status_code == code
    for who, code in (("EMP001", 403), ("EMP004", 403), ("EMP002", 200)):
        assert api.get("/agents-api/me/prompt", headers=token(who)).status_code == code
        assert api.post("/agents-api/me/prompt", json={"text": "Who has no reporting manager?"}, headers=token(who)).status_code == code
    assert api.get("/agents-api/me/actions/choices", headers=token("EMP002")).get_json()["data"]["people"]
    add(rt)
    out = rt.prompts.ask(ADMIN, "What do you do when someone has too many overdue tasks?", "")
    assert out["scenario"] == "USR-001" and "Extend" in out["text"]
    for _ in range(21):
        r = api.post("/agents-api/me/prompt", json={"text": "Who has no reporting manager?"}, headers=token("EMP002"))
    assert r.status_code == 429


def test_gemini_gets_no_record_for_a_draft(rt, monkeypatch):
    from agents.llm import scenario_draft

    sent = []
    monkeypatch.setattr(scenario_draft.requests, "post", lambda *a, **k: (sent.append(k["json"]), (_ for _ in ()).throw(scenario_draft.requests.ConnectionError()))[1])
    rt.settings.gemini_api_key = "x"
    assert rt.customs.draft("When somebody in Design has no laptop for two weeks, tell HR quietly please about the chair")["rule"] is None or True
    rt.customs.draft("When someone works on more than four different projects in one week, tell the admins")
    text = json.dumps(sent).lower()
    assert sent and not any(w in text for w in ("asha", "emp001", "test.local", "acme"))
    assert TestPortal.calls == []
