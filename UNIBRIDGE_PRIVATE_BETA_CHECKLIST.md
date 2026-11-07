# UniBridge Private Beta Checklist

**Date:** 2026-10-22 · **Scope:** a small, invited group of real students (tens, not thousands) · **Evidence:** `UNIBRIDGE_MASTER_AUDIT_REPORT.md`; how to deploy: `UNIBRIDGE_DEPLOYMENT_READINESS.md`

**Priority labels:**
- **MUST**: fix or complete before inviting any real student.
- **SHOULD**: recommended before the beta; launching without it is a deliberate, recorded risk.
- **LATER**: can wait until after the beta.

**Status labels:**
- ✅ **Done**: verified in this audit, with the evidence named.
- ☐ **Open**: work remains, and the note says what.
- ⚠ **Human**: needs a person to decide or do something, such as a legal review, an account with a provider, or a manual test.

**Summary:** the code-level items are done. Every **MUST** still open is operational (hosting, email, backups, monitoring, support), a policy decision, or human acceptance testing. **The beta can't start until every MUST below is ✅.**

---

## Security

| Priority | Item | Status |
| --- | --- | --- |
| MUST | No unresolved critical or high vulnerabilities reachable at runtime | ✅ `pip-audit`: 0 known (certifi raised to 2026.10.19). `npm audit`: 9 high, all one `braces` advisory (no fixed version exists) in build and lint tooling (`shadcn` CLI, `eslint-config-next`), not reachable at runtime. Re-check at launch |
| MUST | Production refuses insecure configuration | ✅ Secret length, proxy secret, hosts, CORS, cookies, dev endpoints, SMTP with TLS, real sender, https `FRONTEND_URL`, real support address (`tests/test_config.py`, 17 tests) |
| MUST | Authorization enforced server-side for every feature | ✅ 437 backend tests, E2E security journeys (forged ids and authors, cross-user edits, CSRF, staff and role checks) |
| MUST | Stored XSS impossible | ✅ No raw-HTML rendering anywhere; injection tests in Vitest and E2E (Chrome, Firefox, phone) |
| MUST | Secrets generated fresh for production and kept in a secret manager | ☐ Open (deployment §4) |
| MUST | `API_PROXY_SECRET` set on the web tier, equal to the API's | ☐ Open. The API can't detect a missing one; without it every visitor shares one rate-limit bucket (deployment §2) |
| SHOULD | Confirm the hosting edge overwrites `X-Forwarded-For` (true on Vercel) | ☐ Open (deployment §2) |
| SHOULD | Independent security review or penetration test of auth, messaging and moderation | ⚠ Human |
| LATER | Nonce-based CSP without `'unsafe-inline'` | ☐ Open (needs Next.js nonce wiring) |
| LATER | Hash-pinned Python requirements (`pip-compile --generate-hashes`) | ☐ Open |

## Authentication

| Priority | Item | Status |
| --- | --- | --- |
| MUST | Registration, email verification, sign-in, sign-out, password reset and change, email change, session revocation | ✅ E2E (account, registration and failure journeys) and pytest |
| MUST | Suspension ends existing sessions on every API | ✅ `tests/test_cross_feature.py`, E2E safety journey |
| MUST | Cookies `HttpOnly`, `SameSite=Lax`, `Secure` and `__Host-` in production; CSRF double-submit plus Origin checks | ✅ E2E security spec, `test_config` |
| MUST | Password and account emails reach real inboxes (not spam) | ☐ Open, needs production SMTP (Email delivery below) |
| SHOULD | First admin created via `create_admin` after the person registers; a second admin as backup | ⚠ Human |
| LATER | Multi-factor sign-in for staff accounts | ☐ Open (not built) |

## Database

