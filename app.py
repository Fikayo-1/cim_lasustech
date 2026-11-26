"""CIM Lasustech: the landing page, sign-in, the Pathway, the Growth Plan and the leader and pastor dashboards."""
import json
import os
import re
import secrets
from datetime import date, datetime, timedelta
from functools import wraps

import click
from flask import Flask, abort, g, jsonify, redirect, render_template, request, send_file, session, url_for
from markupsafe import Markup, escape
from werkzeug.security import check_password_hash, generate_password_hash

import base64
import time

import envfile  # noqa: F401  (loads cim.env first: the modules below read their settings when imported)
import care
import copytext
import db
import follow
import media
import mailer
import pushes
import telegram

app = Flask(__name__)
_key_file = os.path.join(db.BASE, "data", ".secret_key")
if not os.path.exists(_key_file):
    os.makedirs(os.path.dirname(_key_file), exist_ok=True)
    with open(_key_file, "w") as f:
        f.write(secrets.token_hex(32))
app.config.update(
    SECRET_KEY=os.environ.get("CIM_SECRET") or open(_key_file).read().strip(),
    SESSION_COOKIE_SAMESITE="Lax",
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SECURE=os.environ.get("CIM_ENV", "dev") != "dev",   # live sites are https only
    PERMANENT_SESSION_LIFETIME=timedelta(days=30),
    SEND_FILE_MAX_AGE_DEFAULT=60 * 60 * 24 * 7,
)
DEV = os.environ.get("CIM_ENV", "dev") == "dev"
copytext.DEFAULTS["covenant.text"] = db.COVENANT_TEXT
# The feelings and the Growth Plan activities are editable text too.
copytext.GROUPS.append(("How's your heart? feelings", [x for f in db.FEELINGS for x in (
    (f"feel.{f['key']}.question", f"{f['label']}: question", f["question"]),
    (f"feel.{f['key']}.line", f"{f['label']}: line under it", f["line"]))]))
copytext.GROUPS.append(("Growth Plan activities", [x for a in db.ACTIVITIES for x in (
    (f"act.{a['key']}.label", f"{a['label']}: name", a["label"]),
    (f"act.{a['key']}.hint", f"{a['label']}: hint", a["hint"]))]))
for _, items in copytext.GROUPS[-2:]:
    for k, label, d in items:
        copytext.DEFAULTS[k], copytext.LABELS[k] = d, label
# CIM_DEMO=1 adds the demo people on a live server too (for showing the app around); it needs its own password.
DEMO = DEV or os.environ.get("CIM_DEMO") == "1"
if DEMO and not DEV and len(os.environ.get("CIM_DEMO_PASSWORD", "")) < 10:
    raise SystemExit("CIM_DEMO=1 needs CIM_DEMO_PASSWORD (10+ characters) so the demo accounts aren't open to anyone.")
db.init(demo=DEMO)

# Landing-page numbers. Placeholders; the pastor edits them in the dashboard (Settings).
DEFAULT_STATS = {"prospects": 1500, "members": 500, "disciples": 120, "departments": 45}


def rank(role):
    return db.ROLES.index(role) if role in db.ROLES else 0


@app.before_request
def force_https():
    """Live, the login cookie only travels over https, so a sign-in over plain http would silently go nowhere.
    The host's proxy says which one the visitor used. CIM_MOVED_TO sends every visit to the site's new address."""
    moved = os.environ.get("CIM_MOVED_TO", "").rstrip("/")
    if moved:
        return redirect(moved + request.full_path.rstrip("?"), code=301)
    if not DEV and request.headers.get("X-Forwarded-Proto", "").lower() == "http":
        return redirect("https://" + request.url.split("://", 1)[1], code=301 if request.method == "GET" else 307)


@app.before_request
def load_user():
    g.con = db.connect()
    g.user = None
    uid = session.get("uid")
    if uid:
        g.user = g.con.execute("SELECT * FROM users WHERE id=? AND status='active'", (uid,)).fetchone()
        if not g.user:
            session.clear()
    # Hosting without cron: the care watch and reminders run at most every 15 minutes, on someone's visit.
    if not request.path.startswith("/static/") and request.path != "/tick" and not app.testing:
        try:
            care.run(g.con)
        except Exception:   # never let the watch break a page
            app.logger.exception("care run failed")


@app.teardown_request
def close_db(exc):
    con = g.pop("con", None)
    if con:
        if exc is None:
            con.commit()
            # New notifications go to people's phones, in the background so nobody waits for the push services.
            if con.execute("SELECT 1 FROM notifications n JOIN push_subs s ON s.user_id=n.user_id WHERE n.pushed=0 LIMIT 1").fetchone():
                # PythonAnywhere doesn't start threads in web apps: CIM_PUSH_INLINE=1 sends them before the response.
                pushes.flush(con) if os.environ.get("CIM_PUSH_INLINE") == "1" else pushes.flush_in_background()
            else:
                con.execute("UPDATE notifications SET pushed=1 WHERE pushed=0")   # nobody to push to
                con.commit()
        con.close()


@app.url_defaults
def static_version(endpoint, values):
    """Static files are cached for a week; the file's change time in the link makes browsers fetch a new copy."""
    if endpoint == "static" and "filename" in values:
        try:
            values["v"] = int(os.stat(os.path.join(app.static_folder, values["filename"])).st_mtime)
        except OSError:
            pass


# ------------------------------------------------------------------ editable text

def copy_saved():
    if "copy" not in g:
        g.copy = db.get_setting(g.con, "copy", {}) or {}
    return g.copy


def copy_fill(**extra):
    stats = db.get_setting(g.con, "stats", DEFAULT_STATS)
    names, path = db.names(g.con), db.pathway(g.con)
    return {"members": "{:,}".format(stats["members"]), "departments": stats["departments"], "pathway": names["pathway"],
            "heart": names["heart"], "journey": path["member"]["title"], "launchpad": path["member"]["steps"][0]["title"], **extra}


def text(key, **extra):
    """A piece of website text as plain words, placeholders filled in (for emails and messages)."""
    return copytext.resolve(copy_saved(), key, copy_fill(**extra))[1]


SOCIALS = {"instagram": "Instagram", "tiktok": "TikTok", "whatsapp": "WhatsApp community", "email": "Email"}


# CIM Lasustech's own accounts, shown until Settings says otherwise.
DEFAULT_SOCIALS = {"instagram": "https://www.instagram.com/cim_lasustech", "tiktok": "https://www.tiktok.com/@cim_lasustech"}


def socials():
    saved = db.get_setting(g.con, "socials")
    if saved is None:
        saved = DEFAULT_SOCIALS
    return {k: saved.get(k, "") for k in SOCIALS}


def social_links():
    """The filled-in ones, in order, ready for the page: [{key, label, url}]."""
    out = []
    for k, v in socials().items():
        if v:
            out.append({"key": k, "label": SOCIALS[k], "url": "mailto:" + v if k == "email" else v, "text": v})
    return out


COPY_EDITORS = ("leaders", "pastors", "master", "none")   # leaders and pastors | pastors only | the master only | nobody (editing finished)


def copy_editors():
    """Who can change the wording (Edit text and Website text). The master chooses in Settings; the master always can, unless it's "none"."""
    v = db.get_setting(g.con, "copy_editors", "leaders")
    return v if v in COPY_EDITORS else "leaders"


def editing_locked():
    """The master's "Editing finished": every Edit text button disappears and the wording can't be changed until it's turned back on."""
    return copy_editors() == "none"


def can_edit_copy():
    u, who = g.get("user"), copy_editors()
    if not u or who == "none":
        return False
    if u["is_master"]:
        return True
    return u["role"] in ("leader", "pastor") if who == "leaders" else u["role"] == "pastor" if who == "pastors" else False


def locked_error():
    if editing_locked():
        return jsonify(error="Editing is finished. The master account can turn it back on in Settings."), 403
    return jsonify(error="You can't change the wording. The master account chooses who can, in Settings."), 403


def feelings():
    return [{**f, "question": text(f"feel.{f['key']}.question"), "line": text(f"feel.{f['key']}.line")} for f in db.FEELINGS]


def activities(role="disciple"):
    """The Growth Plan for a role. The disciples' names come from Website text; the leaders' plan is edited on its own page."""
    if role == "leader":
        return db.plan(g.con, "leader")
    return [{**a, "label": text(f"act.{a['key']}.label"), "hint": text(f"act.{a['key']}.hint")} for a in db.ACTIVITIES]


@app.context_processor
def inject():
    if not g.get("con"):
        return {"me": None, "ROLE_INFO": db.ROLE_INFO, "dev": DEV, "NAMES": db.DEFAULT_NAMES}
    fill, editing = None, can_edit_copy()

    def c(key):
        """Editable text in the page: leaders and pastors can click it to change it (Edit text)."""
        nonlocal fill
        fill = fill or copy_fill()
        raw, filled = copytext.resolve(copy_saved(), key, fill)
        raw_attr = Markup(' data-raw="%s"') % raw if editing else ""
        return Markup('<span data-copy="%s"%s>%s</span>') % (key, raw_attr, copytext.to_html(filled))

    def ct(key):
        nonlocal fill
        fill = fill or copy_fill()
        return copytext.plain(copytext.resolve(copy_saved(), key, fill)[1])

    return {"me": g.get("user"), "ROLE_INFO": db.ROLE_INFO, "dev": DEV, "NAMES": db.names(g.con), "c": c, "ct": ct,
            "can_edit_copy": editing, "is_master": bool(g.get("user") and g.user["is_master"]), "social_links": social_links(),
            "can_schedule": can_schedule(), "follow_on": follow.mode(g.con)}


def admin(u=None):
    """Pastor-level access: the pastors, and the master account (which may itself be a leader, tracked like one)."""
    u = u or g.user
    return bool(u) and (u["role"] == "pastor" or bool(u["is_master"]))


def login_required(min_role="guest"):
    def deco(fn):
        @wraps(fn)
        def wrapper(*a, **kw):
            if not g.user:
                if request.path.startswith("/api/"):
                    return jsonify(error="Please sign in."), 401
                return redirect(url_for("signin", next=request.path))
            if rank(g.user["role"]) < rank(min_role) and not (min_role == "pastor" and admin()):
                return jsonify(error="You don't have access to this."), 403
            return fn(*a, **kw)
        return wrapper
    return deco


def body():
    """JSON bodies only: a cross-site form can't send one, which keeps the API safe from forged requests."""
    if not request.is_json:
        abort(415)
    return request.get_json(silent=True) or {}


def can_manage(target):
    """Pastors manage everyone; leaders manage the people assigned to them."""
    if not g.user or not target:
        return False
    if admin():
        return True
    # Their mentor, or the leader who added them by hand (that stays true if they later move to another mentor).
    return g.user["role"] == "leader" and (target["leader_id"] == g.user["id"] or (bool(target["managed"]) and target["added_by"] == g.user["id"]))


def scope_ids():
    """The people the signed-in leader or pastor looks after."""
    if admin():
        return [r[0] for r in g.con.execute("SELECT id FROM users WHERE role NOT IN ('pastor') AND status='active' AND id<>?", (g.user["id"],))]
    return [r[0] for r in g.con.execute("SELECT id FROM users WHERE (leader_id=? OR (managed=1 AND added_by=?)) AND status='active'",
                                        (g.user["id"], g.user["id"]))]


def in_clause(ids):
    return "(" + ",".join(str(int(i)) for i in ids) + ")" if ids else "(-1)"


# ------------------------------------------------------------------ pages

@app.route("/manifest.webmanifest")
def manifest():
    return app.send_static_file("manifest.webmanifest"), 200, {"Content-Type": "application/manifest+json", "Cache-Control": "no-cache"}


TICK_EVERY = 15   # minutes between the pinger's visits (cron-job.org)


@app.get("/tick")
def tick():
    """For a free online pinger (cron-job.org, every 15 minutes) on hosting without cron: each visit runs the care watch
    and sends any due reminders (to phones and Telegram), so they go out on time even when nobody has the site open.
    Settings → Reminder timer shows when it last came. Visits closer than 5 minutes apart do nothing extra."""
    db.set_setting(g.con, "tick_last", db.now())
    care.run(g.con, every=5)
    return "ok", 200, {"Content-Type": "text/plain", "Cache-Control": "no-store"}


def tick_status():
    last = db.get_setting(g.con, "tick_last")
    mins = int((db.now_dt() - care.parse(last)).total_seconds() // 60) if last else None
    return {"url": url_for("tick", _external=True, _scheme="http" if DEV else "https"), "last": last, "minutes_ago": mins,
            "every": TICK_EVERY, "state": "never" if mins is None else "ok" if mins <= TICK_EVERY * 2 + 5 else "stopped"}


@app.route("/sw.js")
def service_worker():
    """Served from the root so it can control the whole site; never cached, so updates reach phones quickly."""
    resp = app.send_static_file("js/sw.js")
    resp.headers.update({"Content-Type": "application/javascript", "Cache-Control": "no-cache", "Service-Worker-Allowed": "/"})
    return resp


@app.route("/offline")
def offline():
    return render_template("message.html", title="You're offline", text="Check your connection and try again. Your progress is safe.")


@app.route("/.well-known/assetlinks.json")
def assetlinks():
    """Lets the Play Store app (a Trusted Web Activity) open this site full screen, without a browser bar.
    Set CIM_ANDROID_PACKAGE and CIM_ANDROID_SHA256 (comma-separated fingerprints) once the Android package exists."""
    package, prints = os.environ.get("CIM_ANDROID_PACKAGE"), os.environ.get("CIM_ANDROID_SHA256", "")
    links = [{"relation": ["delegate_permission/common.handle_all_urls"],
              "target": {"namespace": "android_app", "package_name": package,
                         "sha256_cert_fingerprints": [p.strip() for p in prints.split(",") if p.strip()]}}] if package else []
    return jsonify(links)


@app.get("/api/push/key")
@login_required()
def api_push_key():
    has = g.con.execute("SELECT COUNT(*) FROM push_subs WHERE user_id=?", (g.user["id"],)).fetchone()[0]
    return jsonify(key=pushes.VAPID.public_b64, devices=has)


@app.post("/api/push/subscribe")
@login_required()
def api_push_subscribe():
    b = body()
    try:
        pushes.subscribe(g.con, g.user["id"], b.get("subscription") or {}, str(b.get("device", "")))
    except ValueError as e:
        return jsonify(error=str(e)), 400
    return jsonify(ok=True)


@app.post("/api/push/unsubscribe")
@login_required()
def api_push_unsubscribe():
    g.con.execute("DELETE FROM push_subs WHERE user_id=? AND endpoint=?", (g.user["id"], str(body().get("endpoint", ""))))
    return jsonify(ok=True)


@app.post("/api/push/test")
@login_required()
def api_push_test():
    db.notify(g.con, g.user["id"], "Notifications are on. You'll hear about programs, your journey and your people here.", "#home")
    return jsonify(ok=True)


@app.route("/favicon.ico")
def favicon():
    return app.send_static_file("img/favicon-32.png")


@app.route("/")
def home():
    stats = db.get_setting(g.con, "stats", DEFAULT_STATS)
    # Live now, or the next program everyone may come to (shown in a bar at the top of the page).
    live = g.con.execute("SELECT * FROM programs WHERE status='live' AND audience='everyone' ORDER BY went_live_at DESC").fetchone()
    upcoming = None if live else g.con.execute(
        "SELECT * FROM programs WHERE status='scheduled' AND audience='everyone' AND starts_at>=? ORDER BY starts_at",
        (db.now_dt().strftime("%Y-%m-%d %H:%M"),)).fetchone()
    when = care.when_words(care.parse(upcoming["starts_at"]), db.now_dt()) if upcoming else ""
    leaders = g.con.execute(
        "SELECT id,name,title,position,department,photo FROM users WHERE role IN ('pastor','leader') ORDER BY "
        "CASE role WHEN 'pastor' THEN 0 ELSE 1 END, id").fetchall()
    return render_template("landing.html", stats=stats, leaders=leaders, live=live, upcoming=upcoming, when=when, pathway=db.pathway(g.con), activities=activities(),
                           feelings=feelings())


@app.route("/signin", methods=["GET", "POST"])
def signin():
    error = None
    if request.method == "POST":
        u = g.con.execute("SELECT * FROM users WHERE email=?", (request.form.get("email", "").strip().lower(),)).fetchone()
        if u and check_password_hash(u["password_hash"], request.form.get("password", "")) and u["status"] == "pending":
            error = "Your account is waiting for your leader to confirm it. We'll email you as soon as you can sign in."
        elif u and check_password_hash(u["password_hash"], request.form.get("password", "")):
            session.clear()
            session.permanent = True
            session["uid"] = u["id"]
            nxt = request.args.get("next", "")
            return redirect(nxt if nxt.startswith("/") and not nxt.startswith("//") else "/app")
        else:
            error = "That email and password don't match an account."
    return render_template("auth.html", mode="signin", error=error, colleges=db.colleges(), session_now=db.current_session())


@app.route("/join", methods=["GET", "POST"])
def join():
    error = None
    if request.method == "POST":
        f = request.form
        email = f.get("email", "").strip().lower()
        if len(f.get("name", "").strip()) < 3 or "@" not in email:
            error = "Please enter your full name and a real email address."
        elif len(f.get("password", "")) < 8:
            error = "Your password needs at least 8 characters."
        elif g.con.execute("SELECT 1 FROM users WHERE email=?", (email,)).fetchone():
            error = "There is already an account with that email. Sign in instead."
        else:
            dept = f.get("department", "")
            cur = g.con.execute(
                "INSERT INTO users(name,email,password_hash,phone,gender,department,college,level,session_joined,"
                "grad_session,role,status,created_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (f["name"].strip(), email, generate_password_hash(f["password"]), f.get("phone", "").strip(),
                 f.get("gender", ""), dept, db.college_of(dept), f.get("level", ""), f.get("session_joined", ""),
                 f.get("grad_session", ""), "member", "pending", db.now()))
            # Everyone who signs up is a Member, once their leader (or a pastor) confirms them.
            if not db.auto_assign(g.con, cur.lastrowid):
                for (pid,) in g.con.execute("SELECT id FROM users WHERE role='pastor'").fetchall():
                    db.notify(g.con, pid, f"{f['name'].strip()} signed up and is waiting to be confirmed.", "#signups")
            return render_template("message.html", title=text("join.done.title"), text=text("join.done.text"))
    return render_template("auth.html", mode="join", error=error, colleges=db.colleges(), session_now=db.current_session())


