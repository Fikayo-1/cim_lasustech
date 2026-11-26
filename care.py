"""The care watch and the program reminders. run(con) looks at everyone and sends what is due.

It runs from a cron job (flask --app app run-checks, every 15 minutes) and, as a fallback on hosting without
cron, at most every 15 minutes when someone opens the site.

Three levels: a disciple who drifts is flagged to their leader; a leader who drifts, or who doesn't respond to
a disciple's alert in time, is flagged to the pastors."""
import json
from datetime import datetime, timedelta

import db
import follow
import mailer
import media
import telegram

# Placeholder rules, to be tuned. days = how far back to look; the person must have been at their stage that long.
DISCIPLE_RULES = [
    {"key": "low_prayer", "activity": "prayer", "days": 5, "min": 2, "text": "has prayed less than 2 hours in the last 5 days"},
    {"key": "no_word", "activity": "bible", "days": 5, "min": 1, "text": "hasn't had a Bible study in the last 5 days"},
    {"key": "silent", "activity": None, "days": 7, "min": 0.01, "text": "hasn't logged anything on the Growth Plan for 7 days"},
]
LEADER_RULES = DISCIPLE_RULES + [
    {"key": "slow_verify", "days": 3, "text": "has steps waiting for verification for more than 3 days"},
    {"key": "away", "days": 7, "text": "hasn't opened the dashboard for 7 days"},
]
ESCALATE_AFTER_HOURS = 48   # a disciple's alert nobody responded to goes to the pastors
EVERY_MINUTES = 15


def stamp(dt):
    return dt.strftime("%Y-%m-%d %H:%M:%S")


def parse(s):
    return datetime.strptime(s[:16], "%Y-%m-%d %H:%M")


def at_stage_since(con, u):
    row = con.execute("SELECT MAX(created_at) FROM role_changes WHERE user_id=? AND to_role=?", (u["id"], u["role"])).fetchone()
    return parse(row[0] or u["created_at"])


def broken(con, u, rule, now):
    """True when the person currently breaks the rule (and has been at their stage long enough for it to count)."""
    if now - at_stage_since(con, u) < timedelta(days=rule["days"]):
        return False
    since = (now - timedelta(days=rule["days"])).date().isoformat()
    if rule["key"] == "slow_verify":
        old = stamp(now - timedelta(days=rule["days"]))
        return bool(con.execute("SELECT 1 FROM step_progress p JOIN users x ON x.id=p.user_id WHERE x.leader_id=? "
                                "AND p.status='submitted' AND p.submitted_at<? LIMIT 1", (u["id"], old)).fetchone())
    if rule["key"] == "away":
        return bool(u["last_seen"]) and parse(u["last_seen"]) < now - timedelta(days=rule["days"])
    q = "SELECT COALESCE(SUM(amount),0) FROM growth_logs WHERE user_id=? AND log_date>?"
    args = [u["id"], since]
    if rule["activity"]:
        q += " AND activity=?"
        args.append(rule["activity"])
    return con.execute(q, args).fetchone()[0] < rule["min"]


def raise_alert(con, u, rule, level, leader_id, text):
    con.execute("INSERT INTO alerts(user_id,rule,level,leader_id,text,created_at) VALUES(?,?,?,?,?,?)",
                (u["id"], rule["key"], level, leader_id, text, db.now()))
    if level == "leader" and leader_id:
        db.notify(con, leader_id, f"Care alert: {text}. Please reach out, then mark it handled in Care.", "#care")
    else:
        for (pid,) in con.execute("SELECT id FROM users WHERE role='pastor'"):
            db.notify(con, pid, f"Care alert: {text}.", "#care")


def rules_for(con, u, keys):
    """The care rules for one person. With leader-based convenience on, "silent" means a few days with no Growth Plan entry."""
    out = []
    for r in (LEADER_RULES if u["role"] == "leader" else DISCIPLE_RULES):
        if r.get("activity") and r["activity"] not in keys:
            continue
        if r["key"] == "silent" and follow.mode(con):
            days = follow.rules(con)["plan_days"]
            r = {**r, "days": days, "text": f"hasn't submitted their Growth Plan for {days} days"}
        out.append(r)
    return out


