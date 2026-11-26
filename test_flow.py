"""End-to-end check of the main journey on a fresh database: sign up, get confirmed and matched, walk the Pathway, get verified."""
import os
import re
import tempfile

os.environ["CIM_DB"] = os.path.join(tempfile.mkdtemp(), "test.db")
os.environ["CIM_ENV"] = "dev"
import app as cim  # noqa: E402

PW = os.environ.get("CIM_DEMO_PASSWORD", "cim-demo-2026")


def client():
    c = cim.app.test_client()
    return c


def signin(c, email):
    r = c.post("/signin", data={"email": email, "password": PW})
    assert r.status_code == 302, r.data


def test_journey():
    s = client()
    r = s.post("/join", data={"name": "Test Student", "email": "new@student.test", "password": "longenough1", "department": "Computer Engineering",
                              "session_joined": "2026/2027", "grad_session": "2030/2031"})
    assert r.status_code == 200 and "Thank you for signing up" in r.get_data(as_text=True)
    # Nobody can sign in until their leader confirms them.
    r = s.post("/signin", data={"email": "new@student.test", "password": "longenough1"})
    assert r.status_code == 200 and "waiting for your leader" in r.get_data(as_text=True)
    assert s.get("/api/me").status_code == 401

    # Only the matched leader (or a pastor) sees and confirms the sign-up.
    other = client(); signin(other, "jolaade@cim.test")
    lead = client(); signin(lead, "leader@cim.test")
    assert not [x for x in other.get("/api/signups").get_json()["items"] if x["name"] == "Test Student"]
    waiting = [x for x in lead.get("/api/signups").get_json()["items"] if x["name"] == "Test Student"]
    assert len(waiting) == 1 and lead.get("/api/overview").get_json()["signups"]
    assert not [p for p in lead.get("/api/people").get_json()["people"] if p["name"] == "Test Student"]   # not in the team yet
    assert other.post(f"/api/signups/{waiting[0]['id']}", json={"action": "confirm"}).status_code == 403
    assert lead.post(f"/api/signups/{waiting[0]['id']}", json={"action": "confirm"}).status_code == 200
    r = s.post("/signin", data={"email": "new@student.test", "password": "longenough1"})
    assert r.status_code == 302
    me = s.get("/api/me").get_json()
    assert me["me"]["role"] == "member"   # everyone who signs up is a Member
    assert me["me"]["leader"]["name"] == "Joshua Balogun", me["me"]["leader"]   # the only leader in Computer Engineering
    assert me["pathway"][0]["open"] and not me["pathway"][1]["open"]   # the membership journey comes first

    # A declined sign-up is removed, so the email can sign up again.
    client().post("/join", data={"name": "Not Real", "email": "fake@student.test", "password": "longenough1", "department": "Computer Engineering"})
    fake = next(x for x in lead.get("/api/signups").get_json()["items"] if x["name"] == "Not Real")
    assert lead.post(f"/api/signups/{fake['id']}", json={"action": "decline"}).status_code == 200
    assert not cim.db.connect().execute("SELECT 1 FROM users WHERE email='fake@student.test'").fetchone()

    # Steps can't be skipped: an unwatched video is refused.
    assert s.post("/api/pathway/m_launchpad/submit", json={}).status_code == 400
    assert s.post("/api/pathway/d_video_1/submit", json={"watched": True}).status_code == 400   # the disciple journey isn't open yet
    for k in ("m_launchpad", "m_video_1", "m_video_2"):
        assert s.post(f"/api/pathway/{k}/submit", json={"watched": True}).status_code == 200
    link = s.post("/api/covenant/send", json={}).get_json()["dev_link"]
    token = link.rsplit("/", 1)[1]
    assert s.post(f"/covenant/{token}", data={"signature": "wrong name", "agree": "1"}).status_code == 200
    s.post(f"/covenant/{token}", data={"signature": "Test Student", "agree": "1"})
    assert s.post("/api/pathway/m_mentor/submit", json={"note": "Met at the chapel"}).status_code == 200

    # A different leader can't verify; the assigned leader can.
    mine = [v for v in other.get("/api/verify").get_json()["items"] if v["name"] == "Test Student"]
    assert not mine
    items = [v for v in lead.get("/api/verify").get_json()["items"] if v["name"] == "Test Student"]
    assert len(items) == 5, items
    assert other.post(f"/api/verify/{items[0]['id']}", json={"action": "approve"}).status_code == 403
    promoted = None
    for v in items:
        promoted = lead.post(f"/api/verify/{v['id']}", json={"action": "approve"}).get_json().get("promoted") or promoted
    assert promoted is None   # already a Member: finishing the journey opens the next one
    me = s.get("/api/me").get_json()
    assert me["me"]["role"] == "member" and me["pathway"][0]["complete"] and me["pathway"][1]["open"]

    # The Growth Plan starts at Disciple: a Member can't log yet; once commissioned, they can.
    assert s.post("/api/growth", json={"activity": "prayer", "amount": 1.5}).status_code == 403
    sid = s.get("/api/me").get_json()["me"]["id"]
    assert lead.post(f"/api/people/{sid}/role", json={"role": "disciple"}).status_code == 200
    assert s.post("/api/growth", json={"activity": "prayer", "amount": 1.5}).status_code == 200
    assert s.post("/api/growth", json={"activity": "prayer", "amount": 50}).status_code == 400
    team = lead.get("/api/growth/team").get_json()["people"]
    assert any(p["name"] == "Test Student" and p["week"]["prayer"] == 1.5 for p in team)

    # Members can't open leader pages; leaders can't make leaders; pastors see everyone.
    assert s.get("/api/people").status_code == 403
    sid = s.get("/api/me").get_json()["me"]["id"]
    assert lead.post(f"/api/people/{sid}/role", json={"role": "leader"}).status_code == 403
    p = client(); signin(p, "pastor@cim.test")
    assert len(p.get("/api/leaders").get_json()["leaders"]) >= 7
    assert p.post(f"/api/people/{sid}/role", json={"role": "disciple"}).status_code == 200
    html = p.get("/api/outbox").get_json()["items"]
    assert any("covenant" in m["subject"].lower() for m in html)
    # Only the master makes pastors; a second pastor can't, and nobody can change the master.
    p2 = client(); signin(p2, "olukorede@cim.test")
    assert p2.post(f"/api/people/{sid}/role", json={"role": "pastor"}).status_code == 403
    master_id = p.get("/api/me").get_json()["me"]["id"]
    assert p2.post(f"/api/people/{master_id}/role", json={"role": "member"}).status_code == 403

    # Leaders rename the journey; students see the new name. Empty goes back to the default.
    assert lead.post("/api/names", json={"names": {"pathway": "Growth Track"}, "tracks": {"member": {"title": "The Journey"}},
                                          "steps": {"m_launchpad": {"title": "Launch"}}}).status_code == 200
    me = s.get("/api/me").get_json()
    assert me["names"]["pathway"] == "Growth Track" and me["pathway"][0]["title"] == "The Journey"
    assert me["pathway"][0]["steps"][0]["title"] == "Launch"
    lead.post("/api/names", json={})
    assert s.get("/api/me").get_json()["pathway"][0]["title"] == "The Spiritual Growth Journey"

    # Every text is editable by leaders: change it, see it on the site, empty puts the original back. Students can't.
    r = lead.post("/api/copy", json={"changes": {"hero.title": "Raising *disciples* on campus", "faq.1.q": "Is it free?"}}).get_json()
    assert 'class="serif">disciples</span>' in r["items"]["hero.title"]["html"]
    page = client().get("/").get_data(as_text=True)
    assert "Raising <span class=\"serif\">disciples</span> on campus" in page and "Is it free?" in page
    assert "data-raw" not in page   # visitors don't get the editor
    assert "data-raw" in lead.get("/").get_data(as_text=True)
    assert s.post("/api/copy", json={"changes": {"hero.title": "hacked"}}).status_code == 403
    lead.post("/api/copy", json={"changes": {"hero.title": "", "faq.1.q": ""}})
    assert "We raise" in client().get("/").get_data(as_text=True)
    lead.post("/api/copy", json={"changes": {"feel.down.question": "Feeling low?"}})
    assert "Feeling low?" in client().get("/heart").get_data(as_text=True)

    # "I'd like to talk": the mentor is told.
    assert s.post("/api/heart/talk", json={"feeling": "down"}).status_code == 200
    assert any("asked to talk" in n["text"] for n in lead.get("/api/notifications").get_json()["items"])
    # Reading the list doesn't mark it read; opening one, or "Mark all as read", does.
    assert lead.get("/api/me").get_json()["unread"] > 0
    first = lead.get("/api/notifications").get_json()["items"][0]
    assert lead.get("/api/me").get_json()["unread"] > 0
    left = lead.post("/api/notifications/read", json={"id": first["id"]}).get_json()["unread"]
    assert lead.get("/api/notifications").get_json()["items"][0]["is_read"] == 1
    assert lead.post("/api/notifications/read", json={}).get_json()["unread"] == 0 and left >= 0
    assert s.get("/heart").status_code == 200 and client().get("/heart?feel=down").status_code == 200

    for page in ("/", "/signin", "/join", "/app"):
        assert p.get(page).status_code == 200, page
    print("ok")


