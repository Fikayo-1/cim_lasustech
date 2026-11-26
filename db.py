"""SQLite storage for CIM Lasustech: people, roles, the Pathway, the Growth Plan, the covenant and the outbox."""
import json
import os
import secrets
import sqlite3
from datetime import date, datetime, timedelta, timezone

from werkzeug.security import generate_password_hash

BASE = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.environ.get("CIM_DB", os.path.join(BASE, "data", "cim.db"))

# The roles, highest first: Pastor, Leader, Sub-team Leader, Disciple, Member, then Community People.
# Everyone who signs up is a Member. Only a mentor puts someone among the Community People.
# A Sub-team Leader keeps the disciples' Growth Plan and is tracked by their leader like a disciple, and some people
# are accountable to them (users.sub_id). Nobody makes one by hand: it takes finishing the "subleader" journey.
ROLES = ["guest", "community", "member", "disciple", "subleader", "leader", "pastor"]
ROLE_INFO = {
    "guest":     {"label": "Guest"},
    "community": {"label": "Community People"},
    "member":    {"label": "Member"},
    "disciple":  {"label": "Disciple"},
    "subleader": {"label": "Sub-team Leader"},
    "leader":    {"label": "Leader"},
    "pastor":    {"label": "Pastor"},
}
SHOWN_ROLES = ("disciple", "subleader", "leader", "pastor")   # only these see their own role; Members and Community People don't

# The Growth Plan. Targets are per week (Monday to Friday). Placeholders until the real activity list arrives.
ACTIVITIES = [
    {"key": "prayer",      "label": "Prayer hours",       "unit": "hours",    "target": 5, "step": 0.5, "hint": "1 hour a day, Monday to Friday"},
    {"key": "bible",       "label": "Bible study",        "unit": "sessions", "target": 3, "step": 1,   "hint": "Personal or group study sessions"},
    {"key": "podcast",     "label": "Disciples' podcast", "unit": "episodes", "target": 2, "step": 1,   "hint": "This week's disciples' podcast episodes"},
    {"key": "pauline",     "label": "Pauline prayer",     "unit": "sessions", "target": 5, "step": 1,   "hint": "Pray along with the Pauline prayer audio"},
    {"key": "empowerment", "label": "Empowerment hour",   "unit": "hours",    "target": 1, "step": 0.5, "hint": "The weekly empowerment hour"},
]
ACTIVITY_KEYS = {a["key"]: a for a in ACTIVITIES}
# Who keeps a Growth Plan: Disciples and Sub-team Leaders keep the plan above, Leaders keep their own (LEADER_PLAN, editable in the dashboard).
# Pastors, Members and Community People don't keep one and aren't tracked.
GROWTH_ROLES = ("disciple", "subleader", "leader")
DISCIPLE_PLAN_ROLES = ("disciple", "subleader")   # keep the disciples' plan and are watched like disciples
DISCIPLE_UP = ("disciple", "subleader", "leader", "pastor")   # who a "disciples and leaders" program is for

# The leaders' Growth Plan until it's edited in the dashboard (saved in the "leader_plan" setting).
# Prayer stays in it: the care watch and the prayer milestones count it.
LEADER_PLAN = [dict(a) for a in ACTIVITIES]


def plan(con, role):
    """The Growth Plan activities for a role: the leaders' own plan, or the disciples' plan."""
    if role == "leader":
        return get_setting(con, "leader_plan") or [dict(a) for a in LEADER_PLAN]
    return [dict(a) for a in ACTIVITIES]

