# Moving CIM Lasustech to cPanel (your own domain)

This moves the live site from PythonAnywhere to a cPanel host, **with everyone's accounts and progress**.
About an hour. Nothing on PythonAnywhere is deleted, so you can always go back.

> **Before you pay for hosting**, ask the host: *"Does this plan have **Setup Python App** in cPanel
> (Python 3.10 or newer)?"* and *"Is free SSL (AutoSSL) included?"* Without Setup Python App, the app can't run.

---

## 1. Buy the hosting and domain

Buy the plan and the domain (e.g. `cimlasustech.org` or `cimlasustech.com.ng`) from the host. When the domain
is new, it can take a few hours before it opens. Then log in to **cPanel** (the host emails the link).

Below, `yourdomain.com` is your domain and `USER` is your cPanel username (top right of cPanel).

## 2. An email account for the app (5 min)

cPanel → **Email Accounts** → **Create** → e.g. `noreply@yourdomain.com` with a strong password.
The app sends the welcome emails, the covenant and reminders from it. Keep the password for step 3.

## 3. Build the upload files (on your laptop)

In the `cim_lasustech` folder (PowerShell):

```powershell
venv\Scripts\python.exe build_deploy.py --cpanel
```

This makes `deploy\cim_lasustech.zip` (the code, never your database) and `deploy\cim.env` (the settings,
with a new secret key: keep it private). Open `deploy\cim.env` in Notepad and fill in:

| Line | Put |
|---|---|
| `CIM_PUSH_CONTACT` | `mailto:noreply@yourdomain.com` |
| `CIM_SMTP_HOST` | `mail.yourdomain.com` (cPanel → Email Accounts → *Connect Devices* shows the exact "Outgoing Server") |
| `CIM_SMTP_USER` | `noreply@yourdomain.com` |
| `CIM_SMTP_PASSWORD` | the email account's password |
| `CIM_SMTP_FROM` | `CIM Lasustech <noreply@yourdomain.com>` |

Save it.

## 4. Create the Python app

cPanel → **Setup Python App** → **Create Application**:

| Setting | Value |
|---|---|
| Python version | the newest offered (3.10 or higher) |
| Application root | `cim_lasustech` |
| Application URL | your domain (leave the path empty) |
| Application startup file | `passenger_wsgi.py` |
| Application Entry point | `application` |

Click **Create**. Keep this page open: at the top it shows a command starting with `source /home/USER/virtualenv/...`.
You need it in step 9.

## 5. Upload the code and the settings

1. cPanel → **File Manager** → open the `cim_lasustech` folder (step 4 made it).
2. **Upload** `deploy\cim_lasustech.zip`, then right-click it → **Extract** (into `/home/USER/cim_lasustech`). Overwrite if asked.
3. **Upload** `deploy\cim.env` into the same folder, next to `app.py`.

## 6. Install Flask

Back in **Setup Python App** → your app → under *Configuration files* type `requirements.txt` → **Add** →
**Run Pip Install**. Then **Restart**.

(No button? cPanel → **Terminal**, paste the `source ...` command from step 4, then `pip install -r requirements.txt`.)

## 7. Turn on https

1. cPanel → **SSL/TLS Status** → tick your domain → **Run AutoSSL**. Wait until it shows a green padlock.
2. cPanel → **Domains** → turn **Force HTTPS Redirect** on for your domain.

Installing the app on phones, notifications and signing in all need https.

Open `https://yourdomain.com`: the landing page should load (with nobody in it yet).

## 8. Copy the live database over from PythonAnywhere

Do this at a quiet time (late at night is best). Anything people do on the old site after this step won't come across.

1. **Stop the old site**: PythonAnywhere → **Web** tab → **Disable** (at the bottom). Now nobody can change the data.
2. **Download two files**: PythonAnywhere → **Files** → `cim_lasustech/data` → click the download icon next to:
   - `cim.db`: everyone's accounts, journeys, Growth Plans, attendance and settings
   - `vapid.key`: the notifications key (with it, phones that turned notifications on keep receiving them)
3. **Upload them**: cPanel → **File Manager** → `cim_lasustech/data` → **Upload** both files. Say **yes** to overwrite.
   (Using the same `.secret_key` isn't needed: everyone simply signs in once on the new address.)
4. **Setup Python App** → **Restart**.

**Check:** sign in at `https://yourdomain.com/signin` with your master account. Your people, the Website text you
edited and the videos should all be there.

## 9. Reminders and care alerts every 15 minutes (cron)

cPanel → **Cron Jobs** → *Common Settings*: **Once Per Fifteen Minutes (*/15)** → Command: the `source ...` command
from step 4, then ` && flask --app app run-checks`. It looks like this (yours has your username and Python version):

```bash
source /home/USER/virtualenv/cim_lasustech/3.11/bin/activate && cd /home/USER/cim_lasustech && flask --app app run-checks
```

**Add New Cron Job**. Program reminders, "live now" notices and care alerts now go out on time, even when nobody opens the site.

## 10. Test it

On your phone, open `https://yourdomain.com`:

1. Sign in, then Profile → **Notifications on this phone** → **Turn on** → **Send me a test**.
2. Install it: Android → menu → **Install the app**; iPhone → Share → **Add to Home Screen**.
3. Have a friend **Sign up**: you get a "New sign-up" notification; confirm them and they get the welcome email
   (check Spam the first time).
4. If something fails: File Manager → `cim_lasustech` → open `stderr.log`, or Setup Python App → **Restart**.

## 11. Send the old address to the new one

So old links and WhatsApp shares keep working:

1. PythonAnywhere → **Web** tab → open the **WSGI configuration file** and add this line above `from app import ...`:

   ```python
   os.environ["CIM_MOVED_TO"] = "https://yourdomain.com"
   ```

2. **Save**, then **Enable** the web app again (and **Reload**). Every visit to the old address now jumps to the
   same page on the new one. (It keeps working as long as you click "Run until 1 month from today" there monthly.)

## 12. Tell everyone

Post the new address. People who installed the app from the old address should **open the new address,
install it again and turn notifications on again** there, then remove the old icon.

---

## Back up every week

cPanel → File Manager → `cim_lasustech/data` → download `cim.db` (and once, `vapid.key`). Many hosts also have
**Backup** in cPanel for the whole account. **Never delete `vapid.key`**: a new one silently stops notifications for everyone.

## Updating the site after code changes

1. `venv\Scripts\python.exe build_deploy.py --cpanel` (keeps your `cim.env`)
2. File Manager → upload the new zip into `cim_lasustech` → **Extract** → overwrite.
3. Setup Python App → **Restart**. The database, push key and `cim.env` are never touched.

## If emails don't send

Some hosts block sending to outside servers. Check that `CIM_SMTP_HOST` is exactly the "Outgoing Server" from
cPanel → Email Accounts → *Connect Devices*, and the port is `587`. Until it works, every email waits in the
pastor's **Email outbox** in the dashboard, so nothing is lost.