def test_care_and_programs():
    import care
    import db
    from datetime import timedelta
    con = db.connect()
    lead_id = con.execute("SELECT id FROM users WHERE email='leader@cim.test'").fetchone()[0]
    old = (db.now_dt() - timedelta(days=10)).strftime("%Y-%m-%d %H:%M:%S")
    # A disciple of Joshua's who has logged nothing for 10 days, and one of the Community People.
    con.execute("INSERT INTO users(name,email,password_hash,role,department,leader_id,created_at) VALUES(?,?,?,?,?,?,?)",
                ("Quiet Disciple", "quiet@cim.test", cim.generate_password_hash(PW), "disciple", "Computer Engineering", lead_id, old))
    con.execute("INSERT INTO users(name,email,password_hash,role,department,leader_id,created_at) VALUES(?,?,?,?,?,?,?)",
                ("New Comer", "newcomer@cim.test", cim.generate_password_hash(PW), "community", "Computer Engineering", lead_id, old))
    # Joshua (a leader) stops praying too.
    con.execute("DELETE FROM growth_logs WHERE user_id=?", (lead_id,))
    care.run(con, force=True)
    con.commit()
    quiet = con.execute("SELECT id FROM users WHERE email='quiet@cim.test'").fetchone()[0]
    mine = con.execute("SELECT * FROM alerts WHERE user_id=?", (quiet,)).fetchall()
    assert {a["rule"] for a in mine} == {"low_prayer", "no_word", "silent"} and all(a["level"] == "leader" and a["leader_id"] == lead_id for a in mine)
    assert con.execute("SELECT 1 FROM alerts WHERE user_id=? AND level='pastor' AND text LIKE 'Leader %'", (lead_id,)).fetchone()
    care.run(con, force=True)   # no duplicates while an alert is open
    con.commit()
    assert con.execute("SELECT COUNT(*) FROM alerts WHERE user_id=?", (quiet,)).fetchone()[0] == 3

    lead = client(); signin(lead, "leader@cim.test")
    items = [a for a in lead.get("/api/care").get_json()["items"] if a["user_id"] == quiet]
    assert len(items) == 3
    assert lead.post(f"/api/care/{items[0]['id']}", json={"note": ""}).status_code == 400
    assert lead.post(f"/api/care/{items[0]['id']}", json={"note": "Called him, exams week"}).status_code == 200
    # The two the leader ignored escalate after 48 hours, and the pastors hear about both of them.
    con.execute("UPDATE alerts SET created_at=? WHERE user_id=? AND status='open'", (old, quiet))
    care.run(con, force=True)
    con.commit()
    assert con.execute("SELECT COUNT(*) FROM alerts WHERE user_id=? AND status='escalated'", (quiet,)).fetchone()[0] == 2
    pastor = client(); signin(pastor, "pastor@cim.test")
    notes = [n["text"] for n in pastor.get("/api/notifications").get_json()["items"]]
    assert any("Escalated" in n and "Quiet Disciple" in n and "Joshua Balogun" in n for n in notes)
    # When the disciple prays again, the prayer alert closes by itself.
    con.execute("INSERT INTO growth_logs(user_id,activity,amount,log_date,week_start,created_at) VALUES(?,?,?,?,?,?)",
                (quiet, "prayer", 3, db.today().isoformat(), db.week_start(), db.now()))
    care.run(con, force=True)
    con.commit()
    assert con.execute("SELECT status FROM alerts WHERE user_id=? AND rule='low_prayer'", (quiet,)).fetchone()[0] in ("resolved", "handled")

    # Programs: a leader schedules one in two hours; the 24-hour reminder is already due and goes out once.
    soon = db.now_dt() + timedelta(hours=2)
    r = lead.post("/api/programs", json={"title": "Prayer night", "date": soon.strftime("%Y-%m-%d"), "time": soon.strftime("%H:%M"),
                                         "minutes": 120, "location": "Chapel", "reminders": [24, 1], "audience": "disciples"})
    assert r.status_code == 200, r.get_json()
    pid = r.get_json()["id"]
    d = client(); signin(d, "quiet@cim.test")
    texts = [n["text"] for n in d.get("/api/notifications").get_json()["items"]]
    assert sum("Reminder: Prayer night" in t for t in texts) == 1
    c = client(); signin(c, "newcomer@cim.test")   # the program is for disciples and leaders only
    assert not [p for p in c.get("/api/programs").get_json()["items"] if p["id"] == pid]
    assert c.post(f"/api/programs/{pid}/attend", json={}).status_code == 404
    assert d.post(f"/api/programs/{pid}/attend", json={}).status_code == 400   # check-in isn't open yet
    assert d.post(f"/api/programs/{pid}", json={"action": "live"}).status_code == 403   # only leaders go live
    assert lead.post(f"/api/programs/{pid}", json={"action": "live"}).status_code == 200
    # The public feed (read by the LASUSTECH Navigator): only programs for everyone; the link only once live.
    r = lead.post("/api/programs", json={"title": "Open night", "date": soon.strftime("%Y-%m-%d"), "time": soon.strftime("%H:%M"),
                                         "location": "Online", "link": "https://meet.google.com/abc-defg-hij", "audience": "everyone"})
    oid = r.get_json()["id"]
    feed = {p["id"]: p for p in client().get("/api/public/programs").get_json()["items"]}
    assert pid not in feed and oid in feed and feed[oid]["link"] == ""
    assert lead.post(f"/api/programs/{oid}", json={"action": "live"}).status_code == 200
    feed = {p["id"]: p for p in client().get("/api/public/programs").get_json()["items"]}
    assert feed[oid]["status"] == "live" and feed[oid]["link"].startswith("https://meet.google.com")
    lead.post(f"/api/programs/{oid}", json={"action": "delete"})
    assert any("is live now" in n["text"] for n in d.get("/api/notifications").get_json()["items"])
    assert d.post(f"/api/programs/{pid}/attend", json={}).status_code == 200
    # A check-in waits for verification. Quiet can't take attendance yet; Joshua (his team leader) makes him the team's helper.
    att = lead.get(f"/api/programs/{pid}/attendance").get_json()
    assert att["total_present"] == 0 and att["total_pending"] == 1
    assert any(p["mark"] and p["mark"]["status"] == "pending" and p["name"] == "Quiet Disciple" for p in att["people"])
    assert d.get(f"/api/programs/{pid}/attendance").status_code == 403
    other_leader = client(); signin(other_leader, "jolaade@cim.test")
    assert other_leader.post(f"/api/people/{quiet}/attendance-role", json={"role": "team"}).status_code == 403   # not her team
    assert lead.post(f"/api/people/{quiet}/attendance-role", json={"role": "general"}).status_code == 403      # pastors only
    assert lead.post(f"/api/people/{quiet}/attendance-role", json={"role": "team"}).status_code == 200
    att = d.get(f"/api/programs/{pid}/attendance").get_json()
    assert att["scope"] == "team" and {p["name"] for p in att["people"]} >= {"Quiet Disciple", "Joshua Balogun"}
    assert all(p["leader_id"] == lead_id or p["id"] == lead_id for p in att["people"])
    jolaade = con.execute("SELECT id FROM users WHERE email='jolaade@cim.test'").fetchone()[0]
    assert d.post(f"/api/programs/{pid}/attendance", json={"user_id": jolaade, "present": True}).status_code == 403   # outside the team
    assert d.post(f"/api/programs/{pid}/attendance", json={"user_id": quiet, "action": "verify"}).status_code == 200
    assert d.post(f"/api/programs/{pid}/attendance", json={"user_id": lead_id, "present": True}).status_code == 200
    att = lead.get(f"/api/programs/{pid}/attendance").get_json()
    assert att["total_present"] == 2 and att["total_pending"] == 0
    # The pastor makes someone the general attendance admin: they see and verify everyone.
    pastor.post(f"/api/people/{jolaade}/attendance-role", json={"role": "general"})
    j = client(); signin(j, "jolaade@cim.test")
    assert j.get(f"/api/programs/{pid}/attendance").get_json()["scope"] == "everyone"
    # Teams: the pastor sees every team with its helpers and attendance; a leader sees their own.
    teams = pastor.get("/api/teams").get_json()
    jt = next(t for t in teams["teams"] if t["id"] == lead_id)
    assert any(h["name"] == "Quiet Disciple" for h in jt["helpers"]) and jt["size"] >= 2
    assert [t["id"] for t in lead.get("/api/teams").get_json()["teams"]] == [lead_id]
    assert lead.post(f"/api/teams/{lead_id}", json={"name": "Team Engineers"}).status_code == 200
    assert lead.post(f"/api/teams/{jolaade}", json={"name": "Nope"}).status_code == 403
    assert next(t for t in pastor.get("/api/teams").get_json()["teams"] if t["id"] == lead_id)["team_name"] == "Team Engineers"
    csv_text = lead.get(f"/programs/{pid}/attendance.csv").get_data(as_text=True)
    assert "Quiet Disciple" in csv_text and "Joshua Balogun" in csv_text
    # Growth is celebrated: 10 hours since joining, a personal best week, and a new movement record (once each).
    assert d.post("/api/growth", json={"activity": "prayer", "amount": 12}).status_code == 200
    kinds = {m["kind"] for m in con.execute("SELECT kind FROM milestones WHERE user_id=?", (quiet,))}
    assert {"hours", "best_week", "record_week"} <= kinds, kinds
    assert d.post("/api/growth", json={"activity": "prayer", "amount": 1}).status_code == 200
    assert con.execute("SELECT COUNT(*) FROM milestones WHERE user_id=? AND kind='hours' AND value=10", (quiet,)).fetchone()[0] == 1
    assert con.execute("SELECT COUNT(*) FROM milestones WHERE user_id=? AND kind='best_week'", (quiet,)).fetchone()[0] == 1
    lead_notes = [n["text"] for n in lead.get("/api/notifications").get_json()["items"]]
    assert any("Quiet Disciple has prayed 10 hours" in t for t in lead_notes)
    assert any("New CIM Lasustech record" in t for t in lead_notes)
    cared = lead.get("/api/care").get_json()
    assert any(w["user_id"] == quiet for w in cared["wins"])
    print("ok: care and programs")


