# UniBridge: Final Manual Test Plan

**Build under test:** working tree of 2026-10-22 (no commits yet) · **Environment:** a local machine, set up as in `UNIBRIDGE_LOCAL_SETUP.md` · **Companion documents:** `UNIBRIDGE_MASTER_AUDIT_REPORT.md` (what was verified automatically), `UNIBRIDGE_PRIVATE_BETA_CHECKLIST.md`

This is the acceptance test for the whole application, written for testers who don't know the
code. Every test has an ID, the feature it covers, what must be true first (**Preconditions**),
what to do (**Steps**), what you should see (**Expected**), the accounts or data it needs
(**Data**), and a **Result** and **Notes** field to fill in.

**How to record results.** Tick one box per test. *Pass*: everything under Expected happened.
*Fail*: anything else; write what you saw, the page address, the time, and (for errors) the
`request_id` shown in the API terminal or the error. *N/A*: only for items listed under "Not
available in this build". Don't skip a test silently: if you can't run it, tick N/A and say why.

**Safety rules while testing.** Use only the test accounts below and `@example.com` addresses.
Never test against real students' accounts or data. Don't run `python -m app.scripts.retention
--apply` (or set `RETENTION_PURGE_ENABLED=true`) on a database with real data.

**Order.** Run section 0 first. Sections 1–17 test one feature each; 18 tests features against
each other; 19 is the whole journey end to end; 20–22 cover failures, browsers and accessibility,
and data retention. A full pass takes about a day for one tester; sections 18–19 need two or three
browser windows at once.

## Before you start

**Start with `UNIBRIDGE_MANUAL_TEST_STARTER.md`.** It sets up the dedicated `unibridge_manual` database (so the development database is never touched), the accounts, logging and the execution order. Commands below that mention the database assume `DATABASE_URL` points at `unibridge_manual`.

1. Start PostgreSQL, the API (terminal 1) and the web app (terminal 2), as in `UNIBRIDGE_LOCAL_SETUP.md` §3–§8. Open **<http://localhost:3000>**; use `localhost`, not `127.0.0.1`.
2. Seed data must be loaded: `python -m app.scripts.seed --demo`.
3. **Reading emails:** read them from the dev outbox (terminal 1 shows only a masked recipient and the subject):
   `curl -s "http://localhost:8000/api/v1/dev/outbox?to=ADDRESS&limit=5" | python3 -m json.tool`
4. Use a normal browser window for one account and a private window (or another browser) for a second account at the same time.
5. **Rate limits are shared on localhost** (10 registrations per hour for *all* testers together, 10 logins per 15 minutes per email, 3 reset emails per hour per email, 3 university codes per day per address, 20 messages per minute per sender, 10 questions, 30 answers and 120 helpful votes per hour per account). A `429` / "too many requests" message is the limiter working, not a bug. See setup §13 if it blocks you.

### Test accounts

| Name | How to get it | Used for |
| --- | --- | --- |
| **T1** prospective | Register `t1.<yourname>@example.com` in REG-01 | Registration, verification, prospective journey |
| **T2** enrolled | Register `t2.<yourname>@example.com`; onboard as "Already attending university" at UT Dallas, major Computer Science | Profiles, discovery, verification |
| **T3** second student | Register `t3.<yourname>@example.com`; onboard at UT Dallas | Permissions between two accounts |
| **T4** moderator / **T5** admin | Register two more accounts, confirm their emails, then grant roles from `backend/`: `python -m app.scripts.create_admin --email t4… --role moderator` and `… --email t5…` (setup §6b) | Moderation (section 16) |
| **T6** disposable | Register `t6.<yourname>@example.com`, onboard at UT Dallas; it gets deleted in XF-08 | Account deletion (XF-08) |
| **Demo** | `demo.maya@example.com`, `demo.jordan@example.com`, `demo.priya@example.com`, `demo.sam@example.com`, password `demo-password-123` | Seeded students with self-reported memberships, labelled "Demo account" |

Use any 10+ character password for T1–T3, e.g. `manual-test-pass-1`.

### Not available in this build

There is no backend or UI for these. Record **N/A**, not Fail, unless you find a control that pretends to work.

- Saving answers, following questions, answer comments, automatic hiding after several reports
- Admin tools beyond moderation: metrics, university/domain/catalog management, email reveal

---

## 0. Setup and startup

### SET-01 Start the application
- **Feature:** Infrastructure
- **Preconditions:** Setup done once (`UNIBRIDGE_LOCAL_SETUP.md` §1–§6)
- **Steps:** Start PostgreSQL. In `backend/` (virtual environment active): `alembic current`, then `python -m app --reload`. In `frontend/`: `npm run dev`. Open <http://localhost:3000>. In a third terminal: `curl -s http://localhost:8000/api/v1/health`.
- **Expected:** `alembic current` prints `0005 (head)`. The API terminal shows `email_worker_started_in_process` and `Application startup complete.` with no traceback. The health check prints `{"status":"ok","database":"ok"}`. The home page loads with no error banner.
- **Data:** none
- **Result:** ☐ Pass ☐ Fail ☐ N/A
- **Notes:**

### SET-02 No random server errors while idle
- **Feature:** Infrastructure (API proxy keep-alive)
- **Preconditions:** SET-01; the API was started with `python -m app` (not plain `uvicorn`)
- **Steps:** Browse public pages for 2–3 minutes, waiting 10–20 seconds between clicks.
- **Expected:** No "Something went wrong on our side" appears. The web terminal never shows `Failed to proxy … ECONNRESET`.
- **Data:** none
- **Result:** ☐ Pass ☐ Fail ☐ N/A
- **Notes:**

### SET-03 Clean shutdown and restart
- **Feature:** Infrastructure
- **Preconditions:** SET-01
- **Steps:** Press Ctrl+C in the API terminal. Start it again with `python -m app --reload` and reload the browser.
- **Expected:** The API prints `Application shutdown complete.` without a traceback, restarts cleanly, and the page works again (you stay signed in).
- **Data:** none
- **Result:** ☐ Pass ☐ Fail ☐ N/A
- **Notes:**

### SET-04 Retention dry run changes nothing
- **Feature:** Data retention
- **Preconditions:** SET-01
- **Steps:** In `backend/`: `python -m app.scripts.retention` (no other options).
- **Expected:** It prints how many report evidence snapshots and deleted questions/answers are due, then `Dry run: nothing was changed.` Nothing in the app changes.
- **Data:** none
- **Result:** ☐ Pass ☐ Fail ☐ N/A
- **Notes:**

## 1. Public navigation

### PUB-01 Landing page
- **Feature:** Public navigation
- **Preconditions:** signed out
- **Steps:** 1. Open `/`. 2. Scroll the whole page. 3. Click each header link (Home, Explore Universities, How It Works, Sign in, Get started) and each footer link, returning to `/` each time.
- **Expected:** The page shows the hero "Discover Your University. Find Your People." and the marketing sections; the preview card is labelled as illustrative. Every link opens a real page (no "We couldn't find that page"). Sign in → `/login`; Get started → `/register`.
- **Data:** none
- **Result:** ☐ Pass ☐ Fail ☐ N/A
- **Notes:**

### PUB-02 Previously missing routes
- **Feature:** Public navigation
- **Preconditions:** signed out
- **Steps:** Open in turn: `/universities`, `/login`, `/register`, `/login?next=/students`.
- **Expected:** All load, with the headings "Explore universities", "Welcome back", "Create your account" and "Welcome back" respectively. No 404.
- **Data:** none
- **Result:** ☐ Pass ☐ Fail ☐ N/A
- **Notes:**

### PUB-03 Static pages and unknown URLs
- **Feature:** Public navigation
- **Preconditions:** signed out
- **Steps:** 1. Open `/how-it-works`, `/guidelines`, `/privacy`, `/terms`. 2. Open `/this-does-not-exist`.
- **Expected:** 1. Each renders with a heading; legal pages are marked as drafts. 2. "We couldn't find that page" with "Go home" and "Explore universities" buttons that work.
- **Data:** none
- **Result:** ☐ Pass ☐ Fail ☐ N/A
- **Notes:**

### PUB-04 Theme and phone layout
- **Feature:** Public navigation
- **Preconditions:** signed out
- **Steps:** 1. Toggle the theme (sun/moon button) through light and dark. 2. In DevTools device mode at 375px wide, open `/`, `/universities`, `/universities/ut-dallas`, `/login`; open the ☰ menu.
- **Expected:** 1. Both themes are readable. 2. No sideways scrolling; the ☰ menu lists the public links and Sign in.
- **Data:** none
- **Result:** ☐ Pass ☐ Fail ☐ N/A
- **Notes:**

## 2. University discovery

### UNI-01 Header search typeahead
- **Feature:** University discovery
- **Preconditions:** signed out, on `/`
- **Steps:** 1. Type `dal` in the hero search. 2. Use ↓ then Enter, or click "The University of Texas at Dallas". 3. Back on `/`, type `arlington` and press Enter without choosing.
- **Expected:** 1. Suggestions appear within about a second. 2. Opens `/universities/ut-dallas`. 3. Opens `/universities?q=arlington` with 1 result.
- **Data:** seed data
- **Result:** ☐ Pass ☐ Fail ☐ N/A
- **Notes:**

### UNI-02 Directory filters and sorting
- **Feature:** University discovery
- **Preconditions:** on `/universities`
- **Steps:** 1. Note the count ("10 universities"). 2. Search `UT`. 3. Type `TX` in "State or region" and tab out. 4. Choose a major under "Offers major" (e.g. Nursing). 5. Change "Sort by" to "Name (A–Z)". 6. Tick "Has verified students". 7. Reload the page.
- **Expected:** Each change updates the URL and the results; reloading keeps the same filters and results. With "Has verified students" ticked on a fresh database, the list is empty with a "Clear filters" button.
- **Data:** seed data
- **Result:** ☐ Pass ☐ Fail ☐ N/A
- **Notes:**

### UNI-03 Empty results
- **Feature:** University discovery
- **Preconditions:** on `/universities`
- **Steps:** Search `zzzz`.
- **Expected:** "No universities match your search", with a "Clear filters" button that returns to the full list.
- **Data:** none
- **Result:** ☐ Pass ☐ Fail ☐ N/A
- **Notes:**

### UNI-04 University page content
- **Feature:** University discovery
- **Preconditions:** signed out
- **Steps:** Open `/universities/ut-dallas`. Read every section. Search courses for `3345`, then `zzz`. Click the website link.
- **Expected:** Name, location, website hostname, and the source label "Demo data, not yet verified against official sources". Also: Overview, At a glance (counts), Majors offered, Email verification (`utdallas.edu`). Course search finds "CS 3345", and `zzz` shows "No courses match". "Students you can contact" says "Sign in to find students here". The website opens in a new tab.
- **Data:** seed data
- **Result:** ☐ Pass ☐ Fail ☐ N/A
- **Notes:**

