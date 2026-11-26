"""Leader-based convenience: leaders add their own people, log visits, and the app keeps the follow-up honest.

Everything here is switched on by one setting (`leader_mode`) that only the master account can flip.
Think of it as a relay race: each person is at a LEVEL (a leg of the race). The leader's job is to hand them to the next leg.
If someone stays on a leg too long the leader is nudged, and if it drags on the pastors are told.
"""
from datetime import datetime, timedelta

import db

NO_LOGIN = "no-login.cim.invalid"   # people a leader adds by hand have no sign-in until they join themselves
TRACKED = ("community", "member", "disciple", "subleader")
SLACK = timedelta(minutes=20)       # the timer runs every 15 minutes, so "daily" means "a day, give or take"

DEFAULT_RULES = {
    "visit_days": 3,            # red flag: nobody has visited them for this many days
    "checkup_days": 7,          # after this long the leader is notified, then every day
    "plan_days": 3,             # red flag: no Growth Plan entry for this many days (disciples and leaders)
    "late_nudge_days": 2,       # a person is over the time allowed at a level: remind the leader this often
    "late_escalate_days": 14,   # ...and tell the pastors once they are this many days over
    "pastor_nudge_days": 7,     # then remind the pastors this often
}
RULE_LABELS = {
    "visit_days": "Red flag if nobody has visited them for (days)",
    "checkup_days": "Notify the leader, then daily, after no check-up for (days)",
    "plan_days": "Red flag if no Growth Plan entry for (days)",
    "late_nudge_days": "Remind the leader this often once someone is over time (days)",
    "late_escalate_days": "Tell the pastors when someone is this far over time (days)",
    "pastor_nudge_days": "Then remind the pastors this often (days)",
}

# The path. "days" is the longest someone should stay at that level (0 = no limit). Every number can be edited in Settings.
LEVELS = [
    {"key": "visiting", "label": "Visits", "days": 14, "visits": 2,
     "prompt": "{name} was added. Visit them; after the visits needed, invite them to a program."},
    {"key": "programs", "label": "Programs", "days": 14, "programs": 2,
     "prompt": "Time to invite {name} to one of our programs (physical or online)."},
    {"key": "journey", "label": "Spiritual Growth Journey", "days": 21,
     "prompt": "{name} is ready for the Spiritual Growth Journey. Take them through it."},
    {"key": "disciple", "label": "Become a Disciple", "days": 30,
     "prompt": "{name} finished the Spiritual Growth Journey. Next: becoming a Disciple."},
    {"key": "subleader", "label": "Become a Sub-team Leader", "days": 60,
     "prompt": "{name} is a Disciple now. Next: becoming a Sub-team Leader."},
    {"key": "done", "label": "Sub-team Leader", "days": 0, "fixed": True,
     "prompt": "{name} has finished the whole path."},
]
ROLE_FLOOR = {"disciple": "subleader", "subleader": "done"}   # a person's role can lift their level, never lower it
ROLE_START = {"community": "journey", "member": "journey", "disciple": "subleader", "subleader": "done"}


def parse(s):
    s = str(s)
    for n, f in ((19, "%Y-%m-%d %H:%M:%S"), (16, "%Y-%m-%d %H:%M"), (10, "%Y-%m-%d")):
        try:
            return datetime.strptime(s[:n], f)
        except ValueError:
            continue
    return db.now_dt()


def _num(v, default, low=0, high=3650):
    try:
        return max(low, min(high, int(v)))
    except (TypeError, ValueError):
        return default


def mode(con):
    return bool(db.get_setting(con, "leader_mode", False))


def rules(con):
    saved = db.get_setting(con, "follow_rules", {}) or {}
    return {k: _num(saved.get(k), v, low=1) for k, v in DEFAULT_RULES.items()}


def levels(con):
    saved = db.get_setting(con, "levels", {}) or {}
    out = []
    for l in LEVELS:
        s = saved.get(l["key"]) or {}
        m = dict(l)
        for f in ("days", "visits", "programs"):
            if f in l and not l.get("fixed"):
                m[f] = _num(s.get(f), l[f], low=1 if f != "days" else 0)
        out.append(m)
    return out


def save_config(con, b):
    if isinstance(b.get("rules"), dict):
        db.set_setting(con, "follow_rules", {k: _num(b["rules"].get(k), v, low=1) for k, v in DEFAULT_RULES.items()})
    if isinstance(b.get("levels"), dict):
        db.set_setting(con, "levels", {l["key"]: {f: _num((b["levels"].get(l["key"]) or {}).get(f), l[f])
                                                    for f in ("days", "visits", "programs") if f in l}
                                       for l in LEVELS if not l.get("fixed")})