@app.route("/signout", methods=["POST"])
def signout():
    session.clear()
    return redirect("/")


@app.route("/app")
@login_required()
def dashboard():
    # The dashboard draws its pages in the browser, so it gets all its words up front: {key: [as typed, as HTML]}.
    saved, fill = copy_saved(), copy_fill()
    words = {}
    for k in copytext.DEFAULTS:
        if k.startswith("dash."):
            raw, filled = copytext.resolve(saved, k, fill)
            words[k] = [raw, str(copytext.to_html(filled))]
    return render_template("app.html", words=words)


@app.route("/heart")
def heart():
    videos = db.get_setting(g.con, "heart_videos", {})
    feels = [{**f, "videos": videos.get(f["key"], [])} for f in feelings()]
    leader = None
    if g.user and g.user["leader_id"]:
        leader = g.con.execute("SELECT name FROM users WHERE id=?", (g.user["leader_id"],)).fetchone()
    return render_template("heart.html", feelings=feels, leader=leader, pick=request.args.get("feel", ""))


@app.post("/api/heart/talk")
@login_required()
def api_heart_talk():
    """“I'd like to talk to someone”: the person's mentor (or the pastors) hear about it straight away."""
    f = db.FEELING_KEYS.get(body().get("feeling"))
    what = f["label"].lower() if f else "not okay"
    u = g.user
    to = [u["leader_id"]] if u["leader_id"] else [r[0] for r in g.con.execute("SELECT id FROM users WHERE role='pastor'")]
    for uid in to:
        db.notify(g.con, uid, f"{u['name']} is feeling {what} and asked to talk. Please reach out today.", f"#person/{u['id']}")
        lead = g.con.execute("SELECT email, name FROM users WHERE id=?", (uid,)).fetchone()
        mailer.send(g.con, lead["email"], f"{u['name']} asked to talk", mailer.layout(
            f"{u['name']} asked to talk",
            f"<p>{u['name']} ({u['department']}) said they're feeling <b>{what}</b> and would like to talk to someone.</p>"
            f"<p>Phone: {u['phone'] or 'not given'} · Email: {u['email']}</p><p>Please reach out to them today.</p>",
            "Open their page", request.host_url.rstrip("/") + f"/app#person/{u['id']}"))
    return jsonify(ok=True)


@app.route("/covenant/<token>", methods=["GET", "POST"])
def covenant(token):
    c = g.con.execute("SELECT c.*, u.name, u.email FROM covenants c JOIN users u ON u.id=c.user_id WHERE token=?",
                      (token,)).fetchone()
    if not c:
        abort(404)
    done = bool(c["accepted_at"])
    error = None
    if request.method == "POST" and not done:
        sig = request.form.get("signature", "").strip()
        if sig.lower() != c["name"].lower():
            error = "Type your full name exactly as it appears above to sign."
        elif not request.form.get("agree"):
            error = "Tick the box to accept the covenant."
        else:
            g.con.execute("UPDATE covenants SET accepted_at=?, signature=? WHERE id=?", (db.now(), sig, c["id"]))
            submit_step(c["user_id"], "m_covenant", note=f"Signed as “{sig}” from the email link")
            done = True
    return render_template("covenant.html", cov=c, done=done, error=error)


# ------------------------------------------------------------------ shared helpers

def week_totals(ids, week):
    """This week's Growth Plan totals for many people in one query, kept for the rest of the request: {user_id: {activity: total}}."""
    cache = g.setdefault("totals", {}).setdefault(week, {})
    need = [i for i in ids if i not in cache]
    for i in need:
        cache[i] = {}
    if need:
        for r in g.con.execute(f"SELECT user_id, activity, SUM(amount) t FROM growth_logs WHERE week_start=? AND user_id IN {in_clause(need)} "
                               "GROUP BY user_id, activity", (week,)):
            cache[r["user_id"]][r["activity"]] = r["t"]
    return cache


def mentor(uid):
    """{id, name} of a leader, pastor or sub-team leader, looked up once per request for all of them."""
    if "mentors" not in g:
        g.mentors = {r["id"]: dict(r) for r in g.con.execute("SELECT id, name FROM users WHERE role IN ('leader','pastor','subleader')")}
    if uid and uid not in g.mentors:
        row = g.con.execute("SELECT id, name FROM users WHERE id=?", (uid,)).fetchone()
        g.mentors[uid] = dict(row) if row else None
    return g.mentors.get(uid) if uid else None


def person_summary(u, week=None):
    week = week or db.week_start()
    totals = week_totals([u["id"]], week)[u["id"]]
    leader = mentor(u["leader_id"])
    return {
        "id": u["id"], "name": u["name"], "email": "" if u["email"].endswith("@" + follow.NO_LOGIN) else u["email"],
        "phone": u["phone"], "role": u["role"], "role_label": db.ROLE_INFO[u["role"]]["label"], "status": u["status"],
        "department": u["department"], "college": u["college"], "level": u["level"],
        "session_joined": u["session_joined"], "grad_session": u["grad_session"], "school": db.school_status(u),
        "school_mode": u["school_status"],
        "attendance_role": u["attendance_role"] or "", "team_name": u["team_name"] or "", "media": bool(u["media"]),
        "title": u["title"], "position": u["position"], "photo": u["photo"] or "",
        "leader": leader, "created_at": u["created_at"], "week": totals, "sub": mentor(u["sub_id"]),
        "week_score": week_score(totals, u["role"]), "managed": bool(u["managed"]),
        "influencer": bool(u["influencer"] or u["hoc"]), "hoc": bool(u["hoc"]),
        "on_platform": bool(u["on_platform"]), "on_navigator": bool(u["on_navigator"]),
    }


def plan_of(role):
    """The Growth Plan for a role, read once per request."""
    plans = g.setdefault("plans", {})
    if role not in plans:
        plans[role] = db.plan(g.con, "leader" if role == "leader" else "disciple")
    return plans[role]


def week_score(totals, role="disciple"):
    """0 to 100: how much of this week's Growth Plan is done (each activity capped at its target)."""
    parts = [min(1, (totals.get(a["key"], 0) or 0) / a["target"]) for a in plan_of(role)]
    return round(100 * sum(parts) / len(parts))


def pathway_for(u):
    rows = {r["step_key"]: dict(r) for r in g.con.execute("SELECT * FROM step_progress WHERE user_id=?", (u["id"],))}
    videos = db.get_setting(g.con, "videos", {})
    tracks = []
    for key, t in db.pathway(g.con).items():
        steps = []
        for s in t["steps"]:
            p = rows.get(s["key"])
            steps.append({**s, "status": p["status"] if p else "todo", "note": p["note"] if p else "",
                          "video_id": videos.get(s["key"], "") if s["kind"] == "video" else None})
        done = sum(1 for s in steps if s["status"] == "verified")
        # Finished: every step verified, or the person is already past the roles who take it.
        complete = done == len(steps) or rank(u["role"]) > max(rank(r) for r in t["for"])
        after = next((x for x in tracks if x["key"] == t.get("after")), None)
        tracks.append({"key": key, "title": t["title"], "subtitle": t["subtitle"], "to": t["to"], "steps": steps,
                       "done": done, "total": len(steps), "complete": complete,
                       "open": not complete and u["role"] in t["for"] and (after is None or after["complete"])})
    return tracks


def track_open(u, track):
    return any(t["key"] == track and t["open"] for t in pathway_for(u))


def submit_step(user_id, key, note=""):
    existing = g.con.execute("SELECT * FROM step_progress WHERE user_id=? AND step_key=?", (user_id, key)).fetchone()
    if existing and existing["status"] == "verified":
        return
    if existing:
        g.con.execute("UPDATE step_progress SET status='submitted', submitted_at=?, note=? WHERE id=?", (db.now(), note, existing["id"]))
    else:
        g.con.execute("INSERT INTO step_progress(user_id,step_key,status,submitted_at,note) VALUES(?,?,?,?,?)",
                      (user_id, key, "submitted", db.now(), note))
    u = g.con.execute("SELECT name, leader_id FROM users WHERE id=?", (user_id,)).fetchone()
    title = db.step_title(g.con, key)
    if u["leader_id"]:
        db.notify(g.con, u["leader_id"], f"{u['name']} completed “{title}” and is waiting for you to verify it.", "#verify")


def maybe_promote(user_id, by_user):
    """When every step of a journey is verified, the person moves up to the role it leads to
    (a Member who finishes the Spiritual Growth Journey stays a Member, and the next journey opens)."""
    u = g.con.execute("SELECT * FROM users WHERE id=?", (user_id,)).fetchone()
    for t in db.pathway(g.con).values():
        if u["role"] not in t["for"]:
            continue
        keys = [s["key"] for s in t["steps"]]
        n = g.con.execute(f"SELECT COUNT(*) FROM step_progress WHERE user_id=? AND status='verified' AND step_key IN "
                          f"({','.join('?' * len(keys))})", (user_id, *keys)).fetchone()[0]
        if n < len(keys):
            continue
        if t["to"] != u["role"]:
            set_role(u, t["to"], by_user, f"Completed “{t['title']}”")
            return t["to"]
        db.notify(g.con, u["id"], f"You've completed “{t['title']}”. Your next journey is open.", "#pathway")
    return None


def set_role(u, role, by_user, reason=""):
    g.con.execute("UPDATE users SET role=? WHERE id=?", (role, u["id"]))
    if u["role"] == "subleader" and role != "subleader":
        g.con.execute("UPDATE users SET sub_id=NULL WHERE sub_id=?", (u["id"],))
    if role in ("leader", "pastor"):
        db.assign_leaders(g.con)
    g.con.execute("INSERT INTO role_changes(user_id,from_role,to_role,by_user,reason,created_at) VALUES(?,?,?,?,?,?)",
                  (u["id"], u["role"], role, by_user, reason, db.now()))
    info = db.ROLE_INFO[role]
    if role not in db.SHOWN_ROLES:
        return   # Members and Community People aren't told about their role
    db.notify(g.con, u["id"], f"You're now a {info['label']}. {reason}".strip(), "#pathway")
    mailer.send(g.con, u["email"], f"You're now a {info['label']} of CIM Lasustech", mailer.layout(
        f"Congratulations, {u['name'].split()[0]}",
        f"<p>You've moved up to <b>{info['label']}</b>.</p><p>{reason}</p>",
        "See your next step", request.host_url.rstrip("/") + "/app#pathway"))


def weekly_series(ids, activity, weeks=8):
    return weekly_series_many(ids, [activity], weeks)[activity]


def weekly_series_many(ids, activities, weeks=8):
    """Weekly totals of several activities for a group of people over the last weeks, in one query."""
    start = date.fromisoformat(db.week_start()) - timedelta(weeks=weeks - 1)
    rows = {}
    if activities:
        for r in g.con.execute(
                f"SELECT activity, week_start, SUM(amount) t FROM growth_logs WHERE week_start>=? AND user_id IN {in_clause(ids)} "
                f"AND activity IN ({','.join('?' * len(activities))}) GROUP BY activity, week_start", (start.isoformat(), *activities)):
            rows[(r["activity"], r["week_start"])] = r["t"]
    days = [(start + timedelta(weeks=i)).isoformat() for i in range(weeks)]
    return {a: [{"week": d, "value": round(rows.get((a, d), 0) or 0, 1)} for d in days] for a in activities}


# ------------------------------------------------------------------ API: me

@app.get("/api/me")
@login_required()
def api_me():
    u = g.user
    g.con.execute("UPDATE users SET last_seen=? WHERE id=?", (db.now(), u["id"]))
    lifetime = {r["activity"]: round(r["t"], 1) for r in g.con.execute(
        "SELECT activity, SUM(amount) t FROM growth_logs WHERE user_id=? GROUP BY activity", (u["id"],))}
    unread = g.con.execute("SELECT COUNT(*) FROM notifications WHERE user_id=? AND is_read=0", (u["id"],)).fetchone()[0]
    return jsonify(me=person_summary(u), lifetime=lifetime, pathway=pathway_for(u), activities=activities(u["role"]),
                   roles=db.ROLE_INFO, role_order=db.ROLES, unread=unread, names=db.names(g.con), session_now=db.current_session(),
                   live=[program_dict(p) for p in g.con.execute("SELECT * FROM programs WHERE status='live'") if visible_to_me(p)],
                   week=db.week_start(), colleges=db.colleges(), series=weekly_series([u["id"]], "prayer"))


@app.post("/api/me")
@login_required()
def api_me_update():
    b = body()
    fields = {k: str(b[k]).strip()[:120] for k in ("name", "phone", "level", "session_joined", "grad_session", "department", "bio")
              if k in b}
    if g.user["role"] in ("leader", "pastor") or g.user["is_master"]:
        # How they appear in Meet the team on the website, e.g. "Team Lead" / "Leads the Engineering team".
        fields.update({k: str(b[k]).strip()[:limit] for k, limit in (("title", 40), ("position", 90)) if k in b})
    if "department" in fields:
        fields["college"] = db.college_of(fields["department"])
    if fields:
        g.con.execute(f"UPDATE users SET {', '.join(k + '=?' for k in fields)} WHERE id=?", (*fields.values(), g.user["id"]))
    if fields.get("department") and not g.user["leader_id"] and g.user["role"] not in ("leader", "pastor"):
        db.auto_assign(g.con, g.user["id"])
    return jsonify(ok=True)


PHOTOS = os.path.join(os.path.dirname(db.DB_PATH), "photos")


def photo_path(uid):
    return os.path.join(PHOTOS, f"{int(uid)}.jpg")