def test_growth_plans():
    pastor = client(); signin(pastor, "pastor@cim.test")
    lead = client(); signin(lead, "leader@cim.test")
    dis = client(); signin(dis, "quiet@cim.test")
    # Pastors don't keep a Growth Plan.
    assert pastor.post("/api/growth", json={"activity": "prayer", "amount": 1}).status_code == 403
    assert pastor.get("/api/growth/mine").status_code == 403
    # Leaders edit the leaders' plan; prayer has to stay; the disciples' plan doesn't change.
    plan = lead.get("/api/leader-plan").get_json()["activities"]
    assert lead.post("/api/leader-plan", json={"activities": [a for a in plan if a["key"] != "prayer"]}).status_code == 400
    new = [plan[0], {"label": "Mentoring calls", "unit": "calls", "target": 4, "hint": "One call per disciple"}]
    saved = lead.post("/api/leader-plan", json={"activities": new}).get_json()["activities"]
    assert [a["key"] for a in saved] == ["prayer", "l_mentoring_calls"]
    assert dis.post("/api/growth/mine", json={}).status_code == 405
    assert dis.post("/api/growth", json={"activity": "l_mentoring_calls", "amount": 1}).status_code == 400   # not in the disciples' plan
    assert [a["key"] for a in dis.get("/api/growth/mine").get_json()["activities"]] == [a["key"] for a in cim.db.ACTIVITIES]
    assert lead.post("/api/growth", json={"activity": "l_mentoring_calls", "amount": 3}).status_code == 200
    me = lead.get("/api/me").get_json()
    assert [a["key"] for a in me["activities"]] == ["prayer", "l_mentoring_calls"]
    # Pastors see each plan on its own tab; leaders only see their disciples.
    tl = pastor.get("/api/growth/team?plan=leader").get_json()
    assert tl["plan"] == "leader" and any(p["name"] == "Joshua Balogun" and p["week"].get("l_mentoring_calls") == 3 for p in tl["people"])
    assert lead.get("/api/growth/team?plan=leader").get_json()["plan"] == "disciple"
    assert all(p["role"] == "disciple" for p in pastor.get("/api/growth/team").get_json()["people"])
    assert next(l for l in pastor.get("/api/leaders").get_json()["leaders"] if l["email"] == "pastor@cim.test")["own_score"] is None
    print("ok: growth plans")