def watch(con, now):
    for u in con.execute(f"SELECT * FROM users WHERE role IN {db.GROWTH_ROLES} AND status='active'").fetchall():
        keys = {a["key"] for a in db.plan(con, u["role"])}
        # A rule about an activity that isn't in this person's plan (e.g. a leaders' plan without Bible study) doesn't apply.
        rules = rules_for(con, u, keys)
        open_rules = {r["rule"] for r in con.execute(
            "SELECT rule FROM alerts WHERE user_id=? AND status IN ('open','escalated')", (u["id"],))}
        for rule in rules:
            bad = broken(con, u, rule, now)
            if bad and rule["key"] not in open_rules:
                if u["role"] in db.DISCIPLE_PLAN_ROLES and u["leader_id"]:
                    raise_alert(con, u, rule, "leader", u["leader_id"], f"{u['name']} {rule['text']}")
                    if rule["key"] == "silent" and follow.mode(con):   # a disciple who isn't growing is a red flag for the pastors too
                        follow.notify_pastors(con, f"🔴 {u['name']} is not growing: {rule['text']}.", f"#person/{u['id']}", exclude=(u["leader_id"],))
                else:   # leaders (looked after by every pastor), and disciples without a mentor, go to all the pastors
                    who = "Leader " if u["role"] == "leader" else ""
                    raise_alert(con, u, rule, "pastor", None, f"{who}{u['name']} {rule['text']}")
            elif not bad and rule["key"] in open_rules:   # it got better: close it quietly
                con.execute("UPDATE alerts SET status='resolved', handled_at=? WHERE user_id=? AND rule=? AND status IN ('open','escalated')",
                            (db.now(), u["id"], rule["key"]))

    # A leader who didn't respond to a disciple's alert: the pastors are told about both of them.
    late = stamp(now - timedelta(hours=ESCALATE_AFTER_HOURS))
    for a in con.execute("SELECT a.*, u.name, l.name leader_name FROM alerts a JOIN users u ON u.id=a.user_id "
                         "LEFT JOIN users l ON l.id=a.leader_id WHERE a.level='leader' AND a.status='open' AND a.created_at<?",
                         (late,)).fetchall():
        con.execute("UPDATE alerts SET status='escalated', escalated_at=? WHERE id=?", (db.now(), a["id"]))
        msg = (f"{a['leader_name'] or 'The mentor'} hasn't responded in {ESCALATE_AFTER_HOURS} hours: {a['text']}. "
               f"Please check on both {a['name']} and {a['leader_name'] or 'their mentor'}.")
        for p in con.execute("SELECT id, email FROM users WHERE role='pastor'").fetchall():
            db.notify(con, p["id"], "Escalated: " + msg, "#care")
            mailer.send(con, p["email"], f"Care alert escalated: {a['name']}", mailer.layout("A care alert was escalated", mailer.paragraphs(msg)))


# ---------------------------------------------------------------- celebrating growth

PRAYER_MILESTONES = [10, 25, 50, 100, 250, 500, 1000]   # hours of prayer since joining
RECORD_MIN_HOURS = 5   # a week only counts as a record once it reaches the weekly target


def hours(n):
    return f"{n:g} hour{'' if n == 1 else 's'}"


def cheer(con, u, kind, value, week, text):
    """Record it once, and tell the person, their mentor and the pastors."""
    con.execute("INSERT INTO milestones(user_id,kind,value,week_start,text,created_at) VALUES(?,?,?,?,?,?)",
                (u["id"], kind, value, week, text, db.now()))
    db.notify(con, u["id"], "🎉 " + text.replace(u["name"], "You", 1), "#growth")
    told = {u["id"]}
    for (pid,) in [(u["leader_id"],)] + con.execute("SELECT id FROM users WHERE role='pastor'").fetchall():
        if pid and pid not in told:
            db.notify(con, pid, "🎉 " + text, f"#person/{u['id']}")
            told.add(pid)