@app.post("/api/me/photo")
@login_required()
def api_me_photo():
    """A profile photo, already cropped and shrunk to a small JPEG in the browser. {"remove": true} takes it away."""
    b = body()
    uid = g.user["id"]
    if b.get("remove"):
        if os.path.exists(photo_path(uid)):
            os.remove(photo_path(uid))
        g.con.execute("UPDATE users SET photo='' WHERE id=?", (uid,))
        return jsonify(ok=True, photo="")
    head, _, data = str(b.get("image", "")).partition(",")
    try:
        raw = base64.b64decode(data, validate=True) if head == "data:image/jpeg;base64" else b""
    except ValueError:
        raw = b""
    if not raw.startswith(b"\xff\xd8") or len(raw) > 1_500_000:
        return jsonify(error="That photo didn't come through. Try another one (a JPG or PNG from your gallery)."), 400
    os.makedirs(PHOTOS, exist_ok=True)
    with open(photo_path(uid), "wb") as f:
        f.write(raw)
    version = str(int(time.time()))
    g.con.execute("UPDATE users SET photo=? WHERE id=?", (version, uid))
    return jsonify(ok=True, photo=version)


@app.get("/photo/<int:uid>.jpg")
def photo(uid):
    """Profile photos. The link carries the photo's version (?v=), so browsers can keep it for a long time."""
    if not os.path.exists(photo_path(uid)):
        abort(404)
    r = send_file(photo_path(uid), mimetype="image/jpeg", max_age=60 * 60 * 24 * 30)
    return r


@app.get("/api/notifications")
@login_required()
def api_notifications():
    rows = [dict(r) for r in g.con.execute(
        "SELECT * FROM notifications WHERE user_id=? ORDER BY id DESC LIMIT 40", (g.user["id"],))]
    return jsonify(items=rows)


@app.post("/api/notifications/read")
@login_required()
def api_notifications_read():
    """Mark one notification as read ({"id": n}), or all of them (no id)."""
    nid = body().get("id")
    if nid:
        g.con.execute("UPDATE notifications SET is_read=1 WHERE id=? AND user_id=?", (int(nid), g.user["id"]))
    else:
        g.con.execute("UPDATE notifications SET is_read=1 WHERE user_id=?", (g.user["id"],))
    unread = g.con.execute("SELECT COUNT(*) FROM notifications WHERE user_id=? AND is_read=0", (g.user["id"],)).fetchone()[0]
    return jsonify(ok=True, unread=unread)


# ------------------------------------------------------------------ API: Growth Plan

def keeps_growth_plan():
    return g.user["role"] in db.GROWTH_ROLES


@app.get("/api/growth/mine")
@login_required("disciple")
def api_growth_mine():
    if not keeps_growth_plan():
        return jsonify(error="Pastors don't keep a Growth Plan."), 403
    week = db.week_start(request.args.get("week") or None)
    logs = [dict(r) for r in g.con.execute(
        "SELECT * FROM growth_logs WHERE user_id=? AND week_start=? ORDER BY log_date, id", (g.user["id"], week))]
    return jsonify(week=week, logs=logs, activities=activities(g.user["role"]), can_edit_plan=g.user["role"] == "leader")


@app.post("/api/growth")
@login_required("disciple")
def api_growth_log():
    if not keeps_growth_plan():
        return jsonify(error="Pastors don't keep a Growth Plan."), 403
    err = log_growth(g.user, body())
    return (jsonify(error=err), 400) if err else jsonify(ok=True)


def log_growth(u, b):
    """Put one Growth Plan entry on a person's plan. Returns an error message, or None when it worked."""
    act = next((a for a in activities(u["role"]) if a["key"] == b.get("activity")), None)
    try:
        amount = float(b.get("amount", 0))
        d = date.fromisoformat(b.get("date") or db.today().isoformat())
    except ValueError:
        return "Check the amount and the date."
    most = max(12, act["target"] * 4) if act else 12
    if not act or not (0 < amount <= most):
        return f"Pick an activity and an amount between 0 and {most:g}."
    if d > db.today() or d < db.today() - timedelta(days=21):
        return "You can log today or up to three weeks back."
    g.con.execute("INSERT INTO growth_logs(user_id,activity,amount,log_date,week_start,note,created_at) VALUES(?,?,?,?,?,?,?)",
                  (u["id"], act["key"], amount, d.isoformat(), db.week_start(d), str(b.get("note", ""))[:200], db.now()))
    if act["key"] == "prayer":
        care.celebrate(g.con, u["id"])
    return None


@app.delete("/api/growth/<int:log_id>")
@login_required()
def api_growth_delete(log_id):
    g.con.execute("DELETE FROM growth_logs WHERE id=? AND user_id=?", (log_id, g.user["id"]))
    return jsonify(ok=True)


@app.get("/api/growth/team")
@login_required("leader")
def api_growth_team():
    """One plan at a time: the disciples', or (for pastors) the leaders'. Each has its own activities."""
    week = db.week_start(request.args.get("week") or None)
    role = "leader" if request.args.get("plan") == "leader" and admin() else "disciple"
    roles = ("leader",) if role == "leader" else db.DISCIPLE_PLAN_ROLES
    people = g.con.execute(f"SELECT * FROM users WHERE id IN {in_clause(scope_ids())} AND role IN {sql_list(roles)} ORDER BY name").fetchall()
    ids = [u["id"] for u in people]
    week_totals(ids, week)
    rows = [person_summary(u, week) for u in people]
    rows.sort(key=lambda r: -r["week_score"])
    acts = activities(role)
    return jsonify(week=week, plan=role, people=rows, activities=acts, can_see_leaders=admin(),
                   series=weekly_series_many(ids, [a["key"] for a in acts]))


@app.get("/api/leader-plan")
@login_required("leader")
def api_leader_plan():
    return jsonify(activities=db.plan(g.con, "leader"))


@app.post("/api/leader-plan")
@login_required("leader")
def api_leader_plan_save():
    """Leaders and pastors edit the leaders' Growth Plan. Existing activities keep their key, so past logs still count."""
    out, seen = [], set()
    for a in (body().get("activities") or [])[:15]:
        label = str(a.get("label", "")).strip()[:40]
        unit = str(a.get("unit", "")).strip()[:20] or "times"
        try:
            target = round(float(a.get("target", 0)), 1)
        except (TypeError, ValueError):
            target = 0
        if not label or not 0 < target <= 100:
            return jsonify(error="Every activity needs a name and a weekly target between 0 and 100."), 400
        key = str(a.get("key") or "")
        if not re.fullmatch(r"[a-z0-9_]{1,40}", key) or key in seen:
            base = "l_" + (re.sub(r"[^a-z0-9]+", "_", label.lower()).strip("_")[:24] or "activity")
            key, n = base, 2
            while key in seen:
                key, n = f"{base}_{n}", n + 1
        seen.add(key)
        out.append({"key": key, "label": label, "unit": unit, "target": target, "step": 0.5 if "hour" in unit.lower() else 1,
                    "hint": str(a.get("hint", "")).strip()[:120]})
    if not any(a["key"] == "prayer" for a in out):
        return jsonify(error="Keep prayer in the plan: the care watch and the prayer milestones count it."), 400
    db.set_setting(g.con, "leader_plan", out)
    return jsonify(ok=True, activities=out)


# ------------------------------------------------------------------ API: Pathway

@app.post("/api/pathway/<key>/submit")
@login_required()
def api_pathway_submit(key):
    if key not in db.STEP_INDEX:
        abort(404)
    track, step = db.STEP_INDEX[key]
    if not track_open(g.user, track):
        return jsonify(error="This step isn't open for you yet."), 400
    b = body()
    if step["kind"] == "video":
        if not b.get("watched"):
            return jsonify(error="Watch the whole video first."), 400
        submit_step(g.user["id"], key, note="Watched to the end")
    elif step["kind"] == "meeting":
        submit_step(g.user["id"], key, note=str(b.get("note", ""))[:300] or "Says the meeting happened")
    else:
        return jsonify(error="This step is completed another way."), 400
    return jsonify(ok=True)


@app.post("/api/covenant/send")
@login_required()
def api_covenant_send():
    u = g.user
    if not track_open(u, "member"):
        return jsonify(error="The covenant is part of the Spiritual Growth Journey."), 400
    token = secrets.token_urlsafe(24)
    g.con.execute("DELETE FROM covenants WHERE user_id=? AND accepted_at IS NULL", (u["id"],))
    g.con.execute("INSERT INTO covenants(user_id,token,sent_at) VALUES(?,?,?)", (u["id"], token, db.now()))
    link = request.host_url.rstrip("/") + f"/covenant/{token}"
    delivered = mailer.send(g.con, u["email"], text("email.covenant.subject"), mailer.layout(
        "Your membership covenant",
        f"<p>Dear {escape(u['name'].split()[0])},</p>{mailer.paragraphs(text('email.covenant.intro'))}"
        f"<hr style='border:0;border-top:1px solid #eee'>{mailer.paragraphs(text('covenant.text'))}",
        "Read, sign and accept", link))
    # Without an email server (development), the link is handed back so the flow can still be tried.
    return jsonify(ok=True, delivered=bool(delivered), dev_link=link if DEV and not delivered else None)


# ------------------------------------------------------------------ API: verification

@app.get("/api/verify")
@login_required("leader")
def api_verify_list():
    ids = scope_ids()
    rows = g.con.execute(
        f"SELECT p.*, u.name, u.role, u.department FROM step_progress p JOIN users u ON u.id=p.user_id "
        f"WHERE p.status='submitted' AND p.user_id IN {in_clause(ids)} ORDER BY p.submitted_at").fetchall()
    out, paths = [], db.pathway(g.con)
    for r in rows:
        track, step = db.STEP_INDEX.get(r["step_key"], (None, {"kind": ""}))
        out.append({**dict(r), "step_title": db.step_title(g.con, r["step_key"]), "kind": step["kind"],
                    "track": paths[track]["title"] if track else ""})
    return jsonify(items=out)


@app.post("/api/verify/<int:pid>")
@login_required("leader")
def api_verify(pid):
    b = body()
    p = g.con.execute("SELECT * FROM step_progress WHERE id=?", (pid,)).fetchone()
    target = g.con.execute("SELECT * FROM users WHERE id=?", (p["user_id"],)).fetchone() if p else None
    if not p or not can_manage(target):
        return jsonify(error="You can't verify this person's steps."), 403
    title = db.step_title(g.con, p["step_key"])
    if b.get("action") == "approve":
        g.con.execute("UPDATE step_progress SET status='verified', verified_by=?, verified_at=? WHERE id=?",
                      (g.user["id"], db.now(), pid))
        db.notify(g.con, target["id"], f"{g.user['name']} verified “{title}”.", "#pathway")
        promoted = maybe_promote(target["id"], g.user["id"])
        return jsonify(ok=True, promoted=promoted)
    reason = str(b.get("reason", "")).strip()[:300] or "Please do this step again."
    g.con.execute("UPDATE step_progress SET status='rejected', verified_by=?, verified_at=?, note=? WHERE id=?",
                  (g.user["id"], db.now(), reason, pid))
    db.notify(g.con, target["id"], f"“{title}” needs another look: {reason}", "#pathway")
    return jsonify(ok=True)


# ------------------------------------------------------------------ API: new sign-ups

def pending_signups():
    """People who signed up and are waiting to be confirmed: a leader's own, or everyone's for a pastor."""
    where = "" if admin() else f"AND u.leader_id={int(g.user['id'])}"
    return [dict(r) for r in g.con.execute(
        "SELECT u.id, u.name, u.email, u.phone, u.gender, u.department, u.level, u.session_joined, u.created_at, l.name leader_name "
        f"FROM users u LEFT JOIN users l ON l.id=u.leader_id WHERE u.status='pending' {where} ORDER BY u.created_at")]


@app.get("/api/signups")
@login_required("leader")
def api_signups():
    return jsonify(items=pending_signups())


@app.post("/api/signups/<int:uid>")
@login_required("leader")
def api_signup_decide(uid):
    u = g.con.execute("SELECT * FROM users WHERE id=? AND status='pending'", (uid,)).fetchone()
    if not u or not can_manage(u):
        return jsonify(error="This sign-up isn't waiting for you."), 403
    if body().get("action") == "confirm":
        g.con.execute("UPDATE users SET status='active' WHERE id=?", (uid,))
        leader = g.con.execute("SELECT name FROM users WHERE id=?", (u["leader_id"],)).fetchone()
        mailer.send(g.con, u["email"], text("email.welcome.subject"), mailer.layout(
            f"Welcome, {escape(u['name'].split()[0])}",
            mailer.paragraphs(text("email.welcome.body", mentor=leader["name"] if leader else "a leader")),
            "Sign in", request.host_url.rstrip("/") + "/signin"))
        db.notify(g.con, uid, f"Welcome to CIM Lasustech! {g.user['name']} confirmed your account. Start your journey here.", "#pathway")
        return jsonify(ok=True)
    # Declined: the account is removed, so the email can sign up again.
    for table in ("assignments", "notifications", "push_subs"):
        g.con.execute(f"DELETE FROM {table} WHERE user_id=?", (uid,))
    g.con.execute("DELETE FROM users WHERE id=?", (uid,))
    return jsonify(ok=True)


# ------------------------------------------------------------------ API: sub-team leaders

def sql_list(values):
    return "(" + ",".join("'" + v.replace("'", "") + "'" for v in values) + ")"


def sub_choices(u):
    """The Sub-team Leaders someone can be accountable to: those in the same leader's team."""
    if u["role"] not in ("community", "member", "disciple"):
        return []
    return [dict(r) for r in g.con.execute("SELECT id, name FROM users WHERE role='subleader' AND status='active' AND leader_id IS ? "
                                           "AND id<>? ORDER BY name", (u["leader_id"], u["id"]))]


@app.post("/api/people/<int:uid>/sub")
@login_required("leader")
def api_person_sub(uid):
    """The leader (or a pastor) makes someone accountable to a Sub-team Leader in their team, or removes it."""
    u = g.con.execute("SELECT * FROM users WHERE id=?", (uid,)).fetchone()
    if not can_manage(u):
        return jsonify(error="This person isn't in your care."), 403
    sid = body().get("sub_id")
    if sid in (None, "", 0):
        g.con.execute("UPDATE users SET sub_id=NULL WHERE id=?", (uid,))
        return jsonify(ok=True)
    if not any(c["id"] == sid for c in sub_choices(u)):
        return jsonify(error="Pick a Sub-team Leader from the same team."), 400
    g.con.execute("UPDATE users SET sub_id=? WHERE id=?", (sid, uid))
    db.notify(g.con, sid, f"{u['name']} is now accountable to you.", "#my-people")
    return jsonify(ok=True)


@app.get("/api/my-people")
@login_required("subleader")
def api_my_people():
    """A Sub-team Leader's people: those accountable to them."""
    rows = [person_summary(u) for u in g.con.execute("SELECT * FROM users WHERE sub_id=? AND status='active' ORDER BY name", (g.user["id"],))]
    for r in rows:
        r["grows"] = r["role"] in db.GROWTH_ROLES
    return jsonify(people=rows)


# ------------------------------------------------------------------ API: people

@app.get("/api/overview")
@login_required("leader")
def api_overview():
    ids = scope_ids()
    q = in_clause(ids)
    counts = {r["role"]: r["n"] for r in g.con.execute(f"SELECT role, COUNT(*) n FROM users WHERE id IN {q} GROUP BY role")}
    week = db.week_start()
    active = g.con.execute(f"SELECT COUNT(DISTINCT user_id) FROM growth_logs WHERE week_start=? AND user_id IN {q}", (week,)).fetchone()[0]
    prayer_week = g.con.execute(f"SELECT COALESCE(SUM(amount),0) FROM growth_logs WHERE activity='prayer' AND week_start=? AND user_id IN {q}",
                                (week,)).fetchone()[0]
    prayer_all = g.con.execute(f"SELECT COALESCE(SUM(amount),0) FROM growth_logs WHERE activity='prayer' AND user_id IN {q}").fetchone()[0]
    pending = g.con.execute(f"SELECT COUNT(*) FROM step_progress WHERE status='submitted' AND user_id IN {q}").fetchone()[0]
    newest = [person_summary(u) for u in g.con.execute(f"SELECT * FROM users WHERE id IN {q} ORDER BY created_at DESC LIMIT 6")]
    since = (db.today() - timedelta(days=30)).isoformat()
    new_30 = g.con.execute(f"SELECT COUNT(*) FROM users WHERE id IN {q} AND created_at>=?", (since,)).fetchone()[0]
    promotions = [dict(r) for r in g.con.execute(
        f"SELECT rc.*, u.name FROM role_changes rc JOIN users u ON u.id=rc.user_id WHERE rc.user_id IN {q} ORDER BY rc.id DESC LIMIT 6")]
    school = {"in_school": 0, "graduated": 0, "left": 0}
    for u in g.con.execute(f"SELECT school_status, grad_session FROM users WHERE id IN {q}"):
        school[db.school_status(u)] += 1
    return jsonify(counts=counts, total=len(ids), active=active, prayer_week=round(prayer_week, 1),
                   prayer_all=round(prayer_all, 1), pending=pending, newest=newest, new_30=new_30,
                   promotions=promotions, school=school, series=weekly_series(ids, "prayer"), week=week,
                   signups=pending_signups())


