"""Phone notifications: every in-app notification (db.notify) also goes to the devices where the person turned
notifications on. Sent in the background after a request, and again by the care run, so nothing waits on the
push services and nothing is lost if a send fails."""
import os
import secrets
import threading

import db
import webpush

VAPID = webpush.Vapid(os.path.join(os.path.dirname(db.DB_PATH), "vapid.key"),
                      os.environ.get("CIM_PUSH_CONTACT", "mailto:admin@cimlasustech.org"))
_lock = threading.Lock()


def subscribe(con, user_id, sub, device=""):
    endpoint = str(sub.get("endpoint", ""))
    keys = sub.get("keys") or {}
    if not endpoint.startswith("https://") or not keys.get("p256dh") or not keys.get("auth"):
        raise ValueError("That isn't a push subscription.")
    webpush.decode_point(webpush.unb64u(keys["p256dh"]))   # refuses anything that isn't a real P-256 key
    con.execute("INSERT INTO push_subs(user_id,endpoint,p256dh,auth,device,created_at) VALUES(?,?,?,?,?,?) "
                "ON CONFLICT(endpoint) DO UPDATE SET user_id=excluded.user_id, p256dh=excluded.p256dh, auth=excluded.auth",
                (user_id, endpoint, keys["p256dh"], keys["auth"], device[:120], db.now()))


def message(n):
    link = n["link"] or ""
    return {"title": "CIM Lasustech", "body": n["text"], "tag": f"n{n['id']}",
            "url": link if link.startswith("/") else "/app" + (link if link.startswith("#") else "")}


def flush(con=None, limit=200):
    """Send the notifications not yet pushed. Returns how many messages were delivered."""
    own = con is None
    con = con or db.connect()
    sent = 0
    try:
        with _lock:
            claim = -secrets.randbelow(10 ** 9) - 1   # claim the rows first, so two flushes never send the same one twice
            con.execute(f"UPDATE notifications SET pushed=? WHERE id IN (SELECT id FROM notifications WHERE pushed=0 ORDER BY id LIMIT {int(limit)})",
                        (claim,))
            con.commit()
        rows = con.execute("SELECT * FROM notifications WHERE pushed=?", (claim,)).fetchall()
        for n in rows:
            for s in con.execute("SELECT * FROM push_subs WHERE user_id=?", (n["user_id"],)).fetchall():
                try:
                    status = webpush.send(VAPID, s, message(n))
                except OSError:
                    continue   # the push service is unreachable; the in-app notification is still there
                if status in (404, 410):   # the phone unsubscribed or the app was uninstalled
                    con.execute("DELETE FROM push_subs WHERE id=?", (s["id"],))
                elif 200 <= status < 300:
                    sent += 1
                    con.execute("UPDATE push_subs SET last_ok=? WHERE id=?", (db.now(), s["id"]))
        con.execute("UPDATE notifications SET pushed=1 WHERE pushed=?", (claim,))
        con.commit()
    finally:
        if own:
            con.close()
    return sent


def flush_in_background():
    threading.Thread(target=_safe_flush, daemon=True).start()


def _safe_flush():
    try:
        flush()
    except Exception:   # a failed push must never take the site down; the next run tries again
        pass