def celebrate(con, user_id):
    """Called after someone logs prayer: milestones since joining, a personal best week, a new movement record."""
    u = con.execute("SELECT * FROM users WHERE id=?", (user_id,)).fetchone()
    total = con.execute("SELECT COALESCE(SUM(amount),0) FROM growth_logs WHERE user_id=? AND activity='prayer'", (user_id,)).fetchone()[0]
    reached = {r[0] for r in con.execute("SELECT value FROM milestones WHERE user_id=? AND kind='hours'", (user_id,))}
    for m in PRAYER_MILESTONES:
        if total >= m and m not in reached:
            cheer(con, u, "hours", m, None, f"{u['name']} has prayed {hours(m)} since joining CIM Lasustech")

    week = db.week_start()
    this = con.execute("SELECT COALESCE(SUM(amount),0) FROM growth_logs WHERE user_id=? AND activity='prayer' AND week_start=?",
                       (user_id, week)).fetchone()[0]
    if this < RECORD_MIN_HOURS:
        return
    best_before = con.execute("SELECT MAX(t) FROM (SELECT SUM(amount) t FROM growth_logs WHERE user_id=? AND activity='prayer' "
                              "AND week_start<>? GROUP BY week_start)", (user_id, week)).fetchone()[0] or 0
    already = con.execute("SELECT MAX(value) FROM milestones WHERE user_id=? AND kind='best_week' AND week_start=?", (user_id, week)).fetchone()[0] or 0
    if this > best_before and this > already:
        con.execute("DELETE FROM milestones WHERE user_id=? AND kind='best_week' AND week_start=?", (user_id, week))   # one per week, the latest
        cheer(con, u, "best_week", this, week, f"{u['name']} set a personal record: {hours(this)} of prayer this week")

    record = con.execute("SELECT MAX(t) FROM (SELECT SUM(amount) t FROM growth_logs WHERE activity='prayer' "
                         "AND NOT (user_id=? AND week_start=?) GROUP BY user_id, week_start)", (user_id, week)).fetchone()[0] or 0
    held = con.execute("SELECT MAX(value) FROM milestones WHERE kind='record_week'").fetchone()[0] or 0
    if this > record and this > held:
        cheer(con, u, "record_week", this, week, f"New CIM Lasustech record: {u['name']} prayed {hours(this)} in one week")


def thriving(con, ids, week):
    """People who met every Growth Plan target this week, best first (shown in green)."""
    out = []
    for u in con.execute(f"SELECT * FROM users WHERE id IN ({','.join(str(int(i)) for i in ids) or '-1'}) "
                         f"AND role IN {db.GROWTH_ROLES}").fetchall():
        totals = {r[0]: r[1] for r in con.execute(
            "SELECT activity, SUM(amount) FROM growth_logs WHERE user_id=? AND week_start=? GROUP BY activity", (u["id"], week))}
        parts = [min(1, (totals.get(a["key"], 0) or 0) / a["target"]) for a in db.plan(con, u["role"])]
        score = round(100 * sum(parts) / len(parts))
        if score >= 80:
            out.append({"id": u["id"], "name": u["name"], "role": u["role"], "department": u["department"], "score": score,
                        "prayer": round(totals.get("prayer", 0) or 0, 1)})
    return sorted(out, key=lambda x: (-x["score"], -x["prayer"]))


def audience(con, program):
    roles = ("disciple", "leader", "pastor") if program["audience"] == "disciples" else tuple(db.ROLES)
    return con.execute(f"SELECT id, email, name FROM users WHERE status='active' AND role IN ({','.join('?' * len(roles))})", roles).fetchall()


def announce(con, program, text, subject, email=True):
    if program["telegram"]:
        telegram.send(con, "programs", text)
    for p in audience(con, program):
        db.notify(con, p["id"], text, "#programs")
        if email and program["email"]:
            body = mailer.paragraphs(text + ("\n" + program["description"] if program["description"] else ""))
            mailer.send(con, p["email"], subject, mailer.layout(program["title"], body))