@app.get("/api/people")
@login_required("leader")
def api_people():
    ids = scope_ids()
    people = g.con.execute(f"SELECT * FROM users WHERE id IN {in_clause(ids)} ORDER BY name").fetchall()
    week_totals(ids, db.week_start())
    rows = [person_summary(u) for u in people]
    if follow.mode(g.con):
        for row, u in zip(rows, people):
            row["follow"] = follow.info(g.con, u)
    leaders = [dict(r) for r in g.con.execute("SELECT id, name, department FROM users WHERE role IN ('leader','pastor') ORDER BY name")]
    return jsonify(people=rows, leaders=leaders, can_reassign=admin())


@app.get("/api/people/<int:uid>")
@login_required("leader")
def api_person(uid):
    u = g.con.execute("SELECT * FROM users WHERE id=?", (uid,)).fetchone()
    if not can_manage(u):
        return jsonify(error="This person isn't in your care."), 403
    lifetime = {r["activity"]: round(r["t"], 1) for r in g.con.execute(
        "SELECT activity, SUM(amount) t FROM growth_logs WHERE user_id=? GROUP BY activity", (uid,))}
    history = [dict(r) for r in g.con.execute(
        "SELECT rc.*, b.name by_name FROM role_changes rc LEFT JOIN users b ON b.id=rc.by_user WHERE rc.user_id=? ORDER BY rc.id DESC", (uid,))]
    assign = [dict(r) for r in g.con.execute(
        "SELECT a.*, l.name leader_name FROM assignments a LEFT JOIN users l ON l.id=a.leader_id WHERE a.user_id=? ORDER BY a.id DESC", (uid,))]
    can_promote_to = [r for r in reversed(db.ROLES) if r != u["role"] and r != "guest" and (r != "subleader" or admin()) and
                      (admin() or rank(r) <= rank("disciple"))]
    on = follow.mode(g.con)
    return jsonify(person=person_summary(u), lifetime=lifetime, pathway=pathway_for(u), history=history, activities=activities(u["role"]),
                   assignments=assign, series=weekly_series([uid], "prayer"), can_promote_to=can_promote_to, subs=sub_choices(u),
                   roles=db.ROLE_INFO, can_delete=delete_blocker(u) is None, can_edit_basics=bool(u["managed"]), follow=follow.info(g.con, u) if on else None,
                   follow_levels=[{"key": l["key"], "label": l["label"]} for l in follow.levels(g.con)] if on else [])


@app.post("/api/people/<int:uid>/role")
@login_required("leader")
def api_person_role(uid):
    b = body()
    u = g.con.execute("SELECT * FROM users WHERE id=?", (uid,)).fetchone()
    role = b.get("role")
    if not can_manage(u) or role not in db.ROLES or u["id"] == g.user["id"]:
        return jsonify(error="You can't change this person's stage."), 403
    if not admin() and rank(role) > rank("subleader"):
        return jsonify(error="Only a pastor can make someone a leader or a pastor."), 403
    if role == "subleader" and not admin():
        return jsonify(error="Someone becomes a Sub-team Leader by finishing the Become a Sub-team Leader journey. A pastor can also set it by hand."), 403
    if u["is_master"]:
        return jsonify(error="The master account's stage can't be changed."), 403
    if (role == "pastor" or u["role"] == "pastor") and not g.user["is_master"]:
        return jsonify(error="Only the master account can make or remove a pastor."), 403
    set_role(u, role, g.user["id"], str(b.get("reason", "")).strip()[:200] or f"Changed by {g.user['name']}")
    return jsonify(ok=True)


@app.post("/api/people/<int:uid>/assign")
@login_required("pastor")
def api_person_assign(uid):
    b = body()
    u = g.con.execute("SELECT * FROM users WHERE id=?", (uid,)).fetchone()
    if not u:
        abort(404)
    if u["role"] in ("leader", "pastor"):
        return jsonify(error="Leaders are looked after by all the pastors together, so they don't have a single mentor."), 400
    if b.get("leader_id") == "auto":
        g.con.execute("UPDATE users SET leader_id=NULL WHERE id=?", (uid,))
        db.auto_assign(g.con, uid, g.user["id"])
        return jsonify(ok=True)
    lead = g.con.execute("SELECT * FROM users WHERE id=? AND role IN ('leader','pastor')", (b.get("leader_id"),)).fetchone()
    if not lead or lead["id"] == uid:
        return jsonify(error="Pick a leader."), 400
    g.con.execute("UPDATE users SET leader_id=?, assigned_at=? WHERE id=?", (lead["id"], db.now(), uid))
    g.con.execute("INSERT INTO assignments(user_id,leader_id,reason,by_user,created_at) VALUES(?,?,?,?,?)",
                  (uid, lead["id"], f"Reassigned by {g.user['name']}", g.user["id"], db.now()))
    db.notify(g.con, lead["id"], f"{u['name']} was assigned to you by {g.user['name']}.", f"#person/{uid}")
    return jsonify(ok=True)


@app.post("/api/people/<int:uid>/school")
@login_required("leader")
def api_person_school(uid):
    b = body()
    u = g.con.execute("SELECT * FROM users WHERE id=?", (uid,)).fetchone()
    if not can_manage(u) or b.get("status") not in ("auto", "in_school", "graduated", "left"):
        return jsonify(error="You can't change this."), 403
    g.con.execute("UPDATE users SET school_status=? WHERE id=?", (b["status"], uid))
    return jsonify(ok=True)


@app.post("/api/people/<int:uid>/attendance-role")
@login_required("leader")
def api_person_attendance_role(uid):
    """Pastors make someone the general attendance admin (all of CIM Lasustech).
    A team leader makes someone in their own team the team's attendance helper."""
    role = body().get("role", "")
    u = g.con.execute("SELECT * FROM users WHERE id=?", (uid,)).fetchone()
    if not u or role not in ("", "general", "team"):
        return jsonify(error="Pick an attendance role."), 400
    if role == "general" or u["attendance_role"] == "general":
        if not admin():
            return jsonify(error="Only a pastor assigns the general attendance admin."), 403
    elif not (admin() or u["leader_id"] == g.user["id"]):
        return jsonify(error="You can only choose helpers from your own team."), 403
    if role == "team" and not u["leader_id"]:
        return jsonify(error="They aren't in a team yet: assign them a mentor first."), 400
    g.con.execute("UPDATE users SET attendance_role=? WHERE id=?", (role, uid))
    if role:
        where = "all of CIM Lasustech" if role == "general" else "your team"
        db.notify(g.con, uid, f"You're now in charge of attendance for {where}. Open Programs to take and verify attendance.", "#programs")
    return jsonify(ok=True)


def team_card(l, recent):
    ids = [r[0] for r in g.con.execute("SELECT id FROM users WHERE leader_id=? AND status='active'", (l["id"],))]
    q = in_clause(ids)
    members = [dict(r) for r in g.con.execute(f"SELECT id, name, role, department, attendance_role FROM users WHERE id IN {q} ORDER BY "
                                              f"CASE role WHEN 'disciple' THEN 0 WHEN 'member' THEN 1 ELSE 2 END, name")]
    counts = {}
    for m in members:
        counts[m["role"]] = counts.get(m["role"], 0) + 1
    disciples = [m["id"] for m in members if m["role"] in db.GROWTH_ROLES]
    thriving = care.thriving(g.con, disciples, db.week_start())
    week = db.week_start()
    scores = []
    totals = week_totals(disciples, week)
    for m in members:
        if m["role"] in db.GROWTH_ROLES:
            scores.append(week_score(totals[m["id"]], m["role"]))
    # Attendance at the latest programs: verified attendees from the team / team members the program was for.
    att = []
    for p in recent:
        expected = [m for m in members if p["audience"] == "everyone" or m["role"] in db.DISCIPLE_UP]
        came = g.con.execute(f"SELECT COUNT(*) FROM attendance WHERE program_id=? AND status='verified' AND user_id IN {q}", (p["id"],)).fetchone()[0]
        att.append({"title": p["title"], "date": p["starts_at"][:10], "came": came, "expected": len(expected)})
    expected_total = sum(a["expected"] for a in att)
    return {**person_summary(l), "members": members, "counts": counts, "size": len(ids),
            "growth": round(sum(scores) / len(scores)) if scores else None, "thriving": len(thriving),
            "helpers": [m for m in members if m["attendance_role"] == "team"], "attendance": att,
            "attendance_rate": round(100 * sum(a["came"] for a in att) / expected_total) if expected_total else None,
            "alerts": g.con.execute(f"SELECT COUNT(*) FROM alerts WHERE status IN ('open','escalated') AND user_id IN {q}").fetchone()[0]}


@app.get("/api/teams")
@login_required("leader")
def api_teams():
    recent = g.con.execute("SELECT * FROM programs WHERE status IN ('live','ended') OR starts_at<? ORDER BY starts_at DESC LIMIT 3",
                           (db.now_dt().strftime("%Y-%m-%d %H:%M"),)).fetchall()
    if admin():
        leaders = g.con.execute("SELECT * FROM users WHERE role IN ('leader','pastor') AND id IN (SELECT leader_id FROM users WHERE leader_id IS NOT NULL) "
                                "OR role='leader' ORDER BY name").fetchall()
    else:
        leaders = [g.user]
    general = [dict(r) for r in g.con.execute("SELECT id, name, role FROM users WHERE attendance_role='general' ORDER BY name")]
    return jsonify(teams=[team_card(l, recent) for l in leaders], general_admins=general, recent=[dict(p) for p in recent])


@app.post("/api/teams/<int:leader_id>")
@login_required("leader")
def api_team_rename(leader_id):
    if not (admin() or g.user["id"] == leader_id):
        return jsonify(error="Only the team leader or a pastor renames a team."), 403
    g.con.execute("UPDATE users SET team_name=? WHERE id=?", (str(body().get("name", "")).strip()[:60], leader_id))
    return jsonify(ok=True)


@app.get("/api/leaders")
@login_required("pastor")
def api_leaders():
    week = db.week_start()
    out = []
    for l in g.con.execute("SELECT * FROM users WHERE role IN ('leader','pastor') ORDER BY role DESC, name"):
        ids = [r[0] for r in g.con.execute("SELECT id FROM users WHERE leader_id=? AND status='active'", (l["id"],))]
        q = in_clause(ids)
        counts = {r["role"]: r["n"] for r in g.con.execute(f"SELECT role, COUNT(*) n FROM users WHERE id IN {q} GROUP BY role")}
        active = g.con.execute(f"SELECT COUNT(DISTINCT user_id) FROM growth_logs WHERE week_start=? AND user_id IN {q}", (week,)).fetchone()[0]
        pending = g.con.execute(f"SELECT COUNT(*) FROM step_progress WHERE status='submitted' AND user_id IN {q}").fetchone()[0]
        prayer = g.con.execute(f"SELECT COALESCE(SUM(amount),0) FROM growth_logs WHERE activity='prayer' AND week_start=? AND user_id IN {q}",
                               (week,)).fetchone()[0]
        own = {r["activity"]: r["t"] for r in g.con.execute(
            "SELECT activity, SUM(amount) t FROM growth_logs WHERE user_id=? AND week_start=? GROUP BY activity", (l["id"], week))}
        out.append({**person_summary(l), "people": len(ids), "counts": counts, "active": active, "pending": pending,
                    "prayer_week": round(prayer, 1), "own_score": week_score(own, "leader") if l["role"] == "leader" else None,
                    "engagement": round(100 * active / len(ids)) if ids else 0,
                    "best_week": round(g.con.execute("SELECT MAX(t) FROM (SELECT SUM(amount) t FROM growth_logs WHERE user_id=? "
                                                     "AND activity='prayer' GROUP BY week_start)", (l["id"],)).fetchone()[0] or 0, 1)})
    return jsonify(leaders=out)


@app.get("/api/settings")
@login_required("pastor")
def api_settings():
    tg = db.get_setting(g.con, "telegram", {}) or {}
    return jsonify(editing_locked=editing_locked(), copy_editors=copy_editors(), is_master=bool(g.user["is_master"]), socials=socials(),
                   follow={"mode": follow.mode(g.con), "rules": follow.rules(g.con), "rule_labels": follow.RULE_LABELS, "levels": follow.levels(g.con)},
                   tick=tick_status(),
                   telegram={"has_token": bool(telegram.token(g.con)), "token_in_env": bool(os.environ.get("CIM_TELEGRAM_TOKEN")),
                             "chats": telegram.chats(g.con), "token_hint": (tg.get("token") or "")[-4:]},
                   stats=db.get_setting(g.con, "stats", DEFAULT_STATS), videos=db.get_setting(g.con, "videos", {}),
                   feelings=feelings(), heart_videos=db.get_setting(g.con, "heart_videos", {}),
                   steps=[{"key": s["key"], "title": s["title"], "track": t["title"]}
                          for t in db.pathway(g.con).values() for s in t["steps"] if s["kind"] == "video"])


@app.post("/api/settings")
@login_required("pastor")
def api_settings_save():
    b = body()
    if "stats" in b:
        db.set_setting(g.con, "stats", {k: max(0, int(b["stats"].get(k, 0) or 0)) for k in DEFAULT_STATS})
    if "videos" in b:
        db.set_setting(g.con, "videos", {k: youtube_id(v) for k, v in b["videos"].items()})
    if "socials" in b:
        clean = {}
        for k in SOCIALS:
            v = str((b["socials"] or {}).get(k, "")).strip()[:200]
            if k == "email":
                v = v if re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", v) else ""
            elif v and not v.startswith(("https://", "http://")):
                v = "https://" + v.lstrip("/")
            clean[k] = v
        db.set_setting(g.con, "socials", clean)
    if "telegram" in b:
        tg = db.get_setting(g.con, "telegram", {}) or {}
        new_token = str(b["telegram"].get("token") or "").strip()
        if b["telegram"].get("clear_token"):
            tg["token"] = ""
        elif new_token:
            if not re.fullmatch(r"\d{5,}:[\w-]{20,}", new_token):
                return jsonify(error="That doesn't look like a bot token. It comes from @BotFather and looks like 123456789:AAE…"), 400
            tg["token"] = new_token
        tg["chats"] = {k: re.sub(r"[^\w@-]", "", str((b["telegram"].get("chats") or {}).get(k, "")))[:64] for k in telegram.CHATS}
        db.set_setting(g.con, "telegram", tg)
    if "heart_videos" in b:
        clean = {}
        for k, items in b["heart_videos"].items():
            if k in db.FEELING_KEYS:
                clean[k] = [{"title": str(i.get("title", "")).strip()[:120] or "Watch", "youtube": youtube_id(i.get("url", ""))}
                            for i in items if youtube_id(i.get("url", ""))][:20]
        db.set_setting(g.con, "heart_videos", clean)
    return jsonify(ok=True)


def youtube_id(v):
    import re
    v = str(v or "").strip()
    m = re.search(r"(?:v=|youtu\.be/|embed/|shorts/)([\w-]{11})", v)
    return m.group(1) if m else (v if re.fullmatch(r"[\w-]{11}", v) else "")