| Priority | Item | Status |
| --- | --- | --- |
| MUST | Migrations linear, no drift, applied cleanly | ✅ `0001`→`0005`; `alembic check` clean; `test_migrations` passes |
| MUST | Data invariants hold | ✅ 15 consistency queries: 0 violations on the dev DB and on the E2E DB (~2,000 users) |
| MUST | Managed PostgreSQL with backups and point-in-time recovery provisioned | ☐ Open (deployment §5, §8) |
| MUST | Connection limits sized for the number of API processes | ☐ Open (one process peaks at 20 connections) |
| SHOULD | Production database reached over TLS (`?ssl=require`) | ☐ Open |

## Messaging

| Priority | Item | Status |
| --- | --- | --- |
| MUST | Only connected, unblocked, active members can send; history stays readable | ✅ pytest (30 messaging tests), E2E journeys A–F, cross-feature suspension test |
| MUST | No message loss or duplication on retries, outages or lost responses | ✅ E2E "network reliability" and "server side" journeys, idempotent `client_message_id` |
| MUST | Message text never reaches staff except an admin reading a reported message with a stated, audited reason | ✅ Messaging Journey D |
| SHOULD | Polling load acceptable for the expected number of concurrent users | ☐ Open: measured per request (2–5 ms) but not under concurrent load from many tabs |
| LATER | Real-time delivery (WebSockets), editing and deleting messages, attachments | ☐ Not built |

## Connections

| Priority | Item | Status |
| --- | --- | --- |
| MUST | Requests, accept, decline, cancel, remove; no duplicates; cool-downs; caps | ✅ pytest, E2E connections and platform journeys |
| MUST | Blocks cancel requests and remove connections | ✅ pytest, E2E safety Journey A, manual XF-01 |

## University discovery

| Priority | Item | Status |
| --- | --- | --- |
| MUST | **University, major and course data for the beta universities verified against official sources** | ☐ **Open.** All 10 seeded universities are `demo_seed` data, honestly labelled "Demo data, not yet verified against official sources". Verify the entries students will use, record `source_url`, and set `data_source=official`; drop the rest or keep them clearly labelled. There's no admin catalog UI, so this means an updated seed or a reviewed SQL script |
| MUST | Search, filters, detail pages, labels on unverified facts | ✅ E2E public spec |
| LATER | Admin tools for universities, domains and courses | ☐ Not built |

## Q&A

| Priority | Item | Status |
| --- | --- | --- |
| MUST | Ask, answer, vote, accept, edit, delete, save, report; blocking and moderation respected | ✅ 21 pytest, 25 Vitest, 5 E2E journeys plus the platform journey (Chrome, Firefox, phone) |
| MUST | Badges claim only institutional email verification | ✅ pytest and cross-feature verification-expiry test |
| SHOULD | Seed no demo questions in production (`seed` without `--demo` adds none) | ✅ By design |
| LATER | Automatic hiding after several trusted reports (D31) | ☐ Not built; staff hide posts |

## Moderation

| Priority | Item | Status |
| --- | --- | --- |
| MUST | Reports for members, messages, questions and answers; staff queue, evidence, notes, decisions; hide and restore posts; warn, restrict, suspend, reinstate; audit log | ✅ pytest, E2E safety and Q&A journeys, admin UI sweeps |
| MUST | **Named moderators who will check the queue on a schedule during the beta** (at least daily), with a backup | ⚠ Human |
| MUST | A written moderation guideline: what gets hidden or removed, when to suspend, how appeals work | ⚠ Human |
| SHOULD | An escalation path for safety emergencies (threats, self-harm) with local emergency contacts | ⚠ Human |

## Privacy

| Priority | Item | Status |
| --- | --- | --- |
| MUST | Private data never exposed (emails, tokens, hashes, private profile fields, messages, reporter identity) | ✅ E2E security spec, pytest |
| MUST | Privacy, blocking, suspension and verification changes reach every feature | ✅ `tests/test_cross_feature.py` (new), E2E |
| MUST | Account deletion follows the documented rules | ✅ `tests/test_account_deletion.py`, E2E account spec; manual XF-08 |
| MUST | **Retention policy decided and the purge enabled or explicitly deferred** | ⚠ Human. The jobs exist (built in this audit) and run as a dry run; enable after reviewing a production dry run (deployment §9) |
| SHOULD | Backup erasure horizon documented for the privacy notice | ⚠ Human |

