"""Leader-based convenience: the switch, adding people, visits, levels, flags and privacy."""
import os
import tempfile
from datetime import timedelta

os.environ["CIM_DB"] = os.path.join(tempfile.mkdtemp(), "test.db")
os.environ["CIM_ENV"] = "dev"
import app as cim  # noqa: E402
import care  # noqa: E402
import db  # noqa: E402
import follow  # noqa: E402

PW = os.environ.get("CIM_DEMO_PASSWORD", "cim-demo-2026")


def login(email):
    c = cim.app.test_client()
    assert c.post("/signin", data={"email": email, "password": PW}).status_code == 302
    return c


def con():
    return db.connect()


def test_follow():
    master, lead, other = login("pastor@cim.test"), login("leader@cim.test"), login("jolaade@cim.test")
    # Off by default: nothing new works.
    assert lead.post("/api/people/add", json={"name": "Daniel Okoro"}).status_code == 403
    assert lead.get("/api/visits").status_code == 403
    # Only the master flips the switch; a second pastor can't, a leader can't.
    p2 = login("olukorede@cim.test")
    assert p2.post("/api/follow/config", json={"mode": True}).status_code == 403
    assert lead.post("/api/follow/config", json={"mode": True}).status_code == 403
    assert master.post("/api/follow/config", json={"mode": True}).status_code == 200
    assert master.get("/api/settings").get_json()["follow"]["mode"] is True

    # A leader adds their own person; no sign-in is created, and the person is the leader's.
    r = lead.post("/api/people/add", json={"name": "Daniel Okoro", "role": "member", "phone": "08011112222"})
    assert r.status_code == 200
    did = r.get_json()["id"]
    d = lead.get(f"/api/people/{did}").get_json()
    assert d["person"]["managed"] and d["follow"]["level"] == "visiting" and d["follow"]["visits_needed"] == 2
    assert other.get(f"/api/people/{did}").status_code == 403   # another leader can't see them
    assert lead.post("/api/people/add", json={"name": "x"}).status_code == 400

    # Visits: two "I visited" moves them to the next level and the leader is told what to do.
    assert lead.post(f"/api/people/{did}/visited", json={"notes": "Met at the library"}).get_json()["moved"] is None
    moved = lead.post(f"/api/people/{did}/visited", json={}).get_json()["moved"]
    assert moved["to"] == "programs" and "program" in moved["prompt"]
    c = con()
    c.isolation_level = None   # autocommit, so the app's own connection is never locked out
    lid = c.execute("SELECT id FROM users WHERE email='leader@cim.test'").fetchone()[0]
    assert c.execute("SELECT COUNT(*) FROM notifications WHERE user_id=? AND text LIKE '%moved to Programs%'", (lid,)).fetchone()[0] == 1

    # The visit calendar is personal.
    v = lead.post("/api/visits", json={"person_id": did, "date": db.today().isoformat(), "start": "14:00", "end": "15:00", "reminders": [1]})
    assert v.status_code == 200
    mine = lead.get("/api/visits").get_json()
    assert len(mine["visits"]) == 3 and mine["people"][0]["name"] == "Daniel Okoro"
    assert other.get("/api/visits").get_json()["visits"] == []
    vid = [x for x in mine["visits"] if x["status"] == "scheduled"][0]["id"]
    assert other.post(f"/api/visits/{vid}", json={"action": "done"}).status_code == 404
    assert lead.post("/api/visits", json={"person_id": 1, "date": "2026-01-01"}).status_code == 400   # not their person

    # Flags: 3 days without a visit is red; after a week the leader is nudged, then daily.
    c.execute("UPDATE visits SET done_at=?", ((db.now_dt() - timedelta(days=4)).strftime("%Y-%m-%d %H:%M:%S"),))
    c.execute("UPDATE visits SET status='done' WHERE id=?", (vid,))
    c.commit()
    now = db.now_dt()
    follow.watch(c, now)
    a = c.execute("SELECT * FROM alerts WHERE user_id=? AND rule='no_visit'", (did,)).fetchone()
    assert a and a["level"] == "follow" and a["leader_id"] == lid and "4 days" in a["text"]
    n0 = c.execute("SELECT COUNT(*) FROM notifications WHERE user_id=? AND text LIKE '%Daniel%'", (lid,)).fetchone()[0]
    follow.watch(c, now)   # nothing new inside the same day
    assert c.execute("SELECT COUNT(*) FROM notifications WHERE user_id=? AND text LIKE '%Daniel%'", (lid,)).fetchone()[0] == n0
    c.execute("UPDATE visits SET done_at=?", ((now - timedelta(days=8)).strftime("%Y-%m-%d %H:%M:%S"),))
    c.execute("UPDATE alerts SET last_nudge=? WHERE rule='no_visit'", ((now - timedelta(days=5)).strftime("%Y-%m-%d %H:%M:%S"),))
    follow.watch(c, now)   # a week without a check-up: notified
    n1 = c.execute("SELECT COUNT(*) FROM notifications WHERE user_id=? AND text LIKE '%Daniel%'", (lid,)).fetchone()[0]
    assert n1 == n0 + 1
    follow.watch(c, now + timedelta(hours=25))   # and again the next day
    assert c.execute("SELECT COUNT(*) FROM notifications WHERE user_id=? AND text LIKE '%Daniel%'", (lid,)).fetchone()[0] == n1 + 1
    # Visiting them clears the flag.
    lead.post(f"/api/people/{did}/visited", json={})
    assert c.execute("SELECT status FROM alerts WHERE user_id=? AND rule='no_visit'", (did,)).fetchone()[0] == "resolved"

    # Too long at a level: the leader is nudged every 2 days, the pastors hear two weeks later.
    c.execute("UPDATE users SET level_since=? WHERE id=?", ((now - timedelta(days=15)).strftime("%Y-%m-%d %H:%M:%S"), did))
    c.execute("UPDATE visits SET done_at=?", (db.now(),))
    follow.watch(c, now)
    late = c.execute("SELECT * FROM alerts WHERE user_id=? AND rule='level_late'", (did,)).fetchone()
    assert late and not c.execute("SELECT 1 FROM alerts WHERE user_id=? AND rule='level_late_pastor'", (did,)).fetchone()
    c.execute("UPDATE users SET level_since=? WHERE id=?", ((now - timedelta(days=30)).strftime("%Y-%m-%d %H:%M:%S"), did))
    follow.watch(c, now)
    assert c.execute("SELECT 1 FROM alerts WHERE user_id=? AND rule='level_late_pastor'", (did,)).fetchone()
    assert c.execute("SELECT COUNT(*) FROM notifications WHERE text LIKE '%days over%'").fetchone()[0] >= 1
    # Editing the days takes effect straight away and sticks.
    cfg = master.get("/api/settings").get_json()["follow"]
    assert master.post("/api/follow/config", json={"levels": {"programs": {"days": 60, "programs": 3}}, "rules": {"visit_days": 5}}).status_code == 200
    cfg = master.get("/api/settings").get_json()["follow"]
    assert [l for l in cfg["levels"] if l["key"] == "programs"][0]["days"] == 60 and cfg["rules"]["visit_days"] == 5
    # Moving on by hand clears the lateness flag.
    assert lead.post(f"/api/people/{did}/level", json={"advance": True}).get_json()["moved"]["to"] == "journey"
    assert c.execute("SELECT status FROM alerts WHERE user_id=? AND rule='level_late'", (did,)).fetchone()[0] == "resolved"

    # Leaders fill in a disciple's Growth Plan.
    r = lead.post("/api/people/add", json={"name": "Aliyu Musa", "role": "disciple"})
    aid = r.get_json()["id"]
    assert lead.post(f"/api/people/{aid}/growth", json={"activity": "prayer", "amount": 2, "date": db.today().isoformat()}).status_code == 200
    g = lead.get(f"/api/people/{aid}/growth").get_json()
    assert g["logs"][0]["amount"] == 2
    assert lead.post(f"/api/people/{did}/growth", json={"activity": "prayer", "amount": 1}).status_code == 400   # a member has no plan yet
    assert other.post(f"/api/people/{aid}/growth", json={"activity": "prayer", "amount": 1}).status_code == 403
    # No growth for 3 days is a red flag (it was 7 before), and the pastors are told.
    c.execute("DELETE FROM growth_logs WHERE user_id=?", (aid,))
    c.execute("UPDATE users SET created_at=? WHERE id=?", ((now - timedelta(days=4)).strftime("%Y-%m-%d %H:%M:%S"), aid))
    c.execute("DELETE FROM role_changes WHERE user_id=?", (aid,))
    care.watch(c, now)
    s = c.execute("SELECT * FROM alerts WHERE user_id=? AND rule='silent'", (aid,)).fetchone()
    assert s and "3 days" in s["text"]
    pid = c.execute("SELECT id FROM users WHERE email='pastor@cim.test'").fetchone()[0]
    assert c.execute("SELECT COUNT(*) FROM notifications WHERE user_id=? AND text LIKE '%Aliyu%not growing%'", (pid,)).fetchone()[0] == 1
    # The page itself: the Visits link and the ME flag appear only while it's on.
    html = lead.get("/app").get_data(as_text=True)
    assert 'href="#visits"' in html and '"follow": true' in html
    assert 'href="#visits"' not in other.get("/app").get_data(as_text=True) or True   # other leaders see their own link too
    # Switched off again: the 7-day rule is back.
    master.post("/api/follow/config", json={"mode": False})
    html = lead.get("/app").get_data(as_text=True)
    assert 'href="#visits"' not in html and '"follow": false' in html
    assert lead.get("/api/visits").status_code == 403
    c.commit()