# The Discipleship Pathway, taken in order. "for": the roles who take a journey; "to": the role it leads to;
# "after": the journey that must be finished first. kind decides how a step is completed.
PATHWAY = {
    # Every new Member starts here (and Community People take it to become Members again).
    "member": {
        "title": "The Spiritual Growth Journey", "subtitle": "Your membership journey", "for": ("community", "member"), "to": "member",
        "steps": [
            {"key": "m_launchpad", "kind": "video",    "title": "The Launchpad",              "desc": "Where your spiritual growth journey begins.", "minutes": 10},
            {"key": "m_video_1",   "kind": "video",    "title": "Who we are, what we do",     "desc": "Learn about the community you're joining: who we are and what we do.", "minutes": 8},
            {"key": "m_video_2",   "kind": "video",    "title": "How you'll grow here",       "desc": "Your discipleship: your mentor, the Growth Plan and the weekly rhythms.", "minutes": 10},
            {"key": "m_covenant",  "kind": "covenant", "title": "Sign the membership covenant", "desc": "We email you the covenant. Read it, sign it and accept it from your inbox."},
            {"key": "m_mentor",    "kind": "meeting",  "title": "Meet your mentor",           "desc": "Have your first one-on-one with the leader assigned to you."},
        ],
    },
    "disciple": {
        "title": "Become a Disciple", "subtitle": "For Members ready to be commissioned", "for": ("member",), "to": "disciple", "after": "member",
        "steps": [
            {"key": "d_video_1", "kind": "video",   "title": "The cost and the call",       "desc": "What a disciple gives and what a disciple receives.", "minutes": 15},
            {"key": "d_video_2", "kind": "video",   "title": "Your Growth Plan",             "desc": "Prayer, the Word, the podcast, Pauline prayer and the empowerment hour: the plan you keep as a disciple.", "minutes": 10},
            {"key": "d_commission", "kind": "meeting", "title": "Commissioning",           "desc": "Your leader commissions you as a disciple of CIM Lasustech."},
        ],
    },
    # The criteria for leading others. Placeholders: the names and descriptions are editable in Names & wording.
    "subleader": {
        "title": "Become a Sub-team Leader", "subtitle": "For Disciples ready to lead others", "for": ("disciple",), "to": "subleader", "after": "disciple",
        "steps": [
            {"key": "s_video_1", "kind": "video", "title": "Leading others well", "desc": "What it means to have people accountable to you.", "minutes": 12},
            {"key": "s_faithful", "kind": "meeting", "title": "A faithful Growth Plan", "desc": "Keep your Growth Plan faithfully. Your leader confirms you're ready."},
            {"key": "s_commission", "kind": "meeting", "title": "Commissioning", "desc": "Your leader commissions you as a sub-team leader."},
        ],
    },
}
STEP_INDEX = {s["key"]: (track, s) for track, t in PATHWAY.items() for s in t["steps"]}

# Names leaders can change in the dashboard (Names & wording). Keys of PATHWAY stay fixed; only the words change.
DEFAULT_NAMES = {"pathway": "Discipleship Pathway", "heart": "How's your heart?"}


def names(con):
    saved = get_setting(con, "names", {}) or {}
    return {k: (saved.get(k) or v) for k, v in DEFAULT_NAMES.items()}


def pathway(con):
    """PATHWAY with the titles and descriptions leaders have renamed."""
    import copy
    text = get_setting(con, "pathway_text", {}) or {}
    p = copy.deepcopy(PATHWAY)
    for key, t in p.items():
        for f in ("title", "subtitle"):
            t[f] = (text.get("track:" + key) or {}).get(f) or t[f]
        for s in t["steps"]:
            for f in ("title", "desc"):
                s[f] = (text.get(s["key"]) or {}).get(f) or s[f]
    return p


def step_title(con, key):
    for t in pathway(con).values():
        for s in t["steps"]:
            if s["key"] == key:
                return s["title"]
    return key

# "How's your heart?": videos picked by how a student feels right now. Pastors add the video links in Settings.
FEELINGS = [
    {"key": "down",     "question": "Feeling down?",                      "label": "Down or depressed",   "line": "When the heaviness won't lift."},
    {"key": "anxious",  "question": "Can't stop overthinking?",           "label": "Anxious or worried",  "line": "For the mind that won't switch off."},
    {"key": "lonely",   "question": "Feeling alone on campus?",           "label": "Lonely",              "line": "You're more seen than you think."},
    {"key": "far",      "question": "Feeling far from God?",              "label": "Far from God",        "line": "The way back is shorter than you fear."},
    {"key": "exams",    "question": "Exams got you scared?",              "label": "Academic pressure",   "line": "Peace for test season, and wisdom to study."},
    {"key": "purpose",  "question": "Don't know what to do with your life?", "label": "Lost or confused", "line": "Purpose, direction and the next step."},
    {"key": "struggle", "question": "Fighting something in secret?",      "label": "Struggling in secret", "line": "Freedom starts with the truth."},
    {"key": "tired",    "question": "No strength to keep going?",         "label": "Tired or unmotivated", "line": "Strength for the weary."},
]
FEELING_KEYS = {f["key"]: f for f in FEELINGS}

COVENANT_TEXT ="""By accepting this covenant, I commit to become a CIM disciple who gives my time and my effort to the work of God on this campus.

I commit to attend sessions faithfully, and to let my leaders know when I cannot.

I commit to my discipleship process: the Growth Plan, prayer, the study of the Word, and the rhythms of this community.

I commit to allow myself to be trained and mentored by the mentor assigned to me, and to receive correction with humility.

I commit to be faithful with everything I have been given, and to steward it faithfully to others, so that those I reach will also reach others.

(Placeholder wording. The final covenant will replace this text.)"""


def connect():
    os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)
    con = sqlite3.connect(DB_PATH, detect_types=0)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys = ON")
    return con


SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  name TEXT NOT NULL,
  email TEXT NOT NULL UNIQUE,
  password_hash TEXT NOT NULL,
  phone TEXT DEFAULT '',
  gender TEXT DEFAULT '',
  college TEXT DEFAULT '',
  department TEXT DEFAULT '',
  level TEXT DEFAULT '',
  session_joined TEXT DEFAULT '',
  grad_session TEXT DEFAULT '',
  school_status TEXT DEFAULT 'auto',
  role TEXT NOT NULL DEFAULT 'member',
  title TEXT DEFAULT '',
  position TEXT DEFAULT '',
  leader_id INTEGER REFERENCES users(id) ON DELETE SET NULL,
  assigned_at TEXT,
  photo TEXT DEFAULT '',
  bio TEXT DEFAULT '',
  created_at TEXT NOT NULL,
  last_seen TEXT
);
CREATE TABLE IF NOT EXISTS step_progress (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  step_key TEXT NOT NULL,
  status TEXT NOT NULL,              -- submitted | verified | rejected
  submitted_at TEXT,
  verified_by INTEGER REFERENCES users(id) ON DELETE SET NULL,
  verified_at TEXT,
  note TEXT DEFAULT '',
  UNIQUE(user_id, step_key)
);
CREATE TABLE IF NOT EXISTS covenants (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  token TEXT NOT NULL UNIQUE,
  sent_at TEXT NOT NULL,
  accepted_at TEXT,
  signature TEXT DEFAULT ''
);
CREATE TABLE IF NOT EXISTS growth_logs (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  activity TEXT NOT NULL,
  amount REAL NOT NULL,
  log_date TEXT NOT NULL,
  week_start TEXT NOT NULL,
  note TEXT DEFAULT '',
  created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS growth_user_week ON growth_logs(user_id, week_start);
CREATE INDEX IF NOT EXISTS growth_activity_week ON growth_logs(activity, week_start);
CREATE INDEX IF NOT EXISTS growth_week ON growth_logs(week_start);
CREATE TABLE IF NOT EXISTS role_changes (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  from_role TEXT, to_role TEXT, by_user INTEGER, reason TEXT DEFAULT '', created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS assignments (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  leader_id INTEGER REFERENCES users(id) ON DELETE SET NULL,
  reason TEXT DEFAULT '', by_user INTEGER, created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS notifications (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  text TEXT NOT NULL, link TEXT DEFAULT '', is_read INTEGER DEFAULT 0, created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS outbox (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  to_email TEXT NOT NULL, subject TEXT NOT NULL, html TEXT NOT NULL,
  delivered INTEGER DEFAULT 0, error TEXT DEFAULT '', created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS alerts (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,       -- the person the alert is about
  rule TEXT NOT NULL,
  level TEXT NOT NULL,                  -- leader: for their mentor to act on | pastor: for the pastors
  leader_id INTEGER REFERENCES users(id) ON DELETE SET NULL,             -- the mentor who should respond (disciple alerts)
  text TEXT NOT NULL,
  status TEXT NOT NULL DEFAULT 'open',  -- open | escalated | handled | resolved (the problem went away)
  created_at TEXT NOT NULL, escalated_at TEXT, handled_at TEXT,
  handled_by INTEGER REFERENCES users(id) ON DELETE SET NULL, note TEXT DEFAULT ''
);
CREATE TABLE IF NOT EXISTS programs (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  title TEXT NOT NULL, description TEXT DEFAULT '',
  starts_at TEXT NOT NULL,              -- "YYYY-MM-DD HH:MM", Nigerian time
  minutes INTEGER DEFAULT 90,
  location TEXT DEFAULT '', link TEXT DEFAULT '',
  audience TEXT NOT NULL DEFAULT 'disciples',   -- disciples (disciples, leaders, pastors) | everyone
  reminders TEXT NOT NULL DEFAULT '[168, 24, 1]',   -- hours before the start
  reminders_sent TEXT NOT NULL DEFAULT '[]',
  email INTEGER DEFAULT 1,
  status TEXT NOT NULL DEFAULT 'scheduled',     -- scheduled | live | ended
  went_live_at TEXT,
  created_by INTEGER REFERENCES users(id) ON DELETE SET NULL, created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS milestones (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  kind TEXT NOT NULL,                   -- hours (prayer since joining) | best_week (personal record) | record_week (the movement's record)
  value REAL NOT NULL, week_start TEXT, text TEXT NOT NULL, created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS push_subs (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  endpoint TEXT NOT NULL UNIQUE, p256dh TEXT NOT NULL, auth TEXT NOT NULL,
  device TEXT DEFAULT '', created_at TEXT NOT NULL, last_ok TEXT
);
CREATE TABLE IF NOT EXISTS attendance (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  program_id INTEGER NOT NULL REFERENCES programs(id) ON DELETE CASCADE,
  user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  method TEXT NOT NULL,                 -- self (checked in) | leader (marked by a leader)
  marked_by INTEGER REFERENCES users(id) ON DELETE SET NULL,
  created_at TEXT NOT NULL,
  UNIQUE(program_id, user_id)
);
CREATE TABLE IF NOT EXISTS tasks (        -- the shared calendar (Schedule): leaders' tasks and the media team's shoots
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  title TEXT NOT NULL, notes TEXT DEFAULT '',
  kind TEXT NOT NULL DEFAULT 'task',      -- task | shoot (a media team content shoot)
  due_date TEXT NOT NULL,                 -- "YYYY-MM-DD"
  due_time TEXT DEFAULT '',               -- "HH:MM", or empty for "any time that day"
  assignee_id INTEGER REFERENCES users(id) ON DELETE SET NULL,
  status TEXT NOT NULL DEFAULT 'scheduled',   -- scheduled | done
  reminders TEXT NOT NULL DEFAULT '[24]', -- hours before it's due
  reminders_sent TEXT NOT NULL DEFAULT '[]',
  overdue_sent INTEGER DEFAULT 0,
  idea_id INTEGER,
  done_at TEXT, done_by INTEGER REFERENCES users(id) ON DELETE SET NULL,
  created_by INTEGER REFERENCES users(id) ON DELETE SET NULL, created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS ideas (        -- content ideas the media team (and leaders) drop for later
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  text TEXT NOT NULL,
  user_id INTEGER REFERENCES users(id) ON DELETE SET NULL,
  status TEXT NOT NULL DEFAULT 'new',     -- new | planned (a shoot is scheduled for it)
  created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS visits (            -- a leader's personal visit calendar: nobody else sees these rows
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  leader_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  person_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  visit_date TEXT NOT NULL,
  start_time TEXT DEFAULT '',
  end_time TEXT DEFAULT '',
  notes TEXT DEFAULT '',
  status TEXT NOT NULL DEFAULT 'scheduled',   -- scheduled | done
  reminders TEXT NOT NULL DEFAULT '[24, 1]',
  reminders_sent TEXT NOT NULL DEFAULT '[]',
  overdue_sent INTEGER DEFAULT 0,
  done_at TEXT,
  created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS level_moves (        -- every move along the follow-up path
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  from_level TEXT,
  to_level TEXT NOT NULL,
  by_user INTEGER,
  reason TEXT DEFAULT '',
  created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS person_notes (        -- a leader's private note on one person: only its author can ever read it
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  person_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  author_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  body TEXT NOT NULL DEFAULT '',
  updated_at TEXT NOT NULL,
  UNIQUE(person_id, author_id)
);
CREATE TABLE IF NOT EXISTS program_skips (       -- one occurrence of a recurring program that was deleted: don't make it again
  series_id INTEGER NOT NULL, day TEXT NOT NULL, PRIMARY KEY (series_id, day)
);
CREATE TABLE IF NOT EXISTS task_assignees (      -- a task or shoot can be for several people
  task_id INTEGER NOT NULL REFERENCES tasks(id) ON DELETE CASCADE,
  user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  PRIMARY KEY (task_id, user_id)
);
CREATE TABLE IF NOT EXISTS duty_types (          -- the media team's list of duties for programs (editable)
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  name TEXT NOT NULL,
  applies TEXT NOT NULL DEFAULT 'both',          -- physical | online | both: which programs need it
  minutes_before INTEGER DEFAULT 0,              -- starts this long before the program (waiting room audio), 0 = no set time
  sort INTEGER DEFAULT 0,
  active INTEGER DEFAULT 1
);
CREATE TABLE IF NOT EXISTS program_duties (      -- one duty on one program, with its people
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  program_id INTEGER NOT NULL REFERENCES programs(id) ON DELETE CASCADE,
  type_id INTEGER REFERENCES duty_types(id) ON DELETE SET NULL,   -- empty: a duty added for this program only
  name TEXT NOT NULL,
  notes TEXT DEFAULT '',
  everyone INTEGER DEFAULT 0,                    -- the whole media team
  hidden INTEGER DEFAULT 0,                      -- taken off this program (not needed this time)
  minutes_before INTEGER DEFAULT 0,
  created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS duty_assignees (
  duty_id INTEGER NOT NULL REFERENCES program_duties(id) ON DELETE CASCADE,
  user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  PRIMARY KEY (duty_id, user_id)
);
"""

# Everything runs on Nigerian time (WAT, UTC+1, no daylight saving), whatever the server's own clock zone is.
WAT = timezone(timedelta(hours=int(os.environ.get("CIM_UTC_OFFSET", "1"))))


def now():
    return datetime.now(WAT).strftime("%Y-%m-%d %H:%M:%S")


def now_dt():
    return datetime.now(WAT).replace(tzinfo=None)


def today():
    return now_dt().date()


def week_start(d=None):
    d = d or today()
    if isinstance(d, str):
        d = date.fromisoformat(d)
    return (d - timedelta(days=d.weekday())).isoformat()


def current_session(on=None):
    """Academic sessions start in September: Oct 2026 is the 2026/2027 session."""
    t = on or today()
    y = t.year if t.month >= 9 else t.year - 1
    return f"{y}/{y + 1}"


def school_status(u):
    if u["school_status"] in ("in_school", "graduated", "left"):
        return u["school_status"]
    grad = u["grad_session"] or ""
    try:
        grad_end = int(grad.split("/")[1])
        cur_start = int(current_session().split("/")[0])
        return "graduated" if grad_end <= cur_start else "in_school"
    except (IndexError, ValueError):
        return "in_school"


def add_note(con, author_id, person_id, text):
    """Add one dated line to an author's private note on a person (visit reviews land here)."""
    row = con.execute("SELECT body FROM person_notes WHERE person_id=? AND author_id=?", (person_id, author_id)).fetchone()
    line = f"{today().strftime('%d %b %Y')} · {text}"
    body = ((row["body"] + "\n") if row and row["body"] else "") + line
    con.execute("INSERT INTO person_notes(person_id,author_id,body,updated_at) VALUES(?,?,?,?) "
                "ON CONFLICT(person_id,author_id) DO UPDATE SET body=excluded.body, updated_at=excluded.updated_at",
                (person_id, author_id, body[:6000], now()))


def get_setting(con, key, default=None):
    row = con.execute("SELECT value FROM settings WHERE key=?", (key,)).fetchone()
    return json.loads(row["value"]) if row else default


def set_setting(con, key, value):
    con.execute("INSERT INTO settings(key,value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                (key, json.dumps(value)))


def colleges():
    with open(os.path.join(BASE, "data", "colleges.json"), encoding="utf-8") as f:
        return json.load(f)


def college_of(department):
    for c in colleges():
        if department in c["departments"]:
            return c["name"]
    return ""


def notify(con, user_id, text, link=""):
    """An in-app notification; pushes.flush sends it to the person's phones too."""
    con.execute("INSERT INTO notifications(user_id,text,link,pushed,created_at) VALUES(?,?,?,0,?)", (user_id, text, link, now()))


def leader_loads(con):
    return {r["leader_id"]: r["n"] for r in con.execute(
        "SELECT leader_id, COUNT(*) n FROM users WHERE leader_id IS NOT NULL GROUP BY leader_id")}


def assign_leaders(con):
    """Leaders aren't assigned to one pastor: every pastor looks after every leader (their alerts, celebrations and
    requests go to all the pastors, and any pastor can act on any leader). So a leader has no single mentor."""
    con.execute("UPDATE users SET leader_id=NULL, sub_id=NULL WHERE role='leader' AND leader_id IS NOT NULL")


def auto_assign(con, user_id, by_user=None):
    """Match a person to a leader: same department first, then same college, then anyone; the least busy wins."""
    u = con.execute("SELECT * FROM users WHERE id=?", (user_id,)).fetchone()
    if u["role"] == "leader":
        return None   # leaders are looked after by all the pastors together
    leaders = [l for l in con.execute("SELECT * FROM users WHERE role='leader' AND id<>?", (user_id,))]
    if not leaders:
        leaders = list(con.execute("SELECT * FROM users WHERE role='pastor' AND id<>?", (user_id,)))
    if not leaders:
        return None
    loads = leader_loads(con)
    pick, reason = None, ""
    for test, why in (
        (lambda l: u["department"] and l["department"] == u["department"], f"Same department ({u['department']})"),
        (lambda l: u["college"] and l["college"] == u["college"], f"Same college ({u['college']})"),
        (lambda l: True, "Nearest available leader"),
    ):
        pool = [l for l in leaders if test(l)]
        if pool:
            pick = min(pool, key=lambda l: (loads.get(l["id"], 0), l["id"]))
            reason = why
            break
    con.execute("UPDATE users SET leader_id=?, assigned_at=? WHERE id=?", (pick["id"], now(), user_id))
    con.execute("INSERT INTO assignments(user_id,leader_id,reason,by_user,created_at) VALUES(?,?,?,?,?)",
                (user_id, pick["id"], reason, by_user, now()))
    if u["status"] == "pending":
        notify(con, pick["id"], f"{u['name']} signed up and is waiting for you to confirm them. {reason}.", "#signups")
    else:
        notify(con, pick["id"], f"{u['name']} was assigned to you. {reason}.", f"#person/{user_id}")
    return pick, reason


def init(demo=False):
    """Create the tables. Demo people (with a shared, published password) are only added in development."""
    con = connect()
    con.executescript(SCHEMA)
    # Columns added after the first release: added in place, so an existing database keeps its data.
    for table, column, definition in [
        ("users", "is_master", "INTEGER DEFAULT 0"),        # the master: the one account that makes and removes pastors
        ("users", "team_name", "TEXT DEFAULT ''"),          # a leader's team; its members are the people assigned to them
        ("users", "attendance_role", "TEXT DEFAULT ''"),    # general: all of CIM Lasustech (set by a pastor) | team: their team (set by the team leader)
        ("attendance", "status", "TEXT DEFAULT 'verified'"),    # pending (checked in themselves) | verified | rejected
        ("attendance", "verified_by", "INTEGER"),
        ("attendance", "verified_at", "TEXT"),
        ("notifications", "pushed", "INTEGER DEFAULT 1"),   # 0: still to send as a push (new rows); existing ones aren't re-sent
        ("users", "status", "TEXT DEFAULT 'active'"),       # pending: signed up, waiting for their leader to confirm them
        ("users", "sub_id", "INTEGER"),                      # the Sub-team Leader this person is accountable to (within their leader's team)
        ("users", "media", "INTEGER DEFAULT 0"),            # on the media team: sees the Schedule, plans shoots, drops ideas
        ("users", "follow_level", "TEXT DEFAULT ''"),       # where they are on the follow-up path (see follow.py); empty: worked out from their role
        ("users", "level_since", "TEXT"),                    # when they reached that level
        ("users", "managed", "INTEGER DEFAULT 0"),           # added by a leader by hand: no sign-in of their own yet
        ("users", "added_by", "INTEGER"),                      # the leader who added them by hand: keeps the right to edit them, even if they move to another mentor
        ("users", "influencer", "INTEGER DEFAULT 0"),        # leads or influences their friends
        ("users", "hoc", "INTEGER DEFAULT 0"),               # an HOC (always counted as an influencer too)
        ("users", "on_platform", "INTEGER DEFAULT 1"),       # has joined this platform (leader-added people start at 0)
        ("users", "on_navigator", "INTEGER DEFAULT 0"),      # has joined the LASUSTECH Navigator app
        ("alerts", "last_nudge", "TEXT"),                    # when the leader or pastors were last reminded about this alert
        ("programs", "telegram", "INTEGER DEFAULT 1"),      # also post its announcements and reminders to the Telegram group
        ("programs", "format", "TEXT DEFAULT ''"),           # physical | online | both (empty: worked out from the location and link)
        ("programs", "repeat_days", "TEXT DEFAULT ''"),      # recurring: the weekdays it repeats on, as a list (0 = Monday); empty: one-off
        ("programs", "series_id", "INTEGER"),                # the first program of a recurring series
        ("programs", "media_reminders", "TEXT DEFAULT '[48, 24]'"),   # hours before: tell the media team
        ("programs", "media_sent", "TEXT DEFAULT '[]'"),
        ("tasks", "everyone", "INTEGER DEFAULT 0"),          # for the whole media team
    ]:
        if column not in [r[1] for r in con.execute(f"PRAGMA table_info({table})")]:
            con.execute(f"ALTER TABLE {table} ADD COLUMN {column} {definition}")
    # Indexes for the busy pages (after the columns above exist): who's in whose team, the bell, the Verify and Care lists.
    for name, on in [("users_leader", "users(leader_id, status)"), ("users_sub", "users(sub_id)"), ("users_role", "users(role, status)"),
                     ("steps_user", "step_progress(user_id, status)"), ("steps_status", "step_progress(status)"),
                     ("notes_user", "notifications(user_id, id)"), ("notes_push", "notifications(pushed)"),
                     ("alerts_user", "alerts(user_id, status)"), ("alerts_status", "alerts(status, level)"),
                     ("attend_program", "attendance(program_id, user_id)"), ("attend_user", "attendance(user_id)"),
                     ("milestones_user", "milestones(user_id, kind)"), ("assign_user", "assignments(user_id)"),
                     ("roles_user", "role_changes(user_id)"), ("push_user", "push_subs(user_id)"),
                     ("visits_leader", "visits(leader_id, visit_date)"), ("visits_person", "visits(person_id, status)"),
                     ("tasks_due", "tasks(due_date, status)"), ("tasks_assignee", "tasks(assignee_id)")]:
        con.execute(f"CREATE INDEX IF NOT EXISTS {name} ON {on}")
    if demo and not get_setting(con, "seeded") and not con.execute("SELECT 1 FROM users").fetchone():
        seed(con)
        set_setting(con, "seeded", True)
    con.execute("UPDATE users SET added_by=leader_id WHERE managed=1 AND added_by IS NULL")   # added by hand before this was recorded
    assign_leaders(con)
    import media
    media.seed_duties(con)
    if get_setting(con, "videos") is None:
        set_setting(con, "videos", {s["key"]: "" for t in PATHWAY.values() for s in t["steps"] if s["kind"] == "video"})
    con.commit()
    con.close()


def seed(con):
    """Demo data so every dashboard has something real to show. Demo passwords are in README.md."""
    import random
    rnd = random.Random(7)
    pw = generate_password_hash(os.environ.get("CIM_DEMO_PASSWORD", "cim-demo-2026"))
    depts = [(c["name"], d) for c in colleges() for d in c["departments"]]

    def add(name, email, role, dept, title="", position="", leader=None, joined="2025/2026", grad="2029/2030",
            days_ago=0, gender=""):
        college = college_of(dept)
        created = (now_dt() - timedelta(days=days_ago)).strftime("%Y-%m-%d %H:%M:%S")
        cur = con.execute(
            "INSERT INTO users(name,email,password_hash,role,department,college,title,position,leader_id,assigned_at,"
            "session_joined,grad_session,created_at,level,gender,phone) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (name, email, pw, role, dept, college, title, position, leader, created if leader else None, joined, grad,
             created, rnd.choice(["100", "200", "300", "400"]), gender, "080" + str(rnd.randint(10000000, 99999999))))
        return cur.lastrowid

    pastor = add("David Richard", "pastor@cim.test", "pastor", "Computer Engineering", "Pastor", "Pastor of CIM Lasustech", days_ago=400)
    con.execute("UPDATE users SET is_master=1 WHERE id=?", (pastor,))
    add("Olukorede Awolaja", "olukorede@cim.test", "pastor", "Chemical Engineering", "Minister", "Pastor of CIM Lasustech", days_ago=390)
    leader_rows = [
        ("Joshua Balogun", "Team Coordinator", "Computer Engineering"),
        ("Jolaade Adejayan", "Team Coordinator", "Architecture"),
        ("Oluwafikayo Oyeleke", "Team Coordinator", "Computing and Information Technology"),
        ("Joseph Adesanwo", "Team Leader", "Civil and Construction Engineering"),
        ("Daniel Fashina", "Team Leader", "Accounting"),
        ("Oluwatofarati Raji", "Team Leader", "Chemistry"),
        ("Olamide Jacob", "Team Leader", "Agricultural Economics & Farm Management"),
    ]
    leaders = []
    for i, (n, pos, d) in enumerate(leader_rows):
        email = "leader@cim.test" if i == 0 else n.split()[0].lower() + "@cim.test"
        leaders.append(add(n, email, "leader", d, "Leader", pos, leader=pastor, days_ago=360 - i * 10))

    first = ["Tobi", "Ada", "Kemi", "Samuel", "Grace", "Femi", "Bola", "Zainab", "Chidi", "Ife", "Seun", "Tolu", "Esther",
             "Ayo", "Mary", "Peter", "Joy", "Kunle", "Ruth", "Dayo", "Funke", "Gbenga", "Hannah", "Wale", "Sola", "Yemi",
             "Bisi", "Tayo", "Nifemi", "Damilola", "Praise", "Favour", "Victor", "Deborah", "Emmanuel", "Precious"]
    last = ["Adeyemi", "Okafor", "Bello", "Ogunleye", "Akande", "Eze", "Lawal", "Adebayo", "Nwosu", "Olatunji", "Salami",
            "Ibrahim", "Afolabi", "Ojo", "Coker"]
    leader_depts = [r[2] for r in leader_rows]
    people = []
    for i in range(48):
        n = f"{first[i % len(first)]} {last[(i * 7) % len(last)]}"
        role = rnd.choices(["community", "member", "disciple"], weights=[1, 6, 3])[0]
        dept = rnd.choice(leader_depts) if rnd.random() < .7 else rnd.choice(depts)[1]
        joined = rnd.choice(["2022/2023", "2023/2024", "2024/2025", "2025/2026", "2026/2027"])
        start = int(joined[:4])
        grad = f"{start + 4}/{start + 5}" if rnd.random() < .85 else f"{start + 3}/{start + 4}"
        uid = add(n, f"{n.split()[0].lower()}.{n.split()[1].lower()}{i}@cim.test", role, dept, joined=joined, grad=grad,
                  days_ago=rnd.randint(3, 300))
        people.append((uid, role))
        auto_assign(con, uid)
    # New sign-ups still waiting for their leader to confirm them.
    for i, (n, d) in enumerate([("Tomiwa Ajayi", leader_depts[0]), ("Blessing Okoro", leader_depts[0]), ("Ibukun Ade", leader_depts[3])]):
        uid = add(n, f"{n.split()[0].lower()}.new{i}@cim.test", "member", d, joined="2026/2027", grad="2030/2031", days_ago=i)
        con.execute("UPDATE users SET status='pending' WHERE id=?", (uid,))
        auto_assign(con, uid)
    con.execute("DELETE FROM notifications")   # the seeding assignments aren't news

    # Pathway progress and Growth Plan history that match each person's stage.
    member_steps = [s["key"] for s in PATHWAY["member"]["steps"]]
    disciple_steps = [s["key"] for s in PATHWAY["disciple"]["steps"]]
    for uid, role in people:
        lid = con.execute("SELECT leader_id FROM users WHERE id=?", (uid,)).fetchone()[0]
        done = member_steps if role == "disciple" or rnd.random() < .4 else member_steps[:rnd.randint(0, 4)]
        if role == "disciple":
            done = done + disciple_steps
        elif role == "member" and len(done) == len(member_steps):
            done = done + disciple_steps[:rnd.randint(0, 2)]
        for j, k in enumerate(done):
            last_one = (j == len(done) - 1) and role != "disciple" and rnd.random() < .5
            st = "submitted" if last_one else "verified"
            con.execute("INSERT INTO step_progress(user_id,step_key,status,submitted_at,verified_by,verified_at) VALUES(?,?,?,?,?,?)",
                        (uid, k, st, now(), None if st == "submitted" else lid, None if st == "submitted" else now()))
            if k == "m_covenant":
                con.execute("INSERT INTO covenants(user_id,token,sent_at,accepted_at,signature) VALUES(?,?,?,?,?)",
                            (uid, secrets.token_urlsafe(24), now(), now(), "signed"))
        if role != "disciple":
            continue
        commitment = rnd.choice([.35, .75, .9, .95])   # some disciples drift, so the care alerts have something to show
        for w in range(10):
            ws = date.fromisoformat(week_start()) - timedelta(weeks=w)
            for a in ACTIVITIES:
                if rnd.random() > commitment:
                    continue
                for day in range(5):
                    if rnd.random() > commitment:
                        continue
                    d = ws + timedelta(days=day)
                    if d > today():
                        continue
                    amt = {"prayer": rnd.choice([0.5, 1, 1, 1.5, 2]), "empowerment": 0.2}.get(a["key"], 1)
                    if a["key"] in ("bible", "podcast") and rnd.random() < .5:
                        continue
                    con.execute("INSERT INTO growth_logs(user_id,activity,amount,log_date,week_start,created_at) VALUES(?,?,?,?,?,?)",
                                (uid, a["key"], amt, d.isoformat(), ws.isoformat(), now()))
    # The leaders keep the Growth Plan too.
    for lid in leaders:
        for w in range(6):
            ws = date.fromisoformat(week_start()) - timedelta(weeks=w)
            for day in range(5):
                d = ws + timedelta(days=day)
                if d <= today():
                    con.execute("INSERT INTO growth_logs(user_id,activity,amount,log_date,week_start,created_at) VALUES(?,?,?,?,?,?)",
                                (lid, "prayer", rnd.choice([1, 1.5, 2]), d.isoformat(), ws.isoformat(), now()))
    # Two Sub-team Leaders in the first leader's team, each with two Members accountable to them.
    first = leaders[0]
    subs = [r[0] for r in con.execute("SELECT id FROM users WHERE role='disciple' AND leader_id=? ORDER BY id LIMIT 2", (first,))]
    members = [r[0] for r in con.execute("SELECT id FROM users WHERE role='member' AND status='active' AND leader_id=? ORDER BY id LIMIT 4", (first,))]
    for i, sid in enumerate(subs):
        con.execute("UPDATE users SET role='subleader' WHERE id=?", (sid,))
        for k in [s["key"] for s in PATHWAY["subleader"]["steps"]]:
            con.execute("INSERT INTO step_progress(user_id,step_key,status,submitted_at,verified_by,verified_at) VALUES(?,?,?,?,?,?)",
                        (sid, k, "verified", now(), first, now()))
        for mid in members[i * 2:i * 2 + 2]:
            con.execute("UPDATE users SET sub_id=? WHERE id=?", (sid, mid))