### UNI-05 Unknown university
- **Feature:** University discovery
- **Preconditions:** none
- **Steps:** Open `/universities/no-such-place`.
- **Expected:** "We couldn't find that page"; the browser tab reads "University not found · UniBridge".
- **Data:** none
- **Result:** ☐ Pass ☐ Fail ☐ N/A
- **Notes:**

### UNI-06 Save a university
- **Feature:** University discovery
- **Preconditions:** signed in as T2 (or a demo account)
- **Steps:** 1. On `/universities/ut-arlington` click **Save**. 2. Open `/saved` → Universities. 3. Back on the university page click **Saved** to unsave; reload.
- **Expected:** 1. The button changes to "Saved". 2. UT Arlington is listed. 3. The button returns to "Save" and stays that way after reload; it's gone from `/saved`.
- **Data:** T2
- **Result:** ☐ Pass ☐ Fail ☐ N/A
- **Notes:**

## 3. Registration

### REG-01 Register a new account (T1)
- **Feature:** Registration
- **Preconditions:** signed out
- **Steps:** 1. Open `/register`, click **Create account** with everything empty. 2. Enter name, `t1.<you>@example.com`, password `short`, and submit. 3. Fix the password (10+ characters), tick both boxes, submit.
- **Expected:** 1. Errors for name, email, password, the 18+ box and terms. 2. "Use at least 10 characters." 3. "Check your inbox" showing your address; a verification email appears in the dev outbox.
- **Data:** T1
- **Result:** ☐ Pass ☐ Fail ☐ N/A
- **Notes:**

### REG-02 Duplicate registration
- **Feature:** Registration
- **Preconditions:** T1 registered
- **Steps:** Register again with T1's address, a different name and a different password.
- **Expected:** The same "Check your inbox" screen (no "already exists" message, by design). The outbox gets an "You already have a UniBridge account" email. Signing in with the *second* password fails; the first works.
- **Data:** T1
- **Result:** ☐ Pass ☐ Fail ☐ N/A
- **Notes:**

