"""Notes (private to their author), details, deleting people, and the Sub-team Leader correction."""
import os
import tempfile

os.environ["CIM_DB"] = os.path.join(tempfile.mkdtemp(), "test.db")
os.environ["CIM_ENV"] = "dev"
import app as cim  # noqa: E402
import db  # noqa: E402

PW = os.environ.get("CIM_DEMO_PASSWORD", "cim-demo-2026")


def login(email):
    c = cim.app.test_client()
    assert c.post("/signin", data={"email": email, "password": PW}).status_code == 302
    return c


def test_people_extras():
    master, lead, other = login("pastor@cim.test"), login("leader@cim.test"), login("jolaade@cim.test")
    master.post("/api/follow/config", json={"mode": True})
    did = lead.post("/api/people/add", json={"name": "Daniel Okoro", "role": "disciple", "academic_level": "200", "session_joined": "2025/2026"}).get_json()["id"]
    d = lead.get(f"/api/people/{did}").get_json()
    assert d["person"]["level"] == "200" and d["person"]["session_joined"] == "2025/2026" and d["person"]["email"] == ""
    assert d["person"]["on_platform"] is False and d["can_delete"] is True

    # Details: level, sessions and the tick boxes; an HOC is always an influencer; bad values are ignored.
    assert lead.post(f"/api/people/{did}/profile", json={"level": "300", "grad_session": "2027/2028", "hoc": True, "on_navigator": True}).status_code == 200
    p = lead.get(f"/api/people/{did}").get_json()["person"]
    assert (p["level"], p["grad_session"], p["hoc"], p["influencer"], p["on_navigator"]) == ("300", "2027/2028", True, True, True)
    lead.post(f"/api/people/{did}/profile", json={"level": "999", "grad_session": "nonsense", "hoc": False})
    p = lead.get(f"/api/people/{did}").get_json()["person"]
    assert p["level"] == "" and p["grad_session"] == "" and p["hoc"] is False
    assert other.post(f"/api/people/{did}/profile", json={"level": "100"}).status_code == 403

    # A note is private to whoever wrote it: not even the pastor or master sees it.
    assert lead.post(f"/api/people/{did}/note", json={"body": "Loves to swim"}).status_code == 200
    assert lead.get(f"/api/people/{did}/note").get_json()["body"] == "Loves to swim"
    assert master.get(f"/api/people/{did}/note").get_json()["body"] == ""
    assert other.get(f"/api/people/{did}/note").status_code == 403
    master.post(f"/api/people/{did}/note", json={"body": "Pastor's own thoughts"})
    assert lead.get(f"/api/people/{did}/note").get_json()["body"] == "Loves to swim"
    # A visit review lands in the leader's note, and stays editable.
    lead.post(f"/api/people/{did}/visited", json={"notes": "Struggling with exams"})
    body = lead.get(f"/api/people/{did}/note").get_json()["body"]
    assert body.startswith("Loves to swim") and "Visit review: Struggling with exams" in body
    assert "Visit review" not in master.get(f"/api/people/{did}/note").get_json()["body"]
    lead.post(f"/api/people/{did}/note", json={"body": "Edited"})
    assert lead.get(f"/api/people/{did}/note").get_json()["body"] == "Edited"
    # The visit picker has what tells two people apart.
    person = lead.get("/api/visits").get_json()["people"][0]
    assert person["department"] is not None and person["level"] == "" and person["role"] == "disciple"

    # Sub-team Leader correction: leaders can't, pastors can; the stage and the last level agree.
    assert lead.post(f"/api/people/{did}/role", json={"role": "subleader"}).status_code == 403
    assert lead.post(f"/api/people/{did}/level", json={"level": "done"}).status_code == 403
    assert master.post(f"/api/people/{did}/role", json={"role": "subleader", "reason": "Entered wrongly"}).status_code == 200
    assert lead.get(f"/api/people/{did}").get_json()["person"]["role"] == "subleader"
    aid = lead.post("/api/people/add", json={"name": "Aliyu Musa", "role": "disciple"}).get_json()["id"]
    assert master.post(f"/api/people/{aid}/level", json={"level": "done"}).status_code == 200
    assert master.get(f"/api/people/{aid}").get_json()["person"]["role"] == "subleader"
    tracks = {t["key"]: t for t in master.get(f"/api/people/{aid}").get_json()["pathway"]["tracks"]} if "tracks" in master.get(f"/api/people/{aid}").get_json()["pathway"] else None
    assert tracks is None or not tracks.get("subleader", {}).get("locked", False)

    # Delete: the name must be typed; leaders only delete people they added by hand; pastors delete anyone; never the master.
    assert lead.post(f"/api/people/{did}/delete", json={"confirm": "wrong"}).status_code == 400
    assert other.post(f"/api/people/{did}/delete", json={"confirm": "Daniel Okoro"}).status_code == 403
    assert lead.post(f"/api/people/{did}/delete", json={"confirm": "daniel  okoro"}).status_code == 200
    c = db.connect()
    assert c.execute("SELECT COUNT(*) FROM users WHERE id=?", (did,)).fetchone()[0] == 0
    assert c.execute("SELECT COUNT(*) FROM person_notes WHERE person_id=?", (did,)).fetchone()[0] == 0
    assert c.execute("SELECT COUNT(*) FROM visits WHERE person_id=?", (did,)).fetchone()[0] == 0
    real = c.execute("SELECT id, name FROM users WHERE managed=0 AND role='disciple' AND leader_id IS NOT NULL LIMIT 1").fetchone()
    assert lead.post(f"/api/people/{real['id']}/delete", json={"confirm": real["name"]}).status_code == 403   # not added by hand
    assert master.post(f"/api/people/{real['id']}/delete", json={"confirm": real["name"]}).status_code == 200
    mid = c.execute("SELECT id, name FROM users WHERE email='pastor@cim.test'").fetchone()
    assert master.post(f"/api/people/{mid['id']}/delete", json={"confirm": mid["name"]}).status_code == 403
    master.post("/api/follow/config", json={"mode": False})


