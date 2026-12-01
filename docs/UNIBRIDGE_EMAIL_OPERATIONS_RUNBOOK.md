# UniBridge email operations runbook (D4e)

For whoever is on call for email delivery. It covers what the alerts mean, what to do, when to
pause verification, and how to rotate keys and credentials. Everything here works on counts and
hashes; no step needs you to look at a member's address.

**Where to look**

| What | Where |
|---|---|
| Live health (staff) | `GET /api/v1/admin/email-delivery`: queue, oldest queued, retries, last-hour outcomes, latency p50/p95, 7-day sent, bounces, complaints, rates, alerts, switch state |
| Alerts | Worker log `email_alert` (warning), one line per firing rule, every 10 minutes while it fires |
| Snapshot | Worker log `email_delivery_snapshot` (info), every 10 minutes |
| History | `metrics_daily` rows named `email.*` (2 years) |
| Webhook problems | API log `email_webhook_refused` (reason `network`, `credentials` or `too_large`), `email_webhook_invalid` (field names only), `email_event_stale`, `email_event_future_dated` |
| Launch gate | `python -m app.scripts.check_production_data` (includes email key findings) |
| Config check | `python -m app.scripts.check_email_config [--dns --dkim-selector S --return-path H]` |

Steps marked **[Postmark]** depend on the provider account and were checked against Postmark's
documentation on 2026-12-01, but haven't been carried out against a real account. Everything
else is verified locally by the test suite.

## What delivery does and doesn't guarantee

**At least once, bounded; never exactly once.** SMTP can't tell us reliably whether a message
was accepted if the connection drops after the data is sent, and a worker can crash after the
provider accepted a message but before we record it. In both cases the row is retried, so the
member may get **the same email twice**. Bounds:

- every claim counts an attempt, and a row past `EMAIL_MAX_ATTEMPTS` (default 6) fails unsent
  (`attempts_exhausted`), so a crash loop can't send forever;
- a verification code is never sent after its deadline (the code's expiry);
- each row has one Message-ID on every attempt, kept by Postmark (`X-PM-KeepID: true`), so many
  mail clients show a duplicate once. Not all do; Postmark doesn't deduplicate.

A duplicate code is harmless (the same code, the same expiry). There's no way to get exactly-once
delivery over SMTP; don't promise it.

**Never sent, by design**, rechecked just before every attempt:

- codes that are expired, used or superseded;
- codes whose domain or link was revoked or retired;
- anything while verification is paused;
- suppressed recipients;
- rows past their deadline or attempt limit;
- rows that can't be decrypted and authenticated.

A code invalidated *during* the few seconds of an SMTP conversation can still go out; it can't be
used.

**One worker per row.** Claims use `FOR UPDATE SKIP LOCKED`, and the row stays locked while it's
sent, so two workers never send the same row at the same time.

## The verification kill switch

The staff switch (Admin → Domains, `POST /api/v1/admin/verification-switch`, D4c-2) stops new
verification codes. Since D4e it also **stops codes already queued**: the worker re-checks the
switch just before every attempt and cancels queued codes while it's paused. Existing
verifications are untouched.

**Pause when:**

- the complaint rate alert fires (`complaint_rate`, or several `complaint_received` in a day):
  something is sending codes people didn't ask for (abuse of the verify form, a bug);
- a burst of verification requests to one domain looks like enumeration or harassment and rate
  limits aren't holding;
- the provider warns about or suspends the sending server;
- a domain approval turns out to be wrong *and* revoking it isn't enough (revocation already
  cancels its queued codes);
- you can't tell whether the codes going out are correct (a bad deploy of the templates or the
  verification flow).

**Don't pause for** a provider outage alone (`provider_outage`). Mail queues and retries until
the code's deadline, then members are told "we couldn't send your code just now" and can retry.
Pausing would only add confusion. Pause for an outage only if it outlasts the code lifetime and
members are retrying repeatedly.

Resume once the cause is fixed and the complaint source is understood. Write the reason both
times; it's audited.

## Alerts