### REG-03 Invalid input and institutional-address hint
- **Feature:** Registration
- **Preconditions:** on `/register`
- **Steps:** 1. Email `not-an-email`, submit. 2. Email `someone@utdallas.edu`, then tab to the next field.
- **Expected:** 1. "Enter a valid email address." 2. A hint that this looks like a UT Dallas address and a personal email is recommended (it doesn't block registration).
- **Data:** none
- **Result:** ☐ Pass ☐ Fail ☐ N/A
- **Notes:**

### REG-04 Sign-up from a university page returns there
- **Feature:** Registration
- **Preconditions:** signed out
- **Steps:** 1. On `/universities/ut-dallas` click **Get started** in "Students you can contact". 2. Register a new account. 3. Open its verification link, confirm, complete onboarding.
- **Expected:** After finishing onboarding you land back on `/universities/ut-dallas`, not the dashboard.
- **Data:** any new address
- **Result:** ☐ Pass ☐ Fail ☐ N/A
- **Notes:**

## 4. Email verification

### VER-01 Confirm the account email
- **Feature:** Email verification
- **Preconditions:** REG-01 done
- **Steps:** 1. Copy T1's `/verify-email#token=…` link from the dev outbox and open it. 2. Click **Confirm my email**.
- **Expected:** The address bar no longer shows the token; you're signed in and on `/onboarding`.
- **Data:** T1
- **Result:** ☐ Pass ☐ Fail ☐ N/A
- **Notes:**

### VER-02 Reused, broken or missing links
- **Feature:** Email verification
- **Preconditions:** VER-01 done
- **Steps:** 1. Open the same link again and click Confirm. 2. Open `/verify-email#token=garbage` and confirm. 3. Open `/verify-email` with no token while signed in to an unverified account, and while signed out.
- **Expected:** 1–2. "This link is invalid or expired", with a way to get a new link. 3. Unverified and signed in: "Confirm your email" with **Resend verification email**. Signed out: "This confirmation link is incomplete" with Sign in.
- **Data:** T1, plus an unverified account
- **Result:** ☐ Pass ☐ Fail ☐ N/A
- **Notes:**

### VER-03 Resend verification
- **Feature:** Email verification
- **Preconditions:** a signed-in account whose email is not confirmed
- **Steps:** 1. On the dashboard banner click **Resend verification email**. 2. Try the *older* link, then the newest.
- **Expected:** 1. Toast "We sent a new link to …". 2. The old link is rejected; the newest works.
- **Data:** new account
- **Result:** ☐ Pass ☐ Fail ☐ N/A
- **Notes:**

### VER-04 Onboarding wizard
- **Feature:** Email verification
- **Preconditions:** a newly verified account on `/onboarding`
- **Steps:** 1. Click Continue without choosing anything. 2. Choose a goal and continue. 3. Add UT Dallas, set graduation year `1800`, continue; then fix it to `2028`. 4. Add a second university and switch the primary. 5. Steps 3–5: add a course, interests and a skill. 6. Step 6: turn on "Show me in student search", then Finish.
- **Expected:** 1. "Choose at least one option to continue." 3. "Enter a year between 1950 and 2100." 6. Toast "You're all set…" and the dashboard (or your remembered destination). Everything entered appears on `/profile`.
- **Data:** T2 (UT Dallas, "Already attending university", Computer Science)
- **Result:** ☐ Pass ☐ Fail ☐ N/A
- **Notes:**

## 5. Login and logout

### AUTH-01 Sign in
- **Feature:** Login and logout
- **Preconditions:** T1 exists, signed out
- **Steps:** 1. On `/login`, wrong password. 2. An unknown email. 3. The correct password.
- **Expected:** 1–2. The same message, "That email and password don't match an account.", and the password field clears. 3. You're signed in.
- **Data:** T1
- **Result:** ☐ Pass ☐ Fail ☐ N/A
- **Notes:**

### AUTH-02 Protected pages and return to destination
- **Feature:** Login and logout
- **Preconditions:** signed out
- **Steps:** 1. Open `/settings/privacy`. 2. Sign in on the page you land on. 3. Repeat with `/students?tab=search`.
- **Expected:** 1. Redirected to `/login?next=%2Fsettings%2Fprivacy`. 2. After signing in you're on `/settings/privacy`. 3. The same, keeping `?tab=search`.
- **Data:** T1
- **Result:** ☐ Pass ☐ Fail ☐ N/A
- **Notes:**

### AUTH-03 Session persists
- **Feature:** Login and logout
- **Preconditions:** signed in
- **Steps:** Visit Dashboard, Explore, Students, Profile, Saved, Notifications and Settings; reload a few of them; close and reopen the tab.
- **Expected:** You stay signed in throughout; no unexpected sign-in prompts or blank pages.
- **Data:** T2
- **Result:** ☐ Pass ☐ Fail ☐ N/A
- **Notes:**

### AUTH-04 Sign out
- **Feature:** Login and logout
- **Preconditions:** signed in, on `/settings/account`
- **Steps:** 1. Account menu (avatar) → **Sign out**. 2. Press Back; open `/dashboard`.
- **Expected:** 1. You're on `/` showing Sign in and Get started. 2. Protected pages send you to the login page; nothing private is shown.
- **Data:** T2
- **Result:** ☐ Pass ☐ Fail ☐ N/A
- **Notes:**

### AUTH-05 Password reset
- **Feature:** Login and logout
- **Preconditions:** T1 exists, signed out
- **Steps:** 1. `/forgot-password` with T1's address, then with an unknown address. 2. Open the `/reset-password#token=…` link; enter mismatched passwords, then a matching new one. 3. Reuse the link. 4. Sign in with the old password, then the new one.
- **Expected:** 1. Both requests show the same "Check your inbox". 2. "The passwords don't match.", then "Password updated" (and every device is signed out). 3. "This reset link has expired". 4. The old password fails; the new one works.
- **Data:** T1
- **Result:** ☐ Pass ☐ Fail ☐ N/A
- **Notes:**

## 6. Student profiles

### PRO-01 Own profile
- **Feature:** Student profiles
- **Preconditions:** T2 onboarded
- **Steps:** Open `/profile`.
- **Expected:** Name, affiliations with a badge ("Self-reported · Current student" until verified), a completion percentage with missing items, and a privacy summary.
- **Data:** T2
- **Result:** ☐ Pass ☐ Fail ☐ N/A
- **Notes:**

### PRO-02 Edit basics
- **Feature:** Student profiles
- **Preconditions:** T2
- **Steps:** 1. Profile → **Edit profile**. Set headline, bio, pronouns, academic year "Third year" and mentorship; add a club and a project with an `https://` link. Save. 2. Reload `/profile`.
- **Expected:** 1. Toast "Profile saved." 2. Every value is shown; the project link shows the site's hostname.
- **Data:** T2
- **Result:** ☐ Pass ☐ Fail ☐ N/A
- **Notes:**

### PRO-03 Profile validation
- **Feature:** Student profiles
- **Preconditions:** T2 on `/profile/edit`
- **Steps:** Project link `http://example.com`; bio over 1000 characters; save.
- **Expected:** "Use a full https:// link." and "Use at most 1000 characters."; nothing is saved (reload to check).
- **Data:** T2
- **Result:** ☐ Pass ☐ Fail ☐ N/A
- **Notes:**

### PRO-04 Another student's profile
- **Feature:** Student profiles
- **Preconditions:** T2 signed in with a confirmed email
- **Steps:** 1. From `/students` open Maya (Demo). 2. Click **Save profile**, then check `/saved` → Profiles. 3. Open `/students/00000000-0000-0000-0000-000000000000`.
- **Expected:** 1. Maya's profile shows "Demo account", "Self-reported · Current student", interests and skills. Her courses appear only to members verified at UT Dallas (her course visibility is "My university community"), so they show up after ACA-03. There's a **Connect** button (section 10) and a **More actions** menu (Report, Block: section 16), but **no** Message button (you aren't connected with Maya; messaging needs an accepted connection, section 11). 2. "Saved", and Maya is listed. 3. "This profile isn't available".
- **Data:** T2, demo Maya
- **Result:** ☐ Pass ☐ Fail ☐ N/A
- **Notes:**

## 7. Academic information

### ACA-01 Affiliations
- **Feature:** Academic information
- **Preconditions:** T2 on `/settings/affiliations`
- **Steps:** 1. **Add university** → UT Austin, relationship Prospective. 2. Edit it: graduation year `2029`. 3. **Make primary**. 4. **Remove** it and confirm.
- **Expected:** Toasts "Affiliation added." and "Affiliation updated.", and "Class of 2029" is shown. After Make primary it carries the Primary badge. After removal another affiliation becomes primary.
- **Data:** T2
- **Result:** ☐ Pass ☐ Fail ☐ N/A
- **Notes:**

### ACA-02 Courses, majors, interests, skills
- **Feature:** Academic information
- **Preconditions:** T2 on `/profile/edit`
- **Steps:** Add a course (search `3345`) and change its status; add an intended major; toggle interests; add a skill with Enter. Save each section, then reload.
- **Expected:** Each section shows its own "… saved." toast, and everything persists after reload and on `/profile`.
- **Data:** T2
- **Result:** ☐ Pass ☐ Fail ☐ N/A
- **Notes:**

### ACA-03 Institutional email verification (code)
- **Feature:** Academic information
- **Preconditions:** T2 has a UT Dallas affiliation and a confirmed account email
- **Steps:** 1. **Verify university email** → `you@gmail.com` → Send code. 2. `t2.<you>@utdallas.edu` → Send code. 3. Enter a wrong 6-digit code. 4. Enter the code from the email.
- **Expected:** 1. "…isn't accepted for The University of Texas at Dallas." 2. "We sent a 6-digit code to t2•••••@utdallas.edu" (masked) and an expiry time. 3. An error. 4. Toast "Verified utdallas.edu email." The badge reads "Verified utdallas.edu email · <Mon YYYY>" on `/profile`; a notification arrives.
- **Data:** T2
- **Result:** ☐ Pass ☐ Fail ☐ N/A
- **Notes:**

### ACA-04 Institutional verification by link
- **Feature:** Academic information
- **Preconditions:** another affiliation (e.g. add UT Arlington as Current student)
- **Steps:** Send a code to `t2.<you>@mavs.uta.edu`; open the `/verify-university#token=…` link from the email and click **Confirm**. Open the link again.
- **Expected:** "Verified mavs.uta.edu email". The second time: "This verification link can't be used".
- **Data:** T2
- **Result:** ☐ Pass ☐ Fail ☐ N/A
- **Notes:**

## 8. Student discovery

### DIS-01 Verified-email gate
- **Feature:** Student discovery
- **Preconditions:** an account whose email is not confirmed
- **Steps:** Open `/students`.
- **Expected:** "Verify your email to see members", with a resend button; no member data.
- **Data:** unverified account
- **Result:** ☐ Pass ☐ Fail ☐ N/A
- **Notes:**

### DIS-02 Search and filters
- **Feature:** Student discovery
- **Preconditions:** T2, confirmed email
- **Steps:** 1. `/students` → **Search**. 2. Search `maya`. 3. Clear; set University = UT Arlington. 4. Add Relationship, Academic year, Interest and Mentorship filters, and the three checkboxes. 5. Sort "Recently joined". 6. Reload.
- **Expected:** 2. Maya (Demo). 3. Only UT Arlington members (Priya, Sam, plus any testers there). 4–5. Results narrow, with a "No members match these filters" state and "Clear filters" when empty. 6. Filters survive reload (they live in the URL).
- **Data:** T2
- **Result:** ☐ Pass ☐ Fail ☐ N/A
- **Notes:**

### DIS-03 Two-account discovery
- **Feature:** Student discovery
- **Preconditions:** T2 has "Show me in student search" on; T3 signed in (private window)
- **Steps:** As T3, search for T2's name and open the profile.
- **Expected:** T2 is found, showing T2's headline and verification badge, but not T2's email.
- **Data:** T2, T3
- **Result:** ☐ Pass ☐ Fail ☐ N/A
- **Notes:**

### DIS-04 University student list
- **Feature:** Student discovery
- **Preconditions:** T2 signed in
- **Steps:** Open `/universities/ut-dallas` → "Students you can contact"; follow its link.
- **Expected:** Verified UT Dallas students (or "No verified students here yet" if none); the link opens `/students?tab=search&university=ut-dallas`.
- **Data:** T2
- **Result:** ☐ Pass ☐ Fail ☐ N/A
- **Notes:**

## 9. Recommendations

### REC-01 Dashboard suggestions
- **Feature:** Recommendations
- **Preconditions:** T2 onboarded at UT Dallas with Computer Science and some interests
- **Steps:** Open `/dashboard`.
- **Expected:** "Suggested peers at UT Dallas", with cards showing "Relevance N" (never a percentage) and a sentence like "Recommended because you both study Computer Science…". Also profile completion, your universities and saved universities.
- **Data:** T2, demo students
- **Result:** ☐ Pass ☐ Fail ☐ N/A
- **Notes:**

### REC-02 Scope and context
- **Feature:** Recommendations
- **Preconditions:** T2 with two affiliations
- **Steps:** 1. Dashboard "Viewing as": switch to the other university. 2. `/students` → Recommended, and switch "From" between all three options.
- **Expected:** The heading and cards change with the context; each scope gives sensible results or the empty state "No suggestions right now".
- **Data:** T2
- **Result:** ☐ Pass ☐ Fail ☐ N/A
- **Notes:**

### REC-03 Privacy affects recommendations
- **Feature:** Recommendations
- **Preconditions:** T2 and T3
- **Steps:** As T2, in `/settings/privacy` turn **off** "Show me in student search". As T3, look for T2 in search and recommendations. Turn it back on.
- **Expected:** T2 disappears for T3 while off, and reappears when on.
- **Data:** T2, T3
- **Result:** ☐ Pass ☐ Fail ☐ N/A
- **Notes:**

## 10. Connections

Run these in order: the cool-downs (7 days after a cancel, 30 after a decline or a removal) are
part of what is tested, so each test uses a pair that the earlier ones haven't blocked. Use a
normal window for one account and a private window for the other. Every check that says
"after reload" means a full browser reload (⌘R / F5): the state must come from PostgreSQL.

### CON-01 Send a request from search
- **Feature:** Connections
- **Preconditions:** T2 and T3 onboarded and discoverable (the default), signed in in two windows
- **Steps:** As T2, open **Students → Search**, search T3's name. On T3's card click **Connect**. Submit once without a reason, then choose **Study partner**, type a note and click **Send request**.
- **Expected:** Without a reason: "Choose why you'd like to connect." With one: toast "Request sent to T3", and the card shows **Request sent** and **Cancel request**. After reload the card still shows **Request sent**. **Connections → Sent** lists T3 with the note.
- **Data:** T2, T3
- **Result:** ☐ Pass ☐ Fail ☐ N/A
- **Notes:**

### CON-02 No duplicates in either direction
- **Feature:** Connections
- **Preconditions:** CON-01
- **Steps:** As T2, open T3's profile. As T3, open T2's profile.
- **Expected:** T2 sees **Request sent** (no Connect button). T3 sees **Accept** and **Decline** instead of Connect: a second request in the other direction can't be created. (API check, optional: posting another request returns `409 request_pending` / `reverse_request_pending`.)
- **Data:** T2, T3
- **Result:** ☐ Pass ☐ Fail ☐ N/A
- **Notes:**

### CON-03 Notification, email and accept
- **Feature:** Connections
- **Preconditions:** CON-01
- **Steps:** As T3, open the notifications bell or `/notifications`. Click "T2 sent you a connection request". Check the email in the API terminal (or the dev outbox). Click **Accept**.
- **Expected:** One notification; it opens **Connections → Received**, which shows T2 with reason "Study partner" and the note. One email "T2 wants to connect on UniBridge" linking to `/connections?tab=received`. After Accept: toast "You're now connected with T2"; the Received tab is empty; the **Connections** tab lists T2 as **Connected**.
- **Data:** T2, T3
- **Result:** ☐ Pass ☐ Fail ☐ N/A
- **Notes:**

### CON-04 Both members see the connection
- **Feature:** Connections
- **Preconditions:** CON-03
- **Steps:** As T2, open `/notifications`, then `/connections`, then T3's profile. Reload each page.
- **Expected:** T2 has "T3 accepted your connection request", linking to T3's profile (and an email "T3 accepted your connection request"). `/connections` lists T3. T3's profile shows **Connected** and **Remove connection**. Each page shows the same after reload. If T3's course visibility is "Only my connections" (`/settings/privacy`), T2 now sees T3's courses.
- **Data:** T2, T3
- **Result:** ☐ Pass ☐ Fail ☐ N/A
- **Notes:**

### CON-05 Remove a connection
- **Feature:** Connections
- **Preconditions:** CON-04
- **Steps:** As T2, on T3's profile click **Remove connection**, then **Keep connection** in the dialog. Click it again and confirm **Remove connection**. As T3, reload `/connections` and T2's profile.
- **Expected:** "Keep connection" changes nothing. After confirming: toast "Removed T3 from your connections"; T2 sees **Connect** on T3's profile again (the member who removed can reconnect). T3 gets no notification, `/connections` shows "No connections yet", and T2's profile shows "You can send another request later" (30-day cool-down for the removed member).
- **Data:** T2, T3
- **Result:** ☐ Pass ☐ Fail ☐ N/A
- **Notes:**

### CON-06 Cancel a request
- **Feature:** Connections
- **Preconditions:** CON-05
- **Steps:** As T2, send T3 a new request (any reason). As T3, check the notification count. As T2, open **Connections → Sent**, click **Cancel request**, then **Keep request**, then again and **Cancel request**. As T3, reload.
- **Expected:** T3's unread count goes up by one, then the notification disappears after the cancel, and **Received** is empty. T2's Sent tab shows "No pending requests"; T3's profile shows "You can send another request later" for 7 days.
- **Data:** T2, T3
- **Result:** ☐ Pass ☐ Fail ☐ N/A
- **Notes:**

### CON-07 Decline is private
- **Feature:** Connections
- **Preconditions:** T1 (verified) and T2
- **Steps:** As T1, open T2's profile and send a request (reason **Networking**). As T2, open **Connections → Received**, click **Decline**, read the dialog and confirm **Decline request**. As T1, reload T2's profile and open `/notifications`.
- **Expected:** The dialog says T1 isn't told. T2's Received tab is empty, also after reload. T1 sees "You can send another request later" and no notification about the decline. T2 can still send T1 a request (the cool-down only applies to T1).
- **Data:** T1, T2
- **Result:** ☐ Pass ☐ Fail ☐ N/A
- **Notes:**

### CON-08 Accept from the profile
- **Feature:** Connections
- **Preconditions:** T1 and T3
- **Steps:** As T1, send T3 a request. As T3, open T1's profile (from the notification or Connections → Received) and click **Accept** there.
- **Expected:** The profile switches to **Connected**; both members list each other under Connections.
- **Data:** T1, T3
- **Result:** ☐ Pass ☐ Fail ☐ N/A
- **Notes:**

### CON-09 Privacy settings are respected
- **Feature:** Connections
- **Preconditions:** T2 and a demo account (e.g. `demo.priya@example.com`)
- **Steps:** As T2, in `/settings/privacy` turn off **Accept connection requests**. As Priya, open T2's profile. Turn it back on. Then set **Who can view my profile** to "Only my connections" and, as Priya, reload T2's profile.
- **Expected:** With requests paused, Priya sees "Not accepting requests right now" and no Connect button. With "Only my connections", T2's profile isn't available to Priya at all (the same page as for a missing profile), and Priya can't request T2. Restore T2's settings afterwards.
- **Data:** T2, demo Priya
- **Result:** ☐ Pass ☐ Fail ☐ N/A
- **Notes:**

### CON-10 Unverified and signed-out members
- **Feature:** Connections
- **Preconditions:** an account whose email isn't confirmed yet (register one and don't open the link); a signed-out window
- **Steps:** Signed in as the unverified account, open `/connections`. Signed out, open `/connections`.
- **Expected:** Unverified: "Verify your email to see members" with a resend button, no lists. Signed out: redirected to `/login?next=%2Fconnections`, and back on `/connections` after signing in.
- **Data:** new unverified account
- **Result:** ☐ Pass ☐ Fail ☐ N/A
- **Notes:**

## 11. Direct messaging

Use **T1** and **T2** in two windows (normal + private), connected with a fresh request as in
CON-01 and CON-03 (T1 sends, T2 accepts). Run in order: MSG-07 and MSG-09 end the connection.
"After reload" means a full browser reload: the state must come from PostgreSQL. New messages
appear in the other window within about 5 seconds (polling), without a reload.

### MSG-01 Message from a profile or a connection card
- **Feature:** Direct messaging
- **Preconditions:** T1 and T2 connected; T3 not connected to T1
- **Steps:** As T1, open T3's profile, then T2's profile. Then open **Connections**.
- **Expected:** T3's profile has no **Message** button (not connected; a *pending* request doesn't count either). T2's profile and T2's connection card show **Message**; both open `/messages/<id>`, the same id both times (no second conversation). The thread starts with the pinned request ("You asked to connect with T2 · …").
- **Data:** T1, T2, T3
- **Result:** ☐ Pass ☐ Fail ☐ N/A
- **Notes:**