## Email delivery

| Priority | Item | Status |
| --- | --- | --- |
| MUST | SMTP provider account; verified sending domain (SPF, DKIM, DMARC); `EMAIL_FROM` at that domain | ☐ Open |
| MUST | Verification, reset and university-code emails received at Gmail and Outlook, not in spam, links opening production | ☐ Open (deployment §7.3) |
| MUST | Failure handling | ✅ Retries, redaction and scrubbing tested (`tests/test_email_worker.py`, new) |

## Deployment

| Priority | Item | Status |
| --- | --- | --- |
| MUST | Hosting for the web app and API, HTTPS, environment variables as in deployment §2–§3 | ☐ Open |
| MUST | API started with `python -m app` (keep-alive) | ✅ Entrypoint built and E2E uses it; ☐ the host must use it |
| MUST | A staging environment with production settings, used for the restore drill and a release rehearsal | ☐ Open |
| MUST | Migration procedure followed (backup, `alembic upgrade head`, then API, then web) | ☐ Open (deployment §6) |
| SHOULD | Two API processes (or one plus restart-on-failure) for availability | ☐ Open |

## Monitoring

| Priority | Item | Status |
| --- | --- | --- |
| MUST | Uptime checks on `/health` and `/api/v1/health` with alerts to a person | ☐ Open |
| MUST | Alerts on `unhandled_error`, `email_failed` and `maintenance_job_failed` | ☐ Open (no error-tracking service is set up) |
| SHOULD | Database CPU, connection and storage alerts | ☐ Open |
| LATER | Product metrics (`metrics_daily` job) | ☐ Not built |

## Backups

| Priority | Item | Status |
| --- | --- | --- |
| MUST | Automated backups with point-in-time recovery, ≥ 7 days | ☐ Open |
| MUST | **One restore drill completed** into a separate database, with the timing recorded | ☐ Open (deployment §8) |
| SHOULD | Snapshot before every migration | ☐ Open (process) |

## Support

| Priority | Item | Status |
| --- | --- | --- |
| MUST | `SUPPORT_EMAIL` is a real, monitored inbox (enforced at startup) with someone answering within a stated time | ⚠ Human |
| MUST | A way for beta testers to report bugs and safety problems outside the app | ⚠ Human |
| SHOULD | An incident runbook: who is on call, how to take the site offline, how to tell testers | ⚠ Human |

## Legal and policy review

| Priority | Item | Status |
| --- | --- | --- |
| MUST | Terms, privacy notice and community guidelines reviewed by a qualified person (they are marked drafts) | ⚠ Human |
| MUST | Age and eligibility policy confirmed (the app requires an 18+ attestation and stores no birth date) | ⚠ Human |
| MUST | If any university is involved, its permission for using its name and email domains | ⚠ Human |
| SHOULD | Decide whether any regulation applies (e.g. student-data rules), and record the decision | ⚠ Human |

## Human acceptance testing

| Priority | Item | Status |
| --- | --- | --- |
| MUST | `UNIBRIDGE_FINAL_MANUAL_TEST_PLAN.md` executed, with no failing test in sections 0–19 | ⚠ Human (not done) |
| MUST | Real Safari (macOS and iPhone) and a real Android phone checked (BRW-01–03) | ⚠ Human. Automated WebKit couldn't run on this Mac (Playwright's WebKit build needs macOS 15+) |
| SHOULD | Screen-reader pass (BRW-06) | ⚠ Human (axe-core found 0 WCAG A/AA violations; that doesn't replace a person) |