def level_keys():
    return [l["key"] for l in LEVELS]


def effective_level(u):
    key = u["follow_level"] if "follow_level" in u.keys() else ""
    return key if key in level_keys() else ROLE_START.get(u["role"], "journey")


def level_since(con, u):
    if u["level_since"]:
        return parse(u["level_since"])
    row = con.execute("SELECT MAX(created_at) FROM role_changes WHERE user_id=?", (u["id"],)).fetchone()
    return parse(row[0] or u["created_at"])


def next_key(key):
    ks = level_keys()
    i = ks.index(key)
    return ks[i + 1] if i + 1 < len(ks) else None


# ---------------------------------------------------------------- visits

def last_visit(con, uid):
    row = con.execute("SELECT MAX(done_at) FROM visits WHERE person_id=? AND status='done'", (uid,)).fetchone()
    return parse(row[0]) if row and row[0] else None


def visit_count(con, uid, since=None):
    q, a = "SELECT COUNT(*) FROM visits WHERE person_id=? AND status='done'", [uid]
    if since:
        q += " AND done_at>=?"
        a.append(since.strftime("%Y-%m-%d %H:%M:%S"))
    return con.execute(q, a).fetchone()[0]


def programs_attended(con, uid, since=None):
    q, a = "SELECT COUNT(*) FROM attendance WHERE user_id=? AND status='verified'", [uid]
    if since:
        q += " AND created_at>=?"
        a.append(since.strftime("%Y-%m-%d %H:%M:%S"))
    return con.execute(q, a).fetchone()[0]


def info(con, u, now=None):
    """Where a person is on the path, for the People list and the person's page."""
    now = now or db.now_dt()
    by = {l["key"]: l for l in levels(con)}
    key = effective_level(u)
    cur = by[key]
    since = level_since(con, u)
    last = last_visit(con, u["id"])
    base = last or parse(u["assigned_at"] or u["created_at"])
    nk = next_key(key)
    flag_row = con.execute("SELECT rule FROM alerts WHERE user_id=? AND level IN ('follow','pastor') AND status IN ('open','escalated') "
                           "AND rule IN ('no_visit','level_late','level_late_pastor')", (u["id"],)).fetchall()
    return {"level": key, "label": cur["label"], "since": since.strftime("%Y-%m-%d"), "days_at": (now - since).days,
            "limit": cur["days"], "late": bool(cur["days"]) and (now - since).days > cur["days"],
            "visits": visit_count(con, u["id"], since), "visits_needed": cur.get("visits"),
            "programs": programs_attended(con, u["id"], since), "programs_needed": cur.get("programs"),
            "total_visits": visit_count(con, u["id"]), "last_visit_days": (now - last).days if last else None,
            "since_visit_days": (now - base).days, "next": by[nk]["label"] if nk else None,
            "flags": sorted({r["rule"] for r in flag_row})}


def notify_pastors(con, text, link, exclude=()):
    ids = [r[0] for r in con.execute("SELECT id FROM users WHERE status='active' AND (role='pastor' OR is_master=1)")]
    for pid in ids:
        if pid not in exclude:
            db.notify(con, pid, text, link)


def _resolve(con, uid, rules_):
    con.execute(f"UPDATE alerts SET status='resolved', handled_at=? WHERE user_id=? AND status IN ('open','escalated') "
                f"AND rule IN ({','.join('?' * len(rules_))})", (db.now(), uid, *rules_))


def move_level(con, u, to_key, by_id, reason=""):
    """Put a person on a level, tell their leader what comes next, and clear 'running late' flags."""
    frm = effective_level(u)
    if to_key == frm or to_key not in level_keys():
        return None
    by = {l["key"]: l for l in levels(con)}
    con.execute("UPDATE users SET follow_level=?, level_since=? WHERE id=?", (to_key, db.now(), u["id"]))
    con.execute("INSERT INTO level_moves(user_id,from_level,to_level,by_user,reason,created_at) VALUES(?,?,?,?,?,?)",
                (u["id"], frm, to_key, by_id, reason, db.now()))
    _resolve(con, u["id"], ("level_late", "level_late_pastor"))
    prompt = by[to_key]["prompt"].format(name=u["name"])
    if u["leader_id"]:
        db.notify(con, u["leader_id"], f"➡️ {u['name']} moved to {by[to_key]['label']}. {prompt}", f"#person/{u['id']}")
    return {"from": frm, "to": to_key, "label": by[to_key]["label"], "prompt": prompt}