@app.get("/api/names")
@login_required("leader")
def api_names():
    # Lists, not objects: JSON objects come out key-sorted, and the journey order matters.
    return jsonify(names=db.names(g.con), defaults=db.DEFAULT_NAMES,
                   tracks=[{"key": k, **t, "original": db.PATHWAY[k]} for k, t in db.pathway(g.con).items()])


@app.post("/api/names")
@login_required("leader")
def api_names_save():
    """Leaders and pastors rename the journey, its steps and the sections. Empty means “back to the default”."""
    if not can_edit_copy():
        return locked_error()
    b = body()
    clip = lambda v, n=120: str(v or "").strip()[:n]
    db.set_setting(g.con, "names", {k: clip(b.get("names", {}).get(k), 60) for k in db.DEFAULT_NAMES})
    text = {}
    for key, t in db.PATHWAY.items():
        tv = b.get("tracks", {}).get(key, {})
        text["track:" + key] = {"title": clip(tv.get("title"), 80), "subtitle": clip(tv.get("subtitle"), 140)}
        for s in t["steps"]:
            sv = b.get("steps", {}).get(s["key"], {})
            text[s["key"]] = {"title": clip(sv.get("title"), 80), "desc": clip(sv.get("desc"), 240)}
    db.set_setting(g.con, "pathway_text", text)
    return jsonify(ok=True)


@app.get("/api/copy")
@login_required("leader")
def api_copy():
    saved = copy_saved()
    return jsonify(groups=[{"title": t, "items": [{"key": k, "label": copytext.LABELS[k], "default": copytext.DEFAULTS[k],
                                                   "value": saved.get(k, "")} for k, _, _ in items]} for t, items in copytext.GROUPS])


@app.post("/api/copy/lock")
@login_required("leader")
def api_copy_lock():
    """The master chooses who edits the wording ({"editors": ...}), says editing is finished, or turns it back on ({"locked": ...})."""
    if not g.user["is_master"]:
        return jsonify(error="Only the master account can choose who edits the wording."), 403
    b = body()
    who = b.get("editors") if b.get("editors") in COPY_EDITORS else "none" if b.get("locked") else "leaders"
    db.set_setting(g.con, "copy_editors", who)
    return jsonify(ok=True, locked=who == "none", editors=who)


@app.post("/api/copy")
@login_required("leader")
def api_copy_save():
    """Save changed text: {changes: {key: text}}. An empty text goes back to the default. Returns the new HTML of each."""
    if not can_edit_copy():
        return locked_error()
    saved = dict(copy_saved())
    out = {}
    for k, v in (body().get("changes") or {}).items():
        if k not in copytext.DEFAULTS:
            continue
        v = str(v).replace("\r\n", "\n").strip()[:6000]
        if v and v != copytext.DEFAULTS[k]:
            saved[k] = v
        else:
            saved.pop(k, None)
        raw, filled = copytext.resolve(saved, k, copy_fill())
        out[k] = {"raw": raw, "html": str(copytext.to_html(filled))}
    db.set_setting(g.con, "copy", saved)
    g.copy = saved
    return jsonify(ok=True, items=out)


@app.get("/api/outbox")
@login_required("pastor")
def api_outbox():
    return jsonify(items=[dict(r) for r in g.con.execute("SELECT * FROM outbox ORDER BY id DESC LIMIT 50")])


@app.errorhandler(404)
def not_found(e):
    if request.path.startswith("/api/"):
        return jsonify(error="Not found."), 404
    return render_template("message.html", title="Page not found", text="That page doesn't exist."), 404


# ------------------------------------------------------------------ API: care alerts

@app.get("/api/care")
@login_required("leader")
def api_care():
    """Leaders see alerts about their own disciples. Pastors see everything: leaders, escalations and all disciples."""
    q = ("SELECT a.*, u.name, u.role, u.department, l.name leader_name, h.name handled_name FROM alerts a "
         "JOIN users u ON u.id=a.user_id LEFT JOIN users l ON l.id=a.leader_id LEFT JOIN users h ON h.id=a.handled_by ")
    if admin():
        rows = g.con.execute(q + "ORDER BY a.id DESC LIMIT 200").fetchall()
    else:
        rows = g.con.execute(q + "WHERE a.leader_id=? ORDER BY a.id DESC LIMIT 200", (g.user["id"],)).fetchall()
    return jsonify(items=[dict(r) for r in rows], escalate_hours=care.ESCALATE_AFTER_HOURS,
                   rules=[r["text"] for r in care.DISCIPLE_RULES], leader_rules=[r["text"] for r in care.LEADER_RULES],
                   thriving=care.thriving(g.con, scope_ids(), db.week_start()), wins=wins_for(scope_ids()))


def wins_for(ids):
    """Recent milestones and records of the people in my care (and the movement record, for everyone)."""
    return [dict(r) for r in g.con.execute(
        f"SELECT m.*, u.name, u.role FROM milestones m JOIN users u ON u.id=m.user_id "
        f"WHERE m.user_id IN {in_clause(ids)} OR m.kind='record_week' ORDER BY m.id DESC LIMIT 30")]


@app.post("/api/care/<int:aid>")
@login_required("leader")
def api_care_handle(aid):
    a = g.con.execute("SELECT * FROM alerts WHERE id=?", (aid,)).fetchone()
    if not a or not (admin() or a["leader_id"] == g.user["id"]):
        return jsonify(error="This alert isn't yours to handle."), 403
    note = str(body().get("note", "")).strip()[:300]
    if not note:
        return jsonify(error="Say briefly what you did, e.g. “Called her, she's fine”."), 400
    g.con.execute("UPDATE alerts SET status='handled', handled_at=?, handled_by=?, note=? WHERE id=?",
                  (db.now(), g.user["id"], note, aid))
    return jsonify(ok=True)


# ------------------------------------------------------------------ API: programs and attendance

def attendance_scope():
    """Whose attendance I take and verify: pastors and the general attendance admins, everyone; a team leader,
    their team; a team attendance helper, the team they belong to (their leader included). None for anyone else."""
    u = g.user
    if admin(u) or u["attendance_role"] == "general":
        return None   # everyone
    ids = set()
    if u["role"] == "leader":
        ids.update(r[0] for r in g.con.execute("SELECT id FROM users WHERE leader_id=?", (u["id"],)))
        ids.add(u["id"])
    if u["attendance_role"] == "team" and u["leader_id"]:
        ids.update(r[0] for r in g.con.execute("SELECT id FROM users WHERE leader_id=?", (u["leader_id"],)))
        ids.add(u["leader_id"])
    return ids


def takes_attendance():
    return g.user["role"] in ("leader", "pastor") or g.user["attendance_role"] in ("general", "team")


def may_take(target_id):
    scope = attendance_scope()
    return takes_attendance() and (scope is None or target_id in scope)


def program_dict(p):
    d = dict(p)
    d["reminders"] = json.loads(p["reminders"] or "[]")
    d["reminders_sent"] = json.loads(p["reminders_sent"] or "[]")
    d["repeat_days"] = json.loads(p["repeat_days"] or "[]")
    d["format_used"] = media.program_format(p)
    counts = {r["status"]: r["n"] for r in g.con.execute("SELECT status, COUNT(*) n FROM attendance WHERE program_id=? GROUP BY status", (p["id"],))}
    d["attended"] = counts.get("verified", 0)
    d["pending"] = counts.get("pending", 0)
    mine = g.con.execute("SELECT status FROM attendance WHERE program_id=? AND user_id=?", (p["id"], g.user["id"])).fetchone()
    d["me_attended"] = bool(mine) and mine["status"] != "rejected"
    d["my_status"] = mine["status"] if mine else None
    start = care.parse(p["starts_at"])
    now = db.now_dt()
    d["can_check_in"] = p["status"] == "live" or (p["status"] == "scheduled" and start - timedelta(minutes=30) <= now <= start + timedelta(minutes=p["minutes"]))
    return d


def visible_to_me(p):
    return p["audience"] == "everyone" or g.user["role"] in db.DISCIPLE_UP


@app.get("/api/programs")
@login_required()
def api_programs():
    since = (db.now_dt() - timedelta(days=60)).strftime("%Y-%m-%d")
    rows = [program_dict(p) for p in g.con.execute("SELECT * FROM programs WHERE starts_at>=? OR status='live' ORDER BY starts_at", (since,))
            if visible_to_me(p)]
    return jsonify(items=rows, can_manage=g.user["role"] in ("leader", "pastor"), takes_attendance=takes_attendance(), now=db.now())


@app.get("/api/public/programs")
def api_public_programs():
    """Programs open to everyone, for the LASUSTECH Navigator app (no login): upcoming and live ones.
    The joining link is only shared once a program is live."""
    today = db.now_dt().strftime("%Y-%m-%d")
    items = [{"id": p["id"], "title": p["title"], "description": p["description"] or "", "starts_at": p["starts_at"],
              "minutes": p["minutes"] or 90, "location": p["location"] or "", "status": p["status"],
              "link": p["link"] if p["status"] == "live" else ""}
             for p in g.con.execute("SELECT * FROM programs WHERE audience='everyone' AND status!='ended' AND (starts_at>=? OR status='live')"
                                    " ORDER BY starts_at LIMIT 20", (today,))]
    resp = jsonify(items=items, now=db.now())
    resp.headers["Access-Control-Allow-Origin"] = "*"
    resp.headers["Cache-Control"] = "public, max-age=60"
    return resp


def clean_program(b):
    title = str(b.get("title", "")).strip()[:120]
    try:
        start = datetime.strptime(f"{b.get('date')} {b.get('time')}", "%Y-%m-%d %H:%M")
        minutes = max(10, min(24 * 60, int(b.get("minutes") or 90)))
        rem = sorted({max(0, min(24 * 60, float(h))) for h in (b.get("reminders") or [])}, reverse=True)[:6]
        days = sorted({int(x) for x in (b.get("repeat_days") or []) if 0 <= int(x) <= 6})
    except (TypeError, ValueError):
        return None, "Check the date, the time, the length and the reminders."
    if not title:
        return None, "Give the program a name."
    return {"title": title, "description": str(b.get("description", "")).strip()[:1000], "starts_at": start.strftime("%Y-%m-%d %H:%M"),
            "minutes": minutes, "location": str(b.get("location", "")).strip()[:160], "link": str(b.get("link", "")).strip()[:300],
            "audience": "everyone" if b.get("audience") == "everyone" else "disciples",
            "reminders": json.dumps([int(h) if h == int(h) else h for h in rem]), "email": 1 if b.get("email", True) else 0,
            "telegram": 1 if b.get("telegram", True) else 0,
            "format": b.get("format") if b.get("format") in media.APPLIES else "",
            "repeat_days": json.dumps(days) if days else ""}, None


@app.post("/api/programs")
@login_required("leader")
def api_program_create():
    p, err = clean_program(body())
    if err:
        return jsonify(error=err), 400
    cur = g.con.execute(f"INSERT INTO programs({','.join(p)},created_by,created_at) VALUES({','.join('?' * len(p))},?,?)",
                        (*p.values(), g.user["id"], db.now()))
    if p["repeat_days"]:
        g.con.execute("UPDATE programs SET series_id=id WHERE id=?", (cur.lastrowid,))
        media.generate(g.con, db.now_dt())   # the next few weeks appear straight away
    prog = g.con.execute("SELECT * FROM programs WHERE id=?", (cur.lastrowid,)).fetchone()
    care.announce(g.con, prog, f"New program: {prog['title']}, {care.when_words(care.parse(prog['starts_at']), db.now_dt())}.",
                  f"New program: {prog['title']}", email=False)
    care.reminders(g.con, db.now_dt())   # a reminder that's already due goes out now
    return jsonify(ok=True, id=cur.lastrowid)


@app.post("/api/programs/<int:pid>")
@login_required()
def api_program_update(pid):
    b = body()
    prog = g.con.execute("SELECT * FROM programs WHERE id=?", (pid,)).fetchone()
    if not prog:
        abort(404)
    action = b.get("action")
    leads = rank(g.user["role"]) >= rank("leader") or admin()
    # Going live, ending and deleting stay with leaders and pastors. The media team (anyone who uses the Schedule) can edit the details.
    if not (leads or (can_schedule() and action not in ("live", "end", "delete"))):
        return jsonify(error="You don't have access to this."), 403
    if action == "live":
        g.con.execute("UPDATE programs SET status='live', went_live_at=? WHERE id=?", (db.now(), pid))
        where = prog["link"] or prog["location"]
        care.announce(g.con, prog, f"🔴 {prog['title']} is live now{(': ' + where) if where else ''}. Open the app to check in.",
                      f"Live now: {prog['title']}")
    elif action == "end":
        g.con.execute("UPDATE programs SET status='ended' WHERE id=?", (pid,))
    elif action == "delete":
        if prog["series_id"] and prog["repeat_days"]:   # one occurrence of a recurring program: skip it, don't remake it
            g.con.execute("INSERT OR IGNORE INTO program_skips(series_id, day) VALUES(?,?)", (prog["series_id"], prog["starts_at"][:10]))
        g.con.execute("DELETE FROM programs WHERE id=?", (pid,))
    else:
        p, err = clean_program(b)
        if err:
            return jsonify(error=err), 400
        if p["starts_at"] != prog["starts_at"]:
            p["reminders_sent"] = "[]"   # a new time: the reminders go out again
            p["media_sent"] = "[]"
        g.con.execute(f"UPDATE programs SET {', '.join(k + '=?' for k in p)} WHERE id=?", (*p.values(), pid))
        if p["repeat_days"] != (prog["repeat_days"] or ""):   # marked or unmarked as recurring: it applies to the whole series
            sid = prog["series_id"] or pid
            if p["repeat_days"]:
                g.con.execute("UPDATE programs SET series_id=? WHERE id=?", (sid, pid))
                g.con.execute("UPDATE programs SET repeat_days=? WHERE series_id=?", (p["repeat_days"], sid))
                media.generate(g.con, db.now_dt())
            else:   # stop repeating: the upcoming copies that haven't started go away
                g.con.execute("UPDATE programs SET repeat_days='' WHERE series_id=?", (sid,))
                g.con.execute("DELETE FROM programs WHERE series_id=? AND id<>? AND status='scheduled' AND starts_at>?", (sid, pid, db.now()[:16]))
    return jsonify(ok=True)


# ------------------------------------------------------------------ API: Schedule (the shared calendar)

REMIND_CHOICES = (0, 1, 3, 24, 48, 72, 168)   # hours before it's due: at the time, 1 h, 3 h, a day, 3 days, a week


def can_schedule(u=None):
    """The Schedule is for Sub-team Leaders, Leaders, Pastors and the media team."""
    u = u or g.get("user")
    return bool(u) and (u["role"] in ("subleader", "leader", "pastor") or bool(u["media"]) or admin(u))


def runs_schedule(u=None):
    """Leaders and pastors can change anything on the calendar; others change what they planned or what's theirs."""
    u = u or g.user
    return u["role"] in ("leader", "pastor") or admin(u)


def schedule_required(fn):
    @wraps(fn)
    def wrapper(*a, **kw):
        if not g.user:
            return jsonify(error="Please sign in."), 401
        if not can_schedule():
            return jsonify(error="The Schedule is for leaders, pastors, sub-team leaders and the media team."), 403
        return fn(*a, **kw)
    return wrapper


def task_state(t, now):
    if t["status"] == "done":
        return "done"
    return "overdue" if now > care.task_due(t) else "scheduled"


def task_dict(t, now, names):
    d = {k: t[k] for k in ("id", "title", "notes", "kind", "due_date", "due_time", "assignee_id", "status", "created_by", "idea_id")}
    ids = media.task_assignee_ids(g.con, t["id"]) or ([t["assignee_id"]] if t["assignee_id"] else [])
    d.update(reminders=json.loads(t["reminders"] or "[]"), state=task_state(t, now), assignee=media.task_who(g.con, t, names) or None,
             assignee_ids=ids, everyone=bool(t["everyone"]), creator=names.get(t["created_by"]), done_by=names.get(t["done_by"]),
             can_edit=task_editable(t))
    return d


