# UniBridge Manual Test Starter

**For:** the people running the manual acceptance test, who don't need to know the code. **Prepared:** 2026-10-22 on the development Mac. **Full plan:** `UNIBRIDGE_FINAL_MANUAL_TEST_PLAN.md` (136 tests); this starter gets you running and covers the first 10.

---

## 1. Ground rules (read first)

1. **Test only against the `unibridge_manual` database.** It's a dedicated copy made for manual testing, with the same universities, courses and demo accounts as development. The development database (`unibridge`) is never used for manual testing; every command below names the database explicitly, so nothing you do can change it.
2. **Use only made-up `@example.com` accounts** and the four demo accounts. Never a real person's email or data.
3. **Never** run `python -m app.scripts.retention --apply`, set `RETENTION_PURGE_ENABLED=true`, or run `create_admin` against any database other than `unibridge_manual`.
4. **Don't commit, push or deploy anything.** Logs and screenshots go in `~/UniBridge-test-logs/` (outside the project), because dev-outbox emails contain sign-in and reset links.
5. If something looks wrong, **stop and record it** (section 8). Don't try to fix data by hand.

## 2. What's ready

| Item | State (checked 2026-10-22) |
| --- | --- |
| PostgreSQL 18.6 | Running on `localhost:5432` |
| `unibridge_manual` database | Created, migrated to **`0005 (head)`**, seeded: 10 universities, 29 majors, 25 courses, 4 demo accounts, 1 demo question ("(Demo) What should transfer students know about CS prerequisites?"). No staff accounts yet |
| Development database `unibridge` | Untouched: 4 demo accounts, 0 sessions, 0 emails, revision `0005` |
| API startup (`python -m app`) and web startup (`npm run dev`) | Both start cleanly against `unibridge_manual`; health `{"status":"ok","database":"ok"}`; public pages load; both stop cleanly with Ctrl+C |
| Demo sign-in | `demo.maya@example.com` signs in through the web address and out again |
| Email outbox | A password-reset email reached `/api/v1/dev/outbox` with a working link; the API terminal logged only a masked recipient and the subject |
| Staff provisioning tool | `create_admin --list` works on `unibridge_manual` |
| Git | Nothing committed yet. The only unexpected file is `Bash tool output (c3kmqe)` at the project root (a stray copy of a test file; delete it before the first commit). Build folders and `backend/.env` are ignored by Git; no secrets in the files Git would include |

## 3. Start and stop

Open three Terminal windows. Do this at the start of every testing session.

```bash
# Once per machine: a folder for logs outside the project
mkdir -p ~/UniBridge-test-logs
```

**Terminal 1: API** (keep it open; this is the backend log)
```bash
cd ~/Documents/UniBridge/backend && source .venv/bin/activate
export DATABASE_URL=postgresql+asyncpg://unibridge:unibridge@localhost:5432/unibridge_manual
export LOG_JSON=true            # every log line gets a time and a request_id (see section 8)
alembic current                 # must print: 0005 (head)
python -m app --reload 2>&1 | tee -a ~/UniBridge-test-logs/api-$(date +%Y%m%d).log
```
Wait for `Application startup complete`. Always start it with `python -m app`, never plain `uvicorn`.

**Terminal 2: web app**
```bash
cd ~/Documents/UniBridge/frontend && export PATH="$HOME/.local/node/bin:$PATH"
npm run dev 2>&1 | tee -a ~/UniBridge-test-logs/web-$(date +%Y%m%d).log
```
Wait for `Ready`. Then open **<http://localhost:3000>**. Always use `localhost`, not `127.0.0.1`.

**Terminal 3: commands** (checks, reading emails, staff roles)
```bash
cd ~/Documents/UniBridge/backend && source .venv/bin/activate
export DATABASE_URL=postgresql+asyncpg://unibridge:unibridge@localhost:5432/unibridge_manual
curl -s http://localhost:8000/api/v1/health      # {"status":"ok","database":"ok"}
```

**Stop:** press **Ctrl+C** in Terminal 1 and in Terminal 2. The API prints `Application shutdown complete.` Check that nothing is left running with `lsof -nP -iTCP:3000 -iTCP:8000 -sTCP:LISTEN` (it should print nothing).

**PostgreSQL** keeps running between sessions. If it's ever stopped: `brew services start postgresql@18`.

## 4. Test accounts

**Demo accounts** (already in `unibridge_manual`; password `demo-password-123`, local testing only). They're seeded students with self-reported affiliations, labelled "Demo account". Use them as *other people* to look at, search for or connect with. Don't suspend, block or delete them.

| Demo account | Email |
| --- | --- |
| Maya | `demo.maya@example.com` |
| Jordan | `demo.jordan@example.com` |
| Priya | `demo.priya@example.com` |
| Sam | `demo.sam@example.com` |