### MSG-02 Send, receive, reply
- **Feature:** Direct messaging
- **Preconditions:** MSG-01
- **Steps:** As T1, type a message with two lines (Shift+Enter for the line break) and press Enter. As T2, open **Messages** without reloading anything else, open the conversation, and reply.
- **Expected:** T1's message appears once the API stored it (the box clears; Send shows a spinner meanwhile). T2's nav shows a **Messages** badge, the inbox row is bold with an unread count and the preview, and T1 receives T2's reply within ~5 s without reloading. After reload, both see both messages in order, the line break kept. Empty or whitespace-only messages can't be sent.
- **Data:** T1, T2
- **Result:** ☐ Pass ☐ Fail ☐ N/A
- **Notes:**

### MSG-03 Notifications and email
- **Feature:** Direct messaging
- **Preconditions:** MSG-02 (T2 hasn't opened T1's newest message yet: send one more as T1)
- **Steps:** As T2, open the bell. Check the dev outbox for T2's address. Click the notification.
- **Expected:** One notification "T1 sent you a new message" (or "… N new messages" for a burst: never one per message), linking to the conversation. At most one email per conversation every 6 hours; it never contains the message text. Opening the conversation clears the badge and marks the notification read. With **Settings → Notifications → messages** off, no email is queued (in-app still arrives).
- **Data:** T1, T2
- **Result:** ☐ Pass ☐ Fail ☐ N/A
- **Notes:**

### MSG-04 Inbox, search and history
- **Feature:** Direct messaging
- **Preconditions:** MSG-02; T1 has at least one other conversation (optional)
- **Steps:** As T1, open **Messages**, type part of T2's name in **Search by name**. Send 35+ short messages (sending is limited to 20 a minute, so pause or alternate with T2), reload the conversation, scroll up and click **Load earlier messages**.
- **Expected:** Search narrows the list; nonsense shows "No conversations match". The newest 30 load first; older ones load above without the view jumping, with no duplicates or gaps. Long text wraps (no horizontal scrolling).
- **Data:** T1, T2
- **Result:** ☐ Pass ☐ Fail ☐ N/A
- **Notes:**

### MSG-05 Text is plain text
- **Feature:** Direct messaging
- **Preconditions:** MSG-02
- **Steps:** As T1, send `<b>bold</b> <img src=x onerror=alert(1)> **stars**`.
- **Expected:** Shown literally to both members; no bold, image, alert or markdown formatting.
- **Data:** T1, T2
- **Result:** ☐ Pass ☐ Fail ☐ N/A
- **Notes:**

### MSG-06 Phone layout, dark theme, keyboard
- **Feature:** Direct messaging
- **Preconditions:** MSG-02
- **Steps:** Use a phone-width window (≈375 px; DevTools device mode) in dark and light theme. Open **Messages**, then the conversation, then the back arrow. With the keyboard only: Tab to the conversation, type, Enter to send.
- **Expected:** The inbox shows first; the conversation opens full width with **Back to conversations**; the composer stays usable above the tab bar; no horizontal scrolling; readable contrast in both themes. Focus lands on the conversation heading; a screen reader reads each message with its sender ("You: …" / "T2: …"). Incoming messages aren't announced one by one.
- **Data:** T1, T2
- **Result:** ☐ Pass ☐ Fail ☐ N/A
- **Notes:**

### MSG-07 Removing the connection closes the conversation
- **Feature:** Direct messaging
- **Preconditions:** MSG-02; both windows on the conversation
- **Steps:** As T1, **Connections → Remove connection** (T2). As T2, without reloading, try to send a message. Then reload both.
- **Expected:** T2's send is refused and the composer is replaced by "You're no longer connected, so you can't send new messages. Earlier messages stay here." Both still see the history after reload. No **Message** button on either profile.
- **Data:** T1, T2
- **Result:** ☐ Pass ☐ Fail ☐ N/A
- **Notes:**

### MSG-08 Reconnecting reopens the same conversation
- **Feature:** Direct messaging
- **Preconditions:** MSG-07
- **Steps:** As T1 (the member who removed; T2 is in a 30-day cool-down), send T2 a new request; as T2, accept. Open the conversation from T2's profile.
- **Expected:** The same `/messages/<id>` with the full history; sending works again.
- **Data:** T1, T2
- **Result:** ☐ Pass ☐ Fail ☐ N/A
- **Notes:**

### MSG-09 Blocking stops messages both ways
- **Feature:** Direct messaging
- **Preconditions:** MSG-08
- **Steps:** As T2, in the conversation open **More actions → Block T1** and confirm. As T1, try to send. Optional API check as T1: `POST /api/v1/conversations/<id>/messages`. As T2, unblock T1 (Settings → Blocked members), then T1 tries again.
- **Expected:** After the block T1 sees "This conversation is unavailable…" and T2 is shown as "UniBridge member" (nothing mentions a block); the API answers `409 unavailable`. No unread badge from the blocked member. Both can still read the history. After unblocking, T1 sees "You're no longer connected…" (the block ended the connection).
- **Data:** T1, T2
- **Result:** ☐ Pass ☐ Fail ☐ N/A
- **Notes:**

### MSG-10 Report a message
- **Feature:** Direct messaging
- **Preconditions:** MSG-09 (works on the history, after the block too)
- **Steps:** As T1, hover one of T2's messages and click **Report**. Try **Send report** without ticking the consent box, then choose a reason, tick **Share this message with UniBridge moderators** and send. Your own messages offer no Report action.
- **Expected:** Without consent: "Confirm that we may show this message to moderators." Then "Thanks, we received your report"; reporting again while it's open says you already reported it. T2 isn't notified.
- **Data:** T1, T2
- **Result:** ☐ Pass ☐ Fail ☐ N/A
- **Notes:**

### MSG-11 Staff review of a message report
- **Feature:** Direct messaging
- **Preconditions:** MSG-10; T4 moderator, T5 admin (setup §6b)
- **Steps:** As T4, open **Moderation → Reports**, open the report (tagged **Messages**). As T5, open the same report, enter a reason and click **Read the reported messages**. As T5, open **Moderation → Activity → Audit log**.
- **Expected:** T4 sees "Private messages", "1 reported message" and that only admins can read it; the text appears nowhere on T4's screen. T5 sees exactly the reported message (not the rest of the conversation). The audit log shows `report.message_evidence_viewed` by T5. Deciding (e.g. warn) works as for any report and is recorded in the history.
- **Data:** T1, T2, T4, T5
- **Result:** ☐ Pass ☐ Fail ☐ N/A
- **Notes:**

### MSG-12 Outsiders and forged links
- **Feature:** Direct messaging
- **Preconditions:** MSG-02; T3 signed in
- **Steps:** As T3, open T1–T2's `/messages/<id>` URL, then a made-up id (change one character).
- **Expected:** Both say "We couldn't find that conversation"; no names or text appear. (API: `GET`/`POST` on that conversation as T3 → 404.)
- **Data:** T3
- **Result:** ☐ Pass ☐ Fail ☐ N/A
- **Notes:**

### MSG-13 Losing the connection
- **Feature:** Direct messaging
- **Preconditions:** A connected pair (reconnect T1 and T2 as in MSG-08, or use another pair)
- **Steps:** In T2's window set DevTools → Network → **Offline**. As T1, send three messages. Wait 10 s, then go back online. Go offline again, type a message as T2 and press Enter; go online and press Send again.
- **Expected:** While offline T2 sees "Can't reach UniBridge right now. New messages will appear once the connection is back." Back online, the three messages appear once each, in order. The offline send says it couldn't be confirmed and keeps the text; the second press stores it **once** (check after reload).
- **Data:** T1, T2
- **Result:** ☐ Pass ☐ Fail ☐ N/A
- **Notes:**

## 12. Notifications

### NOT-01 Bell and notification centre
- **Feature:** Notifications
- **Preconditions:** T2 after ACA-03 (a verification notification exists)
- **Steps:** 1. Note the bell's badge; open it. 2. Click the notification. 3. Open `/notifications` → Unread; then **Mark all read**.
- **Expected:** 1. "Your … email is verified". 2. Opens `/settings/affiliations` and the badge count drops. 3. "No unread notifications".
- **Data:** T2
- **Result:** ☐ Pass ☐ Fail ☐ N/A
- **Notes:**

### NOT-02 Security notifications
- **Feature:** Notifications
- **Preconditions:** T2
- **Steps:** Change T2's password (ACC-02), then open `/notifications`.
- **Expected:** A security alert about the password change, linking to Settings → Account.
- **Data:** T2
- **Result:** ☐ Pass ☐ Fail ☐ N/A
- **Notes:**

## 13. Account settings

### ACC-01 Privacy and notification settings
- **Feature:** Account settings
- **Preconditions:** T2
- **Steps:** Toggle each switch and radio option in `/settings/privacy` and `/settings/notifications`; reload.
- **Expected:** Each change saves immediately (no Save button) and persists after reload.
- **Data:** T2
- **Result:** ☐ Pass ☐ Fail ☐ N/A
- **Notes:**

### ACC-02 Change password
- **Feature:** Account settings
- **Preconditions:** T2 signed in on two browsers
- **Steps:** In browser A, change the password: first with a wrong current password, then correctly. In browser B, open any page.
- **Expected:** "That password isn't right.", then "Password changed. Your other devices were signed out." Browser A stays signed in; browser B is sent to login.
- **Data:** T2
- **Result:** ☐ Pass ☐ Fail ☐ N/A
- **Notes:**