def task_editable(t):
    """Leaders and pastors change anything; the rest change what they planned or what's theirs (or the whole media team's)."""
    mine = g.user["id"] in ([t["created_by"], t["assignee_id"]] + media.task_assignee_ids(g.con, t["id"]))
    return runs_schedule() or mine or (bool(t["everyone"]) and bool(g.user["media"]))


def schedule_program(p, now):
    media.ensure_duties(g.con, p)
    total, filled = media.duty_counts(g.con, p["id"])
    return {"id": p["id"], "title": p["title"], "date": p["starts_at"][:10], "time": p["starts_at"][11:16], "location": p["location"],
            "format": media.program_format(p), "duties_total": total, "duties_filled": filled, "repeats": json.loads(p["repeat_days"] or "[]"),
            "state": "done" if p["status"] == "ended" or care.parse(p["starts_at"]) + timedelta(minutes=p["minutes"]) < now else "scheduled"}


def schedule_people():
    return [dict(r) for r in g.con.execute(
        "SELECT id, name, role, media FROM users WHERE status='active' AND (role IN ('subleader','leader','pastor') OR media=1 OR is_master=1) "
        "ORDER BY name")]


@app.get("/api/schedule")
@schedule_required
def api_schedule():
    now = db.now_dt()
    try:
        first = datetime.strptime((request.args.get("month") or now.strftime("%Y-%m")) + "-01", "%Y-%m-%d").date()
    except ValueError:
        first = now.date().replace(day=1)
    last = (first.replace(day=28) + timedelta(days=4)).replace(day=1) - timedelta(days=1)
    names = {r["id"]: r["name"] for r in g.con.execute("SELECT id, name FROM users")}
    span = (first.isoformat(), last.isoformat())
    tasks = [task_dict(t, now, names) for t in g.con.execute(
        "SELECT * FROM tasks WHERE due_date BETWEEN ? AND ? ORDER BY due_date, due_time", span)]
    programs = [schedule_program(p, now)
                for p in g.con.execute("SELECT * FROM programs WHERE substr(starts_at,1,10) BETWEEN ? AND ? ORDER BY starts_at", span)
                if visible_to_me(p)]
    mine = [task_dict(t, now, names) for t in g.con.execute(
        "SELECT * FROM tasks WHERE status='scheduled' AND (assignee_id=? OR id IN (SELECT task_id FROM task_assignees WHERE user_id=?) "
        "OR (everyone=1 AND ?) OR (assignee_id IS NULL AND created_by=? AND everyone=0 "
        "AND NOT EXISTS (SELECT 1 FROM task_assignees WHERE task_id=tasks.id))) ORDER BY due_date, due_time LIMIT 8",
        (g.user["id"], g.user["id"], 1 if g.user["media"] else 0, g.user["id"]))]
    ideas = [dict(r, author=names.get(r["user_id"]), can_delete=runs_schedule() or r["user_id"] == g.user["id"]) for r in g.con.execute(
        "SELECT * FROM ideas ORDER BY status='planned', id DESC LIMIT 60")]
    return jsonify(month=first.strftime("%Y-%m"), today=now.date().isoformat(), tasks=tasks, programs=programs, mine=mine,
                   ideas=ideas, people=schedule_people(), runs=runs_schedule(), remind_choices=REMIND_CHOICES)


def clean_task(b):
    title = str(b.get("title", "")).strip()[:120]
    if not title:
        return None, "Give it a name."
    try:
        due = datetime.strptime(str(b.get("date", "")), "%Y-%m-%d").date().isoformat()
        tm = str(b.get("time") or "").strip()
        if tm:
            tm = datetime.strptime(tm, "%H:%M").strftime("%H:%M")
        rem = sorted({int(h) for h in (b.get("reminders") or []) if int(h) in REMIND_CHOICES}, reverse=True)
    except (TypeError, ValueError):
        return None, "Check the date and the time."
    ids = b.get("assignee_ids")
    if ids is None and b.get("assignee_id"):
        ids = [b["assignee_id"]]
    try:
        ids = list(dict.fromkeys(int(i) for i in (ids or [])))
    except (TypeError, ValueError):
        return None, "Pick people from the list."
    if any(i not in {p["id"] for p in schedule_people()} for i in ids):
        return None, "Pick someone who uses the Schedule."
    return {"title": title, "notes": str(b.get("notes", "")).strip()[:1000], "kind": "shoot" if b.get("kind") == "shoot" else "task",
            "due_date": due, "due_time": tm, "assignee_id": ids[0] if ids else None, "reminders": json.dumps(rem),
            "everyone": 1 if b.get("everyone") else 0, "_ids": ids}, None


def task_when(t):
    d = datetime.strptime(t["due_date"], "%Y-%m-%d")
    return d.strftime("%a %d %b") + (f", {datetime.strptime(t['due_time'], '%H:%M').strftime('%I:%M %p').lstrip('0')}" if t["due_time"] else "")


@app.post("/api/tasks")
@schedule_required
def api_task_create():
    b = body()
    t, err = clean_task(b)
    if err:
        return jsonify(error=err), 400
    idea = None
    if b.get("idea_id"):
        idea = g.con.execute("SELECT * FROM ideas WHERE id=?", (int(b["idea_id"]),)).fetchone()
    ids = t.pop("_ids")
    cur = g.con.execute(f"INSERT INTO tasks({','.join(t)},idea_id,created_by,created_at) VALUES({','.join('?' * len(t))},?,?,?)",
                        (*t.values(), idea["id"] if idea else None, g.user["id"], db.now()))
    media.set_task_people(g.con, cur.lastrowid, ids)
    if idea:
        g.con.execute("UPDATE ideas SET status='planned' WHERE id=?", (idea["id"],))
    what = "shoot" if t["kind"] == "shoot" else "task"
    for uid in (set(ids) | (media.team(g.con) if t["everyone"] else set())) - {g.user["id"]}:
        db.notify(g.con, uid, f"{g.user['name']} put you down for a {what}: {t['title']}, {task_when(t)}.", f"#schedule/{t['due_date']}")
    names = {r["id"]: r["name"] for r in g.con.execute("SELECT id, name FROM users")}
    who = media.task_who(g.con, g.con.execute("SELECT * FROM tasks WHERE id=?", (cur.lastrowid,)).fetchone(), names)
    telegram.send(g.con, "media" if what == "shoot" else "leaders",
                  f"📅 New {what}: {t['title']}, {task_when(t)}" + (f" · {who}" if who else "") + f" (planned by {g.user['name']})")
    care.task_reminders(g.con, db.now_dt())   # a reminder that's already due goes out now
    return jsonify(ok=True, id=cur.lastrowid)


@app.post("/api/tasks/<int:tid>")
@schedule_required
def api_task_update(tid):
    t = g.con.execute("SELECT * FROM tasks WHERE id=?", (tid,)).fetchone()
    if not t:
        abort(404)
    if not task_editable(t):
        return jsonify(error="Only the people it's for, whoever planned it, or a leader can change this."), 403
    b = body()
    action = b.get("action")
    if action == "done":
        g.con.execute("UPDATE tasks SET status='done', done_at=?, done_by=? WHERE id=?", (db.now(), g.user["id"], tid))
        for uid in care.task_people(g.con, t) - {g.user["id"]}:
            db.notify(g.con, uid, f"✅ {g.user['name']} marked “{t['title']}” done.", f"#schedule/{t['due_date']}")
    elif action == "undo":
        g.con.execute("UPDATE tasks SET status='scheduled', done_at=NULL, done_by=NULL WHERE id=?", (tid,))
    elif action == "delete":
        g.con.execute("DELETE FROM tasks WHERE id=?", (tid,))
        if t["idea_id"]:
            g.con.execute("UPDATE ideas SET status='new' WHERE id=?", (t["idea_id"],))
    else:
        new, err = clean_task(b)
        if err:
            return jsonify(error=err), 400
        if (new["due_date"], new["due_time"]) != (t["due_date"], t["due_time"]):
            new.update(reminders_sent="[]", overdue_sent=0)   # moved: the reminders go out again
        ids = new.pop("_ids")
        before = set(media.task_assignee_ids(g.con, tid)) | {t["assignee_id"]}
        g.con.execute(f"UPDATE tasks SET {', '.join(k + '=?' for k in new)} WHERE id=?", (*new.values(), tid))
        media.set_task_people(g.con, tid, ids)
        added = set(ids) | (media.team(g.con) if new["everyone"] and not t["everyone"] else set())
        for uid in added - before - {g.user["id"]}:   # only the newly added hear "you're down for this"
            db.notify(g.con, uid, f"{g.user['name']} put you down for: {new['title']}, {task_when(new)}.", f"#schedule/{new['due_date']}")
    return jsonify(ok=True)


@app.post("/api/ideas")
@schedule_required
def api_idea_create():
    text = str(body().get("text", "")).strip()[:600]
    if not text:
        return jsonify(error="Write the idea first."), 400
    g.con.execute("INSERT INTO ideas(text,user_id,created_at) VALUES(?,?,?)", (text, g.user["id"], db.now()))
    telegram.send(g.con, "media", f"💡 New content idea from {g.user['name']}: {text}")
    return jsonify(ok=True)


@app.post("/api/ideas/<int:iid>")
@schedule_required
def api_idea_update(iid):
    idea = g.con.execute("SELECT * FROM ideas WHERE id=?", (iid,)).fetchone()
    if not idea:
        abort(404)
    if not (runs_schedule() or idea["user_id"] == g.user["id"]):
        return jsonify(error="Only whoever dropped it, or a leader, can remove it."), 403
    if body().get("action") == "delete":
        g.con.execute("DELETE FROM ideas WHERE id=?", (iid,))
        g.con.execute("UPDATE tasks SET idea_id=NULL WHERE idea_id=?", (iid,))
    return jsonify(ok=True)


@app.post("/api/people/<int:uid>/media")
@login_required("leader")
def api_person_media(uid):
    """Pastors put anyone on the media team; a leader, people in their own team."""
    u = g.con.execute("SELECT * FROM users WHERE id=?", (uid,)).fetchone()
    if not u:
        abort(404)
    if not (admin() or u["leader_id"] == g.user["id"]):
        return jsonify(error="You can only choose from your own team."), 403
    on = bool(body().get("on"))
    g.con.execute("UPDATE users SET media=? WHERE id=?", (1 if on else 0, uid))
    if on and not u["media"]:
        db.notify(g.con, uid, "You're on the media team. Open Schedule to plan shoots and drop content ideas.", "#schedule")
    return jsonify(ok=True)


# ------------------------------------------------------------------ API: Telegram (pastors)

@app.post("/api/telegram/chats")
@login_required("pastor")
def api_telegram_chats():
    """Groups the bot has seen lately, to pick from. Uses the token typed in (not saved yet) or the saved one."""
    tok = str(body().get("token") or "").strip() or telegram.token(g.con)
    if not tok:
        return jsonify(error="Paste the bot's token first."), 400
    try:
        return jsonify(chats=telegram.recent_chats(tok))
    except RuntimeError as e:
        msg = str(e)
        if "webhook" in msg.lower():
            msg = "This bot already uses a webhook (another tool reads its messages), so it can't list groups here. Paste the group's chat ID instead."
        return jsonify(error=msg), 400


@app.post("/api/telegram/test")
@login_required("pastor")
def api_telegram_test():
    chat = body().get("chat")
    tok, chat_id = telegram.token(g.con), telegram.chats(g.con).get(chat)
    if not tok or not chat_id:
        return jsonify(error="Save the token and this group's chat ID first."), 400
    try:
        telegram.call(tok, "sendMessage", {"chat_id": chat_id, "text": f"✅ CIM Lasustech is connected. {g.user['name']} sent this test from Settings."})
    except RuntimeError as e:
        return jsonify(error=str(e)), 400
    return jsonify(ok=True)


@app.post("/api/programs/<int:pid>/attend")
@login_required()
def api_program_attend(pid):
    prog = g.con.execute("SELECT * FROM programs WHERE id=?", (pid,)).fetchone()
    if not prog or not visible_to_me(prog):
        abort(404)
    if not program_dict(prog)["can_check_in"]:
        return jsonify(error="Check-in opens 30 minutes before the program and when it goes live."), 400
    # A check-in waits for someone with attendance rights to verify it.
    g.con.execute("INSERT OR IGNORE INTO attendance(program_id,user_id,method,status,created_at) VALUES(?,?,?,?,?)",
                  (pid, g.user["id"], "self", "pending", db.now()))
    return jsonify(ok=True)


@app.get("/api/programs/<int:pid>/attendance")
@login_required()
def api_program_attendance(pid):
    prog = g.con.execute("SELECT * FROM programs WHERE id=?", (pid,)).fetchone()
    if not prog:
        abort(404)
    if not takes_attendance():
        return jsonify(error="Only leaders and attendance admins take attendance."), 403
    marks = {r["user_id"]: dict(r) for r in g.con.execute(
        "SELECT a.*, m.name marked_by_name, v.name verified_by_name FROM attendance a LEFT JOIN users m ON m.id=a.marked_by "
        "LEFT JOIN users v ON v.id=a.verified_by WHERE program_id=?", (pid,))}
    roles = db.DISCIPLE_UP if prog["audience"] == "disciples" else tuple(db.ROLES)
    scope = attendance_scope()
    where = "" if scope is None else f"id IN {in_clause(scope)} AND "
    people = g.con.execute(f"SELECT id, name, role, department, leader_id FROM users WHERE {where}status='active' AND role IN {tuple(roles)} ORDER BY name").fetchall()
    rows = [{**dict(p), "present": p["id"] in marks and marks[p["id"]]["status"] != "rejected", "mark": marks.get(p["id"])} for p in people]
    return jsonify(program=program_dict(prog), people=rows, scope="everyone" if scope is None else "team",
                   total_present=sum(1 for m in marks.values() if m["status"] == "verified"),
                   total_pending=sum(1 for m in marks.values() if m["status"] == "pending"))


@app.post("/api/programs/<int:pid>/attendance")
@login_required()
def api_program_mark(pid):
    """Tick someone present (verified at once), untick them, or verify / reject their own check-in."""
    b = body()
    target = g.con.execute("SELECT * FROM users WHERE id=?", (b.get("user_id"),)).fetchone()
    if not target or not may_take(target["id"]):
        return jsonify(error="You can only take attendance for your own team."), 403
    action = b.get("action") or ("present" if b.get("present") else "absent")
    if action == "present":
        g.con.execute("INSERT INTO attendance(program_id,user_id,method,marked_by,status,verified_by,verified_at,created_at) "
                      "VALUES(?,?,?,?,?,?,?,?) ON CONFLICT(program_id,user_id) DO UPDATE SET status='verified', "
                      "verified_by=excluded.verified_by, verified_at=excluded.verified_at",
                      (pid, target["id"], "leader", g.user["id"], "verified", g.user["id"], db.now(), db.now()))
    elif action in ("verify", "reject"):
        status = "verified" if action == "verify" else "rejected"
        if not g.con.execute("UPDATE attendance SET status=?, verified_by=?, verified_at=? WHERE program_id=? AND user_id=?",
                             (status, g.user["id"], db.now(), pid, target["id"])).rowcount:
            return jsonify(error="They haven't checked in."), 400
        if action == "reject":
            prog = g.con.execute("SELECT title FROM programs WHERE id=?", (pid,)).fetchone()
            db.notify(g.con, target["id"], f"Your check-in for {prog['title']} wasn't confirmed. Talk to your leader if you were there.", "#programs")
    else:
        g.con.execute("DELETE FROM attendance WHERE program_id=? AND user_id=?", (pid, target["id"]))
    return jsonify(ok=True)


@app.post("/api/programs/<int:pid>/attendance/verify-all")
@login_required()
def api_program_verify_all(pid):
    scope = attendance_scope()
    if not takes_attendance():
        return jsonify(error="Only leaders and attendance admins verify attendance."), 403
    where = "" if scope is None else f" AND user_id IN {in_clause(scope)}"
    n = g.con.execute(f"UPDATE attendance SET status='verified', verified_by=?, verified_at=? WHERE program_id=? AND status='pending'{where}",
                      (g.user["id"], db.now(), pid)).rowcount
    return jsonify(ok=True, verified=n)


