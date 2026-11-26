# Moving CIM Lasustech from PythonAnywhere to telaHosting

This moves the live site to **telaHosting** with your own domain, **keeping every account and all progress**.
Plan for about 1½ hours, mostly waiting for the domain and the padlock (https). Nothing on PythonAnywhere is
deleted, so you can always go back.

**What it costs** (telaHosting's site, October 2026): the **Starter – cPanel** plan, **₦12,600 a year**, with a
**free domain for the first year**. telaHosting says the renewal price stays the same. From the second year the domain
renews separately (a `.com.ng` is usually the cheapest; check their price at checkout).

---

## Part A: Buy the hosting (15 minutes)

### 1. Ask one question before you pay

Open telaHosting's live chat or WhatsApp (on https://telahosting.ng) and ask:

> *"Does the Starter cPanel plan include **Setup Python App** with Python 3.10 or newer, and **AutoSSL**?"*

- **Yes** → go on.
- **No** → ask which of their plans does, and buy that one instead. The rest of this guide is the same.

### 2. Order

1. Go to **https://telahosting.ng/python-hosting/**.
2. Choose **Annually**, then **Order Now** under **Starter – cPanel**.
3. **Choose your free domain**, e.g. `cimlasustech.com.ng` or `cimlasustech.org` (whichever is free and available).
4. Pay. telaHosting takes a card (through Stripe), PayPal or Bitcoin. If your naira card is refused, try PayPal.
5. Your account is ready within minutes. The welcome email has your **Client Area** login and the **cPanel** link.

A new domain can take a few hours before it opens. You can do Part B meanwhile.

Below, `yourdomain` stands for your domain and `USER` for your cPanel username (shown at the top right of cPanel).

---

## Part B: Prepare (on your laptop, 10 minutes)

### 3. Build the upload files

In the `cim_lasustech` folder (PowerShell):

```powershell
venv\Scripts\python.exe build_deploy.py --cpanel
```

This makes `deploy\cim_lasustech.zip` (the code) and `deploy\cim.env` (the settings, with a new secret key: keep it private).

### 4. An email account for the app

cPanel → **Email Accounts** → **Create** → `noreply@yourdomain` with a strong password.

### 5. Fill in the settings

Open `deploy\cim.env` in Notepad:

| Line | Put |
|---|---|
| `CIM_PUSH_CONTACT` | `mailto:noreply@yourdomain` |
| `CIM_SMTP_HOST` | the **Outgoing Server** from cPanel → Email Accounts → *Connect Devices* (usually `mail.yourdomain`) |
| `CIM_SMTP_USER` | `noreply@yourdomain` |
| `CIM_SMTP_PASSWORD` | that email account's password |
| `CIM_SMTP_FROM` | `CIM Lasustech <noreply@yourdomain>` |

Save it.

---

## Part C: Set up the app on telaHosting (30 minutes)

### 6. Create the Python app

cPanel → **Setup Python App** → **Create Application**:

| Setting | Value |
|---|---|
| Python version | the newest offered (3.10 or higher) |
| Application root | `cim_lasustech` |
| Application URL | your domain (leave the path empty) |
| Application startup file | `passenger_wsgi.py` |
| Application Entry point | `application` |

Click **Create**. At the top of the page there's a command starting with `source /home/USER/virtualenv/...`. Copy it
somewhere: you need it in step 12.

### 7. Upload the code and settings

1. cPanel → **File Manager** → open `cim_lasustech`.
2. **Upload** `deploy\cim_lasustech.zip` → right-click it → **Extract** → into `/home/USER/cim_lasustech`. Overwrite if asked.
3. **Upload** `deploy\cim.env` into the same folder, next to `app.py`.

### 8. Install Flask

**Setup Python App** → your app → *Configuration files*: type `requirements.txt` → **Add** → **Run Pip Install** → **Restart**.

(No button? cPanel → **Terminal**, paste the `source ...` command from step 6, then `pip install -r requirements.txt`.)

### 9. Turn on https

1. cPanel → **SSL/TLS Status** → tick your domain → **Run AutoSSL**. Wait for the green padlock (can take up to an hour on a new domain).
2. cPanel → **Domains** → turn **Force HTTPS Redirect** on.

Open `https://yourdomain`: the landing page should load.

---

## Part D: Move the data from PythonAnywhere (15 minutes, at a quiet time)

Late at night is best: anything people do on the old site after step 10 won't come across.

### 10. Tidy up and stop the old site

On PythonAnywhere, in a **Bash** console:

```bash
cd ~/cim_lasustech && workon cim-venv
flask --app app clear-notifications
```

(Optional: it empties everyone's notification bell, so nobody starts the new site with old test notices.)

Then **Web** tab → **Disable**. Now nobody can change the data.

### 11. Copy the two files across

1. PythonAnywhere → **Files** → `cim_lasustech/data` → download:
   - `cim.db`: everyone's accounts, journeys, Growth Plans, attendance, website text and settings
   - `vapid.key`: the notifications key (with it, phones that turned notifications on keep receiving them)
2. telaHosting cPanel → **File Manager** → `cim_lasustech/data` → **Upload** both. Say **yes** to overwrite.
3. **Setup Python App** → **Restart**.

**Check:** sign in at `https://yourdomain/signin` with your own account (same email and password as before). Your
people, your website text and the videos should all be there.

### 12. Reminders and care alerts every 15 minutes

cPanel → **Cron Jobs** → *Common Settings*: **Once Per Fifteen Minutes (*/15)** → Command: your `source ...` command
from step 6, then ` && cd /home/USER/cim_lasustech && flask --app app run-checks`. For example:

```bash
source /home/USER/virtualenv/cim_lasustech/3.11/bin/activate && cd /home/USER/cim_lasustech && flask --app app run-checks
```

**Add New Cron Job.** (Your username and Python version are already in the command you copied.)

---

## Part E: Finish the switch (15 minutes)

### 13. Test on your phone

Open `https://yourdomain`:

1. Sign in → Profile → **Notifications on this phone** → **Turn on** → **Send me a test**.
2. Install it: Android → menu → **Install the app**; iPhone → Share → **Add to Home Screen**.
3. Have a friend **Sign up**: confirm them under **New sign-ups**; they get the welcome email (check Spam the first time).
4. If something fails: File Manager → `cim_lasustech/stderr.log`, or Setup Python App → **Restart**.

### 14. Send the old address to the new one

So old links and WhatsApp shares keep working:

1. PythonAnywhere → **Web** tab → **WSGI configuration file** → add this line above `from app import ...`:

   ```python
   os.environ["CIM_MOVED_TO"] = "https://yourdomain"
   ```

2. **Save** → **Enable** the web app again → **Reload**. Every visit to the old address now opens the same page on the new one.
   (Keep clicking "Run until 1 month from today" there for a few months while people get used to the new address.)

### 15. Tell everyone

Post the new address. Anyone who installed the app from the old address should **open the new address, install it
again and turn notifications on again**, then delete the old icon.

---

## Later

- **Bring Navigator accounts over** (leaders sign in with the same email and password they use on the Campus Navigator):
  1. On the Navigator's PythonAnywhere account → **Files** → `campus_navigator/database/backups` → download the newest
     `campus-YYYY-MM-DD.db` (a clean copy; `database/campus.db` works too).
  2. Upload it into `cim_lasustech` on telaHosting, then in cPanel → **Terminal** (after the `source ...` command):

     ```bash
     cd ~/cim_lasustech
     flask --app app import-navigator campus-2026-10-28.db
     ```

     That lists the accounts. Bring people over with `--email`, e.g. `--email someone@gmail.com --email other@gmail.com`
     (they come over as **Leaders**; add `--role member` for others). Each adds their department on first sign-in.
  3. Delete the uploaded `campus-....db` file afterwards.
- **When all the wording is right:** in the dashboard, tap **✓ Editing finished** (only your master account has it).
  Every Edit text button disappears for everyone. Settings → **Website editing** turns it back on.
- **Back up every week:** File Manager → `cim_lasustech/data` → download `cim.db`. **Never delete `vapid.key`.**
- **Updating after code changes:** `venv\Scripts\python.exe build_deploy.py --cpanel` → upload the zip → **Extract** (overwrite) →
  Setup Python App → **Restart**. The database, the push key and `cim.env` are never touched.
- **Emails not sending?** Check `CIM_SMTP_HOST` is exactly the "Outgoing Server" from *Connect Devices* and the port is `587`.
  Until it works, every email waits in the pastor's **Email outbox**, so nothing is lost.
