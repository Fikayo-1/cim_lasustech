"""The media side of the Schedule: tasks for several people, duties on programs, reminders, and recurring programs."""
import os
import tempfile
from datetime import timedelta

os.environ["CIM_DB"] = os.path.join(tempfile.mkdtemp(), "test.db")
os.environ["CIM_ENV"] = "dev"
import app as cim  # noqa: E402
import db  # noqa: E402
import media  # noqa: E402

PW = os.environ.get("CIM_DEMO_PASSWORD", "cim-demo-2026")


def login(email):
    c = cim.app.test_client()
    assert c.post("/signin", data={"email": email, "password": PW}).status_code == 302
    return c


def uid(c, email):
    return c.execute("SELECT id FROM users WHERE email=?", (email,)).fetchone()[0]


def notes(c, user, like):
    return c.execute("SELECT COUNT(*) FROM notifications WHERE user_id=? AND text LIKE ?", (user, like)).fetchone()[0]


def make_user(c, name, email, role, leader_email="leader@cim.test"):
    c.execute("INSERT INTO users(name,email,password_hash,role,department,status,leader_id,created_at) VALUES(?,?,?,?,?,?,?,?)",
              (name, email, cim.generate_password_hash(PW), role, "Computer Engineering", "active", uid(c, leader_email), db.now()))