@app.get("/programs/<int:pid>/attendance.csv")
@login_required()
def program_attendance_csv(pid):
    import csv
    import io
    prog = g.con.execute("SELECT * FROM programs WHERE id=?", (pid,)).fetchone()
    if not prog or not takes_attendance():
        abort(404)
    scope = attendance_scope()
    where = "" if scope is None else f" AND a.user_id IN {in_clause(scope)}"
    out = io.StringIO()
    w = csv.writer(out)
    w.writerow(["Name", "Email", "Phone", "Role", "Department", "Team leader", "Checked in at", "How", "Status", "Verified by"])
    for r in g.con.execute("SELECT u.name, u.email, u.phone, u.role, u.department, l.name leader, a.created_at, a.method, a.status, v.name verifier "
                           "FROM attendance a JOIN users u ON u.id=a.user_id LEFT JOIN users l ON l.id=u.leader_id "
                           f"LEFT JOIN users v ON v.id=a.verified_by WHERE a.program_id=?{where} ORDER BY u.name", (pid,)):
        w.writerow([r["name"], r["email"], r["phone"], db.ROLE_INFO[r["role"]]["label"], r["department"], r["leader"] or "", r["created_at"],
                    "Checked in" if r["method"] == "self" else "Marked present", r["status"].capitalize(), r["verifier"] or ""])
    name = "".join(ch if ch.isalnum() else "-" for ch in prog["title"]).strip("-")[:40] or "program"
    return app.response_class(out.getvalue(), mimetype="text/csv",
                              headers={"Content-Disposition": f'attachment; filename="{name}-{prog["starts_at"][:10]}-attendance.csv"'})


# ------------------------------------------------------------------ API: leader-based convenience (visits, levels, adding people)

def follow_required(fn):
    """Leaders (and the master) only, and only while the master has leader-based convenience switched on."""
    @wraps(fn)
    def wrapper(*a, **kw):
        if not g.user:
            return jsonify(error="Please sign in."), 401
        if g.user["role"] not in ("leader", "pastor") and not admin():
            return jsonify(error="This is for leaders."), 403
        if not follow.mode(g.con):
            return jsonify(error="Leader-based convenience is off. The master account turns it on in Settings."), 403
        return fn(*a, **kw)
    return wrapper


@app.post("/api/follow/config")
@login_required("pastor")
def api_follow_config():
    """The master flips the switch; the master and pastors edit the days and thresholds at any time."""
    b = body()
    if "mode" in b:
        if not g.user["is_master"]:
            return jsonify(error="Only the master account can switch leader-based convenience on or off."), 403
        db.set_setting(g.con, "leader_mode", bool(b["mode"]))
    follow.save_config(g.con, b)
    return jsonify(ok=True)


def person_or_404(uid):
    u = g.con.execute("SELECT * FROM users WHERE id=?", (uid,)).fetchone()
    if not u or not can_manage(u):
        abort(403)
    return u


@app.post("/api/people/add")
@follow_required
def api_people_add():
    """A leader adds a person by hand. They're the leader's from the start; there's no sign-in until they join themselves."""
    b = body()
    name = " ".join(str(b.get("name", "")).split())[:80]
    role = b.get("role") if b.get("role") in ("community", "member", "disciple") else "member"
    if len(name) < 3:
        return jsonify(error="Please enter the person's full name."), 400
    email = str(b.get("email", "")).strip().lower()
    if email and not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):
        return jsonify(error="That email doesn't look right. Leave it empty if you don't have it."), 400
    if email and g.con.execute("SELECT 1 FROM users WHERE email=?", (email,)).fetchone():
        return jsonify(error="Someone with that email already has an account."), 400
    email = email or f"p{secrets.token_hex(6)}@{follow.NO_LOGIN}"
    dept = str(b.get("department", "")).strip()[:120]
    key = b.get("level") if b.get("level") in follow.level_keys() else follow.ROLE_START.get(role)
    if role in ("community", "member") and not b.get("level"):
        key = "visiting"
    cur = g.con.execute(
        "INSERT INTO users(name,email,password_hash,phone,gender,department,college,level,session_joined,grad_session,role,status,"
        "leader_id,assigned_at,created_at,follow_level,level_since,managed,on_platform,added_by) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,1,0,?)",
        (name, email, generate_password_hash(secrets.token_urlsafe(24)), str(b.get("phone", "")).strip()[:30],
         str(b.get("gender", ""))[:10], dept, db.college_of(dept) if dept else "", clean_level(b.get("academic_level")),
         clean_session(b.get("session_joined")) or db.current_session(), clean_session(b.get("grad_session")), role, "active", g.user["id"], db.now(), db.now(), key, db.now(), g.user["id"]))
    uid = cur.lastrowid
    g.con.execute("INSERT INTO role_changes(user_id,from_role,to_role,by_user,reason,created_at) VALUES(?,?,?,?,?,?)",
                  (uid, None, role, g.user["id"], f"Added by {g.user['name']}", db.now()))
    g.con.execute("INSERT INTO assignments(user_id,leader_id,reason,created_at) VALUES(?,?,?,?)",
                  (uid, g.user["id"], "Added by their leader", db.now()))
    return jsonify(ok=True, id=uid)


@app.get("/api/people/<int:uid>/growth")
@follow_required
def api_person_growth(uid):
    u = person_or_404(uid)
    if u["role"] not in db.GROWTH_ROLES:
        return jsonify(error=f"{u['name']} keeps a Growth Plan once they're a Disciple."), 400
    week = db.week_start(request.args.get("week") or None)
    logs = [dict(r) for r in g.con.execute("SELECT * FROM growth_logs WHERE user_id=? AND week_start=? ORDER BY log_date, id", (uid, week))]
    return jsonify(week=week, logs=logs, activities=activities(u["role"]))


@app.post("/api/people/<int:uid>/growth")
@follow_required
def api_person_growth_log(uid):
    u = person_or_404(uid)
    if u["role"] not in db.GROWTH_ROLES:
        return jsonify(error=f"{u['name']} keeps a Growth Plan once they're a Disciple."), 400
    err = log_growth(u, body())
    return (jsonify(error=err), 400) if err else jsonify(ok=True)


@app.delete("/api/people/<int:uid>/growth/<int:log_id>")
@follow_required
def api_person_growth_delete(uid, log_id):
    person_or_404(uid)
    g.con.execute("DELETE FROM growth_logs WHERE id=? AND user_id=?", (log_id, uid))
    return jsonify(ok=True)


@app.post("/api/people/<int:uid>/visited")
@follow_required
def api_person_visited(uid):
    """"I visited them": counts as a visit, clears the red flag and moves them on when enough visits are done."""
    u = person_or_404(uid)
    moved = follow.record_visit(g.con, g.user["id"], u, str(body().get("notes", "")).strip()[:500])
    return jsonify(ok=True, moved=moved)


@app.post("/api/people/<int:uid>/level")
@follow_required
def api_person_level(uid):
    u = person_or_404(uid)
    b = body()
    target = follow.next_key(follow.effective_level(u)) if b.get("advance") else b.get("level")
    if target == "done" and u["role"] in ("community", "member", "disciple"):
        # The last level IS being a Sub-team Leader, so the stage has to follow, or the person page keeps saying Disciple.
        if not admin():
            return jsonify(error="Only a pastor can make someone a Sub-team Leader. Ask a pastor to set it."), 403
        set_role(u, "subleader", g.user["id"], f"Set by {g.user['name']}")
    moved = follow.move_level(g.con, u, target, g.user["id"], "Moved by hand") if target else None
    return jsonify(ok=True, moved=moved)


def visit_dict(v, now):
    d = {k: v[k] for k in ("id", "person_id", "visit_date", "start_time", "end_time", "notes", "status", "done_at")}
    d.update(person=v["pname"], state=follow.visit_state(v, now), reminders=json.loads(v["reminders"] or "[]"))
    return d


VISIT_REMINDERS = (1, 3, 24, 72)


@app.get("/api/visits")
@follow_required
def api_visits():
    """My visit calendar. It's personal: every query is limited to the signed-in leader's own rows."""
    now = db.now_dt()
    try:
        first = datetime.strptime((request.args.get("month") or now.strftime("%Y-%m")) + "-01", "%Y-%m-%d").date()
    except ValueError:
        first = now.date().replace(day=1)
    last = (first.replace(day=28) + timedelta(days=4)).replace(day=1) - timedelta(days=1)
    q = "SELECT v.*, p.name pname FROM visits v JOIN users p ON p.id=v.person_id WHERE v.leader_id=? "
    visits = [visit_dict(v, now) for v in g.con.execute(q + "AND v.visit_date BETWEEN ? AND ? ORDER BY v.visit_date, v.start_time",
                                                       (g.user["id"], first.isoformat(), last.isoformat()))]
    mine = [visit_dict(v, now) for v in g.con.execute(q + "AND v.status='scheduled' ORDER BY v.visit_date, v.start_time LIMIT 8", (g.user["id"],))]
    people = [dict(r) for r in g.con.execute("SELECT id, name, role, department, level FROM users WHERE leader_id=? AND status='active' ORDER BY name", (g.user["id"],))]
    flags = [dict(r) for r in g.con.execute(
        "SELECT a.id, a.user_id, a.rule, a.text, u.name, u.department FROM alerts a JOIN users u ON u.id=a.user_id "
        "WHERE a.leader_id=? AND a.level='follow' AND a.status IN ('open','escalated') ORDER BY a.id", (g.user["id"],))]
    return jsonify(month=first.strftime("%Y-%m"), today=now.date().isoformat(), visits=visits, mine=mine, people=people, flags=flags,
                   remind_choices=VISIT_REMINDERS)


def clean_visit(b):
    try:
        day = datetime.strptime(str(b.get("date", "")), "%Y-%m-%d").date().isoformat()
        st, en = (str(b.get(k) or "").strip() for k in ("start", "end"))
        st = datetime.strptime(st, "%H:%M").strftime("%H:%M") if st else ""
        en = datetime.strptime(en, "%H:%M").strftime("%H:%M") if en else ""
        rem = sorted({int(h) for h in (b.get("reminders") or []) if int(h) in VISIT_REMINDERS}, reverse=True)
        pid = int(b.get("person_id"))
    except (TypeError, ValueError):
        return None, "Check the person, the date and the times."
    if en and not st:
        return None, "Add a start time too."
    if st and en and en <= st:
        return None, "The visit has to end after it starts."
    person = g.con.execute("SELECT * FROM users WHERE id=?", (pid,)).fetchone()
    if not person or not can_manage(person):
        return None, "Pick one of your people."
    return {"person_id": pid, "visit_date": day, "start_time": st, "end_time": en, "notes": str(b.get("notes", "")).strip()[:500],
            "reminders": json.dumps(rem)}, None


@app.post("/api/visits")
@follow_required
def api_visit_create():
    v, err = clean_visit(body())
    if err:
        return jsonify(error=err), 400
    g.con.execute(f"INSERT INTO visits({','.join(v)},leader_id,created_at) VALUES({','.join('?' * len(v))},?,?)", (*v.values(), g.user["id"], db.now()))
    follow.reminders(g.con, db.now_dt())   # a reminder that's already due goes out now
    return jsonify(ok=True)


@app.post("/api/visits/<int:vid>")
@follow_required
def api_visit_update(vid):
    v = g.con.execute("SELECT * FROM visits WHERE id=? AND leader_id=?", (vid, g.user["id"])).fetchone()
    if not v:
        abort(404)   # someone else's visit looks like it doesn't exist
    b = body()
    action = b.get("action")
    if action == "done":
        person = g.con.execute("SELECT * FROM users WHERE id=?", (v["person_id"],)).fetchone()
        return jsonify(ok=True, moved=follow.record_visit(g.con, g.user["id"], person, str(b.get("notes", "")).strip()[:500], visit_id=vid))
    if action == "delete":
        g.con.execute("DELETE FROM visits WHERE id=?", (vid,))
        return jsonify(ok=True)
    new, err = clean_visit(b)
    if err:
        return jsonify(error=err), 400
    if (new["visit_date"], new["start_time"]) != (v["visit_date"], v["start_time"]):
        new.update(reminders_sent="[]", overdue_sent=0)   # moved: the reminders go out again
    g.con.execute(f"UPDATE visits SET {', '.join(k + '=?' for k in new)} WHERE id=?", (*new.values(), vid))
    return jsonify(ok=True)



# ------------------------------------------------------------------ API: details, private notes, deleting

ACADEMIC_LEVELS = ("100", "200", "300", "400", "500")


def clean_level(v):
    v = str(v or "").strip()
    return v if v in ACADEMIC_LEVELS else ""


def clean_session(v):
    v = str(v or "").strip()
    m = re.fullmatch(r"(\d{4})/(\d{4})", v)
    return v if m and int(m.group(2)) == int(m.group(1)) + 1 else ""


@app.post("/api/people/<int:uid>/profile")
@login_required("leader")
def api_person_profile(uid):
    """A leader (or pastor) fills in a person's level, sessions, department and tick boxes."""
    u = person_or_404(uid)
    b = body()
    sets = {}
    if any(k in b for k in ("name", "phone", "email", "gender")):
        if not u["managed"]:
            return jsonify(error=f"{u['name']} has their own account, so they edit these themselves."), 403
        if "name" in b:
            name = " ".join(str(b["name"]).split())[:80]
            if len(name) < 3:
                return jsonify(error="Please enter the person's full name."), 400
            sets["name"] = name
        if "phone" in b:
            sets["phone"] = str(b["phone"]).strip()[:30]
        if "gender" in b:
            sets["gender"] = str(b["gender"]).strip()[:10]
        if "email" in b:
            email = str(b["email"]).strip().lower()
            if email and not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):
                return jsonify(error="That email doesn't look right. Leave it empty if you don't have it."), 400
            if email and g.con.execute("SELECT 1 FROM users WHERE email=? AND id<>?", (email, uid)).fetchone():
                return jsonify(error="Someone with that email already has an account."), 400
            sets["email"] = email or (u["email"] if u["email"].endswith("@" + follow.NO_LOGIN) else f"p{secrets.token_hex(6)}@{follow.NO_LOGIN}")
    if "level" in b:
        sets["level"] = clean_level(b["level"])
    for k in ("session_joined", "grad_session"):
        if k in b:
            sets[k] = clean_session(b[k])
    if b.get("department"):
        sets["department"] = str(b["department"]).strip()[:120]
        sets["college"] = db.college_of(sets["department"])
    for k in ("influencer", "hoc", "on_platform", "on_navigator"):
        if k in b:
            sets[k] = 1 if b[k] else 0
    if sets.get("hoc"):
        sets["influencer"] = 1   # an HOC is always an influencer too
    if sets:
        g.con.execute(f"UPDATE users SET {', '.join(k + '=?' for k in sets)} WHERE id=?", (*sets.values(), uid))
    return jsonify(ok=True)


@app.get("/api/people/<int:uid>/note")
@login_required("leader")
def api_person_note(uid):
    """My private note on this person. The query is keyed by the signed-in author: nobody else's note can come back, pastors included."""
    person_or_404(uid)
    row = g.con.execute("SELECT body, updated_at FROM person_notes WHERE person_id=? AND author_id=?", (uid, g.user["id"])).fetchone()
    return jsonify(body=row["body"] if row else "", updated_at=row["updated_at"] if row else None)


@app.post("/api/people/<int:uid>/note")
@login_required("leader")
def api_person_note_save(uid):
    person_or_404(uid)
    text = str(body().get("body", "")).strip()[:6000]
    if not text:
        g.con.execute("DELETE FROM person_notes WHERE person_id=? AND author_id=?", (uid, g.user["id"]))
    else:
        g.con.execute("INSERT INTO person_notes(person_id,author_id,body,updated_at) VALUES(?,?,?,?) "
                      "ON CONFLICT(person_id,author_id) DO UPDATE SET body=excluded.body, updated_at=excluded.updated_at",
                      (uid, g.user["id"], text, db.now()))
    return jsonify(ok=True)


