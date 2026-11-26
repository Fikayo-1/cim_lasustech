# CIM Lasustech

The landing page and discipleship platform of CIM Lasustech (Campus Invasion Movement), LASUSTECH.

- **Landing page** (`/`), kept simple: the headline, About us (mission, vision, our way), Meet the team (tilting leader cards), "Your first step takes two minutes" (one big card), What we do (expanding cards), Stories, the Growth Plan, How's your heart? and Questions, with "Sign up" on every screen.
- **One sign-in** (`/signin`): the app reads your role and opens your dashboard.
- **Sign up** (`/join`): new students become **Members** and are **auto-assigned** to a leader: same department first, then same college, then the least busy leader. They can't sign in until that leader (or a pastor) **confirms** them under **New sign-ups**; a declined sign-up is removed. Confirmed people get the welcome email.
- **Roles**, highest first: Pastor, Leader, **Sub-team Leader**, Disciple, Member, then **Community People** (only a mentor puts someone there, from the person's page). Members and Community People don't see their role; Disciples and up do.
  - **Every pastor looks after every leader**: leaders have no single mentor. All the pastors see every leader, can act on any of them, and get their care alerts, celebrations and requests.
  - A **Sub-team Leader** keeps the disciples' Growth Plan and is tracked by their leader like a disciple; in addition, people in the same team can be made accountable to them (the person's page → *Accountable to*), and they see them under **My people**. Nobody makes a Sub-team Leader by hand: it takes finishing the *Become a Sub-team Leader* journey (placeholder steps, renamable in Names & wording), verified by their leader.
  - The **master** account keeps pastor-level access whatever its role, so it can be a leader who is tracked by the pastors.
- **The Discipleship Pathway** (each student's own journey, only inside the dashboard), taken in order:
  - *The Spiritual Growth Journey*: every new Member's membership journey (Community People take it to become Members again). It starts with **The Launchpad** video, then two more videos (watched to the end), the membership covenant (emailed, signed with your name and accepted from the email link), and a first meeting with your mentor.
  - *Become a Disciple*: opens once the Spiritual Growth Journey is finished: 2 videos and commissioning by your leader.
  - *Become a Sub-team Leader*: opens for Disciples: a video, a faithful Growth Plan confirmed by the leader, and commissioning.
  - Every step is **verified** by the person's leader. When the last step is verified, the person is promoted and emailed.
- **How's your heart?** (`/heart`): videos by how a student feels (down, anxious, lonely, far from God, exam pressure…). Pastors add the video links in Settings. Signed-in students can tap "I'd like to talk" and their mentor is notified and emailed.
- **Names & wording**: leaders and pastors rename the journey, each step and the sections from the dashboard. An empty box goes back to the default.
- **Every text is editable** by leaders and pastors: click **Edit text** on any public page and click the words, or use **Website text** in the dashboard (it also has the covenant, the emails, the feelings and the Growth Plan names). The words live in `copytext.py` as defaults; changes are saved in the database.
- **Care alerts** (three levels): a disciple who drifts (under 2 hours of prayer in 5 days, no Bible study in 5 days, nothing logged in 7 days) is flagged to their leader. A leader who drifts, leaves steps unverified for 3 days or doesn't open the dashboard for 7 days is flagged to the pastors. If a leader doesn't mark a disciple's alert handled within 48 hours, the pastors are warned about both. Alerts close by themselves when things get better. The rules are placeholders at the top of `care.py`.
- **Programs**: leaders and pastors schedule a program (who it's for, where, online link), choose any number of reminders (e.g. 3 days, 1 day and 1 hour before; notifications and optional emails), go live (everyone it's for is notified, and a live bar shows in the dashboard and on the landing page) and take attendance: people tap "I'm here", leaders tick anyone else, and the list downloads as CSV.
- **Attendance verification**: an "I'm here" check-in waits for verification; whoever takes attendance verifies or rejects it (or "Verify all"). Ticking someone present counts as verified. Who takes and verifies attendance: pastors and the **general attendance admin** (assigned by a pastor in People → Attendance) for everyone; each **team leader** for their team, and the **team attendance helpers** the team leader assigns the same way. The CSV shows who verified each one.
- **Teams**: each leader's people form their team (renamable). Pastors see every team: size, members by stage, Growth Plan this week, attendance at the last three programs, attendance helpers, who's doing well and who needs care. Green teams are doing extremely well.
- **Celebrations**: 10, 25, 50, 100, 250, 500 and 1,000 hours of prayer since joining; personal best weeks; and the movement's record week. The person, their mentor and the pastors are told. The Care page shows who's doing well this week (in green) next to who needs care; green leader cards are leaders doing extremely well.
- **Growth Plan**: Disciples keep the disciples' plan (prayer hours Monday to Friday, Bible study, the disciples' podcast, Pauline prayer and the empowerment hour). Leaders keep **their own plan**, which leaders and pastors edit under My Growth Plan → *Edit the leaders' plan* (add, rename or remove activities and set targets; prayer always stays). Pastors, Members and Community People don't keep one and aren't tracked. Weekly targets, a week score and all-time totals; pastors see the disciples and the leaders on separate tabs.
- **Leader dashboard**: Overview, People (filter by stage and school status), each person's page (Growth Plan history, Pathway, stage changes, school status), the team Growth Plan, Verify.
- **Pastor dashboard**: everything above for the whole movement, plus Leaders (each leader's people, engagement, items waiting, their own Growth Plan), reassigning mentors, making leaders and pastors, Settings (Pathway and How's your heart? video links) and the Email outbox.
- **School status**: from "session joined" and "expected graduation" (sessions start in September). Leaders can override it (In school, Graduated, Left school).

