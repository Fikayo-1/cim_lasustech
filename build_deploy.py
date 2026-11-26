"""Make the upload files: deploy/cim_lasustech.zip, plus the settings for the host.

    venv\\Scripts\\python.exe build_deploy.py YOURNAME     PythonAnywhere: also deploy/wsgi_pythonanywhere.py (DEPLOY.md)
    venv\\Scripts\\python.exe build_deploy.py --cpanel     cPanel: also deploy/cim.env (CPANEL.md)

The zip never contains the database, the push key, the secret key or cim.env, so uploading a new version keeps
everyone's data and settings. The settings file is made once, with a new secret key; later runs keep it (delete it to start over).
"""
import os
import secrets
import sys
import zipfile

BASE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(BASE, "deploy")
SKIP_DIRS = {"venv", "__pycache__", "deploy", ".claude", ".git", "docs", "photos"}   # photos: people's uploads stay on the server
SKIP_FILES = {"cim.db", "cim.db-journal", ".secret_key", "vapid.key", "cim.env"}

WSGI = '''# Paste ALL of this into PythonAnywhere: Web tab -> "WSGI configuration file". Then Reload.
# Keep this file private: CIM_SECRET signs everyone's login.
import os
import sys

path = "/home/{user}/cim_lasustech"
if path not in sys.path:
    sys.path.insert(0, path)

os.environ["CIM_ENV"] = "production"
os.environ["CIM_SECRET"] = "{secret}"
os.environ["CIM_PUSH_INLINE"] = "1"          # PythonAnywhere web apps can't run background threads
os.environ["CIM_PUSH_CONTACT"] = "mailto:{user}@pythonanywhere.com"   # better: your Gmail below

# Emails (welcome, covenant, reminders), sent free through Gmail. See DEPLOY.md step 2.
# Left empty, the site still works: emails wait in the pastor's Email outbox instead.
os.environ["CIM_SMTP_HOST"] = "smtp.gmail.com"
os.environ["CIM_SMTP_PORT"] = "587"
os.environ["CIM_SMTP_USER"] = ""       # e.g. "cimlasustech.app@gmail.com"
os.environ["CIM_SMTP_PASSWORD"] = ""   # the 16-letter Google app password, no spaces
os.environ["CIM_SMTP_FROM"] = "CIM Lasustech <" + os.environ["CIM_SMTP_USER"] + ">"
if not os.environ["CIM_SMTP_USER"]:
    del os.environ["CIM_SMTP_HOST"]

# Optional, for showing the app around: the 50 demo people and leaders, with YOUR password (10+ characters).
# Remove both lines (and data/cim.db) before real students sign up.
# os.environ["CIM_DEMO"] = "1"
# os.environ["CIM_DEMO_PASSWORD"] = "choose-a-long-password"

# After moving to cPanel (CPANEL.md step 11): send every visit to the new address.
# os.environ["CIM_MOVED_TO"] = "https://yourdomain.com"

from app import app as application
'''

ENV = '''# CIM Lasustech settings for cPanel. Upload this file into the app folder (next to app.py), then Restart the app.
# Keep it private: CIM_SECRET signs everyone's login, and the email password is here. One setting per line.
CIM_ENV=production
CIM_SECRET={secret}
CIM_PUSH_INLINE=1
CIM_PUSH_CONTACT=mailto:CHANGE-ME@yourdomain.com

# Emails (welcome, covenant, reminders), from the email account you make in cPanel (CPANEL.md step 2).
# The host is usually mail.yourdomain.com. Leave CIM_SMTP_HOST empty and emails wait in the pastor's Email outbox.
CIM_SMTP_HOST=
CIM_SMTP_PORT=587
CIM_SMTP_USER=
CIM_SMTP_PASSWORD=
CIM_SMTP_FROM=CIM Lasustech <CHANGE-ME@yourdomain.com>

# Telegram (optional): the bot token from @BotFather. You can paste it in Settings → Telegram instead.
CIM_TELEGRAM_TOKEN=
'''


def main():
    if len(sys.argv) != 2 or not (sys.argv[1] == "--cpanel" or sys.argv[1].isidentifier()):
        sys.exit("Usage: python build_deploy.py YOUR_PYTHONANYWHERE_USERNAME   or   python build_deploy.py --cpanel")
    user = sys.argv[1]
    os.makedirs(OUT, exist_ok=True)
    zpath = os.path.join(OUT, "cim_lasustech.zip")
    n = 0
    with zipfile.ZipFile(zpath, "w", zipfile.ZIP_DEFLATED) as z:
        for root, dirs, files in os.walk(BASE):
            dirs[:] = [d for d in dirs if d not in SKIP_DIRS]
            for f in files:
                if f in SKIP_FILES or f.endswith(".pyc"):
                    continue
                full = os.path.join(root, f)
                z.write(full, os.path.relpath(full, BASE).replace(os.sep, "/"))
                n += 1
    if user == "--cpanel":
        epath = os.path.join(OUT, "cim.env")
        kept = " (kept the existing one, same secret key)" if os.path.exists(epath) else ""
        if not kept:
            with open(epath, "w", encoding="utf-8") as f:
                f.write(ENV.format(secret=secrets.token_hex(32)))
        print(f"Made {zpath} ({n} files)\nMade {epath}{kept}\nNext: CPANEL.md step 4.")
        return
    wpath = os.path.join(OUT, "wsgi_pythonanywhere.py")
    if os.path.exists(wpath) and f'/home/{user}/' in open(wpath, encoding="utf-8").read():
        kept = " (kept the existing one, same secret key)"
    else:
        with open(wpath, "w", encoding="utf-8") as f:
            f.write(WSGI.format(user=user, secret=secrets.token_hex(32)))
        kept = ""
    print(f"Made {zpath} ({n} files)\nMade {wpath}{kept}\nNext: DEPLOY.md step 4.")


if __name__ == "__main__":
    main()
