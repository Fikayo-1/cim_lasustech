# Putting CIM Lasustech online (PythonAnywhere, free)

Your live address will be **https://cimlasustech.pythonanywhere.com**. About 30 minutes. This is the same routine as the Campus Navigator.

> **Use a NEW PythonAnywhere account.** A free account runs only **one** web app, and your existing
> accounts already run the Campus Navigator and Smart Classroom. Sign up with another email and a
> username that becomes the address, e.g. `cimlasustech` → `https://cimlasustech.pythonanywhere.com`.

---

## 1. Create the PythonAnywhere account

pythonanywhere.com → **Pricing & signup** → **Create a Beginner account** → confirm your email.

## 2. A Gmail "sender" for the app's emails (10 min, optional)

Welcome emails, the membership covenant and program reminders go out by email. On the free plan,
**Gmail is the only email service allowed** (about 500 emails a day).

1. Make a Gmail just for the app, e.g. `cimlasustech.app@gmail.com` (not your personal one).
2. In it: **Google Account → Security → 2-Step Verification → On**.
3. Open https://myaccount.google.com/apppasswords → name it `CIM Lasustech` → **Create** → copy the 16 letters.

Skip this and the site still works: every email waits in the pastor's **Email outbox**, and the
covenant step can't be completed (its link is only in the email), so do it before real sign-ups.

## 3. Build the upload files (on your laptop)

In the `cim_lasustech` folder (PowerShell), with your new username:

```powershell
venv\Scripts\python.exe build_deploy.py cimlasustech
```

This makes `deploy\cim_lasustech.zip` (the code, never your database) and
`deploy\wsgi_pythonanywhere.py` (contains a new secret key: keep it private).

## 4. Upload and unzip

1. PythonAnywhere → **Files** → **Upload a file** → `deploy\cim_lasustech.zip`.
2. **Consoles** → **Bash**:

```bash
unzip -o cim_lasustech.zip -d ~/cim_lasustech
```

## 5. Install Flask

Same console:

```bash
mkvirtualenv --python=python3.13 cim-venv
pip install -r ~/cim_lasustech/requirements.txt
```

(If `python3.13` isn't offered, use the newest one shown and pick the same one in step 6.)

## 6. Create the web app

**Web** tab → **Add a new web app** → Next → **Manual configuration** (not "Flask") → the same Python version.

## 7. Point it at the code

| Setting | Value |
|---|---|
| Source code | `/home/cimlasustech/cim_lasustech` |
| Working directory | `/home/cimlasustech/cim_lasustech` |
| Virtualenv | `/home/cimlasustech/.virtualenvs/cim-venv` |

**Static files** → URL `/static/` → Directory `/home/cimlasustech/cim_lasustech/static`

Turn **Force HTTPS** on. Installing the app on phones and notifications only work over https.

## 8. Paste the WSGI file

1. Web tab → click the **WSGI configuration file** link → delete everything in it.
2. Paste all of `deploy\wsgi_pythonanywhere.py`.
3. If you did step 2: fill in `CIM_SMTP_USER` (the app's Gmail) and `CIM_SMTP_PASSWORD` (the 16 letters,
   no spaces), and change `CIM_PUSH_CONTACT` to `mailto:` + that Gmail.
4. **Showing it around with sample people?** Uncomment the two `CIM_DEMO` lines and set your own
   password (10+ characters). The demo pastor is `pastor@cim.test` and the demo leader `leader@cim.test`, both with that password.
5. **Save**.

## 9. Reload and create the master account

Web tab → green **Reload**. Then in the Bash console:

```bash
cd ~/cim_lasustech
workon cim-venv
flask --app app create-master
```

It asks for your name, email, department (exactly as in the sign-up list, e.g. `Computer Engineering`)
and a password (the typing is hidden). The master is the one pastor who can make or remove pastors.
Leaders: they sign up, then you open them in **People** → *Change stage* → **Leader**.

## 10. Check that phone notifications can get out

Free accounts can only reach an approved list of websites, and the push services must be on it.
In the Bash console:

```bash
python3 -c "import urllib.request as u
for h in ['https://fcm.googleapis.com', 'https://updates.push.services.mozilla.com', 'https://web.push.apple.com']:
    try: u.urlopen(h, timeout=10); print('OK  ', h)
    except Exception as e: print('OK  ' if hasattr(e, 'code') else 'FAILED', h, e)"
```

- `OK` (even with an error like 404 or 406): that push service is reachable. Fine.
- `FAILED ... Tunnel connection failed: 403 Forbidden`: free accounts can't reach it. Ask PythonAnywhere to
  allow it (Help → *Request a site be added to the allowlist*, mentioning it's the Web Push service),
  or use the $5/month **Hacker** plan, which has no limit. Everything else in the app still works:
  people simply get the notifications in the app's bell instead of on the phone.

`fcm.googleapis.com` covers Chrome and Android; `web.push.apple.com` covers iPhones.

## 11. Test it

On your phone, open **https://cimlasustech.pythonanywhere.com**:

1. The landing page loads, then **Sign in** with the master account.
2. Profile → **Notifications on this phone** → **Turn on** → **Send me a test**.
   On a Windows laptop, also turn on Google Chrome under Settings → System → Notifications.
3. Install it: Android shows **Install the app** in the menu; iPhone → Share → **Add to Home Screen**.
4. Have a friend **Sign up**: they should be matched with a leader from their department,
   and get the welcome email (check Spam the first time).
5. If anything fails: Web tab → **Error log**.

## 12. Every month: keep it alive

Free web apps stop unless you visit the Web tab and click **"Run until 1 month from today"**. Set a reminder.

---

## Back up two things

- `~/cim_lasustech/data/cim.db`: everyone's accounts, journeys, Growth Plans and attendance.
  Files tab → `cim_lasustech/data` → download it now and then.
- `~/cim_lasustech/data/vapid.key`: the push key. **Never delete it.** If it changes, notifications
  quietly stop for everyone who turned them on.

## Updating the site after code changes

1. `venv\Scripts\python.exe build_deploy.py cimlasustech` (keeps the same WSGI file and secret key)
2. Upload the new zip (Files tab), then in Bash: `unzip -o cim_lasustech.zip -d ~/cim_lasustech`
3. Web tab → **Reload**. The database, push key and your WSGI settings are never touched.

## Limits of the free plan (fine for a trial)

- **Reminders and care alerts** run when someone opens the site (at most every 15 minutes), because free
  accounts can't schedule a task more than once a day. With students using the app daily that's plenty.
  On a paid plan, add a scheduled task every 15 minutes: `cd ~/cim_lasustech && ~/.virtualenvs/cim-venv/bin/flask --app app run-checks`
  Free alternative: at https://cron-job.org (free account) create a job that opens `https://cimlasustech.pythonanywhere.com/tick`
  every 15 minutes. Each visit sends whatever is due, so Telegram and phone reminders go out on time.
- **Going live with emails ticked** sends one email per person while you wait, so with hundreds of people it can
  take a while. For big programs, untick "Also send reminders by email": phone and in-app notifications still go out.
- One web worker serves everyone in turn: a few hundred people at once is fine. For a big launch day, a paid plan adds workers.

## Before real students sign up (if you used the demo)

Remove the two `CIM_DEMO` lines from the WSGI file, delete `data/cim.db` (Files tab), **Reload**, and run
`flask --app app create-master` again. The database starts empty and real.
