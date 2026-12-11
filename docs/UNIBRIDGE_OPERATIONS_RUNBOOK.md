# UniBridge Operations Runbook

**Status (2026-12-07):** written before the first deployment. Monitoring accounts don't exist yet;
§1 lists what to set up. Hosting assumptions follow `UNIBRIDGE_DEPLOYMENT_GUIDE.md` (Render).
Email-specific operations: `UNIBRIDGE_EMAIL_OPERATIONS_RUNBOOK.md`.

---

## 1. Monitoring and alerting

Nothing is monitored until this is set up (before staging is shared with anyone).

| Check | How | Alert when |
| --- | --- | --- |
| Site up | Uptime monitor on `https://<site>/robots.txt` every minute (Better Stack, UptimeRobot or Render's own) | 2 consecutive failures |
| API ready | Uptime monitor on `https://<site>/api/v1/health` (through the web tier) | any 503, or 2 failures |
| Errors | Forward logs (Render → **Log Streams**, syslog/TLS) to a log service; alert on the events below | see below |
| Database | Render metrics: CPU, memory, connections, storage | CPU > 80% for 10 min; connections > 80; storage > 80% |
| Worker alive | `email_worker_started` after each deploy; outbox not draining (runbook in the email runbook) | queued email older than 10 minutes |

Log events to alert on (JSON logs, `LOG_JSON=true`; the `message` field is the event name):

| Event | Meaning | First response |
| --- | --- | --- |
| `unhandled_error` | A request failed with a 500. The response carried the same `request_id` | Find the request by `request_id`; check recent deploys |
| `email_failed`, `email_worker_iteration_failed` | Delivery failing: nobody can register or reset a password | Email runbook §3 |
| `email_alert` | Bounce/complaint thresholds crossed | Email runbook |
| `email_webhook_refused` | Provider webhook rejected (credentials or network) | Check `EMAIL_WEBHOOK_CREDENTIALS` and allowed networks |
| `email_undecryptable` | Outbox content can't be decrypted: a key was removed too early | Restore the previous key version (§6) |
| `maintenance_job_failed` | Session/token cleanup or retention failed | Read the traceback; rerun happens every 10 minutes |
| `directory_import_job_failed`, `directory_import_jobs_cancelled_at_shutdown` | A directory import failed or was cut off by a deploy | Re-run it from Admin → Directory |
| `verification_switch_unreadable`, `verification_release_refused` | Verification controls in an unexpected state | Admin → Verification; check recent staff actions |
| `Not ready: demo or fictional data…` (logger `app.readiness`) | Readiness failing because the database holds demo data | Run `check_production_data` (deployment guide §3.5) |

Also review weekly: `staff_auth_events` (staff sign-ins, enrollments, key changes) in the staff
audit log (Admin → Activity), and the moderation queue.

**Error tracking** (Sentry or similar) isn't integrated: it would send request data to a third
party, which the privacy policy would have to disclose. Log-based alerting above covers the same
failures without that. Revisit after launch.

## 2. Logs

- One JSON line per request: method, path **without** query string, status, duration, user id,
  `request_id`. No IP addresses, email addresses, passwords, tokens, verification codes or message
  text are logged: that's the logging convention (`app/core/logging.py`), checked by tests for
  messaging, the email outbox and provider webhooks. SQL parameters are never echoed.
- Every error response includes `request_id`; support can ask a member for it.
- Retention: keep 30 days, with access limited to operators (user ids and paths are personal
  data). Render keeps recent logs only; the log stream destination sets the real retention.

## 3. Backups and restore

**Backups (Render managed PostgreSQL):** continuous point-in-time recovery for 3 days (Hobby
workspace) or 7 days (Pro). Logical exports from the dashboard are kept 7 days. Use a Pro
workspace for production.

**Before every migration or data import**, note the current time (the restore point) and take a
logical backup from the operator shell:

```bash
pg_dump --format=custom --file=unibridge-$(date -u +%Y%m%dT%H%MZ).dump "$ADMIN_URL"
```

Store it encrypted (it contains personal data), delete it after 30 days.

**Restore (never over the live database):**

1. Render: database → **Recovery** → restore to a point in time. This creates a **new** instance.
   From a dump instead: create an empty database, run `backend/db/roles.sql` (once per cluster)
   and `backend/db/database.sql`, then
   `pg_restore --exit-on-error --dbname "$NEW_ADMIN_URL" unibridge-<time>.dump`.
2. Verify the copy (see the drill below): `alembic current`, the launch gate with each runtime
   role, row counts against the source, sign-in with a test account.
3. Only then point the services' `DATABASE_URL`/`MAILER_DATABASE_URL` at it and redeploy.
4. Keep the damaged database until the incident is closed.

**Restore drill** (run on staging before launch, then quarterly): record how long each step takes;
that is the real recovery time. The local drill on 2026-12-07 is in
`UNIBRIDGE_PRODUCTION_READINESS_REPORT.md` §7.

**Deleted accounts in backups:** an account deleted today remains in backups until they expire
(7 days with Pro point-in-time recovery, plus any logical dumps you keep). Restoring a backup can
bring back data of members who deleted their account since: after a restore, re-run the deletion
of every account deleted after the restore point (the audit log lists `user.deleted` entries).

## 4. Incidents

1. **Assess:** what is broken (site, sign-in, email, staff tools), since when, how many members.
   Check the latest deploy first.
2. **Mitigate:** roll back the last deploy (§5) if it's the likely cause. For abuse, staff can
   suspend accounts and hide content; `VERIFICATION_FORCE_PAUSED=true` on the APIs stops all
   school-email verification at once.
3. **Communicate:** a status note to affected members from `SUPPORT_EMAIL`.
4. **Data exposure:** if personal data may have been exposed, rotate the affected secrets (§6),
   preserve logs, and get legal advice on notification duties the same day.
5. **Review:** write down the timeline and the fix.

## 5. Rollback

| Situation | Action |
| --- | --- |
| Bad web release | Redeploy the previous web deploy from Render's deploy history |
| Bad API, staff or worker release, no migration | Redeploy that service's previous deploy |
| Bad release with a migration | Redeploy the previous API version: migrations are additive and older code runs on the newer schema. Don't downgrade the schema by hand |
| Damaged data | Point-in-time restore into a **new** instance (§3) |
| Leaked secret | Rotate it (§6) |

## 6. Secret rotation

Generate replacements with `python -m app.scripts.generate_secrets` (use only the lines you need).

| Secret | Procedure | Effect |
| --- | --- | --- |
| `PROXY_SHARED_SECRET` / `API_PROXY_SECRET` | Set the new value on the web tier and both APIs, deploy all three together | Requests in between are rate-limited by the web server's address |
| `EMAIL_ENCRYPTION_KEYS` | Prepend `v2:<new>` (keep `v1`), deploy API, staff API and worker; remove `v1` after 14 days (outbox retention) | None if done in that order |
| `EMAIL_SUPPRESSION_KEYS` | Prepend a new version, deploy, run `python -m app.scripts.reconcile_suppressions`; remove the old version when `check_production_data` reports nothing left on it | None |
| `STAFF_ATTESTATION_KEYS` | Prepend a new version on the staff API, run `staff_access keys` from the operator shell, deploy | Staff sessions continue; remove the old version later |
| `EMAIL_WEBHOOK_CREDENTIALS` | Add the new pair as a second entry, update Postmark, then remove the old pair | None |
| Database passwords | `ALTER ROLE <role> PASSWORD …` from the admin connection, update that service's URL, redeploy it | Brief restart of that service |
| `SECRET_KEY` | Planned migration only, not routine: it keys token hashes and identity fingerprints | Pending email links stop working; plan with the security plan |

After a suspected compromise of a session secret: sign everyone out
(`DELETE FROM user_sessions;` as the owner) and revoke staff sessions
(`python -m app.scripts.staff_access revoke --email <each staff member>`).

## 7. Email worker restarts and duplicate email

Delivery is **at-least-once**, never guaranteed exactly-once (SMTP has no idempotency key):

| Situation | What happens |
| --- | --- |
| Deploy or restart (SIGTERM) | The worker finishes the batch in progress, records each result, logs `email_worker_stopped`, exits. No duplicate, provided the batch finishes within the host's shutdown grace (`maxShutdownDelaySeconds: 60`; a batch is up to 20 messages, normally a few seconds; worst case 20 × the 15 s SMTP timeout) |
| Two workers at once | Rows are claimed with `FOR UPDATE SKIP LOCKED` and stay locked while sending: no double send |
| Crash, out-of-memory kill or host failure after the provider accepted a message but before the result was saved | The row stays `sending`; its 5-minute lease expires; it is claimed again and **sent a second time** |
| Repeated crashes | Every claim counts an attempt; after `EMAIL_MAX_ATTEMPTS` (6) the row is marked failed, unsent, and `email_failed` is logged |
| Provider down or slow | Retries with backoff; nothing lost while queued (encrypted). Codes expire, so a long outage means members ask for a new one |

A duplicate is a second copy of the same email (for a verification email, the same code). If a
member reports one after an incident, it is expected; nothing else needs repair.

## 8. Data retention (automatic deletion)

The retention job (`backend/app/services/retention.py`) runs in the email worker every 10 minutes.
**It is off:** until `RETENTION_PURGE_ENABLED=true` it only logs how many rows are due and changes
nothing. The privacy policy marks it as not yet switched on.

**What it deletes when enabled**

| Data | Trigger | What is removed | What stays |
| --- | --- | --- | --- |
| Report evidence (the staff-only snapshot of reported content, e.g. the messages a member shared) | The report was closed (resolved, resolved without action, dismissed) more than **365 days** ago (`REPORT_EVIDENCE_RETENTION_DAYS`, minimum 30) and the reported member has **no other open or in-review report** | The snapshot's content | The report, its outcome, staff notes, the audit trail, and from the snapshot only its kind, capture time and message count; `evidence_purged_at` records when |
| Questions and answers their authors deleted | Deleted more than **30 days** ago (`DELETED_POST_RETENTION_DAYS`) and **not** the subject of an open or in-review report | The text: titles and bodies are replaced with "deleted by its author", and academic context sharing is turned off | The row (so threads and answers by others stay consistent) |

Each purge writes one `retention.*` audit entry (ids only), works in batches of 500, and is
idempotent.

**Reversible?** No, except by restoring a backup from before the purge (runbook §3). Backups
keep purged content until they expire (up to 7 days with point-in-time recovery, plus any logical
dumps you keep), so the purge takes full effect only once those expire.

**Could it delete something unexpected?** It only touches the two cases above, never anything an
open report is about, and never accounts, messages, profiles or other members' content. The
first run after enabling purges everything already past its date (the backlog), so read the dry
run first.

**Tests:** `backend/tests/test_retention.py` covers: evidence purged only when closed long enough
and not held by another open report; staff screens show that evidence was purged; deleted posts
lose their text after 30 days unless reported; the worker job is a dry run until enabled.

**Enabling it** (owner decision; the privacy policy depends on it):
1. `python -m app.scripts.retention` from the worker's shell: a dry run that prints counts.
2. Have the counts reviewed by whoever owns privacy.
3. Set `RETENTION_PURGE_ENABLED=true` on the worker and redeploy it; then remove the "not switched
   on yet" sentence from the privacy policy.