### ACC-03 Change email
- **Feature:** Account settings
- **Preconditions:** T2
- **Steps:** Change the email to `t2b.<you>@example.com` and open the `/confirm-email-change#token=…` link sent to the new address.
- **Expected:** "We sent a confirmation link to …", then "Email updated". Settings shows the new address; a notice went to the old address.
- **Data:** T2
- **Result:** ☐ Pass ☐ Fail ☐ N/A
- **Notes:**

### ACC-04 Sessions
- **Feature:** Account settings
- **Preconditions:** T2 signed in on two browsers
- **Steps:** In "Where you're signed in", sign out the *other* device, then **This device**.
- **Expected:** The other browser is signed out on its next action; signing out this device lands on `/login`.
- **Data:** T2
- **Result:** ☐ Pass ☐ Fail ☐ N/A
- **Notes:**

### ACC-05 Delete account
- **Feature:** Account settings
- **Preconditions:** a disposable account (not T2)
- **Steps:** Delete the account: wrong password first, then the correct one, and confirm the dialog. Then try to sign in.
- **Expected:** "That password isn't right.", then a confirmation dialog, then "Your account was deleted." on `/`. Signing in fails.
- **Data:** disposable account
- **Result:** ☐ Pass ☐ Fail ☐ N/A
- **Notes:**

## 14. Error scenarios

### ERR-01 Backend unavailable
- **Feature:** Error scenarios
- **Preconditions:** both servers running
- **Steps:** Stop the API (Ctrl-C in terminal 1). Reload `/universities` and `/universities/ut-dallas`; submit the login form. Restart the API and reload.
- **Expected:** "Universities didn't load" and "This university didn't load"; the form says "Something went wrong on our side…". No blank page and no crash. Everything recovers after the restart.
- **Data:** none
- **Result:** ☐ Pass ☐ Fail ☐ N/A
- **Notes:**

### ERR-02 Expired or invalid session
- **Feature:** Error scenarios
- **Preconditions:** signed in on `/settings/privacy`
- **Steps:** In DevTools → Application → Cookies delete `ub_session`, then toggle a switch. Separately, set `ub_session` to `garbage` and reload `/dashboard`.
- **Expected:** You're sent to `/login?next=…` without looping. After signing in you're back where you were.
- **Data:** T2
- **Result:** ☐ Pass ☐ Fail ☐ N/A
- **Notes:**

### ERR-03 Validation messages
- **Feature:** Error scenarios
- **Preconditions:** none
- **Steps:** Submit each form (register, login, reset, onboarding, profile, affiliation, verification) with empty or invalid values.
- **Expected:** Clear field-level messages; nothing is saved; buttons show a spinner and are disabled while a request is in flight.
- **Data:** any
- **Result:** ☐ Pass ☐ Fail ☐ N/A
- **Notes:**

### ERR-04 Rate limit
- **Feature:** Error scenarios
- **Preconditions:** a disposable address
- **Steps:** Request a password reset for the same address 4 times within an hour.
- **Expected:** The first 3 show "Check your inbox"; the 4th shows "You're doing that too often. Please try again later." (HTTP 429). The UI stays usable.
- **Data:** disposable
- **Result:** ☐ Pass ☐ Fail ☐ N/A
- **Notes:**

## 15. Security and permissions

### SEC-01 Profile visibility
- **Feature:** Security and permissions
- **Preconditions:** T2 and T3 at UT Dallas; T3 not email-verified at UT Dallas
- **Steps:** As T2 set "Who can view my profile" to **Only my connections**. As T3, reload T2's profile and search for T2. Then set "My university community" (T3 still unverified), and finally "All UniBridge members".
- **Expected:** "Only my connections" and "My university community" (with T3 unverified): T3 sees "This profile isn't available", and T2 isn't in T3's search. "All UniBridge members": visible again.
- **Data:** T2, T3
- **Result:** ☐ Pass ☐ Fail ☐ N/A
- **Notes:**

### SEC-02 Other members' data isn't exposed
- **Feature:** Security and permissions
- **Preconditions:** T3 signed in
- **Steps:** In DevTools → Network, look at `/api/v1/students/search` and `/api/v1/profiles/<id>` responses.
- **Expected:** No email addresses, no session or CSRF tokens, no password hashes, and no private memberships or hidden fields.
- **Data:** T3
- **Result:** ☐ Pass ☐ Fail ☐ N/A
- **Notes:**

### SEC-03 Cookies
- **Feature:** Security and permissions
- **Preconditions:** signed in
- **Steps:** DevTools → Application → Cookies for localhost:3000.
- **Expected:** `ub_session` is HttpOnly, SameSite=Lax; `ub_csrf` is readable (not HttpOnly). (Locally they aren't Secure; production uses `__Host-` Secure cookies.)
- **Data:** any
- **Result:** ☐ Pass ☐ Fail ☐ N/A
- **Notes:**

### SEC-04 User text is never rendered as HTML
- **Feature:** Security and permissions
- **Preconditions:** T2
- **Steps:** Put `<img src=x onerror=alert(1)><script>alert(2)</script>` in your bio; save; view `/profile`, and as T3 view T2's profile.
- **Expected:** The text appears literally; no alert pops up and no broken image is shown.
- **Data:** T2, T3
- **Result:** ☐ Pass ☐ Fail ☐ N/A
- **Notes:**

### SEC-05 Development endpoints aren't exposed through the site
- **Feature:** Security and permissions
- **Preconditions:** none
- **Steps:** Open `http://localhost:3000/api/v1/dev/outbox`.
- **Expected:** Not found (404). The outbox is only reachable on the API port (8000) in development.
- **Data:** none
- **Result:** ☐ Pass ☐ Fail ☐ N/A
- **Notes:**

---

## 16. Safety: blocking, reporting and moderation

Blocking and reporting work for every signed-in member; moderation needs T4 (moderator) and T5
(admin) from the accounts table. Use private windows so each account keeps its own session.
Moderation emails appear in the API terminal like every other email.

### SAF-01 Block from a profile
- **Feature:** Safety: blocking, reporting and moderation
- **Preconditions:** T2 and T3 signed in in two windows; ideally connected (section 10) and with each other saved
- **Steps:** As T2, open T3's profile → **More actions** → **Block T3**. Read the dialog, press **Cancel**, then do it again and press **Block**.
- **Expected:** The dialog explains: hidden from each other, requests canceled, connection removed, T3 isn't notified, unblock in Settings. Cancel changes nothing. Block → toast "You blocked T3" and `/settings/blocked` lists T3.
- **Data:** T2, T3
- **Result:** ☐ Pass ☐ Fail ☐ N/A
- **Notes:**

### SAF-02 Both sides are hidden, and nothing reveals the block
- **Feature:** Safety: blocking, reporting and moderation
- **Preconditions:** SAF-01
- **Steps:** As T2 and as T3: search each other's name, check recommendations, open the other's profile URL directly, check `/connections` and `/saved`. As T3, look at notifications and `/settings/blocked`.
- **Expected:** Neither appears for the other anywhere; the profile URL shows "This profile isn't available" (the same page as a private or deleted profile). The connection and pending requests between them are gone; saved-profile entries are gone. T3 has no notification and an empty blocked list: nothing says T2 blocked them.
- **Data:** T2, T3
- **Result:** ☐ Pass ☐ Fail ☐ N/A
- **Notes:**

### SAF-03 Unblock
- **Feature:** Safety: blocking, reporting and moderation
- **Preconditions:** SAF-01
- **Steps:** As T2, in `/settings/blocked` click **Unblock** → **Keep blocked**, then **Unblock** → **Unblock**. As T3, reload T2's profile.
- **Expected:** "Keep blocked" changes nothing. After unblocking, T3 sees T2's profile again (under T2's privacy settings) and they find each other in search. The old connection does **not** come back.
- **Data:** T2, T3
- **Result:** ☐ Pass ☐ Fail ☐ N/A
- **Notes:**

### SAF-04 Mutual blocks (API only)
- **Feature:** Safety: blocking, reporting and moderation
- **Preconditions:** T2, T3 not blocked
- **Steps:** Blocking starts from the other member's profile, and a block hides that profile, so a block in the *other* direction can only be made through the API (`POST /api/v1/blocks {"user_id": …}` with the session cookie and CSRF header). Automated coverage: `backend/tests/test_blocks.py::test_mutual_blocks_stay_until_both_are_lifted`.
- **Expected:** While either block exists they stay hidden from each other; one member unblocking isn't enough.
- **Data:** T2, T3
- **Result:** ☐ Pass ☐ Fail ☐ N/A (covered by automated tests)  Notes:

### REP-01 Report a member
- **Feature:** Safety: blocking, reporting and moderation
- **Preconditions:** T2 and T3 signed in, not blocked
- **Steps:** As T2, open T3's profile → **More actions** → **Report T3**. Click **Send report** without a reason, then choose **Harassment or bullying**, add details and send.
- **Expected:** Without a reason: "Choose what's wrong." With one: "Thanks, we received your report" saying T3 isn't told who reported them, with **Block T3** and **Done**. A notification "We received your report" appears for T2.
- **Data:** T2, T3
- **Result:** ☐ Pass ☐ Fail ☐ N/A
- **Notes:**

### REP-02 Duplicate report
- **Feature:** Safety: blocking, reporting and moderation
- **Preconditions:** REP-01 (report still open)
- **Steps:** As T2, report T3 again.
- **Expected:** "You've already reported this member" (no second report is created). Another account can still report T3.
- **Data:** T2, T3
- **Result:** ☐ Pass ☐ Fail ☐ N/A
- **Notes:**

### REP-03 The reported member learns nothing
- **Feature:** Safety: blocking, reporting and moderation
- **Preconditions:** REP-01
- **Steps:** As T3, check notifications, email (API terminal) and every page.
- **Expected:** Nothing mentions the report or T2.
- **Data:** T3
- **Result:** ☐ Pass ☐ Fail ☐ N/A
- **Notes:**

### REP-04 Members can't see reports
- **Feature:** Safety: blocking, reporting and moderation
- **Preconditions:** REP-01
- **Steps:** As T2 (and T3) open `/admin`, `/admin/reports`. Optional: `curl` `http://localhost:3000/api/v1/admin/reports` with that browser's cookie.
- **Expected:** "You don't have access to moderation"; the API answers 403. The account menu has no Moderation entry.
- **Data:** T2, T3
- **Result:** ☐ Pass ☐ Fail ☐ N/A
- **Notes:**

### MOD-01 Moderator review
- **Feature:** Safety: blocking, reporting and moderation
- **Preconditions:** REP-01; T4 is a moderator
- **Steps:** As T4: account menu → **Moderation**. Check the overview counts, open **Reports**, filter by status and reason, sort oldest first, then open T2's report about T3. Click **Start review**, add a note.
- **Expected:** Counts match the queue. The report shows the reason, T2's details, the reporter, and the profile snapshot (as it was when reported). "Marked as in review." The note appears with T4's name and can't be edited.
- **Data:** T4, T2's report
- **Result:** ☐ Pass ☐ Fail ☐ N/A
- **Notes:**

