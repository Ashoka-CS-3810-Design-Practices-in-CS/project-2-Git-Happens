## Ashoka Lost and Found with Map

This is a web app that helps people at Ashoka University find lost things. You report a lost or found item, drop a pin on the campus map, and the app suggests likely matches. If you lost something, you can also add the places you went that day.

Built for CS-3810 Design Practices in Computer Science by team **Git happens**.

**Live site:** _add the link here once it is up_

---

## What you can do

| Feature | Where |
| --- | --- |
| Sign up with an Ashoka email only, confirm it from the email, log in and out | `/accounts/` |
| Report a lost or found item: what it is, category, when, where (click the map or pick a nearby place) and up to 5 photos | `/reports/new/` |
| Choose who sees the location (exact, nearby place only, or hidden) and whether your visited places are public | Report form |
| See open reports as pins on the campus map (red for lost, green for found), filter by type and category | `/map/` |
| Browse all open reports as a list and filter by words, lost or found, category, status, dates and nearby place | `/reports/browse/` |
| Add the places you went, in order, on a map: drag, reorder, remove; each change saves straight away | Report page → See visited places |
| The app suggests likely matches by itself as soon as a report is saved or changed: score from distance (to the pin or the visited places), shared words and time, best 5 shown | Report page → Possible matches |
| Possible matches for your report: accept with "That's mine" or dismiss with "Not mine" | Report page → Possible matches |
| Tell an owner "This may be your item" from one of your found reports | Someone else's lost report |
| Private chat between owner and finder, opened when a match is accepted or with "Contact reporter". New messages appear without reloading, and email and phone numbers are never shown | `/chats/` |
| Handover: the owner taps "I got it back" and the finder "I handed it over"; when both have, both reports are recovered. Either can cancel | Report page |
| Mark a lost item as recovered (found it yourself), or close a report. Its chats then become read-only | Report page |
| Reports with no activity for 90 days expire and leave the map; the owner can reopen them | Report page |
| Flag a report or a chat message as inappropriate | "Report this post" / in a chat |
| Moderators keep, hide or remove flagged posts with a reason; the poster is emailed | `/moderation/` |

The app uses no AI while it runs.

---

## Run it on your laptop

You need Python 3.13 and PostgreSQL.

1. Get the code and make a virtual environment:

   ```
   git clone https://github.com/Ashoka-CS-3810-Design-Practices-in-CS/project-2-Git-Happens.git
   cd project-2-Git-Happens
   python3 -m venv .venv
   source .venv/bin/activate          # Windows: .venv\Scripts\activate
   pip install -r requirements.txt
   ```

2. Make an empty database called `lostfound` in PostgreSQL.

3. Copy `.env.example` to `.env` and fill in your own values. `.env` is in `.gitignore`, so it never goes to GitHub.

4. Make the tables, load the campus outline and named places from OpenStreetMap (needs internet), and add the demo data:

   ```
   python manage.py migrate
   python manage.py import_campus
   python manage.py load_demo_data --password <pick a password>
   python manage.py runserver
   ```

5. Open http://127.0.0.1:8000 and log in as one of the demo users below, with the password you picked.

| Demo user | Role |
| --- | --- |
| `aarav.demo@ashoka.edu.in` | Student |
| `diya.demo@ashoka.edu.in` | Student |
| `meera.demo@ashoka.edu.in` | Moderator (sees the Moderation page) |

The demo data has a suggested match, a chat in progress, a finished recovery, a visited path and a flag waiting for a moderator. Running `load_demo_data` again resets just the demo users and their reports.

Until you set `EMAIL_BACKEND`, emails (like the sign-up link) are printed in the terminal instead of being sent.

### Settings

All settings come from environment variables (or `.env`). Never put real values in the code.

| Setting | What it is | Example |
| --- | --- | --- |
| `SECRET_KEY` | Django's secret key. Required | a long random string |
| `DEBUG` | `True` on your laptop, `False` on the live site | `True` |
| `DATABASE_URL` | Where the database is | `postgres://postgres:<password>@localhost:5432/lostfound` |
| `ALLOWED_HOSTS` | Web addresses the site answers on, comma separated | `localhost,127.0.0.1` |
| `EMAIL_BACKEND`, `EMAIL_HOST`, `EMAIL_PORT`, `EMAIL_HOST_USER`, `EMAIL_HOST_PASSWORD`, `DEFAULT_FROM_EMAIL` | Sending real emails on the live site | see `.env.example` |
| `AWS_STORAGE_BUCKET_NAME`, `AWS_S3_REGION_NAME` | The private S3 bucket for photos (live site). Leave empty on your laptop: photos then go to `private_uploads/` | `ashoka-lostfound-photos`, `ap-south-1` |
| `CSRF_TRUSTED_ORIGINS`, `HTTPS` | The live site's address; `HTTPS=True` only once it has an `https://` address | `http://<name>.ap-south-1.elasticbeanstalk.com` |
| `REPORT_EXPIRY_DAYS` | Days without activity before a report expires | `90` |

