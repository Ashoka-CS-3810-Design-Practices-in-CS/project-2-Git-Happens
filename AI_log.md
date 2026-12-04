# AI usage log

We used Claude (Anthropic) while building the app. The app itself uses no AI when it runs. Each row says who asked, what we asked for, what we kept and what we checked or changed. Each of us adds rows for our own tasks.

| Date | Who | Task | What we asked Claude | What we kept / changed | How we checked it |
| --- | --- | --- | --- | --- | --- |
| 21 Nov | Yashita | Tracker | Split the coding work into tasks with owners, branches and due dates | Kept the tracker; moved all database tables (D1-D10) to Yashita and set due dates ourselves | Agreed the split as a team |
| 22 Nov | Yashita | S1, S2, S5 | Help set up the repo, `.gitignore`, README outline and the GitHub Actions test run | Yashita made the Django project and apps herself; kept the workflow and `.gitignore` | Tests ran on the first pull request |
| 22 Nov | Yashita | D1, D2 | Help set up the users and roles table and the reports table | Kept the fields from our A4 class diagram | Migrations ran on PostgreSQL |
| 3 Dec | Yashita | D4-D10 | Write the photo, visited path, match, chat, recovery, status history and flag tables, indexes and demo data | Kept; demo users log in with their email, and the demo password is typed in, never stored in code | Model tests; loaded the demo data and clicked through it |
| 3 Dec | Yashita | A1, A2 | Explain A2, then build Ashoka-only sign-up, email confirmation, log-in pages | Kept; asked for the confirmation link to also print on its own line because the email wrapped it | Tests for non-Ashoka and unconfirmed emails; signed up by hand |
| 3 Dec | Yashita | R3, R4 | Build the report page, My reports, the report form and connect them to the rules | Kept; fixed the Lost/Found buttons showing a blank option | Tests for owner-only edits, future times and finished reports |
| 3 Dec | Yashita | M2-M4 | Build the campus map with pins, the location picker, and a fallback when map pictures don't load | Kept; the map library is saved in the repo instead of loaded from the internet | Tests for the map data; checked the map by hand |
| 3 Dec | Yashita | P2, P3 | Build the visited places editor (add, drag, reorder, remove) and its data requests | Kept | Tests for the path rules; browser test adds places and reloads |
| 3 Dec | Yashita | X5 | Build the possible matches page with "That's mine", "Not mine" and "This may be your item" | Kept | Tests for accept and reject |
| 3 Dec | Yashita | C2, MO1, MO2 | Build the chat page, flagging and the moderator queue | Kept | Tests for chat and moderation rules; checked the chat and the queue in a browser |
| 3 Dec | Yashita | U2, U3 | One place that turns errors into the right page or message; accessibility and phone check | Kept; Claude also found that `ALLOWED_HOSTS` was empty, which would have stopped the live site | Automatic accessibility check (axe) on 13 pages at laptop and phone size; error tests |
| 3 Dec | Yashita | T3, T4 | Write tests in a real browser and an end-to-end test from lost report to recovered | Kept; we edited the GitHub workflow on the website because our token couldn't change it | All 155 tests pass on Yashita's laptop; GitHub runs them on every pull request |
| 4 Dec | Yashita | W1, W2, W3 | Finish the README, this log and a script for the demo video | Claude drafted them from the code and our tracker; Yashita read them through before hand-in | Claude ran the README setup steps and the full test suite on a fresh database |

## What we learned about using AI

- Claude wrote most of Yashita's code from our A4/A5 design. We reviewed every pull request, ran the tests on our own laptops before merging, and clicked through each feature.
- Checking mattered: running things ourselves caught problems, such as the confirmation link breaking inside the email and a zip that overwrote files when unzipped.
- We kept AI out of the app itself, so there are no AI results to check while it runs.