def advance(con, u, by_id, reason=""):
    nk = next_key(effective_level(u))
    return move_level(con, u, nk, by_id, reason) if nk else None


def record_visit(con, leader_id, person, notes="", visit_id=None):
    """The leader says: I have visited this person. It counts, clears the flag, and may move them on."""
    stamp = db.now()
    if visit_id:
        con.execute("UPDATE visits SET status='done', done_at=?, notes=CASE WHEN ?<>'' THEN ? ELSE notes END WHERE id=?",
                    (stamp, notes, notes, visit_id))
    else:
        con.execute("INSERT INTO visits(leader_id,person_id,visit_date,notes,status,done_at,created_at) VALUES(?,?,?,?,?,?,?)",
                    (leader_id, person["id"], db.today().isoformat(), notes, "done", stamp, stamp))
    _resolve(con, person["id"], ("no_visit",))
    if notes.strip():
        db.add_note(con, leader_id, person["id"], f"Visit review: {notes.strip()}")
    person = con.execute("SELECT * FROM users WHERE id=?", (person["id"],)).fetchone()
    key = effective_level(person)
    cur = {l["key"]: l for l in levels(con)}[key]
    if key == "visiting" and cur.get("visits"):
        n = visit_count(con, person["id"], level_since(con, person))
        if n >= cur["visits"]:
            return advance(con, person, leader_id, f"{n} visits done")
    return None


# ---------------------------------------------------------------- the watch

def _open(con, uid, rule):
    return con.execute("SELECT * FROM alerts WHERE user_id=? AND rule=? AND status IN ('open','escalated')", (uid, rule)).fetchone()


def _flag(con, uid, rule, level, leader_id, text):
    stamp = db.now()
    con.execute("INSERT INTO alerts(user_id,rule,level,leader_id,text,created_at,last_nudge) VALUES(?,?,?,?,?,?,?)",
                (uid, rule, level, leader_id, text, stamp, stamp))


def _due(last, every_days, now):
    return not last or now - parse(last) >= timedelta(days=every_days) - SLACK


def sync(con, now):
    """Moves that happen by themselves: programs attended, Spiritual Growth Journey finished, a role that already passed a level."""
    by = {l["key"]: l for l in levels(con)}
    member_keys = [s["key"] for s in db.pathway(con).get("member", {}).get("steps", [])]
    for u in tracked(con):
        key = effective_level(u)
        floor = ROLE_FLOOR.get(u["role"])
        if floor and level_keys().index(key) < level_keys().index(floor):
            move_level(con, u, floor, None, f"Now a {db.ROLE_INFO[u['role']]['label']}")
            continue
        if key == "programs" and programs_attended(con, u["id"], level_since(con, u)) >= by["programs"]["programs"]:
            advance(con, u, None, "Programs attended")
        elif key == "journey" and member_keys:
            n = con.execute(f"SELECT COUNT(*) FROM step_progress WHERE user_id=? AND status='verified' AND step_key IN "
                            f"({','.join('?' * len(member_keys))})", (u["id"], *member_keys)).fetchone()[0]
            if n >= len(member_keys):
                advance(con, u, None, "Finished the Spiritual Growth Journey")


def tracked(con):
    return con.execute(f"SELECT * FROM users WHERE status='active' AND role IN ({','.join('?' * len(TRACKED))}) "
                       "AND leader_id IS NOT NULL", TRACKED).fetchall()