def test_subleaders_and_master():
    import db
    from click.testing import CliRunner
    con = db.connect()
    pastor = client(); signin(pastor, "pastor@cim.test")
    lead = client(); signin(lead, "leader@cim.test")
    lead_id = con.execute("SELECT id FROM users WHERE email='leader@cim.test'").fetchone()[0]
    # Leaders have no single pastor: both pastors see every leader, can act on any of them and hear about all of them.
    assert not con.execute("SELECT 1 FROM users WHERE role='leader' AND leader_id IS NOT NULL").fetchone()
    p2 = client(); signin(p2, "olukorede@cim.test")
    for p in (pastor, p2):
        leaders = [x for x in p.get("/api/people").get_json()["people"] if x["role"] == "leader"]
        assert len(leaders) >= 7 and p.get(f"/api/people/{lead_id}").status_code == 200
        assert any(x["name"] == "Joshua Balogun" for x in p.get("/api/growth/team?plan=leader").get_json()["people"])
    assert pastor.post(f"/api/people/{lead_id}/assign", json={"leader_id": "auto"}).status_code == 400
    care_alerts = [n["text"] for n in p2.get("/api/notifications").get_json()["items"]]
    assert any("Leader Joshua Balogun" in t for t in care_alerts)   # a leader's care alert reached the second pastor too

    # A leader can't make a Sub-team Leader by hand: it takes finishing the journey. A pastor can, to correct a mistake.
    dis = con.execute("SELECT id FROM users WHERE email='quiet@cim.test'").fetchone()[0]
    assert "subleader" not in lead.get(f"/api/people/{dis}").get_json()["can_promote_to"]
    assert "subleader" in pastor.get(f"/api/people/{dis}").get_json()["can_promote_to"]
    assert lead.post(f"/api/people/{dis}/role", json={"role": "subleader"}).status_code == 403
    assert pastor.post(f"/api/people/{dis}/role", json={"role": "subleader", "reason": "Entered wrongly"}).status_code == 200
    assert pastor.post(f"/api/people/{dis}/role", json={"role": "disciple"}).status_code == 200   # back, so the journey below still runs
    d = client(); signin(d, "quiet@cim.test")
    track = next(t for t in d.get("/api/me").get_json()["pathway"] if t["key"] == "subleader")
    assert track["open"]   # Quiet is a disciple, so the sub-team leader journey is open
    assert d.post("/api/pathway/s_video_1/submit", json={"watched": True}).status_code == 200
    for k in ("s_faithful", "s_commission"):
        assert d.post(f"/api/pathway/{k}/submit", json={"note": "done"}).status_code == 200
    promoted = None
    for v in [v for v in lead.get("/api/verify").get_json()["items"] if v["user_id"] == dis]:
        promoted = lead.post(f"/api/verify/{v['id']}", json={"action": "approve"}).get_json().get("promoted") or promoted
    assert promoted == "subleader"
    # Same Growth Plan as a disciple, still tracked by their leader.
    assert [a["key"] for a in d.get("/api/growth/mine").get_json()["activities"]] == [a["key"] for a in db.ACTIVITIES]
    assert any(p["id"] == dis for p in lead.get("/api/growth/team").get_json()["people"])
    # People become accountable to them (only within the same team), and they see them.
    member = con.execute("INSERT INTO users(name,email,password_hash,role,department,leader_id,created_at) VALUES(?,?,?,?,?,?,?)",
                         ("Sub Member", "submember@cim.test", cim.generate_password_hash(PW), "member", "Computer Engineering", lead_id, db.now())).lastrowid
    con.commit()
    choices = lead.get(f"/api/people/{member}").get_json()["subs"]
    assert any(c["id"] == dis for c in choices)
    other = con.execute("SELECT id FROM users WHERE role='subleader' AND leader_id<>? LIMIT 1", (lead_id,)).fetchone()
    if other:
        assert lead.post(f"/api/people/{member}/sub", json={"sub_id": other[0]}).status_code == 400
    assert lead.post(f"/api/people/{member}/sub", json={"sub_id": dis}).status_code == 200
    assert [p["name"] for p in d.get("/api/my-people").get_json()["people"]] == ["Sub Member"]
    assert d.get("/api/people").status_code == 403   # not a leader's dashboard
    # Back to Disciple: their people are no longer accountable to them.
    assert lead.post(f"/api/people/{dis}/role", json={"role": "disciple"}).status_code == 200
    assert con.execute("SELECT sub_id FROM users WHERE id=?", (member,)).fetchone()[0] is None

    # The master becomes a leader: tracked like a leader (matched with a pastor), with pastor-level access still.
    con.execute("UPDATE users SET is_master=1 WHERE email='oluwafikayo@cim.test'")
    con.execute("UPDATE users SET is_master=0 WHERE email='pastor@cim.test'")
    con.commit()
    r = CliRunner().invoke(cim.set_role_cli, ["oluwafikayo@cim.test", "leader"])
    assert "master account's access" in r.output, r.output
    m = client(); signin(m, "oluwafikayo@cim.test")
    assert m.get("/api/leaders").status_code == 200 and m.get("/api/settings").status_code == 200
    assert m.post("/api/growth", json={"activity": "prayer", "amount": 1}).status_code == 200   # tracked
    mid = con.execute("SELECT id, leader_id FROM users WHERE email='oluwafikayo@cim.test'").fetchone()
    assert mid[1] is None and "pastors look after them" in r.output
    assert mid[0] not in [p["id"] for p in m.get("/api/people").get_json()["people"]]
    assert m.post(f"/api/people/{member}/role", json={"role": "pastor"}).status_code == 200   # only the master makes pastors
    assert pastor.post(f"/api/people/{member}/role", json={"role": "member"}).status_code == 403
    con.execute("UPDATE users SET is_master=1 WHERE email='pastor@cim.test'")
    con.execute("UPDATE users SET is_master=0 WHERE email='oluwafikayo@cim.test'")
    con.commit()
    print("ok: sub-team leaders and the master")


