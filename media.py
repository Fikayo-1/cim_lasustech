"""The media team's side of the Schedule: tasks for several people, duties for each program, and recurring programs.

Think of a program as a stage show. The duties (videography, photography, audio...) are the crew jobs, and each job can have
one person, several people, or the whole team on it. Which jobs a show needs depends on whether it's in a room, online, or both.
"""
import json
from datetime import datetime, timedelta

import db
import telegram

DEFAULT_DUTIES = [   # name, where it applies, minutes before the start it begins (0: not tied to a time)
    ("Videography", "physical", 0),
    ("Photography", "physical", 0),
    ("Audio management", "both", 0),
    ("Live coverage", "both", 0),
    ("Waiting room audio", "online", 10),
]
APPLIES = ("physical", "online", "both")
HORIZON_DAYS = 21   # recurring programs are created this far ahead
MEDIA_REMINDERS = (168, 72, 48, 24, 3, 1)


def parse(s):
    return datetime.strptime(str(s)[:16], "%Y-%m-%d %H:%M")


def seed_duties(con):
    """The starting list of duties, put in once. After that the list belongs to the team and is theirs to change."""
    if db.get_setting(con, "duties_seeded"):
        return
    if not con.execute("SELECT 1 FROM duty_types").fetchone():
        for i, (name, applies, mins) in enumerate(DEFAULT_DUTIES):
            con.execute("INSERT INTO duty_types(name,applies,minutes_before,sort) VALUES(?,?,?,?)", (name, applies, mins, i))
    db.set_setting(con, "duties_seeded", True)


# ---------------------------------------------------------------- tasks with several people

def team(con):
    return {r[0] for r in con.execute("SELECT id FROM users WHERE status='active' AND media=1")}


def task_assignee_ids(con, tid):
    return [r[0] for r in con.execute("SELECT user_id FROM task_assignees WHERE task_id=? ORDER BY user_id", (tid,))]


def set_task_people(con, tid, ids):
    con.execute("DELETE FROM task_assignees WHERE task_id=?", (tid,))
    for i in dict.fromkeys(ids):
        con.execute("INSERT INTO task_assignees(task_id,user_id) VALUES(?,?)", (tid, i))


def task_audience(con, t):
    """Everyone who hears about a Schedule item: whoever planned it, each person it's for, and the whole media team if it's for them all."""
    ids = {i for i in (t["assignee_id"], t["created_by"]) if i} | set(task_assignee_ids(con, t["id"]))
    if t["everyone"]:
        ids |= team(con)
    return ids


def task_who(con, t, names):
    ids = task_assignee_ids(con, t["id"]) or ([t["assignee_id"]] if t["assignee_id"] else [])
    who = [names[i] for i in ids if i in names]
    if t["everyone"]:
        return "Whole media team" + (f" + {', '.join(who)}" if who else "")
    return ", ".join(who[:3]) + (f" +{len(who) - 3}" if len(who) > 3 else "")


# ---------------------------------------------------------------- duties for a program

def program_format(p):
    """physical, online or both: what the team set, otherwise worked out from the location and the link."""
    if p["format"] in APPLIES:
        return p["format"]
    link, place = (p["link"] or "").strip(), (p["location"] or "").strip()
    online_place = place.lower() in ("online", "zoom", "google meet", "meet", "virtual")
    if link and (not place or online_place):
        return "online"
    return "both" if link and place else "physical"


def applies_to(applies, fmt):
    return applies == "both" or fmt == "both" or applies == fmt


def ensure_duties(con, p):
    """Give the program a row for each duty its kind of event needs, and drop unfilled ones it no longer needs."""
    fmt = program_format(p)
    have = {r["type_id"]: r for r in con.execute("SELECT * FROM program_duties WHERE program_id=? AND type_id IS NOT NULL", (p["id"],))}
    for t in con.execute("SELECT * FROM duty_types WHERE active=1 ORDER BY sort, id"):
        if applies_to(t["applies"], fmt) and t["id"] not in have:
            con.execute("INSERT INTO program_duties(program_id,type_id,name,minutes_before,created_at) VALUES(?,?,?,?,?)",
                        (p["id"], t["id"], t["name"], t["minutes_before"], db.now()))
    for tid, row in have.items():
        t = con.execute("SELECT * FROM duty_types WHERE id=?", (tid,)).fetchone()
        unneeded = not t or not t["active"] or not applies_to(t["applies"], fmt)
        filled = row["everyone"] or con.execute("SELECT 1 FROM duty_assignees WHERE duty_id=?", (row["id"],)).fetchone()
        if unneeded and not filled and t:
            con.execute("DELETE FROM program_duties WHERE id=?", (row["id"],))


def duties_for(con, pid, names, hidden=False):
    out = []
    for r in con.execute("SELECT d.*, t.name tname, t.minutes_before tmin FROM program_duties d LEFT JOIN duty_types t ON t.id=d.type_id "
                         "WHERE d.program_id=? ORDER BY COALESCE(t.sort, 999), d.id", (pid,)):
        if bool(r["hidden"]) != hidden:
            continue
        ids = [x[0] for x in con.execute("SELECT user_id FROM duty_assignees WHERE duty_id=? ORDER BY user_id", (r["id"],))]
        out.append({"id": r["id"], "type_id": r["type_id"], "name": r["tname"] or r["name"], "custom": r["type_id"] is None, "notes": r["notes"] or "",
                    "everyone": bool(r["everyone"]), "user_ids": ids, "people": [names[i] for i in ids if i in names],
                    "minutes_before": r["tmin"] if r["type_id"] and r["tmin"] is not None else r["minutes_before"] or 0})
    return out