### MOD-02 Moderator limits
- **Feature:** Safety: blocking, reporting and moderation
- **Preconditions:** MOD-01
- **Steps:** As T4, open the **Decision** list. Choose **Suspend for a number of days** and enter 45. Open T5's account page (`/admin/users`, search T5) and your own.
- **Expected:** No "Disable" option for moderators. 45 days → "Enter 1 to 30 days." On T5's page: "Only administrators can act on staff accounts." On your own: "You can't moderate your own account."
- **Data:** T4, T5
- **Result:** ☐ Pass ☐ Fail ☐ N/A
- **Notes:**

### MOD-03 Suspend from a report
- **Feature:** Safety: blocking, reporting and moderation
- **Preconditions:** MOD-01; T3 signed in in another window
- **Steps:** As T4, decide **Suspend** for 3 days with a reason → **Review decision** → read the dialog → **Suspend**. As T3, reload any page, then try to sign in again.
- **Expected:** "Decision saved. The report is closed." and status "Resolved: action taken". T3 is signed out on the next request; signing in shows "Your account is suspended until <date>. To ask for a review, email support@…". T3 gets a "Your UniBridge account is suspended" email with the support address and no reporter or report text.
- **Data:** T3, T4
- **Result:** ☐ Pass ☐ Fail ☐ N/A
- **Notes:**

### MOD-04 Restriction
- **Feature:** Safety: blocking, reporting and moderation
- **Preconditions:** Another report (or use T3 after MOD-07), as T4
- **Steps:** From a member's page (`/admin/users/<id>`) choose **Restrict** for 2 days. As that member, sign in and open Students, a profile, `/connections` and `/settings/blocked`.
- **Expected:** They can sign in. Students, profiles and connections show "Your account is restricted" (no member data, no requests); account settings and `/settings/blocked` still work. (The API still accepts reports from restricted members, but the Report button sits on profiles, which they can't open.)
- **Data:** a test account, T4
- **Result:** ☐ Pass ☐ Fail ☐ N/A
- **Notes:**

### MOD-05 Warning, dismissal, no action
- **Feature:** Safety: blocking, reporting and moderation
- **Preconditions:** Three open reports (file them from different accounts)
- **Steps:** As T4, decide one **Warn**, one **Dismiss**, one **Resolve without action**.
- **Expected:** Warn → the member gets a generic notice and email; Dismiss/No action → nobody is notified. Statuses: "Resolved: action taken", "Dismissed", "Resolved: no action". A closed report can't be decided again.
- **Data:** T4 + test accounts
- **Result:** ☐ Pass ☐ Fail ☐ N/A
- **Notes:**

### MOD-06 Audit trail
- **Feature:** Safety: blocking, reporting and moderation
- **Preconditions:** MOD-03; T5 is an admin
- **Steps:** As T4 open **Activity**. As T5 open **Activity** → **Audit log**.
- **Expected:** T4 sees the moderation history (who, what, when, linked report) but no Audit log tab. T5 sees `report.viewed`, `report.review_started`, `report.note_added`, `user.suspend`, `report.resolved` entries with actor and role. There is no way to edit or delete entries.
- **Data:** T4, T5
- **Result:** ☐ Pass ☐ Fail ☐ N/A
- **Notes:**

### MOD-07 Admin restores and disables
- **Feature:** Safety: blocking, reporting and moderation
- **Preconditions:** MOD-03
- **Steps:** As T5, open T3's account page → **Reinstate** → confirm. As T3, sign in and search. Then, as T5, choose **Disable the account** for a disposable test account, and as T4 try to reinstate it.
- **Expected:** T3 signs in and uses the app normally. The disabled account can't sign in ("Your account is disabled…"); T4 gets "An administrator set this account's current restriction…".
- **Data:** T3, T4, T5, a disposable account
- **Result:** ☐ Pass ☐ Fail ☐ N/A
- **Notes:**

### MOD-08 Roles
- **Feature:** Safety: blocking, reporting and moderation
- **Preconditions:** T5 admin
- **Steps:** As T5 open a member's account page → **Role** → Moderator → **Change role** → enter a wrong password, then the right one. As T4, try the same on any account (there's no Role card) and on your own account.
- **Expected:** Wrong password → an error, nothing changes. Right password → "<name> is now moderator." Moderators never see the Role card; the API refuses role changes from them. Revoke the test role afterwards (`create_admin --role user`).
- **Data:** T4, T5, a test account
- **Result:** ☐ Pass ☐ Fail ☐ N/A
- **Notes:**

## 17. University Q&A

Use **T1** (prospective, UT Dallas), **T2** (enrolled at UT Dallas), **T3**, **T4** (moderator) and
**T5** (admin), plus a signed-out private window. The demo seed adds one question titled
"(Demo) …"; everything else you see you created. Answers come from members; nothing on these
pages is official university information, and each page says so.

### QA-01 Browse signed out
- **Feature:** University Q&A
- **Preconditions:** Signed out
- **Steps:** Open **Questions** in the header (or `/questions`). Search a word, choose a university, a category, "Unanswered only" and a sort. Reload, press Back, then open a question.
- **Expected:** Filters show in the URL and survive reload and Back/Forward. "Best match" is offered only with search words. Cards show category, university, answer and helpful counts and "Accepted answer" when there is one. On a question: the disclaimer, answers with counts but no **Helpful**, **Report**, **Save** or **Accept** buttons, author names without profile links, and "**Sign in** to answer" returning to the question afterwards.
- **Data:** demo question
- **Result:** ☐ Pass ☐ Fail ☐ N/A
- **Notes:**

### QA-02 Ask from a university page
- **Feature:** University Q&A
- **Preconditions:** T1 signed in
- **Steps:** Open UT Dallas → **Questions & answers** → **Ask a question**. Press **Post question** with the form empty. Then pick **Academics**, write a 10+ character title and 20+ character details, and post. Reload. Open `/questions?university=ut-dallas` and the UT Dallas page.
- **Expected:** The university is preselected ("You don't need to attend it to ask"). Empty fields show errors and nothing is posted. After posting, the new question opens; it survives reload, shows **Edit question** / **Delete question** for T1, appears in the filtered list and on the UT Dallas page, and "Questions asked" counts it.
- **Data:** T1
- **Result:** ☐ Pass ☐ Fail ☐ N/A
- **Notes:**

### QA-03 Double submits and duplicates
- **Feature:** University Q&A
- **Preconditions:** QA-02 within the last 10 minutes
- **Steps:** As T1 ask again with exactly the same title. Then double-click **Post question** on a new question.
- **Expected:** The repeat says "You just asked this." with a link to the existing question, keeping what you typed. A double click stores one question.
- **Data:** T1
- **Result:** ☐ Pass ☐ Fail ☐ N/A
- **Notes:**

### QA-04 Answer, and the asker is notified
- **Feature:** University Q&A
- **Preconditions:** QA-02; T2 signed in (second window)
- **Steps:** As T2 open T1's question, press **Post answer** empty, then write and post an answer. As T3 post a second answer. As T1 open the bell / **Notifications**, then the dev outbox for T1.
- **Expected:** Empty → "Write your answer first." The answer appears once stored, is focused, the box clears and the heading counts it. T1 sees one notification that reads "T2 answered your question", then "2 new answers to your question" (one entry, not two). The email "Your question has a new answer" links to the question and never contains the answer text; a second email for the same question isn't sent within 6 hours. T1's answer-email preference (Settings → Notifications) turns the email off.
- **Data:** T1, T2, T3
- **Result:** ☐ Pass ☐ Fail ☐ N/A
- **Notes:**

### QA-05 Academic context and verification badges
- **Feature:** University Q&A
- **Preconditions:** T2 has a public UT Dallas affiliation (Settings → Affiliations); T2's email at utdallas.edu is *not* verified
- **Steps:** As T2 post one answer with "Show my public affiliation with UT Dallas on this answer" checked and one with it unchecked. If you can, verify a utdallas.edu address for T2 (ACA-03) and reload.
- **Expected:** Checked: "Current student at UT Dallas" with **Self-reported**. Unchecked: the name only. After institutional verification the badge reads **Verified email** (tooltip names the domain). Nothing ever says "verified" because of a profile choice; T1 (prospective) shows "Prospective at UT Dallas · Self-reported" when shared.
- **Data:** T2
- **Result:** ☐ Pass ☐ Fail ☐ N/A
- **Notes:**

### QA-06 Helpful votes
- **Feature:** University Q&A
- **Preconditions:** QA-04
- **Steps:** As T3 press **Helpful** on T2's answer, reload, press it again. As T2 look at your own answer. Signed out, open the question.
- **Expected:** The count goes up by one and the button shows pressed; it stays after reload; pressing again removes the vote. T2 sees only "N helpful votes" (no button on your own answer). Signed out sees the count only. Pressing quickly many times never counts more than one vote.
- **Data:** T2, T3
- **Result:** ☐ Pass ☐ Fail ☐ N/A
- **Notes:**

### QA-07 Accept an answer
- **Feature:** University Q&A
- **Preconditions:** QA-04 (two answers)
- **Steps:** As T1 press **Accept this answer** on T2's answer, reload, then accept T3's answer instead, then **Remove acceptance**. As T3 look for an accept button. As T2 open **Notifications** and the accepted-answer notification.
- **Expected:** "Accepted by the person who asked" on exactly one answer, listed first after reload; accepting another moves the label (never two). Only T1 sees accept buttons. T2's notification "Your answer was accepted by the person who asked" opens the question scrolled to and focusing the answer. No answer is ever called "correct" or "official".
- **Data:** T1, T2, T3
- **Result:** ☐ Pass ☐ Fail ☐ N/A
- **Notes:**

### QA-08 Edit and delete your own posts
- **Feature:** University Q&A
- **Preconditions:** QA-07
- **Steps:** As T2 edit your answer (try making it empty), then delete it. As T1 edit the question title to under 10 characters, then to a valid one, then delete the question. Open the question's old link.
- **Expected:** Edits save with "edited"; invalid edits show an error and change nothing. Deleting an accepted answer removes the acceptance. A deleted question disappears from lists and its link shows "This question isn't available". Nobody sees edit or delete buttons on other people's posts.
- **Data:** T1, T2
- **Result:** ☐ Pass ☐ Fail ☐ N/A
- **Notes:**

### QA-09 Save a question and profile contributions
- **Feature:** University Q&A
- **Preconditions:** A visible question
- **Steps:** As T3 press **Save question**, open **Saved → Questions**, unsave. Open T2's profile, then your own profile.
- **Expected:** Saved appears and disappears. T2's profile shows "Questions & answers" counts (questions, answers, accepted, helpful votes) and recent posts linking to them; it's hidden for someone without any. Your own profile invites you to browse questions when you have none.
- **Data:** T2, T3
- **Result:** ☐ Pass ☐ Fail ☐ N/A
- **Notes:**