## Run it

```bash
python -m venv venv
venv/Scripts/python.exe -m pip install -r requirements.txt
venv/Scripts/python.exe app.py
```

Open http://localhost:5100. The first run creates `data/cim.db` with demo data.

## Demo accounts (development only)

All demo accounts use the password `cim-demo-2026` (or the value of `CIM_DEMO_PASSWORD` when the database was first created).

| Role | Email |
|---|---|
| Pastor | `pastor@cim.test` |
| Leader (Computer Engineering) | `leader@cim.test` |
| Other leaders | `jolaade@cim.test`, `oluwafikayo@cim.test`, `joseph@cim.test`, `daniel@cim.test`, `oluwatofarati@cim.test`, `olamide@cim.test` |
| Members, disciples, Community People | see People in the pastor dashboard |

Demo people are only created in development (`CIM_ENV` not set). On the live server (`CIM_ENV=production`) the database starts empty.

## Accounts: master, pastors, leaders

- **Master**: a pastor who alone can make or remove pastors. Nobody can change the master's stage. Create it on the server (it asks for the name, email, department and password):

  ```bash
  flask --app app create-master
  ```

  In development, `pastor@cim.test` is the master.
- **Leaders**: the person signs up at `/join`, then a pastor opens them in **People**, chooses **Leader** under *Change stage* and saves. From then on, new students in that leader's department are assigned to them automatically.
- **Pastors**: the same, but only the master can choose **Pastor**.
- **From the server**, for any account: `flask --app app set-role someone@email.com leader` (the master keeps its access whatever its role).
- **Campus Navigator accounts**: `flask --app app import-navigator campus.db` lists them; add `--email someone@x.com` (repeat) or `--all` to bring them over as leaders (`--role member` for others). They sign in with the same email and password and add their department on first sign-in.
- **Emptying the notification bells**: `flask --app app clear-notifications`.
- **Editing finished**: the master's button (bottom left, and Settings → Website editing) hides every Edit text button for everyone; it can be turned back on.
- **Starting clean** (removing test accounts): `flask --app app clean-start` keeps only the master (add `--keep someone@email.com` for others) and removes everyone else, their data, all programs and the email outbox, after asking. Website text, names, videos and the Growth Plans stay. Download `data/cim.db` first as a backup.

## Test

```bash
venv/Scripts/python.exe test_flow.py
```

It goes through the whole journey on a fresh database: sign up, auto-assignment, videos, covenant email and signature, mentor meeting, verification, promotion, the Growth Plan, and who can do what.

## The care watch and reminders (cron)

On cPanel, add a cron job every 15 minutes so alerts and reminders go out on time:

```bash
cd ~/cim_lasustech && venv/bin/flask --app app run-checks
```

Without cron, they still run, at most every 15 minutes, whenever someone opens the site. To make that on time
anyway (free): at https://cron-job.org create a job that opens `https://<your-site>/tick` every 15 minutes.

## Profile photos and Meet the team

Profile → **Your photo**: anyone can add one (cropped to the card shape and shrunk in the browser). Leaders and pastors also
set their **Title** and **What you do** under *On the website*; with the photo, that's their card in Meet the team.
Photos are kept in `data/photos/` on the server (never in the deploy zip), so back that folder up with the database.

## Schedule, the media team and Telegram

- **Schedule** (menu, for Sub-team Leaders, Leaders, Pastors and the media team): one shared calendar of programs, leaders'
  tasks and media shoots. Blue: coming up. Green: done. Red: overdue. Dark: nothing planned. Whoever a task or shoot is for
  (and whoever planned it) gets reminders and one overdue notice. **Content ideas** live under the calendar; any idea
  becomes a shoot with **Plan a shoot**.