def test_editing():
    lead = client(); signin(lead, "leader@cim.test")
    master = client(); signin(master, "pastor@cim.test")
    dis = client(); signin(dis, "quiet@cim.test")
    # Only leaders and pastors get the editor: not disciples or sub-team leaders, on the site or the dashboard.
    assert "data-raw" not in dis.get("/").get_data(as_text=True) and "data-raw" not in dis.get("/app").get_data(as_text=True)
    assert dis.post("/api/copy", json={"changes": {"dash.home.hello": "Hi"}}).status_code == 403
    # The dashboard's words are editable and reach the dashboard.
    assert lead.post("/api/copy", json={"changes": {"dash.home.hello": "Welcome back,", "dash.nav.programs": "Events"}}).status_code == 200
    page = dis.get("/app").get_data(as_text=True)
    assert "Welcome back," in page and "Events" in page
    assert 'id="ce-toggle"' in lead.get("/app").get_data(as_text=True)
    # Only the master finishes editing; then nobody sees the buttons or can change the wording, until it's reopened.
    assert lead.post("/api/copy/lock", json={"locked": True}).status_code == 403
    assert 'id="finish-editing"' in master.get("/app").get_data(as_text=True) and 'id="finish-editing"' not in lead.get("/app").get_data(as_text=True)
    assert master.post("/api/copy/lock", json={"locked": True}).status_code == 200
    for c in (lead, master):
        html = c.get("/").get_data(as_text=True) + c.get("/app").get_data(as_text=True)
        assert 'id="ce-toggle"' not in html and "data-raw" not in html and 'href="#text"' not in html
    assert lead.post("/api/copy", json={"changes": {"dash.home.hello": "x"}}).status_code == 403
    assert lead.post("/api/names", json={}).status_code == 403
    assert master.get("/api/settings").get_json()["editing_locked"] is True
    assert master.post("/api/copy/lock", json={"locked": False}).status_code == 200
    lead.post("/api/copy", json={"changes": {"dash.home.hello": "", "dash.nav.programs": ""}})
    assert "Good to see you," in dis.get("/app").get_data(as_text=True)
    print("ok: editing")