### QA-10 Report a question or answer
- **Feature:** University Q&A
- **Preconditions:** A question by T1 with an answer by T2
- **Steps:** As T3 press **Report** on the answer, submit without a reason, then with a reason. Report it again. As T2 check notifications.
- **Expected:** The dialog shows only that answer's text and says reports are private. A reason is required. Confirmation is neutral and offers no block; a second report says "You've already reported this answer". The answer stays visible (reports never hide anything). T2 is never told who reported or that a report exists. Nobody can report their own post (no button).
- **Data:** T2, T3
- **Result:** ☐ Pass ☐ Fail ☐ N/A
- **Notes:**

### QA-11 Moderate a reported post
- **Feature:** University Q&A
- **Preconditions:** QA-10; T4 moderator, T5 admin
- **Steps:** As T4 open **Moderation → Reports**, open the report (tagged **Answer**). **Hide post** with a reason. Check as T1, T3, signed out and T2. **Restore post** with a reason; close the report with **Resolve without action**. As T5 open **Activity → Moderation history** and **Audit log**.
- **Expected:** The report shows "Public answer", the text as reported, its current state and **Open the post**. Hidden: gone for T1, T3 and signed-out visitors (count drops), T2 still sees it marked "Hidden by moderators" and gets "A moderator hid one of your posts" (no reporter named). Restored: visible to all again and T2 gets "One of your posts is visible again". History lists "Content hidden" and "Content restored" with reasons; the audit log shows `content.hide` and `content.restore` by T4. T4 can't moderate their own posts or T5's.
- **Data:** T1–T5
- **Result:** ☐ Pass ☐ Fail ☐ N/A
- **Notes:**

### QA-12 Blocking
- **Feature:** University Q&A
- **Preconditions:** T1 and T3 each have a question
- **Steps:** As T1 block T3. Both open **Questions** and each other's question links. Signed out, open both.
- **Expected:** Signed in, neither sees the other's questions or answers (lists, counts and direct links say "This question isn't available"), so neither can answer, vote, accept, save or report them. Signed out, both are readable. Unblocking brings visibility back.
- **Data:** T1, T3
- **Result:** ☐ Pass ☐ Fail ☐ N/A
- **Notes:**

### QA-13 Who can post
- **Feature:** University Q&A
- **Preconditions:** An account with an unconfirmed email; T3 restricted by T4 (MOD-04)
- **Steps:** Open a question and `/questions/ask` with each, and signed out.
- **Expected:** Unconfirmed: "Confirm your email address to answer questions." Restricted: reading works, "Your account can't post answers right now", asking is refused with a clear message. Signed out: `/questions/ask` goes to sign-in and returns afterwards.
- **Data:** T3, a new account
- **Result:** ☐ Pass ☐ Fail ☐ N/A
- **Notes:**

### QA-14 Plain text, phone, dark theme, keyboard
- **Feature:** University Q&A
- **Preconditions:** T1
- **Steps:** Ask a question whose title contains `<b>bold</b> <img src=x onerror=alert(1)>`. View `/questions`, the question and the UT Dallas page at 375 px wide and in dark theme. Use only the keyboard to vote, accept and post an answer.
- **Expected:** The markup shows as literal text and nothing runs. No horizontal scrolling; the bottom bar shows **Q&A**. Text and badges are readable in both themes. Every control is reachable and labelled; **Helpful** announces pressed/not pressed.
- **Data:** T1
- **Result:** ☐ Pass ☐ Fail ☐ N/A
- **Notes:**

## 18. Cross-feature consistency

Each test changes one thing and checks that every other feature respects it. Use T1, T2 and T3 in
three windows (normal, private, another browser), plus T4 (moderator) where noted.

### XF-01 A block reaches connections, messages, profiles, search, recommendations and Q&A
- **Feature:** Blocking across features
- **Preconditions:** T1 and T2 connected with a conversation (MSG-02); each has asked a question (QA-02); T2 saved T1's profile
- **Steps:** As T1 block T2 (profile → **More actions** → **Block**). Then, as each of them: open the other's profile link, search their name in **Students**, open **Dashboard** recommendations, open the conversation, open the other's question by its link and the **Questions** list. Sign out and open both questions. As T1 unblock T2 in **Settings → Blocked members**.
- **Expected:** While blocked: the connection is gone for both; the conversation says "This conversation is unavailable…" and can't send; each profile link says it isn't available; neither appears in the other's search or recommendations; signed in, neither sees the other's question (the link says "This question isn't available"); T2's saved copy of T1 is gone; neither is told about the block. Signed out, both questions are readable. After unblocking: profiles and search work again, but the connection is **not** restored (a new request is needed) and the old messages stay readable.
- **Data:** T1, T2
- **Result:** ☐ Pass ☐ Fail ☐ N/A
- **Notes:**

### XF-02 A suspension reaches sessions, Q&A, search, profiles and messaging
- **Feature:** Suspension across features
- **Preconditions:** T2 has answered a question and is connected to T1 with a conversation; T4 moderator
- **Steps:** As T4 open **Moderation → Members**, find T2 → **Suspend** for 3 days with a reason. In T2's still-open window, click anything. As T1: open the question T2 answered, search T2, open T2's profile link and the conversation. As T4 **Reinstate** T2; T2 signs in again.
- **Expected:** T2 is signed out on the next action, and signing in says "Your account is suspended until …" with the support address. T1 sees T2's answer still there but signed "UniBridge member" without a link or badge, T2 is missing from search, T2's profile isn't available, and the conversation says it's unavailable. After reinstatement everything is back, and T2 can sign in and message again. T2 got a generic email and notice (no reporter named).
- **Data:** T1, T2, T4
- **Result:** ☐ Pass ☐ Fail ☐ N/A
- **Notes:**

### XF-03 Privacy changes take effect in search, profiles and Q&A
- **Feature:** Privacy across features
- **Preconditions:** T2 has answered a question; T3 isn't connected to T2
- **Steps:** As T2 open **Settings → Privacy**: set profile visibility to **Only my connections** and turn off **Show me in student search and recommendations**. As T3 search T2, open T2's profile link and the question T2 answered. Then T2 restores both settings.
- **Expected:** With the new settings T3 can't find or open T2's profile, and T2's answer shows T2's name **without** a link and without the Questions & answers card on a profile. After restoring, all of it is back. No page reveals which setting caused it.
- **Data:** T2, T3
- **Result:** ☐ Pass ☐ Fail ☐ N/A
- **Notes:**

### XF-04 A hidden answer disappears from every count and list
- **Feature:** Moderation across Q&A
- **Preconditions:** A question by T1 with two answers, one by T2 that T1 accepted and T3 voted helpful; T4 moderator
- **Steps:** As T3 report T2's answer; as T4 **Hide post** from the report page. Check as T1, T3 and signed out: the question page, the **Questions** list card, the UT Dallas Q&A section, T2's profile contributions. Then **Restore post**.
- **Expected:** While hidden: the answer is gone for everyone but T2 (who sees "Hidden by moderators"); the answer count, helpful-vote count and "Accepted answer" marker no longer include it; T2's contributions for others drop by one. After restoring the answer is back, but it is **no longer accepted** (T1 can accept it again).
- **Data:** T1–T4
- **Result:** ☐ Pass ☐ Fail ☐ N/A
- **Notes:**

### XF-05 Badges follow affiliation privacy and verification
- **Feature:** Verification badges
- **Preconditions:** T2 has verified a utdallas.edu address (ACA-03) and answered with "Show my public affiliation…" checked
- **Steps:** As T3 open the answer. As T2 open **Settings → Affiliations** and make the UT Dallas affiliation private. As T3 reload. As T2 make it public again.
- **Expected:** First: "Current student at UT Dallas" with **Verified email**. While private: only T2's name, no affiliation or badge. Public again: the badge is back. A self-reported affiliation never shows "Verified".
- **Data:** T2, T3
- **Result:** ☐ Pass ☐ Fail ☐ N/A
- **Notes:**

### XF-06 Signing out elsewhere ends the session here
- **Feature:** Sessions across devices
- **Preconditions:** T1 signed in in two browsers
- **Steps:** In browser B open **Settings → Account → Sessions** and sign out the other device (or change the password). In browser A click any link that loads data.
- **Expected:** Browser A goes to the sign-in page (with the page kept as the return address); no member data is shown after the session ended.
- **Data:** T1
- **Result:** ☐ Pass ☐ Fail ☐ N/A
- **Notes:**

### XF-07 Turning off an email type stops only that email
- **Feature:** Notification preferences
- **Preconditions:** T1 has asked a question
- **Steps:** As T1 turn off **Answers to my questions** in **Settings → Notifications**. As T2 answer T1's question. Check T1's bell and the dev outbox for T1. Turn it back on.
- **Expected:** T1 still gets the in-app notification but no "Your question has a new answer" email. Other email types are unaffected.
- **Data:** T1, T2
- **Result:** ☐ Pass ☐ Fail ☐ N/A
- **Notes:**

### XF-08 Deleting an account follows the documented rules everywhere
- **Feature:** Account deletion across features
- **Preconditions:** A disposable account T6 connected to T1 with messages both ways; T6 asked a question that T1 answered and voted helpful on T1's other answer; T6 reported nothing
- **Steps:** As T6 open **Settings → Account → Delete account**, leave **Also delete my public questions and answers** unchecked, enter the password and confirm. As T1 check: connections, the conversation, T6's question, the helpful count on T1's answer. Try to sign in as T6.
- **Expected:** T6 is signed out and can't sign in (the email can register again later). T1's connection is gone; the conversation history stays readable but T6's messages show without a name and nothing can be sent; T6's question stays, signed by a former member without a link; T6's helpful vote no longer counts. A receipt email was sent to T6's address.
- **Data:** T1, T6 (disposable)
- **Result:** ☐ Pass ☐ Fail ☐ N/A
- **Notes:**

## 19. Complete journeys

Run each journey in one sitting with fresh accounts. They repeat steps from earlier sections, but in
the order a real student would, so problems that only appear in combination show up.

### JRN-A From browsing to an accepted answer, and back after signing in again
- **Feature:** Prospective student, end to end
- **Preconditions:** Signed out; T2 (enrolled at UT Dallas, discoverable) exists
- **Steps:** Open the home page → **Explore** → search "dallas" → filter → open UT Dallas; read its courses and **Questions & answers**. **Sign up** from the university page, confirm the email, finish onboarding as "Exploring universities" at UT Dallas. Check you're back on UT Dallas. **Students** → find T2 → **Connect**. (T2 accepts.) **Message** T2. **Ask a question** about UT Dallas. (T2 answers.) Open the notification, **Accept this answer**. Sign out, sign in again.
- **Expected:** Every step works without errors. After signing in again: T2 is in **Connections**, the conversation shows all messages in order, your question shows T2's answer as accepted, and notifications are marked read where you opened them.
- **Data:** T1 (new), T2
- **Result:** ☐ Pass ☐ Fail ☐ N/A
- **Notes:**