def when_words(start, now):
    days = (start.date() - now.date()).days
    clock = start.strftime("%I:%M %p").lstrip("0")
    if days == 0:
        return f"today at {clock}"
    if days == 1:
        return f"tomorrow at {clock}"
    return f"on {start.strftime('%A %d %B')} at {clock}"


def reminders(con, now):
    for p in con.execute("SELECT * FROM programs WHERE status='scheduled'").fetchall():
        start = parse(p["starts_at"])
        if start < now - timedelta(hours=1):
            continue
        sent = set(json.loads(p["reminders_sent"] or "[]"))
        due = [h for h in json.loads(p["reminders"] or "[]") if h not in sent and now >= start - timedelta(hours=h)]
        if not due:
            continue
        # Several due at once (e.g. a program created at short notice): one reminder, not three.
        where = f" · {p['location']}" if p["location"] else ""
        announce(con, p, f"Reminder: {p['title']} is {when_words(start, now)}{where}.", f"Reminder: {p['title']}")
        sent.update(h for h in json.loads(p["reminders"]) if now >= start - timedelta(hours=h))
        con.execute("UPDATE programs SET reminders_sent=? WHERE id=?", (json.dumps(sorted(sent)), p["id"]))


def task_due(t):
    """When a Schedule item is due: its time, or the end of the day when it has none."""
    return datetime.strptime(f"{t['due_date']} {t['due_time'] or '23:59'}", "%Y-%m-%d %H:%M")


def task_words(t, now):
    due = task_due(t)
    if not t["due_time"]:
        days = (due.date() - now.date()).days
        return "today" if days == 0 else "tomorrow" if days == 1 else f"on {due.strftime('%A %d %B')}"
    return when_words(due, now)


def task_people(con, t):
    """Who hears about a Schedule item: the person it's for, and whoever planned it."""
    return media.task_audience(con, t)


def task_reminders(con, now):
    """Schedule reminders (to the people, their phones and the Telegram group), and one notice when something goes overdue."""
    for t in con.execute("SELECT * FROM tasks WHERE status='scheduled'").fetchall():
        due = task_due(t)
        chat = "media" if t["kind"] == "shoot" else "leaders"
        what = "Shoot" if t["kind"] == "shoot" else "Task"
        names = {r["id"]: r["name"] for r in con.execute("SELECT id, name FROM users")}
        who = {"name": media.task_who(con, t, names)} if media.task_who(con, t, names) else None
        link = f"#schedule/{t['due_date']}"
        if now > due:
            if not t["overdue_sent"]:
                text = f"Overdue: {t['title']} ({what.lower()}, due {due.strftime('%a %d %b')}). Mark it done in Schedule, or move it."
                for uid in task_people(con, t):
                    db.notify(con, uid, text, link)
                telegram.send(con, chat, f"⚠️ {text}" + (f" · {who['name']}" if who else ""))
                con.execute("UPDATE tasks SET overdue_sent=1 WHERE id=?", (t["id"],))
            continue
        sent = set(json.loads(t["reminders_sent"] or "[]"))
        hours = json.loads(t["reminders"] or "[]")
        if not [h for h in hours if h not in sent and now >= due - timedelta(hours=h)]:
            continue
        text = f"Reminder: {t['title']} is {task_words(t, now)}."
        for uid in task_people(con, t):
            db.notify(con, uid, text, link)
        telegram.send(con, chat, f"⏰ {what}: {t['title']}, {task_words(t, now)}" + (f" · {who['name']}" if who else "")
                      + (f"\n{t['notes']}" if t["notes"] else ""))
        sent.update(h for h in hours if now >= due - timedelta(hours=h))
        con.execute("UPDATE tasks SET reminders_sent=? WHERE id=?", (json.dumps(sorted(sent)), t["id"]))


def run(con, force=False, every=EVERY_MINUTES):
    now = db.now_dt()
    last = db.get_setting(con, "care_last_run")
    if not force and last and parse(last) > now - timedelta(minutes=every):
        return False
    db.set_setting(con, "care_last_run", stamp(now))
    watch(con, now)
    reminders(con, now)
    task_reminders(con, now)
    follow.run(con, now)
    media.run(con, now)
    return True