def watch(con, now):
    r = rules(con)
    by = {l["key"]: l for l in levels(con)}
    names = {x["id"]: x["name"] for x in con.execute("SELECT id, name FROM users")}
    for u in tracked(con):
        lid, link = u["leader_id"], f"#person/{u['id']}"
        # 1. Red flag: not visited. After a week the leader is notified, then every day until they visit.
        last = last_visit(con, u["id"])
        base = last or parse(u["assigned_at"] or u["created_at"])
        quiet = now - base
        if quiet >= timedelta(days=r["visit_days"]):
            text = f"{u['name']} hasn't been visited for {quiet.days} days"
            a = _open(con, u["id"], "no_visit")
            if not a:
                _flag(con, u["id"], "no_visit", "follow", lid, text)
                db.notify(con, lid, f"🔴 {text}. Plan a visit.", link)
            else:
                con.execute("UPDATE alerts SET text=? WHERE id=?", (text, a["id"]))
                week = base + timedelta(days=r["checkup_days"])
                if now >= week and (parse(a["last_nudge"]) < week or _due(a["last_nudge"], 1, now)):
                    db.notify(con, lid, f"🔴 You haven't checked up on {u['name']} for {quiet.days} days. Please visit or call today.", link)
                    con.execute("UPDATE alerts SET last_nudge=? WHERE id=?", (db.now(), a["id"]))
        # 2. Too long at one level: nudge the leader, and the pastors when it drags on.
        cur = by[effective_level(u)]
        if cur["days"]:
            elapsed = now - level_since(con, u)
            over = elapsed.days - cur["days"]
            if elapsed > timedelta(days=cur["days"]):
                text = f"{u['name']} has been at “{cur['label']}” for {elapsed.days} days (allowed: {cur['days']})"
                a = _open(con, u["id"], "level_late")
                if not a:
                    _flag(con, u["id"], "level_late", "follow", lid, text)
                    db.notify(con, lid, f"⏰ {text}. Check on their growth and help them move on.", link)
                else:
                    con.execute("UPDATE alerts SET text=? WHERE id=?", (text, a["id"]))
                    if _due(a["last_nudge"], r["late_nudge_days"], now):
                        db.notify(con, lid, f"⏰ {text}. Check on their growth and help them move on.", link)
                        con.execute("UPDATE alerts SET last_nudge=? WHERE id=?", (db.now(), a["id"]))
                if over >= r["late_escalate_days"]:
                    ptext = f"{names.get(lid, 'A leader')}'s person {u['name']} is {over} days over the time allowed at “{cur['label']}”"
                    p = _open(con, u["id"], "level_late_pastor")
                    if not p:
                        _flag(con, u["id"], "level_late_pastor", "pastor", None, ptext)
                        notify_pastors(con, f"🔴 {ptext}.", link, exclude=(lid,))
                    else:
                        con.execute("UPDATE alerts SET text=? WHERE id=?", (ptext, p["id"]))
                        if _due(p["last_nudge"], r["pastor_nudge_days"], now):
                            notify_pastors(con, f"🔴 {ptext}.", link, exclude=(lid,))
                            con.execute("UPDATE alerts SET last_nudge=? WHERE id=?", (db.now(), p["id"]))


def _when_words(due, now):
    day = "today" if due.date() == now.date() else "tomorrow" if due.date() == now.date() + timedelta(days=1) else due.strftime("on %a %d %b")
    return f"{day} at {due.strftime('%I:%M %p').lstrip('0')}"


def visit_start(v):
    return datetime.strptime(f"{v['visit_date']} {v['start_time'] or '09:00'}", "%Y-%m-%d %H:%M")


def visit_end(v):
    if v["end_time"]:
        return datetime.strptime(f"{v['visit_date']} {v['end_time']}", "%Y-%m-%d %H:%M")
    if v["start_time"]:
        return visit_start(v) + timedelta(hours=1)
    return datetime.strptime(f"{v['visit_date']} 23:59", "%Y-%m-%d %H:%M")


def visit_state(v, now):
    if v["status"] == "done":
        return "done"
    return "overdue" if now > visit_end(v) else "scheduled"


def reminders(con, now):
    """Personal reminders to the leader who booked the visit (nobody else sees a visit)."""
    import json
    for v in con.execute("SELECT v.*, p.name pname FROM visits v JOIN users p ON p.id=v.person_id WHERE v.status='scheduled'"):
        start = visit_start(v)
        if now > visit_end(v):
            if not v["overdue_sent"]:
                db.notify(con, v["leader_id"], f"⏰ Did you visit {v['pname']}? It was planned for {start.strftime('%a %d %b')}. Mark it visited, or move it.",
                          f"#visits/{v['visit_date']}")
                con.execute("UPDATE visits SET overdue_sent=1 WHERE id=?", (v["id"],))
            continue
        sent = json.loads(v["reminders_sent"] or "[]")
        for h in json.loads(v["reminders"] or "[]"):
            if h not in sent and now >= start - timedelta(hours=h):
                db.notify(con, v["leader_id"], f"📅 You're meeting {v['pname']} {_when_words(start, now)}.", f"#visits/{v['visit_date']}")
                sent.append(h)
        con.execute("UPDATE visits SET reminders_sent=? WHERE id=?", (json.dumps(sent), v["id"]))


def run(con, now):
    if not mode(con):
        return
    sync(con, now)
    watch(con, now)
    reminders(con, now)