### JRN-B From registration to helping others
- **Feature:** Enrolled student, end to end
- **Preconditions:** Signed out
- **Steps:** Register, confirm the email, onboard as "Already attending university" at UT Dallas with a major. In **Profile** add courses, skills and interests; in **Settings → Affiliations** verify a utdallas.edu address (dev code from the outbox); in **Settings → Privacy** make sure you're discoverable. Accept T1's connection request, reply to messages, answer T1's question, receive a helpful vote and an acceptance. Turn off **New messages** emails. Sign out and in.
- **Expected:** You appear in T1's search with **Verified email**; the request, messages, answer, vote and acceptance each arrive (bell and, where enabled, email); after turning off message emails a new message gives only an in-app notice; everything is still there after signing in again.
- **Data:** T2 (new), T1
- **Result:** ☐ Pass ☐ Fail ☐ N/A
- **Notes:**

## 20. Failure and recovery

These tests stop or disturb parts of the system. Do them on your own machine only.

### FAIL-01 The site degrades to friendly errors when the API is down
- **Feature:** API unavailable
- **Preconditions:** SET-01; signed in
- **Steps:** Stop the API (Ctrl+C). Click around: home, a university, **Messages**, **Questions**. Start the API again and reload.
- **Expected:** Pages show friendly "didn't load" or "Something went wrong on our side" messages with **Try again**, never a blank page or a raw error. After the restart, everything works and you're still signed in.
- **Data:** T1
- **Result:** ☐ Pass ☐ Fail ☐ N/A
- **Notes:**

### FAIL-02 The API reports a database outage safely
- **Feature:** Database unavailable
- **Preconditions:** SET-01; a tester comfortable stopping PostgreSQL **on their own machine**
- **Steps:** Stop PostgreSQL (`brew services stop postgresql@18`). Run `curl -s -i http://localhost:8000/api/v1/health` and open a page. Start PostgreSQL again; wait 10 seconds; reload.
- **Expected:** Health answers **503** `{"status":"degraded","database":"down"}`; pages show friendly errors; the API keeps running and its errors never show passwords or SQL. After PostgreSQL is back, everything recovers without restarting the API.
- **Data:** none
- **Result:** ☐ Pass ☐ Fail ☐ N/A
- **Notes:**

### FAIL-03 Messages typed while offline are never lost or duplicated
- **Feature:** Network loss while messaging
- **Preconditions:** T1 and T2 in a conversation
- **Steps:** In T1's browser open developer tools → Network → **Offline**. Type a message and press Enter. Go back **Online** and press **Try again** (or send again).
- **Expected:** Offline: the message isn't shown as sent; your text stays with an explanation. Online: it's sent once; T2 sees it exactly once, in order.
- **Data:** T1, T2
- **Result:** ☐ Pass ☐ Fail ☐ N/A
- **Notes:**

### FAIL-04 Double clicks and reloads during a submit store one item
- **Feature:** Double submissions
- **Preconditions:** Signed in
- **Steps:** Double-click **Post question**, **Post answer**, **Send request** and a message's send button. Reload the page right after pressing **Post answer** once.
- **Expected:** Each action is stored once (one question, one answer, one request, one message). After the reload, the answer is either there once or not at all (and can be posted again); never twice.
- **Data:** T1, T2
- **Result:** ☐ Pass ☐ Fail ☐ N/A
- **Notes:**

### FAIL-05 A failed email never blocks the action and is retried
- **Feature:** Email delivery failure
- **Preconditions:** SET-01 with `EMAIL_BACKEND=smtp` pointed at a port where nothing listens (e.g. `SMTP_PORT=2`), API restarted
- **Steps:** Request a password reset; answer a question.
- **Expected:** Both actions succeed in the app with no error shown. No email arrives while delivery fails (each is kept queued and retried with growing delays, up to 6 attempts). After restoring the email settings and restarting the API, the queued emails are delivered on a later retry, once each.
- **Data:** T1
- **Result:** ☐ Pass ☐ Fail ☐ N/A
- **Notes:**

### FAIL-06 An expired session never loses a typed answer silently
- **Feature:** Expired session mid-form
- **Preconditions:** T1 signed in on a question page in two tabs
- **Steps:** In tab 1 type an answer. In tab 2 sign out. In tab 1 press **Post answer**.
- **Expected:** The post is refused (you're sent to sign in or shown an error); nothing is stored for the signed-out session. Signing in again and posting works.
- **Data:** T1
- **Result:** ☐ Pass ☐ Fail ☐ N/A
- **Notes:**

## 21. Browsers, devices and accessibility

Automated tests cover Chrome (desktop), Firefox (desktop) and a Chrome phone emulation. Real Safari
(macOS and iPhone) and real Android phones were **not** tested automatically: these tests are the
only coverage for them.

### BRW-01 The core journey works in Safari
- **Feature:** Safari (macOS)
- **Preconditions:** Safari on a Mac
- **Steps:** Repeat JRN-A's main steps in Safari: browse a university, sign in, send a message, ask and answer a question, accept it.
- **Expected:** Same results as in Chrome; no layout breaks, dialogs open and close, the composer sends with Enter.
- **Data:** T1, T2
- **Result:** ☐ Pass ☐ Fail ☐ N/A
- **Notes:**

### BRW-02 The site works on a real iPhone
- **Feature:** iPhone (Safari)
- **Preconditions:** An iPhone with the dev site reachable (e.g. `npm run dev -- -H 0.0.0.0`, and the phone's address added to `CORS_ORIGINS`/`FRONTEND_URL`)
- **Steps:** Browse, sign in, open **Q&A** and **Messages** from the bottom bar, post an answer, send a message, open a dialog (Report) and close it. Rotate the phone.
- **Expected:** No horizontal scrolling; the bottom bar shows Home, Explore, Students, Q&A, Messages; the keyboard doesn't hide the message box; buttons are easy to tap.
- **Data:** T1
- **Result:** ☐ Pass ☐ Fail ☐ N/A
- **Notes:**

### BRW-03 The site works on a real Android phone
- **Feature:** Android phone
- **Preconditions:** An Android phone with Chrome, set up as in BRW-02
- **Steps:** As BRW-02.
- **Expected:** As BRW-02.
- **Data:** T1
- **Result:** ☐ Pass ☐ Fail ☐ N/A
- **Notes:**

### BRW-04 Layouts work at 320 px, 768 px and wide screens
- **Feature:** Tablet and narrow screens
- **Preconditions:** Any desktop browser
- **Steps:** Use responsive mode at 320 px, 768 px and 1440 px wide: home, a university, **Questions**, a question, **Messages**, **Settings**, **Moderation**.
- **Expected:** No horizontal scrolling or overlapping text at any width; navigation is reachable at every width.
- **Data:** T1, T4
- **Result:** ☐ Pass ☐ Fail ☐ N/A
- **Notes:**

### BRW-05 Everything important works without a mouse
- **Feature:** Keyboard only
- **Preconditions:** Signed in
- **Steps:** Using only Tab, Shift+Tab, Enter, Space, arrows and Escape: sign in, search students, send a connection request, send a message, ask a question, vote, open and close the Report dialog, change a setting.
- **Expected:** Focus is always visible, follows a logical order, never gets trapped (Escape closes dialogs and returns focus), and every action is possible.
- **Data:** T1
- **Result:** ☐ Pass ☐ Fail ☐ N/A
- **Notes:**

### BRW-06 A screen reader can use the main flows
- **Feature:** Screen reader
- **Preconditions:** VoiceOver (Cmd+F5 on a Mac) or NVDA
- **Steps:** Navigate the home page by headings, sign in, open a question, vote **Helpful**, post an answer, read a message thread.
- **Expected:** Every control has a meaningful name (no "button" alone); errors are announced; **Helpful** announces pressed/not pressed; messages are read with the sender.
- **Data:** T1
- **Result:** ☐ Pass ☐ Fail ☐ N/A
- **Notes:**

### BRW-07 Both themes are readable
- **Feature:** Dark theme and contrast
- **Preconditions:** Any browser
- **Steps:** Switch the theme (header button) on the main pages and dialogs.
- **Expected:** All text, badges, focus rings and disabled states are readable in both themes; nothing is invisible or low-contrast.
- **Data:** T1
- **Result:** ☐ Pass ☐ Fail ☐ N/A
- **Notes:**

## 22. Data retention

The retention jobs delete data permanently. Test them **only** on a scratch database (for example a
copy of `unibridge_e2e`), never on one with real people's data.

### RET-01 The dry run reports and changes nothing
- **Feature:** Data retention
- **Preconditions:** SET-01
- **Steps:** Run `python -m app.scripts.retention`. Open a closed report in **Moderation** and a question you deleted recently.
- **Expected:** Counts are printed and "Dry run: nothing was changed."; the report still shows its evidence.
- **Data:** T4
- **Result:** ☐ Pass ☐ Fail ☐ N/A
- **Notes:**

### RET-02 An approved purge keeps the record but removes the content
- **Feature:** Data retention
- **Preconditions:** A **scratch** database with a report closed more than 12 months ago (set `resolved_at` back with SQL) and a question deleted more than 30 days ago
- **Steps:** `DATABASE_URL=<scratch database> python -m app.scripts.retention --apply`, answer `y`. Open that report as an admin.
- **Expected:** The report, its outcome, notes and history are still there; its evidence reads "The snapshot was deleted after the retention period…"; message reports keep only the message count and **Read the reported messages** says it's no longer stored. The deleted question's text is replaced. The audit log shows one `retention.*` entry per item. Running it again purges nothing.
- **Data:** T5 on a scratch database
- **Result:** ☐ Pass ☐ Fail ☐ N/A
- **Notes:**

## Sign-off

| Area | Tests | Passed | Failed | N/A | Tester | Date |
| --- | --- | --- | --- | --- | --- | --- |
| Setup and startup | SET-01–04 | | | | | |
| Public navigation | PUB-01–04 | | | | | |
| University discovery | UNI-01–06 | | | | | |
| Registration | REG-01–04 | | | | | |
| Email verification | VER-01–04 | | | | | |
| Login and logout | AUTH-01–05 | | | | | |
| Student profiles | PRO-01–04 | | | | | |
| Academic information | ACA-01–04 | | | | | |
| Student discovery | DIS-01–04 | | | | | |
| Recommendations | REC-01–03 | | | | | |
| Connections | CON-01–10 | | | | | |
| Messaging | MSG-01–13 | | | | | |
| Notifications | NOT-01–02 | | | | | |
| Account settings | ACC-01–05 | | | | | |
| Error scenarios | ERR-01–04 | | | | | |
| Security and permissions | SEC-01–05 | | | | | |
| Safety: blocking | SAF-01–04 | | | | | |
| Safety: reporting | REP-01–04 | | | | | |
| Moderation | MOD-01–08 | | | | | |
| University Q&A | QA-01–14 | | | | | |
| Cross-feature consistency | XF-01–08 | | | | | |
| Complete journeys | JRN-A, JRN-B | | | | | |
| Failure and recovery | FAIL-01–06 | | | | | |
| Browsers, devices, accessibility | BRW-01–07 | | | | | |
| Data retention | RET-01–02 | | | | | |

**Overall result:** ☐ Accepted for private beta ☐ Not accepted · **Blocking failures (IDs):** ____________ · **Tester(s) and date:** ____________