### Jobs

| Command | What it does | On the live site |
| --- | --- | --- |
| `python manage.py retry_matching` | Runs matching again for any report where it failed | every 15 minutes |
| `python manage.py expire_reports` | Expires reports with no activity for 90 days | every day at 03:00 IST |
| `python manage.py speed_check` | Adds 5,000 test reports, times the map data, then removes them again (laptop only) | no |

How the live site is set up on AWS (database, photo bucket, Elastic Beanstalk) is in [`deploy/DEPLOY.md`](deploy/DEPLOY.md).

---

## Tests

```
python manage.py test
```

| Tests | What they check | Where |
| --- | --- | --- |
| Logic (white-box) | Status rules, match score and top 5, running and retrying matching, visited-place rules, who can see what, permissions, photos, handover, expiry, chat and moderation rules | `tests.py` and `test_*.py` in each app |
| Requirements (black-box) | At least one test for each error case ER1 to ER8, through the pages | `config/test_errors.py`, `config/tests.py` and each app |
| Speed | Map data with 5,000 reports answers in under 1.5 s | `config/test_errors.py`, and `manage.py speed_check` for measured numbers |
| Browser | Logging in, creating a report, map pins, the visited-places editor, chat | `e2e/test_pages.py` |
| End to end | Lost report, found report, "This may be your item", accept, chat, recovered, chat read-only | `e2e/test_end_to_end.py` |

There are 271 tests. They also run automatically on every pull request through GitHub Actions; a pull request with failing tests is not merged.

The browser and end-to-end tests open a real Chrome. To run them on your laptop, install it once:

```
pip install -r requirements-dev.txt
python -m playwright install chromium
python manage.py test e2e            # add HEADED=1 in front to watch them
```

Without these, `python manage.py test` skips the browser tests and runs the rest.

---

## How the code is organised

The pages only show data and collect input. Every rule lives in a `services.py` file, so the rules can be tested without opening a browser. When a rule is broken it raises an error with a short code (for example `ER4` not allowed, `ER8` already changed), and one place (`config/errors.py`) turns that into the right page or message.

| Folder | What is in it |
| --- | --- |
| `accounts/` | Users and roles, Ashoka-only sign-up, email confirmation, log in |
| `reports/` | Lost and found reports, their statuses and history, demo data |
| `maps/` | Campus map, landmarks, campus outline, visited places |
| `matching/` | The match score (`scoring.py`), running it after each save (`runner.py`), accept and dismiss, "This may be your item" |
| `messaging/` | Private chats between owner and finder |
| `moderation/` | Flags and the moderator queue |
| `recovery/` | The handover: "I got it back", "I handed it over", cancel |
| `media/` | Photos: checks, removing hidden GPS data, the private S3 bucket; photos are only sent after a log-in check |
| `reports/visibility.py` | One place that decides who can see a report, its location, path, photos and chats |
| `deploy/`, `.ebextensions/`, `.platform/`, `Procfile` | Going live on AWS Elastic Beanstalk |
| `config/` | Settings, web addresses, error handling |
| `templates/`, `static/` | Pages, styles and the page scripts (map, path editor, chat) |
| `e2e/` | Browser and end-to-end tests |

---

## Use of AI

We used Claude to help plan, design, write code and review this project. Every prompt, what we kept and what we changed is recorded in [`AI_log.md`](AI_log.md). The app itself uses no AI when it runs.

---

## Known limits

- Built for one campus. Map searches use a simple box around the area on screen, which is fast enough at this size but would need a proper map index for a much bigger area.
- New chat messages can take up to 15 seconds to appear, because the page checks for them every 10 to 15 seconds instead of keeping a live connection.
- The match score compares words exactly (after dropping common words), so "earbuds" and "AirPods" don't count as the same. Scores suggest possibilities; they never mark anything recovered.
- The matching retry and expiry jobs run on each server, so with more than one server they would run more than once (harmless, as each change is locked, but wasteful).
- The campus outline and named places come from OpenStreetMap (`import_campus`) and can be fixed in the admin page (`/admin/`). Until an outline is loaded, every spot counts as on campus.

---

## Team

| Name | Main work |
| --- | --- |
| Yashita Mishra | Repo setup, database tables, all pages and forms, the map and visited-places editor, chat and moderation pages, error handling and accessibility, browser and end-to-end tests, README |
| Megha Mudakkayil | Feature logic (reports, matching, statuses, chat, privacy), photo storage, putting the app on AWS, logic tests |
