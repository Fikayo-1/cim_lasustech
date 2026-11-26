# CIM Lasustech: the app, version 1 (MVP)

*What has been built so far. For the pastors and leaders of CIM Lasustech. October 2026.*

CIM Lasustech is the website and app of the Campus Invasion Movement at LASUSTECH. It does two jobs:

1. **The public website** welcomes students and invites them to sign up.
2. **The dashboard** walks every person through their discipleship, and gives leaders and pastors a clear view
   of their people: who is growing, who needs care, who came to programs.

It runs in any phone browser and **installs like an app** (no app store needed), with notifications on the phone.

---

## 1. Who is who

| Role | Who they are | What they see |
|---|---|---|
| **Pastor** | The pastors of CIM Lasustech (currently two) | Everything: every person, every leader, every team. Both pastors look after **every leader** together. |
| **Leader** | Team leaders | Their own team: people, Growth Plans, steps to verify, care alerts, attendance. Keep the **leaders' Growth Plan**; tracked by the pastors. |
| **Sub-team Leader** | Disciples who lead a few people within a leader's team | Same Growth Plan as a disciple and tracked by their leader like one; some people are **accountable to them** (their "My people" page). |
| **Disciple** | Commissioned disciples | Their journey and the disciples' **Growth Plan**. |
| **Member** | Everyone who signs up | Their journey: The Spiritual Growth Journey. |
| **Community People** | People a mentor places here | A gentler space; they can take the membership journey again. |

- **The master account** (the founder's) keeps full pastor-level access while being a leader who is tracked by the pastors. Only the master makes or removes pastors.
- **Members and Community People don't see their role.** Disciples and up do.
- **There are no badges or "seals".**

## 2. The public website

Built to be simple ("less is more"), in this order:

1. **The headline**: *We don't just fill rooms. We raise disciples who raise disciples.* with **Sign up** and **See who we are**.
2. **About us**: the campus rush (*Lectures. Assignments. Exams. Another semester gone.*), the question that matters, who we are, and our mission, vision and way.
3. **Meet the team**: pastors and leaders (cards that tilt on hover).
4. **Your first step takes two minutes**: one big card with *It's for you if you want to…* and the Sign up button.
5. **What we do**: five weekly rhythms (prayer, the Word, mentorship, podcast and Pauline prayer, empowerment hour).
6. **In their words**: students' words, each with a name and role.
7. **What happens after you sign up**: four simple steps and a Sign up button.
8. **The Growth Plan** (the disciples' plan).
9. **How's your heart?**: a changing question and a button to a page of videos for whatever a student is going through, with *I'd like to talk*, which tells their mentor.
10. **Questions** (FAQ), then a closing call to sign up.

Our **Instagram and TikTok** (cim_lasustech) are in the footer and the menus, in their own colours; a WhatsApp
community link and a contact email appear there too once added in Settings.
A bar at the top shows a program that is **live now** or coming up next.

## 3. Signing up and signing in

- **Sign up** takes two minutes: name, email, phone, department, level, sessions.
- Each new person is **matched with a leader automatically**: same department first, then same college, then the least busy leader.
- **A leader (or a pastor) confirms every new sign-up** before they can sign in, under **New sign-ups** (also shown at the top of their Overview). Declined sign-ups are removed. Confirmed people get the welcome email.
- **One sign-in for everyone**: the app opens the right dashboard for each person.

## 4. The Discipleship Pathway (inside the dashboard only)

Journeys taken in order. Every step is **verified** by the person's leader:

1. **The Spiritual Growth Journey** (the membership journey): *The Launchpad* video, two more videos, the **membership covenant** (emailed, signed with their name and accepted from the email), and a first meeting with their mentor.
2. **Become a Disciple**: two teachings and commissioning by their leader.
3. **Become a Sub-team Leader**: a teaching, a faithful Growth Plan confirmed by their leader, and commissioning. *Nobody can make someone a Sub-team Leader by hand; finishing this journey is the only way.*

All journey names and steps can be renamed. Videos are set in Settings (YouTube links).

## 5. The Growth Plan

- **Disciples and Sub-team Leaders** keep the disciples' plan: prayer hours (Monday to Friday), Bible study, the disciples' podcast, Pauline prayer and the empowerment hour, with weekly targets.
- **Leaders** keep **their own plan**, which leaders and pastors edit (add, rename or remove activities and set targets; prayer always stays).
- **Pastors, Members and Community People** don't keep one and aren't tracked.
- Each person sees their week, a week score and all-time totals. Leaders see their team; pastors see the disciples and the leaders on separate tabs.

## 6. Care

- **Care alerts on three levels.** A disciple who drifts (little prayer, no Bible study, nothing logged) is flagged to their leader. A leader who drifts, leaves steps unverified or stops opening the dashboard is flagged to **all the pastors**. If a leader doesn't respond to an alert within 48 hours, the pastors are told.
- **Celebrations**: prayer milestones (10, 25, 50, 100… hours), personal best weeks and the movement's record week. The person, their mentor and the pastors are told. People doing very well show in **green**.

## 7. Programs and attendance

- Leaders and pastors schedule programs with **any number of reminders** (e.g. 3 days, 1 day and 1 hour before), then **go live**: everyone it's for is notified.
- People tap **I'm here**; check-ins wait for **verification**. A **general attendance admin** (chosen by a pastor) takes attendance for everyone, and **team helpers** (chosen by team leaders) for their team.
- Attendance downloads as a spreadsheet (CSV).

## 8. Teams and leaders

- **Teams**: each leader's people form their team. Pastors see every team: size, stages, Growth Plan, attendance, helpers, who's doing well and who needs care.
- **Leaders page** (pastors): each leader's people, engagement, items waiting and their own Growth Plan.
- **People**: everyone in your care, filtered by stage and school status, with each person's full page.

## 9. Notifications and the phone app

- **Install it**: Android shows *Install the app*; on iPhone, Share → *Add to Home Screen*.
- **Phone notifications** for reminders, "live now", verified steps, care alerts, milestones and new sign-ups.
- Works on a weak connection, and fits iPhone screens with a notch.

## 10. Editing the words

- **Every word on the website and in the dashboard is editable** by leaders and pastors: tap **✎ Edit text**, then tap the words. The button can be **dragged** out of the way.
- Everything is also listed under **Website text**; journey names under **Names & wording**.
- **When all the wording is right**, the master taps **Editing finished** in the dashboard menu ("Are you sure?"). Every Edit text button disappears for everyone. Settings can turn it back on.

## 11. Behind the scenes

- **Hosting**: live on PythonAnywhere for now. A step-by-step move to **telaHosting** with our own domain is written and ready (data included).
- **Speed**: tested with 1,000+ people; every page answers in under about 85 milliseconds.
- **Safety**: login only over https, unconfirmed sign-ups can't sign in, and tests run on every change.
- **Tools for the master**: bring Campus Navigator accounts across (same email and password), clear all notifications, and start clean (remove test accounts).

## 12. The other documents

- **Copy and content**: the photos, words and videos we need, how we talk, and the copy brief for the copywriters.
- **Version 2**: what we plan to build next.