def test_navigator_import():
    import sqlite3
    from click.testing import CliRunner
    nav = os.path.join(tempfile.mkdtemp(), "campus.db")
    c = sqlite3.connect(nav)
    c.execute("CREATE TABLE users (id INTEGER PRIMARY KEY, username TEXT, full_name TEXT, email TEXT, email_verified INTEGER, "
              "password_hash TEXT, role TEXT, created_at TEXT, last_login TEXT)")
    c.executemany("INSERT INTO users(username,full_name,email,email_verified,password_hash,role,created_at) VALUES(?,?,?,?,?,?,?)", [
        ("ada", "Ada Navigator", "Ada.Nav@Example.com", 1, cim.generate_password_hash("navigator-pass"), "student", "2026"),
        ("bo", "Bo Unconfirmed", "bo@example.com", 0, cim.generate_password_hash("x"), "student", "2026")])
    c.commit(); c.close()
    run = lambda *a: CliRunner().invoke(cim.import_navigator, [nav, *a]).output
    assert "can come over" in run() and "email not confirmed" in run()
    out = run("--email", "ada.nav@example.com", "--email", "bo@example.com")
    assert "Brought over 1 as Leader" in out and "bo@example.com (email not confirmed" in out, out
    assert "already has an account here" in run("--email", "ada.nav@example.com")
    s = client()
    assert s.post("/signin", data={"email": "ada.nav@example.com", "password": "navigator-pass"}).status_code == 302   # same password
    me = s.get("/api/me").get_json()["me"]
    assert me["role"] == "leader" and me["department"] == ""
    print("ok: navigator import")