def test_added_by_hand_stays_editable():
    """Whoever added a person keeps the right to edit them, even after a pastor moves them to another mentor. Their mentors can too."""
    master, lead, other = login("pastor@cim.test"), login("leader@cim.test"), login("jolaade@cim.test")
    master.post("/api/follow/config", json={"mode": True})
    c = db.connect()
    c.isolation_level = None
    lid, oid = [c.execute("SELECT id FROM users WHERE email=?", (e,)).fetchone()[0] for e in ("leader@cim.test", "jolaade@cim.test")]
    pid = lead.post("/api/people/add", json={"name": "Tunde Bello", "role": "member"}).get_json()["id"]
    # Edit the basics: name, phone, email, department.
    assert lead.post(f"/api/people/{pid}/profile", json={"name": "Tunde A. Bello", "phone": "08033334444", "email": "tunde@example.com"}).status_code == 200
    p = lead.get(f"/api/people/{pid}").get_json()
    assert p["person"]["name"] == "Tunde A. Bello" and p["person"]["phone"] == "08033334444" and p["person"]["email"] == "tunde@example.com" and p["can_edit_basics"]
    assert lead.post(f"/api/people/{pid}/profile", json={"email": "not-an-email"}).status_code == 400
    assert lead.post(f"/api/people/{pid}/profile", json={"email": "leader@cim.test"}).status_code == 400   # already someone's account
    lead.post(f"/api/people/{pid}/profile", json={"email": ""})   # emptied: back to no email, still no sign-in
    assert lead.get(f"/api/people/{pid}").get_json()["person"]["email"] == ""
    # A different leader can't touch them...
    assert other.post(f"/api/people/{pid}/profile", json={"name": "Hacked Name"}).status_code == 403
    # ...until they are their mentor. Then both can edit.
    assert master.post(f"/api/people/{pid}/assign", json={"leader_id": oid}).status_code == 200
    assert other.post(f"/api/people/{pid}/profile", json={"phone": "09099990000"}).status_code == 200
    assert lead.post(f"/api/people/{pid}/profile", json={"phone": "08122223333", "level": "100"}).status_code == 200   # the one who added them still can
    assert lead.get(f"/api/people/{pid}").status_code == 200
    assert pid in [x["id"] for x in lead.get("/api/people").get_json()["people"]]
    # A real account's details are theirs to edit, not a leader's.
    real = c.execute("SELECT id FROM users WHERE managed=0 AND role='disciple' AND leader_id=? LIMIT 1", (lid,)).fetchone()
    if real:
        assert lead.post(f"/api/people/{real['id']}/profile", json={"name": "Someone Else"}).status_code == 403
    # Whoever added them can delete them; their current mentor (who didn't add them) can't. A pastor can.
    assert other.post(f"/api/people/{pid}/delete", json={"confirm": "Tunde A. Bello"}).status_code == 403
    assert lead.post(f"/api/people/{pid}/delete", json={"confirm": "Tunde A. Bello"}).status_code == 200
    master.post("/api/follow/config", json={"mode": False})