**Your test accounts.** Replace `yourname` with your first name. Choose any 10+ character password and write it in your own notes, not in the results. T1 is created by test REG-01; create T2–T6 before section 6 of the plan.

| Account | Email | Onboarding answers | Used for |
| --- | --- | --- | --- |
| **T1** prospective | `t1.yourname@example.com` | "Exploring universities", UT Dallas | Registration and the prospective journey |
| **T2** enrolled | `t2.yourname@example.com` | "Already attending university", UT Dallas, major Computer Science | Profiles, discovery, verification, messaging, answers |
| **T3** second student | `t3.yourname@example.com` | Any, UT Dallas | The other side of every two-person test; gets suspended (MOD-03) |
| **T4** moderator | `t4.yourname@example.com` | Any | Moderation (made a moderator below) |
| **T5** admin | `t5.yourname@example.com` | Any | Admin-only actions (made an admin below) |
| **T6** disposable | `t6.yourname@example.com` | Any, UT Dallas | **Gets deleted** in XF-08 |
| Extra disposables | `x1.yourname@example.com`, `x2…` | Any | ACC-05 (deleted), MOD-07 (disabled), QA-13 (left unconfirmed), JRN-A/JRN-B (fresh accounts) |

### Creating and confirming an account

1. Open <http://localhost:3000/register>, enter the name, email and password, tick both boxes, and press **Create account**.
2. Get the confirmation link. In Terminal 3, define this helper once per terminal session:
   ```bash
   latest_link() { curl -s "http://localhost:8000/api/v1/dev/outbox?to=$1&limit=1" | python3 -c 'import json,re,sys; rows=json.load(sys.stdin); m=rows and re.search(r"http://localhost:3000/\S+", rows[0]["body_text"] or ""); print(m.group(0) if m else "No email for that address yet")'; }
   ```
   Then run `latest_link t2.yourname@example.com` and paste the link into the browser **where you registered**.
3. Press **Confirm my email**, then complete the six onboarding steps with the answers from the table.

To read a whole email, for example a 6-digit university code in ACA-03:

```bash
curl -s "http://localhost:8000/api/v1/dev/outbox?to=ADDRESS&limit=3" | python3 -m json.tool
```

Emails also appear in Terminal 1 as `email_console_delivery … body=…` lines.

**Registration limit.** Every local tester shares one rate-limit address, and only 10 registrations per hour are allowed for all of them together. Create T2–T6 in one go at the start of a session. If you see "Too many requests", wait for the hour to pass; it's the limiter working (test ERR-04 checks it on purpose).

### Making T4 a moderator and T5 an admin

This is the only supported way, and it never sets or shows a password.

1. Register and confirm T4 and T5 as above.
2. In Terminal 3 (with `DATABASE_URL` pointing at `unibridge_manual`):
   ```bash
   python -m app.scripts.create_admin --email t4.yourname@example.com --role moderator
   python -m app.scripts.create_admin --email t5.yourname@example.com --role admin
   python -m app.scripts.create_admin --list        # shows both, with masked emails
   ```
   Answer `y` to each confirmation.
3. T4 and T5 sign out and back in, then open **Moderation** from the account menu.

At the end of testing, remove the roles with `--role user` for each.

## 5. Execution order

Run the plan in this order. It keeps account-changing tests late, so earlier tests aren't disturbed.

| Session | Tests | Accounts | Notes |
| --- | --- | --- | --- |
| 1. Setup and public site | SET-01–04, PUB-01–04, UNI-01–05, QA-01, SEC-05 | none (signed out) | **Start here.** Nothing is changed |
| 2. Registration and sign-in | REG-01–04, VER-01–04, AUTH-01–04; then create T2–T6 and the staff roles | T1–T6 | AUTH-05 (password reset) at the end of the session: it changes T1's password |
| 3. Profiles and academics | PRO-01–04, ACA-01–04, UNI-06 | T1, T2 | ACA-03 needs the code from the outbox |
| 4. Discovery | DIS-01–04, REC-01–03 | T1, T2, T3, demo | |
| 5. Connections and messaging | CON-01–10, MSG-01–13, NOT-01–02 | T1, T2, T3, T4, T5 | Run in plan order: MSG-07/09 end connections; CON-09 changes T2's privacy (turn it back) |
| 6. Q&A | QA-01–14 | T1–T5 | QA-08 deletes posts (your own test posts only) |
| 7. Safety and moderation | SAF-01–04, REP-01–04, MOD-01–08 | T2–T5, a disposable | MOD-03 suspends T3, MOD-07 reinstates T3 and **disables a disposable account**, MOD-08 changes a role (revert it) |
| 8. Cross-feature and journeys | XF-01–07, JRN-A, JRN-B | T1–T5, fresh accounts | XF-02 suspends and reinstates T2 |
| 9. Account changes and errors | ACC-01, ACC-02, ACC-04, ERR-01–03, SEC-01–04, FAIL-01, FAIL-03, FAIL-04, FAIL-06, then ACC-05, XF-08, ERR-04, **ACC-03 last** | T2, T6, disposables | ACC-03 changes T2's email: do it last, or use a disposable account |
| 10. Environment-changing (optional, one tester, own Mac) | FAIL-02, FAIL-05, RET-01, RET-02 | T1, T5 | See section 6 before starting |
| 11. Browsers and devices | BRW-01–07 | T1, T2, T4 | Real Safari, iPhone and Android; keyboard; screen reader |