def test_push():
    import db
    import pushes
    import webpush
    con = db.connect()
    s = client(); signin(s, "quiet@cim.test")
    key = s.get("/api/push/key").get_json()["key"]
    assert len(webpush.unb64u(key)) == 65   # the VAPID public key the phone subscribes with
    phone = webpush.new_private_key()
    sub = {"endpoint": "https://fcm.googleapis.com/fcm/send/test-quiet", "keys": {
        "p256dh": webpush.b64u(webpush.encode_point(webpush.mul(phone))), "auth": webpush.b64u(b"0123456789abcdef")}}
    assert s.post("/api/push/subscribe", json={"subscription": {"endpoint": "http://evil", "keys": {}}}).status_code == 400
    assert s.post("/api/push/subscribe", json={"subscription": sub, "device": "Test phone"}).status_code == 200
    assert s.get("/api/push/key").get_json()["devices"] == 1

    # Send through a fake push service: the first message is delivered, then the phone is gone (410) and removed.
    got, real_send, real_bg = [], webpush.send, pushes.flush_in_background
    webpush.send = lambda vapid, subscription, data, **kw: got.append((subscription["endpoint"], data)) or (201 if len(got) == 1 else 410)
    pushes.flush_in_background = lambda: None   # the test sends by itself, in order
    try:
        con.execute("UPDATE notifications SET pushed=1")
        con.commit()
        assert s.post("/api/push/test", json={}).status_code == 200
        pushes.flush(con)
        assert got and got[0][0] == sub["endpoint"] and "Notifications are on" in got[0][1]["body"] and got[0][1]["url"] == "/app#home"
        assert con.execute("SELECT COUNT(*) FROM notifications WHERE pushed<>1").fetchone()[0] == 0   # sent once, never again
        s.post("/api/push/test", json={})
        pushes.flush(con)
        assert con.execute("SELECT COUNT(*) FROM push_subs WHERE endpoint=?", (sub["endpoint"],)).fetchone()[0] == 0
    finally:
        webpush.send, pushes.flush_in_background = real_send, real_bg
    for path in ("/manifest.webmanifest", "/sw.js", "/offline", "/.well-known/assetlinks.json"):
        assert client().get(path).status_code == 200, path
    assert "application/manifest+json" in client().get("/manifest.webmanifest").content_type
    print("ok: push")