def delete_blocker(u):
    """Why the signed-in user can't delete this person, or None when they can."""
    if not can_manage(u) or u["id"] == g.user["id"]:
        return "You can't delete this person."
    if u["is_master"]:
        return "The master account can't be deleted."
    if u["role"] == "pastor" and not g.user["is_master"]:
        return "Only the master account can delete a pastor."
    if admin() or (u["managed"] and g.user["id"] == (u["added_by"] or u["leader_id"])):
        return None
    return "Leaders can only delete people they added by hand. Ask a pastor."


@app.post("/api/people/<int:uid>/delete")
@login_required("leader")
def api_person_delete(uid):
    u = g.con.execute("SELECT * FROM users WHERE id=?", (uid,)).fetchone()
    if not u:
        abort(404)
    err = delete_blocker(u)
    if err:
        return jsonify(error=err), 403
    if " ".join(str(body().get("confirm", "")).lower().split()) != " ".join(u["name"].lower().split()):
        return jsonify(error="Type their full name to confirm."), 400
    orphans = [r[0] for r in g.con.execute("SELECT id FROM users WHERE leader_id=?", (uid,))]
    g.con.execute("UPDATE users SET sub_id=NULL WHERE sub_id=?", (uid,))
    g.con.execute("DELETE FROM users WHERE id=?", (uid,))   # their visits, notes, growth logs and alerts go with them
    for o in orphans:
        db.auto_assign(g.con, o, g.user["id"])   # people they were leading get a new mentor
    return jsonify(ok=True)


# ------------------------------------------------------------------ API: the media plan for a program, and the duties list

def names_map():
    return {r["id"]: r["name"] for r in g.con.execute("SELECT id, name FROM users")}


@app.get("/api/programs/<int:pid>/media")
@schedule_required
def api_program_media(pid):
    """Who is in charge of what for this program. The duties it needs depend on whether it's physical, online or both."""
    p = g.con.execute("SELECT * FROM programs WHERE id=?", (pid,)).fetchone()
    if not p:
        abort(404)
    media.ensure_duties(g.con, p)
    names = names_map()
    return jsonify(program={"id": p["id"], "title": p["title"], "starts_at": p["starts_at"], "location": p["location"], "link": p["link"],
                            "format": media.program_format(p), "format_set": p["format"], "repeat_days": json.loads(p["repeat_days"] or "[]")},
                   duties=media.duties_for(g.con, pid, names), hidden=media.duties_for(g.con, pid, names, hidden=True),
                   people=schedule_people(), media_reminders=json.loads(p["media_reminders"] or "[]"), remind_choices=media.MEDIA_REMINDERS)


@app.post("/api/programs/<int:pid>/media")
@schedule_required
def api_program_media_save(pid):
    b = body()
    p = g.con.execute("SELECT * FROM programs WHERE id=?", (pid,)).fetchone()
    if not p:
        abort(404)
    ok = {x["id"] for x in schedule_people()}
    start, now = media.parse(p["starts_at"]), db.now_dt()
    try:
        rem = sorted({int(h) for h in (b.get("media_reminders") or []) if int(h) in media.MEDIA_REMINDERS}, reverse=True)
    except (TypeError, ValueError):
        return jsonify(error="Check the reminders."), 400
    sent = [h for h in json.loads(p["media_sent"] or "[]") if h in rem]
    g.con.execute("UPDATE programs SET media_reminders=?, media_sent=? WHERE id=?", (json.dumps(rem), json.dumps(sent), pid))
    if b.get("format") in media.APPLIES:
        g.con.execute("UPDATE programs SET format=? WHERE id=?", (b["format"], pid))
        media.ensure_duties(g.con, g.con.execute("SELECT * FROM programs WHERE id=?", (pid,)).fetchone())

    def assign(duty_id, name, ids, everyone, was_everyone=False):
        ids = [i for i in dict.fromkeys(int(i) for i in (ids or [])) if i in ok]
        before = {r[0] for r in g.con.execute("SELECT user_id FROM duty_assignees WHERE duty_id=?", (duty_id,))}
        g.con.execute("DELETE FROM duty_assignees WHERE duty_id=?", (duty_id,))
        for i in ids:
            g.con.execute("INSERT INTO duty_assignees(duty_id,user_id) VALUES(?,?)", (duty_id, i))
        told = set(ids) - before | (media.team(g.con) if everyone and not was_everyone else set())
        for uid in told - {g.user["id"]}:
            db.notify(g.con, uid, f"{g.user['name']} put you in charge of {name} for {p['title']}, {media.words(start, now)}.", f"#schedule/{p['starts_at'][:10]}")

    for d in b.get("duties") or []:
        row = g.con.execute("SELECT d.*, t.name tname FROM program_duties d LEFT JOIN duty_types t ON t.id=d.type_id WHERE d.id=? AND d.program_id=?",
                            (d.get("id"), pid)).fetchone()
        if not row:
            continue
        name = (row["tname"] or str(d.get("name") or row["name"]).strip()[:60]) or row["name"]
        g.con.execute("UPDATE program_duties SET notes=?, everyone=?, hidden=?, name=? WHERE id=?",
                      (str(d.get("notes", "")).strip()[:300], 1 if d.get("everyone") else 0, 1 if d.get("hidden") else 0, name, row["id"]))
        assign(row["id"], name, d.get("user_ids"), bool(d.get("everyone")), bool(row["everyone"]))
    for n in b.get("new") or []:
        name = str(n.get("name", "")).strip()[:60]
        if not name:
            continue
        type_id = None
        if n.get("applies") in media.APPLIES:   # "add it to every program like this" as well
            top = g.con.execute("SELECT COALESCE(MAX(sort), 0) + 1 FROM duty_types").fetchone()[0]
            type_id = g.con.execute("INSERT INTO duty_types(name,applies,sort) VALUES(?,?,?)", (name, n["applies"], top)).lastrowid
        cur = g.con.execute("INSERT INTO program_duties(program_id,type_id,name,notes,everyone,created_at) VALUES(?,?,?,?,?,?)",
                            (pid, type_id, name, str(n.get("notes", "")).strip()[:300], 1 if n.get("everyone") else 0, db.now()))
        assign(cur.lastrowid, name, n.get("user_ids"), bool(n.get("everyone")))
    return jsonify(ok=True)


@app.get("/api/duty-types")
@schedule_required
def api_duty_types():
    return jsonify(types=[dict(r) for r in g.con.execute("SELECT * FROM duty_types ORDER BY sort, id")], applies=media.APPLIES)


@app.post("/api/duty-types")
@schedule_required
def api_duty_types_save():
    """The media team's list of duties. Rename, change where each applies, switch off, add, remove. All of it is editable."""
    seen = []
    for i, t in enumerate(body().get("types") or []):
        name = str(t.get("name", "")).strip()[:60]
        applies = t.get("applies") if t.get("applies") in media.APPLIES else "both"
        try:
            mins = max(0, min(240, int(t.get("minutes_before") or 0)))
        except (TypeError, ValueError):
            return jsonify(error="Check the minutes."), 400
        if t.get("id") and t.get("delete"):
            g.con.execute("DELETE FROM duty_types WHERE id=?", (int(t["id"]),))   # programs keep it as a duty of their own
            continue
        if not name:
            continue
        if t.get("id"):
            g.con.execute("UPDATE duty_types SET name=?, applies=?, minutes_before=?, sort=?, active=? WHERE id=?",
                          (name, applies, mins, i, 1 if t.get("active", True) else 0, int(t["id"])))
        else:
            g.con.execute("INSERT INTO duty_types(name,applies,minutes_before,sort,active) VALUES(?,?,?,?,?)",
                          (name, applies, mins, i, 1 if t.get("active", True) else 0))
        seen.append(name)
    return jsonify(ok=True)


@app.cli.command("run-checks")
def run_checks():
    """For cron (every 15 minutes): flask --app app run-checks"""
    con = db.connect()
    care.run(con, force=True)
    con.commit()
    pushes.flush(con)
    print("Care watch and reminders done.")


@app.cli.command("create-master")
def create_master():
    """The first real account on a live server: flask --app app create-master
    The master is a pastor who alone can make and remove pastors, and whose stage nobody can change."""
    import getpass
    name, email = input("Full name: ").strip(), input("Email: ").strip().lower()
    dept = input("Department (exactly as in the sign-up list): ").strip()
    pw = getpass.getpass("Password (8+ characters): ")
    if len(pw) < 8 or "@" not in email:
        raise SystemExit("Check the email and use at least 8 characters for the password.")
    con = db.connect()
    if con.execute("SELECT 1 FROM users WHERE email=?", (email,)).fetchone():
        con.execute("UPDATE users SET role='pastor', is_master=1, password_hash=? WHERE email=?", (generate_password_hash(pw), email))
    else:
        con.execute("INSERT INTO users(name,email,password_hash,department,college,role,title,position,is_master,created_at) "
                    "VALUES(?,?,?,?,?,?,?,?,1,?)",
                    (name, email, generate_password_hash(pw), dept, db.college_of(dept), "pastor", "Pastor", "Pastor of CIM Lasustech", db.now()))
    con.commit()
    print(f"{email} is now the master account. Sign in and make leaders from People.")


@app.cli.command("import-navigator")
@click.argument("navigator_db", type=click.Path(exists=True, dir_okay=False))
@click.option("--email", "emails", multiple=True, help="An account to bring over. Repeat for more.")
@click.option("--all", "everyone", is_flag=True, help="Bring over every account with a confirmed email.")
@click.option("--role", default="leader", type=click.Choice(["member", "disciple", "leader"]), help="Their role here (default: leader).")
def import_navigator(navigator_db, emails, everyone, role):
    """Bring Campus Navigator accounts over, so people sign in here with the same email and password.

        flask --app app import-navigator campus.db                      lists the accounts
        flask --app app import-navigator campus.db --email a@b.com      brings one over as a leader

    Only accounts with a confirmed email come across, and an email that already has an account here is skipped.
    The Navigator has no department, so each person adds theirs in Profile the first time (they're asked on Home)."""
    import sqlite3
    nav = sqlite3.connect(f"file:{os.path.abspath(navigator_db)}?mode=ro&immutable=1", uri=True)   # read only: the copy isn't changed
    nav.row_factory = sqlite3.Row
    try:
        accounts = nav.execute("SELECT username, full_name, email, email_verified, password_hash, role FROM users ORDER BY full_name").fetchall()
    except sqlite3.DatabaseError:
        raise SystemExit("That file isn't a Campus Navigator database (database/campus.db, or a copy from database/backups).")
    con = db.connect()
    here = {r[0] for r in con.execute("SELECT email FROM users")}
    wanted = {e.strip().lower() for e in emails}
    if not wanted and not everyone:
        print(f"{len(accounts)} Navigator accounts:")
        for a in accounts:
            email = (a["email"] or "").lower()
            note = "no email: can't come over" if not email else "email not confirmed: can't come over" if not a["email_verified"] \
                else "already has an account here" if email in here else "can come over"
            print(f"  {a['full_name'] or a['username']:<28} {email or '-':<34} {note}")
        print("Bring someone over with --email THEIR@EMAIL (repeat for more), or everyone who can with --all.")
        return
    added, skipped = [], []
    for a in accounts:
        email = (a["email"] or "").lower()
        if not email or not (everyone or email in wanted):
            continue
        if not a["email_verified"]:
            skipped.append(f"{email} (email not confirmed on the Navigator)")
        elif email in here:
            skipped.append(f"{email} (already has an account here)")
        else:
            uid = con.execute("INSERT INTO users(name,email,password_hash,department,college,role,status,title,created_at) VALUES(?,?,?,?,?,?,?,?,?)",
                              ((a["full_name"] or a["username"]).strip(), email, a["password_hash"], "", "", role, "active",
                               "Leader" if role == "leader" else "", db.now())).lastrowid
            con.execute("INSERT INTO role_changes(user_id,from_role,to_role,by_user,reason,created_at) VALUES(?,?,?,?,?,?)",
                        (uid, None, role, None, "Brought over from the Campus Navigator", db.now()))
            here.add(email)
            added.append(email)
    missing = wanted - {(a["email"] or "").lower() for a in accounts}
    con.commit()
    print(f"Brought over {len(added)} as {db.ROLE_INFO[role]['label']}: {', '.join(added) or 'nobody'}.")
    for x in skipped:
        print("  Skipped " + x)
    for x in sorted(missing):
        print(f"  No Navigator account has {x}")
    if added:
        print("They sign in with the same email and password as on the Navigator, then add their department in Profile.")


@app.cli.command("clear-notifications")
def clear_notifications():
    """Empty everyone's notification bell: flask --app app clear-notifications"""
    con = db.connect()
    n = con.execute("DELETE FROM notifications").rowcount
    con.commit()
    print(f"{n} notifications removed.")


@app.cli.command("clean-start")
@click.option("--keep", multiple=True, help="Another account (email) to keep. Repeat for more.")
@click.option("--yes", is_flag=True, help="Don't ask for confirmation.")
def clean_start(keep, yes):
    """Remove every account except the master (and any --keep), with everything they did, plus all programs and
    the email outbox. Website text, names, videos and the Growth Plans stay. Download data/cim.db first as a backup."""
    con = db.connect()
    keep = {e.strip().lower() for e in keep}
    kept = con.execute(f"SELECT id, name, email, role FROM users WHERE is_master=1 OR email IN ({','.join('?' * len(keep)) or 'NULL'})",
                       tuple(keep)).fetchall()
    if not any(1 for k in kept):
        raise SystemExit("There's no master account, so nothing was deleted.")
    missing = keep - {k["email"] for k in kept}
    if missing:
        raise SystemExit(f"No account has these emails: {', '.join(sorted(missing))}. Nothing was deleted.")
    ids = [k["id"] for k in kept]
    gone = con.execute(f"SELECT COUNT(*) FROM users WHERE id NOT IN ({','.join('?' * len(ids))})", ids).fetchone()[0]
    print("Keeping: " + "; ".join(f"{k['name']} <{k['email']}> ({db.ROLE_INFO[k['role']]['label']})" for k in kept))
    print(f"Deleting {gone} other accounts, every program and the email outbox.")
    if not yes and not click.confirm("Go ahead? This can't be undone", default=False):
        raise SystemExit("Nothing was deleted.")
    q = ",".join("?" * len(ids))
    # Deleting a person also removes their journey, Growth Plan, notifications, alerts, milestones and attendance.
    con.execute(f"DELETE FROM users WHERE id NOT IN ({q})", ids)
    con.execute(f"UPDATE users SET leader_id=NULL WHERE leader_id IS NOT NULL AND leader_id NOT IN ({q})", ids)
    con.execute("UPDATE users SET sub_id=NULL")
    for table in ("programs", "outbox"):
        con.execute(f"DELETE FROM {table}")
    db.assign_leaders(con)
    con.commit()
    con.execute("VACUUM")
    print(f"Done. {gone} accounts removed.")


@app.cli.command("set-role")
@click.argument("email")
@click.argument("role", type=click.Choice(db.ROLES))
def set_role_cli(email, role):
    """Change someone's role from the server: flask --app app set-role someone@email.com leader
    The master keeps its master access whatever its role; a new leader is matched with a pastor."""
    con = db.connect()
    u = con.execute("SELECT * FROM users WHERE email=?", (email.strip().lower(),)).fetchone()
    if not u:
        raise SystemExit("No account has that email. They need to sign up first.")
    con.execute("UPDATE users SET role=? WHERE id=?", (role, u["id"]))
    if u["role"] == "subleader" and role != "subleader":
        con.execute("UPDATE users SET sub_id=NULL WHERE sub_id=?", (u["id"],))
    db.assign_leaders(con)
    con.commit()
    pastors = con.execute("SELECT COUNT(*) FROM users WHERE role='pastor'").fetchone()[0]
    print(f"{email} is now a {db.ROLE_INFO[role]['label']}." + (" They keep the master account's access." if u["is_master"] else "")
          + (f" All {pastors} pastors look after them." if role == "leader" and pastors else ""))
    if role == "leader" and not pastors:
        print("There's no pastor yet: make the pastors (People → Change stage → Pastor) and they look after every leader.")


if __name__ == "__main__":
    app.run(debug=DEV, port=int(os.environ.get("PORT", 5100)))