## 6. Tests that change or delete data

All of these are safe in `unibridge_manual` when used with the accounts shown.

| Test | What it changes | Use |
| --- | --- | --- |
| AUTH-05, ACC-02 | Password of T1 / T2 | Update your notes with the new password |
| ACC-03 | T2's sign-in email | Do it last, or on a disposable account |
| ACC-04, XF-06 | Signs out other sessions | Any |
| ACC-05, XF-08 | **Deletes the account** | Disposable `x…` account, T6. Never T1–T5 or demo |
| CON-05–07, MSG-07, MSG-09, SAF-01–04, XF-01 | Removes connections, blocks | T1–T3 (unblock afterwards as the tests say) |
| MOD-03, MOD-04, XF-02 | Suspends or restricts | T3 / T2 (reinstated in MOD-07 / XF-02) |
| MOD-07 | **Disables an account indefinitely** | A disposable `x…` account only |
| MOD-08 | Changes a role | Revert it with `create_admin --role …` |
| QA-08, XF-04 | Deletes, hides or restores posts | Your own test posts |
| CON-09, XF-03, XF-05, XF-07 | Privacy and notification settings | Turn them back afterwards |
| ERR-04 | Rate-limit counters | A disposable address; counters expire on their own |
| FAIL-02 | **Stops PostgreSQL** (all local databases, including development; no data is lost) | Optional; only on your own Mac, last |
| FAIL-05 | Edits `backend/.env` email settings | Keep a copy (`cp backend/.env ~/UniBridge-test-logs/env.backup`) and restore it afterwards |
| RET-02 | **Permanently purges** test evidence | **Only on a scratch copy:** stop the API, run `createdb -h localhost -U unibridge -T unibridge_manual unibridge_manual_scratch`, then point `DATABASE_URL` at `unibridge_manual_scratch` for that test only |

**If you need a clean slate:** you can rebuild `unibridge_manual` itself. Never run this with any other database name.

```bash
# stop the API first
dropdb -h localhost -U unibridge unibridge_manual && createdb -h localhost -U unibridge unibridge_manual
cd ~/Documents/UniBridge/backend && source .venv/bin/activate
export DATABASE_URL=postgresql+asyncpg://unibridge:unibridge@localhost:5432/unibridge_manual
alembic upgrade head && python -m app.scripts.seed --demo
```

## 7. Protecting development data

- Every terminal sets `DATABASE_URL=…/unibridge_manual` before starting the API or running a script. If you forget, `alembic current` and `create_admin --list` would be reading the development database. So check that `echo $DATABASE_URL` ends in `unibridge_manual` before running anything.
- To confirm development is untouched at the end of testing:
  ```bash
  psql -h localhost -U unibridge -d unibridge -At -c "select count(*) from users"   # expect 4
  ```
- Optional, before testing starts: a backup of the development database, stored outside the project.
  ```bash
  mkdir -p ~/UniBridge-backups
  pg_dump -h localhost -U unibridge -Fc unibridge > ~/UniBridge-backups/unibridge-dev-$(date +%Y%m%d).dump
  ```

## 8. Recording failures

For every **Fail**, capture all four of these, then fill in the template below.

**1. A screenshot.** Press Cmd+Shift+4 and save it as `~/UniBridge-test-logs/<TEST-ID>-<n>.png`.

**2. Browser console errors.**
- Open the developer tools: Chrome Cmd+Option+J, Firefox Cmd+Option+K. In Safari, first enable Settings → Advanced → "Show features for web developers", then press Cmd+Option+C.
- In Console settings (Chrome) or the console filter (Firefox), tick **Preserve log**, so errors survive page changes.
- Reproduce the problem. Right-click in the console → **Save as…**, or copy the red lines into your notes.

**3. The failing network request and its `request_id`.**
- In the developer tools **Network** tab (with **Preserve log** ticked), reproduce the problem.
- Click the red (4xx/5xx) row whose address contains `/api/v1/`.
- Copy the response header **`x-request-id`** and, under **Response**, the error text, such as `{"error": {"code": "...", "message": "...", "request_id": "..."}}`.