| Alert | Meaning | Do this |
|---|---|---|
| `provider_authentication` | The SMTP server rejected our credentials. Mail is held, not lost. | Check the server token in the secret store and in the provider (revoked? rotated?). Fix and redeploy; the queue drains on its own. Page-worthy: codes expire in minutes. |
| `provider_outage` | At least 5 queued rows are retrying and nothing has been sent for 15 minutes. | Check the provider status page and our egress (DNS, firewall, TLS). Don't pause verification (see above). If it outlasts code lifetimes, post a status notice. |
| `queue_age` | The oldest queued email is over 10 minutes old. | Is the worker running (`email_worker_started`, recent snapshots)? Is it crash-looping (`email_worker_iteration_failed`)? Restart it; check the database. |
| `repeated_temporary_failures` | 3+ rows on their third or later attempt. | Usually the start of an outage or a throttled sender. Look at `last_error` codes in the outbox (`temporary:recipient_deferred:4xx`, `temporary:connection`). |
| `permanent_failures` | 5+ permanent failures in an hour. | Look at `failure_class` counts. `permanent_sender_refused` or `permanent_message_refused` usually means our configuration (From domain, DKIM, stream). `permanent_recipient_rejected` from many different domains at once is suspicious (typo'd form? abuse?). |
| `complaint_rate` / `complaint_received` | Someone marked our mail as spam (7-day rate over 0.1 %, or any complaint at low volume). | Consider pausing (see above). The address is suppressed with no automatic bypass. Find the category in `email_provider_events` and why that mail went out. |
| `hard_bounce_rate` | Hard bounces above 4 % of sent mail over 7 days. | Members typing bad addresses at scale, or enumeration through the verify form. Check rate limits and the domains involved; providers suspend senders around 10 %. |
| `encryption_key_missing` | Queued mail is under a key that isn't configured, or mail failed `undecryptable` in the last day. That mail is **not** sent, and there's no plaintext fallback. | Restore the missing key version to `EMAIL_ENCRYPTION_KEYS` (see recovery below) and redeploy. Rows already failed stay failed; members can ask for a new code. If no key is missing, rows were tampered with: investigate database access. |
| `suppression_key_missing` | Suppressions exist under a hashing key that isn't configured, so they no longer match anyone. | Put the old version back in `EMAIL_SUPPRESSION_KEYS` (after the current one) until reconciliation has re-keyed them. |
| `foreign_provider_events` | Events arrived from another provider server or stream (e.g. staging's webhook points at production). They were recorded and **not applied**. | Fix the webhook URL in the other environment's provider server; check `EMAIL_PROVIDER_SERVER_ID` and `EMAIL_MESSAGE_STREAM` here. |
| `stale_provider_events` | A provider event arrived more than 7 days late. A stale reactivation was **not** applied; a stale soft bounce was recorded but suppresses nothing. | Find why the webhook was failing (refusals in the API log; the provider's webhook retry log). Re-run reconciliation (below). |

Thresholds live in `app/services/email_monitoring.py` (`Thresholds`). Change them there, with a
test.

## Suppressions

Recipients are stored only as keyed hashes (`email_suppressions.address_hmac`, with
`key_version`). Rules:

- **Hard bounce:** suppressed until a **provider-approved reactivation** (a `SubscriptionChange`
  with `SuppressSending=false`) newer than the latest bounce arrives. Never released by time.
  `review_after` (1 year) only puts it in front of an operator.
- **Soft bounce:** 72 hours after the latest soft bounce.
- **Complaint:** never lifted automatically, and not by a reactivation event either. No member
  or staff bypass in the product.
- Reasons only escalate. Older or replayed events never lift a newer suppression.
- A member who corrects an address starts a fresh verification. A suppressed address stays
  suppressed whatever account uses it.

**Reviewing a hard bounce after a year.** Nothing becomes eligible automatically. If the provider
still lists the address, leave it. If the provider has reactivated it, the reactivation event
will already have lifted ours. Leaving it is always safe.

**Lifting a complaint** (only on a verified request from the mailbox owner, through support):
the owner confirms in writing from that mailbox. Then the operator reactivates it in the
provider and deletes the row by hash:

```sql
-- in a reviewed change, with the hash computed by a trusted shell:
-- python -c "from app.core import suppression_keys as k; print(k.all_hashes('ADDRESS'))"
DELETE FROM email_suppressions WHERE address_hmac = '<hash>' AND key_version = '<version>';
```

Record it in the support ticket. Never paste the address into chat, logs or the audit trail.

**Reconciliation** (monthly, and after any webhook outage):

1. Export the stream's suppressions from the provider (Postmark:
   `GET /message-streams/outbound/suppressions/dump` with the server token) to a local file.
2. Run `python -m app.scripts.reconcile_suppressions export.json` (dry run), then add `--apply`.
   It adds the provider's suppressions we're missing and counts ours the provider doesn't have
   (`local_only`). It never lifts anything.
3. Delete the export: it contains addresses.

## Key and credential rotation

All are deployment secrets kept in the secret store, never in the database or the repository.
Staging and production use different values.

**Outbox encryption (`EMAIL_ENCRYPTION_KEYS`, `v<n>:<base64url 32 bytes>`, the first one
encrypts, every listed one decrypts):**

1. Generate a key:
   `python -c "import os,base64; print(base64.urlsafe_b64encode(os.urandom(32)).decode().rstrip('='))"`.
   Store it in the secret store under the next version number. **Never reuse a version number.**
2. Deploy `v2:<new>,v1:<old>` to the API and the worker.
3. Wait for the re-encryption job (every 10 minutes, 200 rows a pass). It decrypts and
   re-encrypts in memory only and logs only counts (`email_reencrypted`).
4. Run `python -m app.scripts.check_production_data` with **only `v2`** configured in the shell
   that runs it (e.g. `EMAIL_ENCRYPTION_KEYS=v2:<new>`). It must report no "queued email under an
   encryption key that is no longer configured". If it does, wait and repeat. Finished rows hold
   no ciphertext, so only queued rows matter.
5. Deploy `v2:<new>`. Keep v1 in the secret store, marked retired, for as long as backups that
   might contain queued v1 rows exist (see backups below), then destroy it.

Suspected key leak: do steps 1–5 at once (step 3 is minutes). Queued rows hold at most a few
hours of mail, and finished rows are scrubbed.

**Suppression hashing (`EMAIL_SUPPRESSION_KEYS`, `v<n>:<secret, 32+ chars>`):**

1. Deploy `v2:<new>,v1:<old>`. Every lookup checks both, and a match under v1 is re-recorded under
   v2. Active suppressions keep working throughout.
2. Run reconciliation (above) so the provider's list is recorded under v2. Suppressions we hold
   that the provider doesn't have (SMTP-time rejections) are re-keyed only when that address is
   used again.
3. Removing v1 forgets any suppression not yet re-keyed. `check_production_data` reports how many
   ("suppressions under a hashing key that is no longer configured"), and the
   `suppression_key_missing` alert fires. The safe default is to **keep v1 listed indefinitely**
   (one extra hash per lookup). Retire it only if it leaked, and then re-run reconciliation first.

Outbox rows also store a keyed recipient hash (`recipient_hash`, `recipient_key_version`) so
provider events can only annotate the row they concern. After v1 is removed, events for rows
hashed under v1 still suppress the address but no longer annotate the row. Rows are deleted after
14 days anyway.

**Webhook credentials (`EMAIL_WEBHOOK_CREDENTIALS`, `user:password`, both 16+ characters, up to
two pairs):**

1. Deploy `new_user:new_pass,old_user:old_pass`.
2. **[Postmark]** Change the webhook's Basic credentials, either in the webhook URL
   (`https://user:pass@host/...`) or in the webhook's HTTP Auth username and password.
3. Deploy `new_user:new_pass`.

They must differ from the SMTP token; `check_email_config` checks. A credentials mismatch makes us
answer 401, which **Postmark doesn't retry** (it drops 4xx other than 408 and 429). Events are
lost until it's fixed. Run reconciliation afterwards.

**SMTP server token [Postmark]:** rotate in the provider and the secret store, then redeploy.
During the switch `provider_authentication` may fire briefly. Mail is held, not lost.

## Recovery: lost or wrong keys, and restores

**A key version was removed too early, or a deploy has the wrong key.** The worker refuses to
send what it can't authenticate (`undecryptable`), and nothing falls back to plaintext. The
`encryption_key_missing` alert fires. Put the right key back under its **original version
number** and redeploy. Queued rows that haven't failed yet are sent normally. Rows that already
failed stay failed; members request a new code (codes expire within the hour anyway).

**A key is truly lost.** Queued mail under it can never be sent. Leave those rows: they fail on
their next attempt and are deleted after 14 days. No other data depends on outbox keys. A lost
**suppression** key means its suppressions stop matching. Re-import the provider's list with
reconciliation under the current key; SMTP-time hard bounces under the lost key are gone.

**Backups.** A database backup contains outbox ciphertext, keyed hashes and provider events, but
**no keys and no addresses**, so a stolen backup alone reveals neither recipients nor content.
Keys live only in the secret store, so:

- back up the secret store separately from the database, with its own access control;
- keep every key version that might be needed to read a database backup for as long as that
  backup is kept. Outbox ciphertext matters only for rows still queued when the backup was taken.
  Suppression hashes matter for as long as the backup could be restored.

**Restoring a database backup.**

1. Restore the database. Deploy with the keys that were current then, plus today's keys, current
   key first: `EMAIL_ENCRYPTION_KEYS=v3:<today>,v2:<then>` and the same for suppression keys.
2. Run `check_production_data`. It lists any key version the restored rows need that isn't
   configured.
3. Queued rows from the backup are old. The worker re-checks each one before sending: codes are
   past their deadline and expire unsent. Other mail is sent if still within its attempt limit;
   if that's unwanted, cancel queued rows before starting the worker
   (`UPDATE email_outbox SET status='cancelled', to_email=NULL, subject=NULL, body_text=NULL,
   body_html=NULL WHERE status IN ('pending','sending')`, in a reviewed change).
4. Suppressions added after the backup are missing. Run reconciliation with a fresh provider
   export before starting the worker.

## Provider configuration [Postmark] (checked against the docs on 2026-12-01)

- **SMTP:** `smtp.postmarkapp.com`, ports 25, 2525 or 587, STARTTLS. The username and password
  are both the **server API token**. Stream header `X-PM-Message-Stream` (the app sends it).
  Postmark replaces a client Message-ID unless `X-PM-KeepID: true` is sent (the app sends it).
- **Tracking:** the app sends `X-PM-TrackOpens: false` and `X-PM-TrackLinks: None` on every
  message. **Per-message headers can't turn off open tracking if the server's "Open tracking"
  setting is on**, so that server setting must be off. Link tracking defaults to `None`; keep the
  server default `None` too.
- **Webhook authentication:** Postmark doesn't sign webhooks (no HMAC). Use Basic credentials,
  in the URL or the webhook's HTTP Auth fields. Optional IP allowlist: Postmark publishes
  individual webhook source IPs, which change. As of 2026-10-26: `3.134.147.250`, `50.31.156.6`,
  `50.31.156.77`, `18.217.206.57`. Recheck before setting `EMAIL_WEBHOOK_ALLOWED_NETWORKS`; a stale
  list drops events, because Postmark doesn't retry a 403.
- **Webhook content:** leave bounce "include message content" (`IncludeContent`) **off**, which
  is the default. The app never reads `Content`, and it would carry the message, code included.
- **Identifiers:**
  - Bounce and spam-complaint events carry their own `ID`, which the app's dedup key uses.
  - Delivery events have no ID; the app keys them on MessageID, recipient hash and DeliveredAt,
    as Postmark recommends.
  - `ServerID` and `MessageStream` identify the environment. Set `EMAIL_PROVIDER_SERVER_ID`;
    deployed settings require it with the postmark provider.
  - Postmark also sends `X-PM-Webhook-Trace-Id`, stable across retries. The app doesn't need it,
    because its own keys are stable across retries too.
- **Retries:**
  - Postmark retries 5xx, 408, 429 and network errors after 1, 5, 10, 10, 10 and 15 minutes
    (about 51 minutes in total).
  - It drops other 4xx: our 401, 403, 413, 415 and 422.
  - If an event type fails every attempt, Postmark warns by email and disables it after 48 hours.
- **Bounce types:**
  - `Inactive: true` means Postmark deactivated the address; the app treats that as a hard bounce.
  - Spam complaints are deactivated permanently (`CanActivate: false`).
  - The docs don't publish which other types deactivate.

## Staging live-delivery test (before enabling production)

Done by a person with provider access, on **staging only**, with mailboxes the team controls.
Nothing here has been run yet. Local tests cover the app's side of every row below with fake
delivery.

**Setup [Postmark]:**

1. Create a staging **server** (never shared with production) with a transactional stream.
   Note its Server ID.
2. Add the staging sending domain (e.g. `mail-staging.<domain>`) with DKIM and a custom
   Return-Path, and publish the DNS records it shows.
3. In the server's settings, turn **Open tracking off** and leave link tracking `None`.
4. Set the staging secrets:
   - `EMAIL_BACKEND=smtp`, `EMAIL_PROVIDER=postmark`, `EMAIL_MESSAGE_STREAM=<stream id>`,
     `EMAIL_PROVIDER_SERVER_ID=<server id>`;
   - `SMTP_HOST=smtp.postmarkapp.com`, `SMTP_PORT=587`, `SMTP_STARTTLS=true`, and the server
     token as both `SMTP_USERNAME` and `SMTP_PASSWORD`;
   - `EMAIL_FROM="UniBridge Staging <no-reply@mail-staging.<domain>>"`;
   - new `EMAIL_ENCRYPTION_KEYS`, `EMAIL_SUPPRESSION_KEYS` and `EMAIL_WEBHOOK_CREDENTIALS`, none
     shared with production;
   - optionally `EMAIL_WEBHOOK_ALLOWED_NETWORKS` from the IPs above, as /32s.
5. Run `python -m app.scripts.check_email_config --dns --dkim-selector <selector> --return-path <host>`
   in the staging environment. It must report 0 failures.
6. Add the webhook at `https://<staging api>/api/v1/email/events/postmark` with the Basic
   credentials and the Bounce, Spam complaint, Delivery and Subscription change triggers. Leave
   `IncludeContent` off.
7. Check the webhook:
   - each test post from Postmark returns 200;
   - a post with a wrong password returns 401;
   - a post with another environment's server id is recorded as `ignored_other_server`.

**Tests (watch `/api/v1/admin/email-delivery` and the logs throughout):**

| # | Do | Expect |
|---|---|---|
| 1 | Register a test account with a team mailbox | Verification email arrives within a minute; headers show DKIM, SPF (Return-Path domain) and DMARC pass; no tracking pixel; links go straight to the staging web app; Message-ID is `<outbox id@…>` |
| 2 | Start a school-email verification to a team mailbox at an approved test domain | Code arrives; the dialog changes from "sending" to "sent" |
| 3 | Start one, then immediately start another for the same affiliation | Only the second code arrives (the first shows "closed" if it hadn't gone out yet) |
| 4 | Stop the worker, start a verification, pause verification, start the worker, resume | The queued code is cancelled, not sent |
| 5 | Verify to Postmark's hard-bounce test address (**[Postmark] confirm the address in their sandbox docs**) | Dialog shows the neutral "couldn't deliver" message; a `suppressed_hard_bounce` event linked to the outbox row; the next attempt to that address is suppressed without sending |
| 6 | Use the spam-complaint test address (**[Postmark] confirm**) | `suppressed_complaint`; `complaint_received` alert in the next snapshot |
| 7 | Reactivate the bounced address in Postmark | A `SubscriptionChange` event lifts the hard bounce; the complaint is not lifted |
| 8 | Temporarily set a wrong SMTP password on staging | `provider_authentication` alert; mail queues; restoring the password drains the queue; codes that expired meanwhile show "couldn't send your code just now" |
| 9 | Run `check_production_data` | No email key findings |
| 10 | Rotate `EMAIL_ENCRYPTION_KEYS` (add v2, wait, check, remove v1) with mail queued | Queued mail is still delivered; no findings afterwards |
| 11 | Temporarily break the webhook password for one bounce, then fix it and reconcile | The bounce is dropped by Postmark (401 isn't retried); reconciliation adds it |

Record the results (counts and pass/fail only, no addresses). Production gets its own server,
domain, credentials and keys; repeat tests 1, 2 and 5 there before launch.