def test_media():
    c = db.connect()
    c.isolation_level = None
    make_user(c, "Media Disciple", "mediad@cim.test", "disciple")
    make_user(c, "Plain Member", "plain@cim.test", "member")
    make_user(c, "Media Two", "mediae@cim.test", "disciple")
    master, lead, other, dis = login("pastor@cim.test"), login("leader@cim.test"), login("jolaade@cim.test"), login("mediad@cim.test")
    a, b, d = uid(c, "leader@cim.test"), uid(c, "jolaade@cim.test"), uid(c, "mediad@cim.test")
    # Two media people: one is a leader, one a disciple who is on the team.
    assert master.post(f"/api/people/{d}/media", json={"on": True}).status_code == 200
    e = uid(c, "mediae@cim.test")
    assert master.post(f"/api/people/{e}/media", json={"on": True}).status_code == 200
    day = (db.now_dt() + timedelta(days=3)).date().isoformat()

    # The starting duties exist, and are theirs to change.
    types = {t["name"]: t for t in master.get("/api/duty-types").get_json()["types"]}
    assert set(types) == {"Videography", "Photography", "Audio management", "Live coverage", "Waiting room audio"}
    assert types["Waiting room audio"]["applies"] == "online" and types["Waiting room audio"]["minutes_before"] == 10
    assert dis.get("/api/duty-types").status_code == 200   # a media team member can manage them
    assert login("plain@cim.test").get("/api/duty-types").status_code == 403

    # A task or shoot for several people, or the whole media team.
    r = lead.post("/api/tasks", json={"title": "Shoot the reel", "kind": "shoot", "date": day, "assignee_ids": [b, d], "reminders": [24]})
    assert r.status_code == 200
    tid = r.get_json()["id"]
    assert notes(c, b, "%put you down for a shoot%") == 1 and notes(c, d, "%put you down for a shoot%") == 1 and notes(c, a, "%put you down%") == 0
    t = [x for x in lead.get("/api/schedule").get_json()["tasks"] if x["id"] == tid][0]
    assert t["assignee_ids"] == sorted([b, d]) and "," in t["assignee"]
    assert any(x["id"] == tid for x in other.get("/api/schedule").get_json()["mine"])   # it's on their own list too
    assert other.post(f"/api/tasks/{tid}", json={"title": "Shoot the reel", "kind": "shoot", "date": day, "assignee_ids": [b, d]}).status_code == 200   # and they can edit it
    # Add the whole team: only the people newly added are told.
    n_b = notes(c, b, "%put you down%")
    assert lead.post(f"/api/tasks/{tid}", json={"title": "Shoot the reel", "kind": "shoot", "date": day, "assignee_ids": [b], "everyone": True}).status_code == 200
    assert notes(c, b, "%put you down%") == n_b and notes(c, d, "%put you down%") == 1   # already told: not told twice
    assert notes(c, e, "%put you down for: Shoot the reel%") == 1                      # the rest of the team is told once
    # A reminder goes to everyone it's for.
    c.execute("UPDATE tasks SET due_date=?, due_time='10:00', reminders='[24]', reminders_sent='[]' WHERE id=?", (db.now_dt().date().isoformat(), tid))
    import care
    care.task_reminders(c, db.now_dt().replace(hour=9, minute=30))
    assert notes(c, d, "%Reminder: Shoot the reel%") == 1 and notes(c, b, "%Reminder: Shoot the reel%") == 1 and notes(c, e, "%Reminder: Shoot the reel%") == 1
    assert dis.post("/api/tasks", json={"title": "x", "date": day, "assignee_ids": [999999]}).status_code == 400

    # Programs: the duties follow the kind of event.
    def program(title, **kw):
        r = lead.post("/api/programs", json={"title": title, "date": day, "time": "18:00", "minutes": 90, **kw})
        assert r.status_code == 200
        return r.get_json()["id"]

    def duty_names(pid):
        return [x["name"] for x in master.get(f"/api/programs/{pid}/media").get_json()["duties"]]

    phys = program("Sunday service", location="Chapel")
    onl = program("Prayer night", location="Online", link="https://meet.example/abc")
    both = program("Convention", location="Hall", link="https://meet.example/xyz")
    assert duty_names(phys) == ["Videography", "Photography", "Audio management", "Live coverage"]
    assert duty_names(onl) == ["Audio management", "Live coverage", "Waiting room audio"]
    assert len(duty_names(both)) == 5
    # The team can set the format by hand, and the list follows.
    assert dis.post(f"/api/programs/{onl}/media", json={"format": "physical", "media_reminders": [48, 24]}).status_code == 200
    assert "Videography" in duty_names(onl) and "Waiting room audio" not in duty_names(onl)
    dis.post(f"/api/programs/{onl}/media", json={"format": "online", "media_reminders": [48, 24]})

    # Several people on a duty, and the whole team on another. Everyone put on it is told.
    plan = dis.get(f"/api/programs/{phys}/media").get_json()
    vid, pho = plan["duties"][0]["id"], plan["duties"][1]["id"]
    assert dis.post(f"/api/programs/{phys}/media", json={"media_reminders": [48, 24], "duties": [
        {"id": vid, "user_ids": [a, b], "notes": "Wide shots"}, {"id": pho, "everyone": True}]}).status_code == 200
    assert notes(c, a, "%in charge of Videography%") == 1 and notes(c, b, "%in charge of Videography%") == 1
    assert notes(c, d, "%in charge of Photography%") == 0   # they set it themselves
    sched = {p["id"]: p for p in lead.get("/api/schedule").get_json()["programs"]}
    assert sched[phys]["duties_total"] == 4 and sched[phys]["duties_filled"] == 2 and sched[phys]["format"] == "physical"
    got = {x["name"]: x for x in dis.get(f"/api/programs/{phys}/media").get_json()["duties"]}
    assert got["Videography"]["people"] and got["Videography"]["notes"] == "Wide shots" and got["Photography"]["everyone"]

    # Forgot a duty? Add it to this event only, or to every event of its kind.
    dis.post(f"/api/programs/{phys}/media", json={"media_reminders": [48, 24], "new": [{"name": "Drone shots", "user_ids": [b]}]})
    assert "Drone shots" in duty_names(phys) and "Drone shots" not in duty_names(both)
    dis.post(f"/api/programs/{phys}/media", json={"media_reminders": [48, 24], "new": [{"name": "Backdrop setup", "applies": "physical"}]})
    other_phys = program("Fellowship", location="Library")
    assert "Backdrop setup" in duty_names(other_phys) and "Backdrop setup" not in duty_names(onl)
    # Remove one from an event (not needed this time), then bring it back.
    gone = [x for x in dis.get(f"/api/programs/{phys}/media").get_json()["duties"] if x["name"] == "Live coverage"][0]["id"]
    dis.post(f"/api/programs/{phys}/media", json={"media_reminders": [48, 24], "duties": [{"id": gone, "hidden": True}]})
    assert "Live coverage" not in duty_names(phys)
    assert [h["name"] for h in dis.get(f"/api/programs/{phys}/media").get_json()["hidden"]] == ["Live coverage"]
    # The whole list is editable: rename, change where it applies, switch off, remove.
    tl = {t["name"]: t for t in master.get("/api/duty-types").get_json()["types"]}
    master.post("/api/duty-types", json={"types": [
        {"id": tl["Photography"]["id"], "name": "Photography & stills", "applies": "both", "active": True},
        {"id": tl["Waiting room audio"]["id"], "name": "Waiting room audio", "applies": "online", "minutes_before": 5, "active": False},
        {"id": tl["Videography"]["id"], "delete": True}, {"name": "Lighting", "applies": "physical"}]})
    after = {t["name"]: t for t in master.get("/api/duty-types").get_json()["types"]}
    assert "Videography" not in after and "Photography & stills" in after and after["Waiting room audio"]["active"] == 0 and after["Waiting room audio"]["minutes_before"] == 5
    assert "Photography & stills" in duty_names(onl) and "Waiting room audio" not in duty_names(onl) and "Lighting" in duty_names(program("Retreat", location="Camp"))

    # Reminders: the media team hears 2 days and 1 day ahead, each person with their own duty. Telegram-free here; it just must not repeat.
    start = (db.now_dt() + timedelta(hours=47)).strftime("%Y-%m-%d %H:%M")
    c.execute("UPDATE programs SET starts_at=?, media_sent='[]' WHERE id=?", (start, phys))
    media.program_reminders(c, db.now_dt())
    assert notes(c, d, "%Sunday service is%") == 1 and notes(c, a, "%Sunday service is%Your duty: %") == 1
    media.program_reminders(c, db.now_dt())
    assert notes(c, d, "%Sunday service is%") == 1   # not twice
    c.execute("UPDATE programs SET starts_at=? WHERE id=?", ((db.now_dt() + timedelta(hours=23)).strftime("%Y-%m-%d %H:%M"), phys))
    media.program_reminders(c, db.now_dt())
    assert notes(c, d, "%Sunday service is%") == 2   # the day-before reminder

    # Recurring: every Monday and Wednesday, then switch it off. Deleting one occurrence skips it.
    r = lead.post("/api/programs", json={"title": "Midweek meeting", "date": (db.now_dt() + timedelta(days=1)).date().isoformat(), "time": "19:00",
                                        "location": "Chapel", "repeat_days": [0, 2]})
    pid = r.get_json()["id"]
    rows = c.execute("SELECT id, starts_at FROM programs WHERE series_id=? ORDER BY starts_at", (pid,)).fetchall()
    import datetime as dt
    assert len(rows) >= 5 and all(dt.datetime.strptime(x["starts_at"][:10], "%Y-%m-%d").weekday() in (0, 2) or x["id"] == pid for x in rows)
    assert len({x["starts_at"][:10] for x in rows}) == len(rows)
    media.generate(c, db.now_dt())   # running it again doesn't duplicate
    assert c.execute("SELECT COUNT(*) FROM programs WHERE series_id=?", (pid,)).fetchone()[0] == len(rows)
    victim = rows[-1]
    assert lead.post(f"/api/programs/{victim['id']}", json={"action": "delete"}).status_code == 200
    media.generate(c, db.now_dt())
    assert not c.execute("SELECT 1 FROM programs WHERE series_id=? AND starts_at=?", (pid, victim["starts_at"])).fetchone()
    # The crew carries over week to week.
    first = [x for x in master.get(f"/api/programs/{rows[0]['id']}/media").get_json()["duties"]][0]
    dis.post(f"/api/programs/{rows[0]['id']}/media", json={"media_reminders": [48], "duties": [{"id": first["id"], "user_ids": [b]}]})
    c.execute("DELETE FROM programs WHERE series_id=? AND id<>?", (pid, rows[0]["id"]))
    c.execute("DELETE FROM program_skips")
    media.generate(c, db.now_dt())
    nxt = c.execute("SELECT id FROM programs WHERE series_id=? AND id<>? ORDER BY starts_at", (pid, rows[0]["id"])).fetchone()[0]
    assert master.get(f"/api/programs/{nxt}/media").get_json()["duties"][0]["user_ids"] == [b]
    # Unmark: the upcoming copies go; the one you're editing stays.
    cur = [x for x in master.get("/api/programs").get_json()["items"] if x["id"] == pid][0]
    assert cur["repeat_days"] == [0, 2]
    assert lead.post(f"/api/programs/{pid}", json={"title": "Midweek meeting", "date": cur["starts_at"][:10], "time": "19:00", "location": "Chapel", "repeat_days": []}).status_code == 200
    assert c.execute("SELECT COUNT(*) FROM programs WHERE series_id=?", (pid,)).fetchone()[0] == 1
    media.generate(c, db.now_dt())
    assert c.execute("SELECT COUNT(*) FROM programs WHERE series_id=?", (pid,)).fetchone()[0] == 1
    # Someone who can't use the Schedule can't see or change any of this.
    assert login("plain@cim.test").get(f"/api/programs/{phys}/media").status_code == 403
    # Programs are editable by the media team too (details only), and after they've happened. Going live, ending and deleting stay with leaders.
    row = master.get("/api/programs").get_json()["items"][0]
    edit = {"title": row["title"] + " (updated)", "date": row["starts_at"][:10], "time": row["starts_at"][11:16], "location": "New hall"}
    assert dis.post(f"/api/programs/{row['id']}", json=edit).status_code == 200
    assert [x for x in master.get("/api/programs").get_json()["items"] if x["id"] == row["id"]][0]["location"] == "New hall"
    c.execute("UPDATE programs SET status='ended' WHERE id=?", (row["id"],))
    assert dis.post(f"/api/programs/{row['id']}", json={**edit, "location": "Fixed after the event"}).status_code == 200
    for action in ("live", "end", "delete"):
        assert dis.post(f"/api/programs/{row['id']}", json={"action": action}).status_code == 403
    assert login("plain@cim.test").post(f"/api/programs/{row['id']}", json=edit).status_code == 403