**4. The backend log lines for that request.** In Terminal 3:
```bash
grep "PASTE-THE-REQUEST-ID" ~/UniBridge-test-logs/api-$(date +%Y%m%d).log
```
Each line has a time (`ts`), `path`, `status` and, for crashes, `"event": "unhandled_error"` with the error. Also note any red or `ERROR` lines in Terminal 2 (the web app) around that time.

**Do not paste** passwords, `ub_session` or `ub_csrf` cookie values, or full reset or confirmation links into reports. Those logs contain them, which is why they stay in `~/UniBridge-test-logs/`.

**Failure template** (one per failure, in the Notes field or a shared sheet):

```text
Test ID:            e.g. UNI-02
Tester / date-time: 
Browser + version:  e.g. Chrome 141, macOS 14.5, window 1440 px
Account(s):         e.g. T2 (t2.alex@example.com)
Page address:       
Steps taken:        (only if different from the plan)
Expected:           (copy from the plan)
Actual:             
request_id(s):      
Console errors:     
Screenshot file:    
Severity:           Blocker (stops testing) / Major (feature wrong) / Minor (cosmetic)
```

Mark a test **Fail** even if the problem seems small. Mark **N/A** only for items in the plan's "Not available in this build" list, and say why.

## 9. The first 10 tests

Run them in this order, signed out, in Chrome. They change nothing. After them, continue with UNI-03 in `UNIBRIDGE_FINAL_MANUAL_TEST_PLAN.md`.

### SET-01 Start the application
- **Feature:** Infrastructure
- **Preconditions:** section 3 not yet started
- **Steps:** Start Terminals 1–3 exactly as in section 3. In Terminal 3 run `curl -s http://localhost:8000/api/v1/health`. Open <http://localhost:3000>.
- **Expected:** `alembic current` printed `0005 (head)`. Terminal 1 shows `email_worker_started_in_process` and `Application startup complete` with no `Traceback`. The health check prints `{"status":"ok","database":"ok"}`. The home page loads with no error message.
- **Data:** none
- **Result:** ☐ Pass ☐ Fail ☐ N/A
- **Notes:**

### SET-02 No random server errors while idle
- **Feature:** Infrastructure
- **Preconditions:** SET-01 passed
- **Steps:** Browse the public pages (home, Explore, a university, Questions) for 2–3 minutes, waiting 10–20 seconds between clicks.
- **Expected:** "Something went wrong on our side" never appears, and Terminal 2 never shows `Failed to proxy … ECONNRESET`.
- **Data:** none
- **Result:** ☐ Pass ☐ Fail ☐ N/A
- **Notes:**

### SET-03 Clean shutdown and restart
- **Feature:** Infrastructure
- **Preconditions:** SET-01 passed
- **Steps:** Press Ctrl+C in Terminal 1. Start the API again with the same `python -m app --reload …` line, and reload the browser.
- **Expected:** Terminal 1 printed `Application shutdown complete.` with no `Traceback`; the API starts again; the page works.
- **Data:** none
- **Result:** ☐ Pass ☐ Fail ☐ N/A
- **Notes:**

### SET-04 Retention dry run changes nothing
- **Feature:** Data retention
- **Preconditions:** Terminal 3 with `DATABASE_URL` set to `unibridge_manual` (check with `echo $DATABASE_URL`)
- **Steps:** Run `python -m app.scripts.retention`. Do **not** add any options.
- **Expected:** It prints how many report evidence snapshots and deleted questions/answers are due (0 on a fresh database), then `Dry run: nothing was changed.`
- **Data:** none
- **Result:** ☐ Pass ☐ Fail ☐ N/A
- **Notes:**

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
- **Steps:** 1. Toggle the theme (sun/moon button) through light and dark. 2. In the developer tools' device mode (Cmd+Shift+M in Chrome) at 375 px wide, open `/`, `/universities`, `/universities/ut-dallas`, `/login`; open the ☰ menu.
- **Expected:** 1. Both themes are readable. 2. No sideways scrolling; the ☰ menu lists the public links and Sign in.
- **Data:** none
- **Result:** ☐ Pass ☐ Fail ☐ N/A
- **Notes:**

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
- **Expected:** Each change updates the address bar and the results; reloading keeps the same filters and results. With "Has verified students" ticked on this fresh database, the list is empty with a "Clear filters" button.
- **Data:** seed data
- **Result:** ☐ Pass ☐ Fail ☐ N/A
- **Notes:**

---

**Next:** UNI-03 onward in `UNIBRIDGE_FINAL_MANUAL_TEST_PLAN.md`, following the session order in section 5. Record every result there and file the sign-off table at the end.