def duty_counts(con, pid):
    """(duties that need someone, duties that have someone), for the badge on the Schedule."""
    rows = con.execute("SELECT d.id, d.everyone FROM program_duties d WHERE d.program_id=? AND d.hidden=0", (pid,)).fetchall()
    filled = sum(1 for r in rows if r["everyone"] or con.execute("SELECT 1 FROM duty_assignees WHERE duty_id=?", (r["id"],)).fetchone())
    return len(rows), filled


def duty_people(con, duty):
    ids = {x[0] for x in con.execute("SELECT user_id FROM duty_assignees WHERE duty_id=?", (duty["id"],))}
    return ids | (team(con) if duty["everyone"] else set())


# ---------------------------------------------------------------- reminders for the media team

def words(start, now):
    days = (start.date() - now.date()).days
    clock = start.strftime("%I:%M %p").lstrip("0")
    return {0: f"today at {clock}", 1: f"tomorrow at {clock}"}.get(days, f"in {days} days, {start.strftime('%a %d %b')} at {clock}")


def program_reminders(con, now):
    """Upcoming programs: tell the media team (and anyone given a duty) 2 days ahead, a day ahead... each person with their own duties."""
    for p in con.execute("SELECT * FROM programs WHERE status='scheduled'").fetchall():
        start = parse(p["starts_at"])
        if now > start:
            continue
        sent = set(json.loads(p["media_sent"] or "[]"))
        hours = json.loads(p["media_reminders"] or "[]")
        due = [h for h in hours if h not in sent and now >= start - timedelta(hours=h)]
        if not due:
            continue
        ensure_duties(con, p)
        duties = [d for d in con.execute("SELECT * FROM program_duties WHERE program_id=? AND hidden=0", (p["id"],))]
        names = {}
        for d in duties:
            names[d["id"]] = (con.execute("SELECT name FROM duty_types WHERE id=?", (d["type_id"],)).fetchone() or {"name": d["name"]})["name"]
        mine, open_ = {}, []
        for d in duties:
            people = duty_people(con, d)
            if not people:
                open_.append(names[d["id"]])
            for uid in people:
                mine.setdefault(uid, []).append(names[d["id"]])
        what = f"{p['title']} is {words(start, now)}"
        for uid in team(con) | set(mine):
            line = f"📣 {what}." + (f" Your duty: {', '.join(mine[uid])}." if uid in mine else "")
            db.notify(con, uid, line, "#schedule/" + p["starts_at"][:10])
        if p["telegram"]:
            telegram.send(con, "media", f"📣 {what}" + (f" · {p['location']}" if p["location"] else "") +
                          (f"\nStill without someone: {', '.join(open_)}" if open_ else ""))
        sent.update(h for h in hours if now >= start - timedelta(hours=h))
        con.execute("UPDATE programs SET media_sent=? WHERE id=?", (json.dumps(sorted(sent)), p["id"]))


# ---------------------------------------------------------------- recurring programs

def copy_program(con, src, start):
    cur = con.execute(
        "INSERT INTO programs(title,description,starts_at,minutes,location,link,audience,reminders,email,telegram,format,repeat_days,series_id,"
        "media_reminders,created_by,created_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (src["title"], src["description"], start.strftime("%Y-%m-%d %H:%M"), src["minutes"], src["location"], src["link"], src["audience"],
         src["reminders"], src["email"], src["telegram"], src["format"], src["repeat_days"], src["series_id"], src["media_reminders"],
         src["created_by"], db.now()))
    new = cur.lastrowid
    for d in con.execute("SELECT * FROM program_duties WHERE program_id=?", (src["id"],)).fetchall():   # the same crew, week after week
        c = con.execute("INSERT INTO program_duties(program_id,type_id,name,notes,everyone,hidden,minutes_before,created_at) VALUES(?,?,?,?,?,?,?,?)",
                        (new, d["type_id"], d["name"], d["notes"], d["everyone"], d["hidden"], d["minutes_before"], db.now()))
        for u in con.execute("SELECT user_id FROM duty_assignees WHERE duty_id=?", (d["id"],)):
            con.execute("INSERT INTO duty_assignees(duty_id,user_id) VALUES(?,?)", (c.lastrowid, u[0]))
    return new


def generate(con, now):
    """Keep recurring programs going: each one is repeated on its chosen weekdays, a few weeks ahead."""
    for (sid,) in con.execute("SELECT DISTINCT series_id FROM programs WHERE series_id IS NOT NULL").fetchall():
        rows = con.execute("SELECT * FROM programs WHERE series_id=? ORDER BY starts_at", (sid,)).fetchall()
        src = rows[-1]
        days = json.loads(src["repeat_days"] or "[]")
        if not days:
            continue
        have = {r["starts_at"][:10] for r in rows} | {r[0] for r in con.execute("SELECT day FROM program_skips WHERE series_id=?", (sid,))}
        t = parse(src["starts_at"]).time()
        first = parse(rows[0]["starts_at"])   # a series never reaches back before its first program
        for i in range(HORIZON_DAYS + 1):
            day = (now + timedelta(days=i)).date()
            start = datetime.combine(day, t)
            if day.weekday() in days and day.isoformat() not in have and start > now and start > first:
                copy_program(con, src, start)
                have.add(day.isoformat())


def run(con, now):
    generate(con, now)
    program_reminders(con, now)
