# UniBridge Production Readiness Report

**Date:** 2026-12-07 · **Release candidate:** the local commits on `main` after `bdf42dc`
(listed in the final report that accompanies this document) · **Scope:** readiness of the
existing product for its first deployment. Feature freeze: no features were added.

**Recommendation: GO for staging. NO-GO for public launch** until hosted staging has passed its
checklist (§10) and the launch blockers in §2 that need the owner, a provider account or a legal
reviewer are closed.

Related: `UNIBRIDGE_STAGING_SETUP.md` (the owner's step-by-step staging checklist),
`UNIBRIDGE_DEPLOYMENT_GUIDE.md` (architecture, environment variables, migrations, first
administrator), `UNIBRIDGE_OPERATIONS_RUNBOOK.md` (monitoring, backups, incidents, email restarts,
retention), `UNIBRIDGE_EMAIL_OPERATIONS_RUNBOOK.md`, `UNIBRIDGE_DIRECTORY_IMPORT.md`,
`UNIBRIDGE_PILOT_DOMAIN_UTA.md`.

---

## 1. Test results (final code)

All runs local, retries off, against disposable databases. WebKit and iPhone ran in the
official Playwright Linux image (v1.64.1), as on CI.

| Suite | Result |
| --- | --- |
| Backend, PostgreSQL 16 (disposable container) | **1278 passed** |
| Backend, PostgreSQL 18 (local, disposable `unibridge_test`) | **1277 passed, 1 skipped** (an attack test that needs a login allowed to grant roles; it runs on CI) |
| Backend lint and format (`ruff`) | clean |
| Frontend unit and component tests (Vitest) | **379 passed** (33 files) |
| ESLint, TypeScript | clean |
| Production build (`next build`) | succeeds; `/robots.txt` and `/sitemap.xml` generated |
| E2E, Chrome desktop + global-state | **111 passed, 1 skipped** (the opt-in HD2024 import check, which needs the NCES file) |
| E2E, Firefox, phone, WebKit, iPhone | **128 passed** |
| E2E targeted repeats | picker-race test on WebKit, iPhone, Firefox: 15/15; session-expiry test: 10/10 |
| Accessibility and focus checks | part of the E2E suite (focus visibility, keyboard and picker tests): passed |
| Migrations | covered by the backend suite (fresh migrate, migrate as the migrator login, drift); 0020 applied to a fresh database in the import rehearsal |
| Dependency audits | `pip-audit`: no known vulnerabilities; `npm audit --omit=dev`: 0 vulnerabilities |
| Clean checkout | the files Git would commit, copied to an empty folder: fresh install, lint, 1278 backend and 373 frontend tests and the build passed (before this gate's later additions, which the suites above cover) |

**Not run locally:** GitHub Actions itself (it runs when the commits are pushed); the opt-in
HD2024 load check; anything on real hosting.

**Diagnosed, not product defects:** an earlier combined run had 14 failures and 57 errors on
PostgreSQL 16 and two WebKit timeouts. Both came from running the backend suite, the IPEDS import
and the browser-heavy E2E run on one laptop at once (the WebKit browser connection dropped). Run
alone, both passed in full (above).

## 2. Issues found in this gate, and their status

| ID | Sev | Issue | Status |
| --- | --- | --- | --- |
| G-1 | P1 | **Staging was protected only by robots.txt**, which asks crawlers to stay away but stops nobody | **Fixed:** an access gate in the web proxy (HTTP basic credentials, `STAGING_ACCESS_CREDENTIALS`). Required on staging, refused in production. Pages and API calls without it: 401 (verified live). Known limit: a hand-made prefetch request skips it and gets a page's static shell (no member data; verified), because Next.js hides the prefetch headers from the proxy |
| G-2 | P1 | **`render.yaml` said `autoDeployTrigger: off` unquoted**: YAML reads that as the boolean `false`, not the value `"off"`, so auto-deploy might not have been disabled | **Fixed** (quoted; a parse check confirms `"off"` on all four services) |
| G-3 | P2 | **The shared search picker swapped its list for a spinner while the next search loaded**, so a click landing at that moment was lost. It caused an intermittent E2E failure on WebKit and most likely the earlier unexplained Firefox "moderator" timeout (same test, same step) | **Fixed:** current results stay visible while a search loads (`keepPreviousData`); a component test fails without it |
| G-4 | P2 | A first version of G-1 also sent link prefetches through the proxy; Next.js hides the prefetch headers there, so prefetches of signed-in pages were redirected again (the old 404 noise). Caught by E2E | **Reverted** to the original matcher before commit |
| G-5 | P1 | The privacy policy said deleted data is removed "immediately", didn't mention backups, cookies, request logs, IP-based rate limits, providers or staff access, and described the purge as running | **Fixed factually** (draft banner kept; provider names marked "to be confirmed before launch"). A test pins the corrected statements |
| G-6 | P2 | The email worker's behaviour on a crash (not a deploy) wasn't documented | **Documented** (runbook §7): at-least-once delivery; a duplicate is possible only after a hard crash mid-send, bounded by the attempt limit |
| G-7 | P3 | Search ranking on the real directory: "MIT" doesn't rank MIT first; "university of texas" and "texas a&m" rank other campuses first | Recorded; product tuning, not changed during the freeze |

**Still open (not fixable in code):**

| ID | Sev | Issue | Needs |
| --- | --- | --- | --- |
| L-1 | P0 | No staging or production environment exists | Owner: accounts and setup (`UNIBRIDGE_STAGING_SETUP.md`) |
| L-2 | P0 | Policies are unreviewed drafts; providers not final | Legal review; owner confirms providers |
| L-3 | P0 | No published directory; no approved school domain | Staff, on staging then production (directory import, UTA packet) |
| L-4 | P0 | Retention purge is off (the policy now says so) | Owner decision (runbook §8) |
| P1-5 | P1 | Monitoring and alerting not set up | Owner, free tiers (runbook §1) |
| P1-6 | P1 | The host edge's `X-Forwarded-For` behaviour is unverified | Staging test (guide §3.10); the code's resistance is verified locally (§5) |
| P1-7 | P1 | Email domain authentication and real-inbox delivery untested | Owner, Postmark (staging setup step 5) |
| P1-8 | P1 | Restore never tested on the real provider | Staging drill (runbook §3) |
| P1-9 | P1 | No administrators | Owner (staging setup step 7) |

**No unresolved critical or high-severity code-level blocker is known.**

## 3. Files changed in this gate (since the readiness review)

| File | Change |
| --- | --- |
| `frontend/proxy.ts` | Staging access gate; the provider webhook passes with its own credentials; the gate's header never reaches the APIs |
| `frontend/lib/deploy-config.ts` | Staging requires `STAGING_ACCESS_CREDENTIALS` (password 24+); production refuses it |
| `frontend/components/shared/search-combobox.tsx` | Keeps current results while the next search loads (G-3) |
| `frontend/app/(public)/privacy/page.tsx` | Factual corrections (G-5) |
| `frontend/.env.example` | `STAGING_ACCESS_CREDENTIALS` |
| `frontend/tests/proxy-client-ip.test.ts`, `batch5.test.tsx`, `search-combobox.test.tsx`, `d1-truthful-copy.test.tsx` | Tests for each of the above |
| `backend/app/scripts/generate_secrets.py` | Also generates the staging access credentials |
| `render.yaml` | Quoted `"off"` (G-2); balanced plans (§7) |
| `docs/` (7 release documents) | Version-controlled (§8) |

Earlier in the same readiness phase: web-tier production checks, robots and sitemap, the email
worker's graceful shutdown, the secret generator, the load-test tool, the Render template, a
README fix.

## 4. Local commits

Listed with their hashes in the final report that accompanies this document (they are created
after this file). Nothing has been pushed, so GitHub CI hasn't run on them yet.

## 5. Verified behaviours (this gate)

- **Production configuration:** the API refuses to start with a missing secret (naming the
  setting, never the value); readiness answers 503 on a database holding demo data; API docs and
  dev endpoints are off when deployed. The web build refuses incomplete production settings, a
  staging deployment without its gate, and a production deployment with one.
- **Real client address and spoofing (live, rate limits on):** through the proxy with
  `TRUSTED_PROXY_HOPS=1`, 31 failed sign-ins, each claiming a different `X-Forwarded-For` first
  hop, a forged `X-UB-Client-IP` and a guessed proxy secret: **30 × 401, then 429**, keyed on the
  edge-appended address; another address was unaffected. Directly against the API with a forged
  `X-UB-Client-IP` and no secret: **30 × 401, then 429** (the socket address was used).
- **Public/staff separation:** staff paths go only to the staff service and each service receives
  only its own cookies (unit-tested; the E2E staff journeys run through the proxy); the staff API
  is a private service in `render.yaml`.
- **Staging gate (live):** `/`, `/dashboard`, `/api/v1/*` answer 401 without credentials and are
  served with them; a wrong password gets 401; `/robots.txt` answers 200 with `Disallow: /`; the
  provider webhook path is left to the API's own check.
- **robots and sitemap:** production allows public pages and disallows signed-in areas, staff
  pages, token links and the API; staging and local disallow everything; the sitemap lists public
  pages only (unit-tested; the staging form checked live).
- **Secret generator:** every value fresh and distinct, validated by the application's own
  parsers; the output passes the production configuration check for all three services.
- **Email worker:** SIGTERM finishes the batch in progress and exits (tested, including a real
  signal); crash behaviour documented (runbook §7). Exactly-once delivery is **not** guaranteed.
- **`render.yaml`:** only the web service is public; every secret `sync: false`; no connection
  string derived from the administrator login; no migration credential or pre-deploy command;
  auto-deploy `"off"` on every service; the database on the private network only.

## 6. Performance and sizing

Local measurements (Apple M3, 8 GB, PostgreSQL 18, one API process behind one Next.js production
server, closed-loop load, demo data):

| Configuration | Workload | Req/s | p95 | Peak API memory |
| --- | --- | --- | --- | --- |
| Default (4 concurrent password hashes) | browse, 10 / 100 users | 273 / 263 | 84 ms / 1.28 s | 145 MiB |
| | member, 10 / 100 users | 322 / 274 | 105 ms / 1.41 s | 411 MiB |
| | sign-in, 20 / 50 users | 41 / 42 | 637 ms / 2.27 s | 406 MiB |
| `PASSWORD_HASH_CONCURRENCY=2` | sign-in, 20 / 50 users | 40 / 40 | 511 ms / 2.33 s | 206 MiB |
| | member, 10 / 50 users | 326 / 318 | 101 ms / 530 ms | **272 MiB** |
| | browse, 10 / 50 users | 286 / 296 | 81 ms / 488 ms | 157 MiB |

- 0% errors in every run; no memory growth across repeated runs.
- The bottleneck is the API process's CPU (one core at ~100%; PostgreSQL ~30%).
- Most of the 411 MiB peak was password hashing (64 MiB per Argon2 hash, 4 at once). With 2 at
  once the peak is 272 MiB and throughput is the same (sign-in is CPU-bound either way).
- **Sizing:** a 512 MB instance with one API process and 2 concurrent hashes leaves ~240 MiB
  headroom at the measured peak. Render's `0.5c` instance has half a CPU, so expect roughly half
  the throughput above (not measured; repeat the load test on staging).
- **Real data:** search over the 4,016 official institutions answered in ≤ 43 ms per query.

Not proven: how many people the site supports. These are one machine's numbers; the staging load
test is the evidence that counts.

## 7. Infrastructure options and cost

Prices from the official pages, read 2026-12-07: render.com/pricing, render.com/docs/free,
render.com/docs/postgresql-backups, postmarkapp.com/pricing, resend.com/pricing,
aws.amazon.com/ses/pricing, uptimerobot.com/pricing, betterstack.com/pricing,
cloudflare.com/products/registrar. Check again before buying.

All three keep the same architecture and security boundaries: one public web service, public and
staff APIs as **private** services, a separate email worker, a private PostgreSQL with its own role
per process.

| | **A. Minimum viable** (staging; closed pilot of tens of people) | **B. Balanced** (recommended for public launch) | **C. Higher capacity** (earlier recommendation) |
| --- | --- | --- | --- |
| Web (Next.js) | `0.5c-512mb` $7 | `0.5c-512mb` $7 | `0.5c-512mb` $7 |
| Public API | `0.5c-512mb` $7 (1 process, 2 hashes) | `0.5c-512mb` $7 (1 process, 2 hashes) | `1c-2g` $25 (2 processes) |
| Staff API | `0.5c-512mb` $7 | `0.5c-512mb` $7 | `0.5c-512mb` $7 |
| Email worker | `0.5c-512mb` $7 | `0.5c-512mb` $7 | `0.5c-512mb` $7 |
| PostgreSQL | `0.1c-256mb` $6 | `0.5c-1g` $19 | `0.5c-1g` $19 |
| Storage ($0.30/GB, ~5–10 GB) | ~$2 | ~$3 | ~$3 |
| Workspace | Hobby $0 | Hobby $0 | Pro $25 |
| Email | Postmark Developer $0 (100/month) | Postmark Basic $15 (10,000/month) | Postmark Basic $15 |
| Domain | ~$1 (~$10–15/year, at cost) | ~$1 | ~$1 |
| Monitoring | UptimeRobot free (50 monitors, 5-minute checks) | UptimeRobot free + Better Stack free logs (3 GB, 3 days) | same as B |
| **Monthly** | **≈ $37** | **≈ $66** | **≈ $109** |
| **Annual** | **≈ $440** | **≈ $790** | **≈ $1,310** |
| Backups | Point-in-time recovery 3 days; manual logical exports kept 7 days | same, plus a weekly operator `pg_dump` kept encrypted off Render | 7-day point-in-time recovery |
| Memory/CPU | API: one half-CPU process, 512 MB (272 MiB measured peak). DB: 256 MB RAM, 100 connections | DB 1 GB RAM (the directory and its search indexes fit in memory) | API 2 GB, two processes |
| Limits | Email capped at 100/month (no overage on the free plan); 5 GB bandwidth/month included, then $0.15/GB; 1 team seat; 7-day logs | Same seat, bandwidth and log limits as A | Team seats; 7-day recovery |
| Operations | Lowest; watch the email quota | Low | Low |
| Scaling | Raise plans without downtime; `numInstances` | Same | Autoscaling (Pro) |

**Can the staff API or the worker be dropped or made free?** Not without weakening security: each
holds credentials the others must not have (the staff signing key; the only database role that can
read verification codes). Render's free instances can't receive private-network traffic and spin
down after 15 minutes, and free PostgreSQL expires after 30 days with no backups, so none of them
is usable. **One saving needs your approval:** the worker could run as a Render cron job every
minute (billed per minute: about $1–2/month instead of $7) once a small "run once" mode is added;
emails would then wait up to a minute. Not done (an architecture change).

**Recommendation:** **A for staging and a closed pilot; B at public launch** (Postmark Basic
because 100 emails a month run out quickly once strangers sign up; the 1 GB database for the
directory). Move to C when the metrics show it: API CPU above ~70% or memory above ~80%
sustained, or when 7-day recovery or team seats are needed. Other email providers (Resend: free
3,000/month; Amazon SES: $0.10 per 1,000) also take SMTP, but the code's bounce and complaint
handling is built for Postmark's webhooks; switching would lose it.

## 8. Documentation in the repository

The essential documents are now version-controlled in `docs/`. The rest of `docs/`, including the
design notes, the security plan's detailed attack analysis and `docs/history/`, stays local under
the existing exclude rules:

- `UNIBRIDGE_PRODUCTION_READINESS_REPORT.md` (this file, with the staging and launch checklists);
- `UNIBRIDGE_DEPLOYMENT_GUIDE.md` (architecture, environment reference, database bootstrap and
  migrations, first administrator, email setup, releases);
- `UNIBRIDGE_OPERATIONS_RUNBOOK.md` (monitoring, logs, backups and restore, incidents, rollback,
  secret rotation, email restarts, retention);
- `UNIBRIDGE_EMAIL_OPERATIONS_RUNBOOK.md`;
- `UNIBRIDGE_DIRECTORY_IMPORT.md`;
- `UNIBRIDGE_PILOT_DOMAIN_UTA.md`;
- `UNIBRIDGE_STAGING_SETUP.md`.

A secret and personal-data review of these files found only placeholders, public provider
addresses and example domains.

## 9. Directory data and the UTA pilot

- **IPEDS HD2023 (final)**, checksum-verified, imported into an isolated local database: 6,163
  records, 4,016 in scope, 0 invalid, 0 duplicates, idempotent, every record a draft; nothing can
  be published without staff review (enforced by the database). Sample check against College
  Scorecard: 43 of 50 match, 6 with one differing field, 1 not found. Results and the production
  procedure: `UNIBRIDGE_DIRECTORY_IMPORT.md`.
- **2026-12-09:** the full workflow (import, review of all 50, validate, publish) rehearsed through
  the staff service on a production-like database: 4,016 published, all reachable by paging and by
  searching their own names. The seven sample differences are explained (directory import §3.1).
- **UTA:** students use `NetID@mavs.uta.edu`, faculty and staff `@uta.edu` (UTA OIT,
  `oit.uta.edu/services/email/`, read 2026-12-07). Not established from official pages we could
  read: when student addresses are created, and what happens to them after graduation. Evidence
  packet and the exact administrator workflow: `UNIBRIDGE_PILOT_DOMAIN_UTA.md`. Nothing approved
  anywhere real; the whole verification journey was rehearsed locally on 2026-12-09 (§4.1 there).

## 10. Staging validation checklist

Run on staging with test accounts only:

- [ ] Every service deployed from the release commit; the browser asks for the staging
      credentials; `/robots.txt` disallows everything.
- [ ] `check_production_data` exits 0 in each service's shell (api, staff-api, worker).
- [ ] `/api/v1/health` is `ok`; `/docs` and `/api/v1/dev/outbox` return 404.
- [ ] X-Forwarded-For test (guide §3.10) ends with a 429.
- [ ] Sign-up with Gmail and Outlook: email arrives outside spam, the link signs in; password
      reset works.
- [ ] Postmark webhook: a test bounce and a complaint suppress the address (email runbook).
- [ ] Two administrators enrolled with passkeys; a moderator can't see admin-only pages.
- [ ] Official directory imported, reviewed, validated and published; the launch gate re-run.
- [ ] `mavs.uta.edu` approved with evidence; a consenting UTA tester verifies; the badge shows
      the domain and date only.
- [ ] Two testers: connect, message, block, report; a moderator handles the report.
- [ ] Account deletion behaves as the privacy policy says.
- [ ] Response-time spot check on staging with the real directory (staging guide Step 19); the
      load tool stays local-only (it signs in demo accounts).
- [ ] Restore drill (runbook §3), timed.
- [ ] Redeploy the worker: `email_worker_stopped`, then `email_worker_started`; no duplicate email.
- [ ] Alerts fire on a forced failure (stop the worker; break a database URL).

## 11. Public launch checklist

- [ ] Staging checklist complete.
- [ ] Legal review done; draft banners removed; providers confirmed in the privacy policy.
- [ ] Retention decided and enabled (or the policy changed).
- [ ] Production secrets generated fresh; production database bootstrapped; launch gate clean.
- [ ] Directory published; pilot domains approved.
- [ ] Two administrators; support inbox monitored; monitoring live.
- [ ] Backups confirmed; first logical backup taken.
- [ ] DNS, TLS, SPF, DKIM and DMARC verified.
- [ ] Production smoke test.

## 12. Readiness by area

| Area | Ready? | Evidence / missing |
| --- | --- | --- |
| Codebase | **Yes, for staging** | §1: every suite passes on the final code; no known code-level blocker |
| Infrastructure | No | Nothing created yet; template, guide and owner checklist ready |
| Production data | No | Import rehearsed locally on official data; review and publication happen on staging and production |
| Operations | Partly | Runbooks and local drills done; monitoring and the hosted restore drill not yet |
| Legal | No | Drafts, factually corrected; professional review pending |
| Public launch | **No** | Requires hosted staging validation and the items above |

## 13. Product completeness verification (2026-12-09, updated after the academic data work)

Method: a production-like local stack (database bootstrapped as in production and marked
deployed, each service logged in as its own role, no demo data, rate limits on, developer
endpoints off, real SMTP to a local capture server), the published HD2023 directory, fictional
accounts driven through the web origin, and database inspection after each journey. Features not
re-run there are covered by the end-to-end suite named in the table. "Local" means this stack.

| Feature | Real-world behaviour expected | Implementation (frontend · backend) | Real data needed | Verified locally | External dependency | Remaining issue | Status |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Directory browse, search, filters | Find any U.S. degree-granting institution | `components/universities/university-directory.tsx` · `services/universities.py` | IPEDS HD | 4,016 published; paging reaches all; each found by its own name (3,974 first, 42 on page 1); state/level/control filters equal DB counts | None | Fixed: exact alias ("MIT") was 14th. Tuning: "university of texas" ordering | COMPLETE AND VERIFIED |
| Directory import, review, publish (staff) | Official data, reviewed before anyone sees it | `app/(app)/admin/directory` · `services/ipeds.py`, `directory_review.py` | IPEDS HD | Real HD2023 via passkey staff API: refused before review, 50 decisions, 4,016 published | NCES download | Run on staging and production | COMPLETE AND VERIFIED |
| University page: name, place, website, type, overview | Facts about the right institution | `university-detail.tsx` · `build_university_detail` | IPEDS HD | 14 institutions checked field by field; overview built only from official fields | None | IPEDS "4-year" includes colleges with one bachelor's | COMPLETE AND VERIFIED |
| Official programs per university | Programs the institution actually awards, with level and year | `university-programs.tsx` · `services/ipeds_programs.py`, `admin_programs.py`, migration 0021 | IPEDS Completions C2023_A | Real file: 253,153 records, 4,001 of 4,016 institutions; idempotent; review gate enforced by the database; published and shown with year and caveat (directory import §3.3) | NCES download | Awards reported for 2022-23, not current availability; import on staging/production | COMPLETE AND VERIFIED |
| Majors per university and major filter | Find universities by field | `university-directory.tsx` · `program_majors.py`, `search_universities` | Published programs | 27,561 official links; Computer Science → 1,663 institutions incl. UTA, UTD, UT Austin, Texas A&M | None | 28 of 29 majors mapped; "Arts and Technology" unmapped by design | COMPLETE AND VERIFIED |
| Courses per university (member-submitted, moderated) | Real courses at that university, added by its students, approved by moderators | `UniversityCourses`, `CoursePicker`, `admin/courses` · `catalog.py`, `course_review.py` | Member submissions | Fixed 2026-12-09: approval didn't exist (submissions stayed hidden forever). Now: submit (students/alumni only), duplicate returns the same course, hidden until approved in Admin → Courses, then visible and labelled member-submitted; reject hides it | None (no national course source) | Empty until members add courses | IMPLEMENTED — REAL DATA REQUIRED |
| Majors (self-reported) | A member's own field of study | `MajorPicker` · `/majors` | 29 neutral names | Shared list, never shown as a university's offering | None | Not university-specific by design | COMPLETE AND VERIFIED |
| Registration and email confirmation | Account activated only by the emailed link | `app/(auth)` · `services/auth.py` | None | Real SMTP; resend; wrong, used and replayed tokens refused; duplicate sign-up looks identical | Postmark (or SMTP) account | Real external delivery not yet done | IMPLEMENTED — EXTERNAL CONFIGURATION REQUIRED |
| Password reset | Emailed one-time link | `reset-password` · `services/auth.py` | None | Known and unknown address both 202; reset works; replay refused; old password stops | Postmark | As above | IMPLEMENTED — EXTERNAL CONFIGURATION REQUIRED |
| Email delivery | Delivered or retried, never faked | — · `email_outbox`, `workers/email_worker.py`, `email_transport.py` | None | SMTP down: pending with `temporary:connection`, retried, sent after recovery; staging/production refuse console/none backends | Postmark, DNS (SPF/DKIM/DMARC) | Bounce webhook untested with the provider | IMPLEMENTED — EXTERNAL CONFIGURATION REQUIRED |
| School email verification | Mailbox control at an approved domain | `verify-university`, `affiliations-settings.tsx` · `services/verification.py`, `trust.py` | Approved domains | UTA end to end (pilot doc §4.1): lookalikes refused, codes expire, lock, can't be reused; rate limit; badge; revocation suspends | Email provider; approved domains | 0 approved domains anywhere real | IMPLEMENTED — EXTERNAL CONFIGURATION REQUIRED |
| Domain review and approval (staff) | Evidence-based approval, revocable | `admin/domains` · `services/domains.py` | Evidence per domain | Candidate, evidence (address-containing evidence refused), approve with step-up, link approval, revoke with impact preview | None | One review per institution domain | COMPLETE AND VERIFIED |
| Onboarding | Goals, universities, academics, privacy | `onboarding-wizard.tsx` · `services/onboarding.py` | Directory | On real UTA/UT Dallas records | None | — | COMPLETE AND VERIFIED |
| Profiles and privacy settings | Members control visibility | `profile`, `settings/privacy` · `profiles.py` | None | Hiding from search took effect at once; pages load on desktop and phone | None | Affiliations public by default only for a primary enrolled/alumni membership (by design) | COMPLETE AND VERIFIED |
| Student search and recommendations | Find people by university, course, interests | `students-view.tsx` · `services/discovery.py` | Members | Results honour public affiliations and discoverability | None | — | COMPLETE AND VERIFIED |
| Connections | Request, accept, decline | `connections-view.tsx` · `services/connections.py` | Members | Request → notification → accept; messaging refused before connecting | None | — | COMPLETE AND VERIFIED |
| Direct messaging | Private messages between connections | `messages` · `services/messaging.py` | Members | Sent, unread count, shown to the recipient; persisted | None | — | COMPLETE AND VERIFIED |
| Questions and answers, votes, accepted answers | Prospective students ask, students answer | `questions` · `services/questions.py` | Members | Ask, answer, vote (self-vote refused), accept (only the asker) | None | — | COMPLETE AND VERIFIED |
| Saved content | Save universities, questions, profiles | `saved` · `saved.py`, `profiles.py` | None | Saved university and question persisted; saved profiles in `account`/`journey-c` | None | — | COMPLETE AND VERIFIED |
| Notifications | In-app; optional email | `notifications` · `services/notifications.py` | None | Connection request notification delivered and persisted | Email part: Postmark | — | COMPLETE AND VERIFIED |
| Blocking and reporting | Stop contact; reach moderators | `settings/blocked` · `services/safety.py` | None | Blocked member can't find or request; report reached staff | None | — | COMPLETE AND VERIFIED |
| Staff moderation | Review reports, act, audit | `admin/reports`, `admin/users` · `services/moderation.py` | None | Report decided ("warn"); moderation actions and audit entries persisted | None | — | COMPLETE AND VERIFIED |
| Staff sign-in and roles | Passkey-only, step-up for risky actions | `staff/enroll`, `admin` · `services/staff_auth.py` | None | Enrolment link, passkey sign-in, step-up | Domain for the passkey RP ID | Set `STAFF_RP_ID` per environment | COMPLETE AND VERIFIED |
| Account deletion | Account gone, sign-in impossible | `settings/account` · `services/account_deletion.py` | None | Row removed, blocks cleared, sign-in 401, `user.deleted` audited | None | — | COMPLETE AND VERIFIED |
| Data retention purge | Old evidence and deleted text purged | — · `services/retention.py` | None | Dry run only (tests) | None | Owner/privacy decision to enable | IMPLEMENTED — EXTERNAL CONFIGURATION REQUIRED |
| Verification switch, alumni lifecycle | Pause all verification; alumni expiry | `admin` · `verification_controls.py`, `trust.py` | None | End-to-end suite (`verification-switch`, `alumni-lifecycle`) | None | — | COMPLETE AND VERIFIED |
| Staging access gate, robots, sitemap | Staging private; production indexable | `proxy.ts`, `robots.ts` | None | Previous gate (§5) | Render | Confirm on hosted staging | COMPLETE AND VERIFIED |

No mock APIs, hard-coded responses, fabricated university data or simulated email/verification
were found on production paths. The console and "none" email backends exist for development and
tests; staging and production refuse to start with them. Demo seeding is refused on deployed
databases, and `check_production_data` blocks readiness if demo rows exist.