- **Media team**: a pastor (anyone) or a leader (their own team) opens the person in People and ticks **On the media team**.
- **Telegram**: Settings → Telegram. Paste the bot token from @BotFather (or set `CIM_TELEGRAM_TOKEN` in `cim.env`), add the
  bot to your groups, tap **Find my groups** and pick the everyone / leaders / media group, then **Test**. Programs
  (announcements, reminders, live now) go to the everyone group; tasks to the leaders' group; shoots and ideas to the media group.

## The phone app (installable web app)

CIM Lasustech installs on phones straight from the browser, with no app store:

- **Android (Chrome):** the dashboard menu shows **Install the app**, or use Chrome's menu → *Install app*.
- **iPhone (Safari):** Share → **Add to Home Screen**. **Install the app** in the menu shows these steps.
- **Notifications:** Profile → *Notifications on this phone* → **Turn on** (the Home page also offers it once). Every in-app notification also goes to the phone: program reminders, "live now", steps verified, care alerts, milestones. On iPhone this needs iOS 16.4+ and the installed app.

Push needs nothing extra to install: `webpush.py` does the encryption in plain Python (checked by `test_webpush.py` against Node's own crypto). The server's push key is created in `data/vapid.key` on the first run. **Back it up and never delete it:** a new key silently stops notifications for everyone who turned them on. The site must be on **HTTPS** for install and push to work (cPanel's free AutoSSL is enough).

### Publishing on Google Play (later, $25 once)

1. Go to https://www.pwabuilder.com, enter the live site's address and choose **Package for stores → Android**. Keep the package name it suggests (e.g. `org.cimlasustech.app`) and download the package, which includes the signing key. Keep that key safe.
2. On the server, set `CIM_ANDROID_PACKAGE` to the package name and `CIM_ANDROID_SHA256` to the SHA-256 fingerprint shown by PWABuilder (`assetlinks.json` in the download). Restart the app. Then `https://<your-site>/.well-known/assetlinks.json` proves to Android that the app and the site belong together, so it opens full screen without a browser bar.
3. Create a Google Play developer account ($25 once), upload the `.aab` file, add the store listing (icon, screenshots, description, privacy policy link) and send it for review. New personal accounts must first run a closed test with a group of testers for about two weeks.

The Play app is the same website, so every update to the site reaches the app instantly, with no new upload.

## Settings (environment variables)

| Variable | What it does |
|---|---|
| `CIM_ENV` | `production` on the live server (turns off debug and the development covenant link) |
| `CIM_UTC_OFFSET` | Hours from UTC for all dates and times (default `1`, Nigerian time) |
| `CIM_PUSH_CONTACT` | Contact the push services see, e.g. `mailto:admin@yourdomain` |
| `CIM_ANDROID_PACKAGE`, `CIM_ANDROID_SHA256` | For the Google Play app (see above) |
| `CIM_SECRET` | Session secret (otherwise one is generated in `data/.secret_key`) |
| `CIM_SMTP_HOST`, `CIM_SMTP_PORT`, `CIM_SMTP_USER`, `CIM_SMTP_PASSWORD`, `CIM_SMTP_FROM` | Email server. Without it, emails wait in the pastor's Email outbox |
| `CIM_PUSH_INLINE` | `1` sends phone notifications during the request instead of in a background thread (PythonAnywhere, cPanel) |
| `CIM_TELEGRAM_TOKEN` | The Telegram bot's token (otherwise the one saved in Settings → Telegram) |
| `CIM_MOVED_TO` | The site's new address: every visit is sent there (for the old host after a move) |

Any of these can also go in a `cim.env` file next to `app.py`, one `KEY=value` per line. Settings already in the environment win.

## Hosting

**Step-by-step for PythonAnywhere (free): [DEPLOY.md](DEPLOY.md).** `build_deploy.py` makes the upload zip and the WSGI file.
**Moving to cPanel with your own domain, data included: [CPANEL.md](CPANEL.md).** `build_deploy.py --cpanel` makes the zip and `cim.env`.
**For the leaders: [docs/MVP.md](docs/MVP.md) (what's built) and [docs/VERSION2.md](docs/VERSION2.md) (what's next) and [docs/CONTENT.md](docs/CONTENT.md) (photos, words, videos, tone and the copy brief), also as PDFs; `docs/make_pdfs.py` remakes the PDFs.**
**Moving to telaHosting specifically (buying the plan included): [MOVE_TO_TELAHOSTING.md](MOVE_TO_TELAHOSTING.md).**


Built to run on cheap shared hosting: Flask + SQLite, with no build step and no separate database server.

- **cPanel**: Setup Python App → Python 3.10+ → app root = this folder → startup file `passenger_wsgi.py`, entry point `application`. The settings go in `cim.env` next to `app.py` (read by the site and by cron alike). Full steps in [CPANEL.md](CPANEL.md).
- **PythonAnywhere**: point the WSGI file at `app.app`, the same as the Campus Navigator.

## Brand

The colours and fonts are tokens at the top of `static/css/base.css`. The primary colour is maroon (`--maroon-*`), the secondary is gold (`--gold-*`), and the fonts are Plus Jakarta Sans with Instrument Serif for accents. To rebrand, change them there.

## Placeholders to replace

- Leader photos (they use crops of the group photos for now), testimonies, the covenant text (`COVENANT_TEXT` in `db.py`), landing-page numbers (Settings), the Pathway videos (Settings), the Growth Plan targets (`ACTIVITIES` in `db.py`).
- Importing people from the Campus Navigator is not connected yet.


## Leader-based convenience (new)

Off by default. Only the **master account** can switch it on: Settings → Leader-based convenience. When it is on:

- **Add a person**: leaders add their own people (People → Add a person). They have no sign-in; they are that leader's from the start.
- **Growth Plans**: a leader can fill in a Disciple's Growth Plan from the person's page. The same flags fire for a quiet disciple or a quiet leader (3 days, editable).
- **Visits** (menu): a personal calendar, built like the Schedule, that only the leader who booked a visit can see. Reminders go to that leader only. "I visited" counts the visit and clears the red flag.
- **Levels**: Visits → Programs → Spiritual Growth Journey → Become a Disciple → Become a Sub-team Leader. Visits and program attendance move someone on by themselves; the leader gets a prompt about what to do next.
- **Red flags and reminders**: not visited for 3 days; no check-up for a week (then a notification every day); too long at a level (leader reminded every 2 days, pastors told 2 weeks later); no Growth Plan entry for 3 days (pastors told too).
- **Everything is editable** in Settings, at any time: the days allowed at each level, the visits and programs needed, and every flag timing. Saving applies straight away.

The logic lives in `follow.py`; `test_follow.py` covers it. Run everything with `python -m pytest`.

### People: details, private notes, filters, deleting (new)

- **Details** on a person's page: level, session joined, expected graduation, and tick boxes for Influencer, HOC (always counts as an influencer), Joined this platform, Joined the Navigator app. Leaders can fill these in for their people.
- **My private note**: one note per person per leader. Only the person who wrote it can read it, not even the pastors. Visit reviews (optional) are added to it automatically, and it can be edited any time.
- **People page**: filter by level, session joined, influencers/HOCs, platform, Navigator; sort by name, level, session joined or date added.
- **Deleting**: pastors can delete anyone except the master account (only the master deletes a pastor). Leaders can delete people they added by hand. The full name must be typed to confirm.
- **Sub-team Leader**: a pastor can set it by hand to correct a mistake; moving someone to the last level does the same, so the stage and the journey step stay in step.
- **Visit picker** shows department, level and stage, so two people with the same name can be told apart.

### Media team: duties, several people, recurring programs (new)

- **Several people on one task or shoot**: pick as many people as you like, or **the entire media team** (anyone who joins it later is included). Everyone chosen gets the reminders; only people newly added are told "you're down for this".
- **Media plan for each program** (Schedule → click *Media plan* on a program, or on the Programs page): who is in charge of videography, photography, audio management, live coverage and the waiting-room audio. A duty can have one person, several, or the whole team. Physical programs get videography and photography; online ones get the waiting-room audio (begins 10 minutes before); a program can be marked physical, online or both.
- **Media duties list** (Schedule → *Media duties*): rename, change where each applies, switch off, add or remove. A duty can also be added to one program only, or to every program of a kind. Duties already given to someone stay when a program's format changes.
- **Reminders**: the media team is told 2 days and 1 day before each program (editable per program), each person with their own duties, and the Telegram media group is told which duties still have nobody.
- **Recurring programs**: tick the weekdays in the program form. The next 3 weeks are created automatically with the same crew; untick them all to stop it (upcoming copies go). Deleting one occurrence skips just that one.
- Run `python -m pytest`; `test_media.py` covers all of this.

### People added by hand: who can edit them (new)

The leader who added someone keeps the right to edit them (name, phone, email, department, level, sessions, ticks, notes) even if a pastor later moves them to another mentor. Their current mentor and the pastors can edit them too. Only the adder (or a pastor) can delete them. People who have their own account edit their own name, phone and email themselves.

Programs can be edited by anyone who uses the Schedule (the media team included), at any time, even after the program has happened. Going live, ending a program and deleting it stay with leaders and pastors.