def test_schedule_and_telegram():
    import care
    import db
    import telegram
    sent = []
    telegram.call = lambda tok, method, data=None, timeout=8: sent.append((method, data)) or {}
    master = client(); signin(master, "pastor@cim.test")
    lead = client(); signin(lead, "leader@cim.test")
    dis = client(); signin(dis, "quiet@cim.test")
    con = db.connect()
    quiet = con.execute("SELECT id FROM users WHERE email='quiet@cim.test'").fetchone()["id"]
    lead_id = con.execute("SELECT id FROM users WHERE email='leader@cim.test'").fetchone()["id"]

    # Who edits the wording: the master chooses; leaders and pastors by default.
    assert master.post("/api/copy/lock", json={"editors": "pastors"}).status_code == 200
    assert lead.post("/api/copy", json={"changes": {"dash.home.hello": "x"}}).status_code == 403
    assert master.post("/api/copy/lock", json={"editors": "leaders"}).status_code == 200
    assert lead.post("/api/copy", json={"changes": {"dash.home.hello": ""}}).status_code == 200
    assert lead.post("/api/copy/lock", json={"editors": "master"}).status_code == 403

    # The Schedule is for leaders, pastors, sub-team leaders and the media team, not other disciples.
    assert dis.get("/api/schedule").status_code == 403 and 'href="#schedule"' not in dis.get("/app").get_data(as_text=True)
    assert master.post(f"/api/people/{quiet}/media", json={"on": True}).status_code == 200
    assert dis.get("/api/schedule").status_code == 200 and 'href="#schedule"' in dis.get("/app").get_data(as_text=True)

    # Telegram: pastors save the token and the groups.
    assert master.post("/api/settings", json={"telegram": {"token": "not-a-token"}}).status_code == 400
    tg = {"token": "123456789:AAEabcdefghijklmnopqrstuvwxyz012345", "chats": {"programs": "-1001", "leaders": "-1002", "media": "-1003"}}
    assert master.post("/api/settings", json={"telegram": tg}).status_code == 200
    st = master.get("/api/settings").get_json()["telegram"]
    assert st["has_token"] and st["chats"]["media"] == "-1003" and "token" not in st
    assert lead.get("/api/settings").status_code == 403

    # A media team member plans a shoot for tomorrow: it's blue, the leader hears, the media group gets it.
    tomorrow = (db.now_dt() + cim.timedelta(days=3)).date().isoformat()   # far enough that no reminder is due yet
    due = cim.datetime.strptime(tomorrow + " 10:00", "%Y-%m-%d %H:%M")
    r = dis.post("/api/tasks", json={"title": "Testimony reel", "kind": "shoot", "date": tomorrow, "time": "10:00",
                                      "assignee_id": quiet, "reminders": [24, 1]})
    assert r.status_code == 200, r.data
    tid = r.get_json()["id"]
    assert any(d and d["chat_id"] == "-1003" and "Testimony reel" in d["text"] for _, d in sent)
    d = dis.get(f"/api/schedule?month={tomorrow[:7]}").get_json()
    t = next(x for x in d["tasks"] if x["id"] == tid)
    assert t["state"] == "scheduled" and t["can_edit"] and any(x["id"] == tid for x in d["mine"])
    # Someone outside it can't change it.
    assert dis.post("/api/tasks", json={"title": "x", "date": "bad"}).status_code == 400
    r = lead.post("/api/tasks", json={"title": "Book the hall", "date": tomorrow, "assignee_id": lead_id, "reminders": [0]})
    other = r.get_json()["id"]
    assert dis.post(f"/api/tasks/{other}", json={"action": "done"}).status_code == 403

    # The day-before reminder goes out (to the people and the group), then it goes overdue once.
    sent.clear()
    care.task_reminders(con, due - cim.timedelta(hours=23))
    con.commit()
    assert any("Reminder: Testimony reel" in n["text"] for n in dis.get("/api/notifications").get_json()["items"])
    assert any(d and d["chat_id"] == "-1003" and "Testimony reel" in d["text"] for _, d in sent)
    later = due + cim.timedelta(hours=1)
    care.task_reminders(con, later); care.task_reminders(con, later)
    con.commit()
    assert sum("Overdue: Testimony reel" in n["text"] for n in dis.get("/api/notifications").get_json()["items"]) == 1
    # Marked done: green, and the planner is told.
    assert dis.post(f"/api/tasks/{tid}", json={"action": "done"}).status_code == 200
    d = lead.get(f"/api/schedule?month={tomorrow[:7]}").get_json()
    assert next(x for x in d["tasks"] if x["id"] == tid)["state"] == "done"

    # Ideas: dropped, sent to the media group, planned as a shoot.
    sent.clear()
    assert dis.post("/api/ideas", json={"text": "Why we pray before lectures"}).status_code == 200
    assert any(d and d["chat_id"] == "-1003" and "Why we pray" in d["text"] for _, d in sent)
    idea = lead.get("/api/schedule").get_json()["ideas"][0]
    assert lead.post("/api/tasks", json={"title": idea["text"], "kind": "shoot", "date": tomorrow, "idea_id": idea["id"]}).status_code == 200
    assert lead.get("/api/schedule").get_json()["ideas"][0]["status"] == "planned"

    # Programs post to the everyone group, unless unticked.
    sent.clear()
    day = (db.now_dt() + cim.timedelta(days=3)).date().isoformat()
    lead.post("/api/programs", json={"title": "Prayer night", "date": day, "time": "18:00", "reminders": [24], "telegram": True})
    lead.post("/api/programs", json={"title": "Quiet one", "date": day, "time": "19:00", "reminders": [24], "telegram": False})
    texts = [d["text"] for _, d in sent if d and d.get("chat_id") == "-1001"]
    assert any("Prayer night" in x for x in texts) and not any("Quiet one" in x for x in texts)
    # The reminder timer: cron-job.org's visits to /tick show in Settings.
    assert master.get("/api/settings").get_json()["tick"]["state"] == "never"
    assert client().get("/tick").data == b"ok"
    t = master.get("/api/settings").get_json()["tick"]
    assert t["state"] == "ok" and t["url"].endswith("/tick")
    con.close()
    print("ok: schedule, media team and telegram")


def test_profile_photo():
    import base64
    lead = client(); signin(lead, "leader@cim.test")
    dis = client(); signin(dis, "quiet@cim.test")
    # Leaders set how they appear in Meet the team; others can't.
    assert lead.post("/api/me", json={"title": "Team Lead", "position": "Leads the Engineering team"}).status_code == 200
    dis.post("/api/me", json={"title": "Boss"})
    home = client().get("/").get_data(as_text=True)
    assert "Leads the Engineering team" in home and "Boss" not in home
    # A photo: a small JPEG (made in the browser). Anything else is refused.
    jpg = bytes([0xFF, 0xD8, 0xFF, 0xE0]) + b"0" * 200
    assert lead.post("/api/me/photo", json={"image": "data:image/png;base64,AAAA"}).status_code == 400
    r = lead.post("/api/me/photo", json={"image": "data:image/jpeg;base64," + base64.b64encode(jpg).decode()})
    assert r.status_code == 200
    me = lead.get("/api/me").get_json()["me"]
    assert me["photo"] and f'/photo/{me["id"]}.jpg?v={me["photo"]}' in client().get("/").get_data(as_text=True)
    assert client().get(f'/photo/{me["id"]}.jpg').data == jpg
    assert lead.post("/api/me/photo", json={"remove": True}).status_code == 200
    assert client().get(f'/photo/{me["id"]}.jpg').status_code == 404
    print("ok: profile photo")


if __name__ == "__main__":
    test_journey()
    test_care_and_programs()
    test_growth_plans()
    test_subleaders_and_master()
    test_editing()
    test_navigator_import()
    test_push()
    test_schedule_and_telegram()
    test_profile_photo()
