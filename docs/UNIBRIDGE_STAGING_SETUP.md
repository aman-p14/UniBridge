# Setting up UniBridge staging: the owner's checklist

**For:** the project owner, doing this for the first time. **Goal:** a private staging copy of
UniBridge, on the real hosting and email services, where you and a few testers can check every
journey before anyone else is invited. Nothing here is public.

Technical reference for each step: `UNIBRIDGE_DEPLOYMENT_GUIDE.md` (§ numbers below).
Costs: `UNIBRIDGE_PRODUCTION_READINESS_REPORT.md` §8. Prices were read on 2026-12-07; check them
again before paying.

Every step says **why** it's needed and **when** it's needed: *now* (staging can't work without
it) or *launch* (can wait until public launch).

---

## Step 0. Decide two names (5 minutes)

- **A domain name** for UniBridge (e.g. `unibridge.org`). *When: now, recommended.* Staging
  can run on Render's free `onrender.com` address, but two things need your own domain: staff
  passkeys are tied to a domain (a passkey made on `onrender.com` won't work on your real site),
  and email can't be authenticated (SPF/DKIM/DMARC) without one. Buying it now avoids redoing both.
  Cost: about $10–15 a year (Cloudflare Registrar sells at cost).
- **The structure:** `unibridge.org` for production later; **`staging.unibridge.org`** for
  staging now; email from `mail.unibridge.org` (or the main domain).

## Step 1. Create the accounts (30 minutes)

| Account | Why | When | Cost |
| --- | --- | --- | --- |
| Domain registrar (e.g. Cloudflare) | Own the name; manage DNS | Now | ~$10–15/year |
| **Render** (render.com) | Hosts the website, both APIs, the email worker and PostgreSQL | Now | Hobby workspace $0 + services (Step 3) |
| **Postmark** (postmarkapp.com) | Delivers sign-up, password reset and verification emails; reports bounces | Now | Free developer plan: 100 emails/month, enough for staging |
| Uptime monitor (UptimeRobot or Better Stack, free) | Tells you when the site is down | Before testers join | $0 |
| Password manager (if you don't have one) | Keeps the secrets of Step 2 | Now | — |

Turn on two-factor authentication on every one of these accounts.

## Step 2. Generate the secrets (10 minutes, on your computer)

Why: every service needs long random keys; the app refuses to start without them.

```bash
cd UniBridge/backend
source .venv/bin/activate
python -m app.scripts.generate_secrets > ~/unibridge-staging.secrets.env
```

Open the file, copy each value into your password manager (an entry "UniBridge staging"), then
delete the file. It includes `STAGING_ACCESS_CREDENTIALS`, the user name and password the browser
will ask for before showing staging to anyone. Production gets its **own** set later; never reuse
these.

## Step 3. Create the services on Render (45 minutes)

Why: this creates the five pieces of the architecture (guide §1–2).

1. Render dashboard → **New → Blueprint** → connect GitHub → pick the UniBridge repository,
   branch `main`. Render reads `render.yaml` and shows four services and one database.
2. **Choose the plans for staging** (smaller than production): every service `0.5c-512mb`
   ($7/month each) and PostgreSQL `0.1c-256mb` ($6/month). Workspace: **Hobby**.
   Expected: about $35/month while running. Render bills services by the second, so you can
   suspend them between test sessions; the database keeps billing.
3. For each variable Render asks for, paste the value from your password manager. Leave the three
   `DATABASE_URL`/`MAILER_DATABASE_URL` values as `postgresql+asyncpg://placeholder` for now
   (Step 4 replaces them; the services won't start until then, which is expected).
4. On **unibridge-web** set `ENVIRONMENT=staging` (instead of `production`) and add
   `STAGING_ACCESS_CREDENTIALS` from Step 2. Do the same `ENVIRONMENT=staging` on the other three.
5. **Custom domain:** unibridge-web → Settings → Custom Domains → add `staging.unibridge.org`, then
   in your registrar's DNS add the `CNAME` record Render shows. Render issues HTTPS automatically.
6. Web-tier addresses (guide §4): `API_PROXY_TARGET` and `API_INTERNAL_URL` =
   `http://<unibridge-api internal address>` and `STAFF_API_PROXY_TARGET` =
   `http://<unibridge-staff-api internal address>`, from each service's **Connect → Internal**
   tab. `NEXT_PUBLIC_SITE_URL=https://staging.unibridge.org`. On both APIs:
   `FRONTEND_URL` and `CORS_ORIGINS` = `https://staging.unibridge.org`,
   `ALLOWED_HOSTS` = that service's internal host name. On the staff API:
   `STAFF_ORIGINS=https://staging.unibridge.org`, `STAFF_RP_ID=staging.unibridge.org`.

## Step 4. Set up the database (30 minutes, on your computer)

Why: the app's security depends on separate database roles; this creates them. Follow guide
§3.3 exactly:
1. On the database's **Access Control**, add your computer's IP address (temporarily).
2. Run `roles.sql`, set the five role passwords (from Step 2), run `database.sql`, run the
   migrations.
3. Put the real connection URLs into the four `DATABASE_URL`/`MAILER_DATABASE_URL` values
   (guide §3.4), and add `DB_MAX_OVERFLOW=5` on the staff API and the worker.
4. Load the reference lists: `python -m app.scripts.seed --taxonomy-only` (guide §3.5).
5. Remove your IP address from Access Control again.

## Step 5. Email (45 minutes, plus DNS waiting time)

Why: nobody can sign up, reset a password or verify a school email without it. *When: now.*
Guide §3.8:
1. Postmark: create a server "UniBridge staging", a transactional stream, add your sending domain.
2. Add the DKIM, Return-Path and DMARC records Postmark shows to your DNS; wait until Postmark
   shows them verified (minutes to hours).
3. Put the server token into `SMTP_USERNAME` and `SMTP_PASSWORD`, plus `EMAIL_PROVIDER_SERVER_ID`,
   on the public API, staff API and worker.
4. Add the bounce/spam webhook pointing at `https://staging.unibridge.org/api/v1/email/events/postmark`
   with the `EMAIL_WEBHOOK_CREDENTIALS` user and password.

## Step 6. Start everything and check it (20 minutes)

Deploy, in order: unibridge-api, unibridge-staff-api, unibridge-email-worker, unibridge-web
(each service → **Manual Deploy**). Then:
- open `https://staging.unibridge.org`: the browser asks for the staging user name and password;
- in each API's and the worker's **Shell** tab: `python -m app.scripts.check_production_data`
  must print "No demo or fictional data found." (guide §3.5);
- `https://staging.unibridge.org/api/v1/health` shows `"status":"ok"`.

## Step 7. Your administrator account and passkey (20 minutes)

Why: staff tools need an administrator, and administrators sign in only with a passkey. Guide
§3.7:
1. Register on staging with your own email; confirm it from the email.
2. On your computer: `staff_access keys`, `create_admin --email <you>`,
   `staff_access enroll --email <you>` (prints a one-time link valid 24 hours).
3. Open the link on the device you'll use for staff work; create the passkey (Touch ID, Windows
   Hello or a security key).
4. Sign in at `https://staging.unibridge.org/admin`.
5. Repeat for a **second** administrator (a trusted co-founder), so a lost passkey can't lock you
   out. *When: before launch (recommended now).*

## Step 8. Load the real university directory (1–2 hours, mostly review)

Why: the directory starts empty; only official data is shown. *When: now, staging.*
Follow `UNIBRIDGE_DIRECTORY_IMPORT.md` §4: download HD2023 from NCES, check the SHA-256, upload in
Admin → Directory → Imports, review the dry run, apply, run the sample check, record a decision for
each of the 50 sampled institutions, validate, publish.

Then the official programs (§3.3 and §4.1 of the same document): download `C2023_A.zip` from NCES,
check the SHA-256, upload in Admin → Directory → Programs, apply, review the 30 sampled
institutions against College Navigator or their catalogs, publish. University pages then show
their programs, and the major filter works.

## Step 9. Approve the pilot school domain (30 minutes)

Why: school-email verification only works at approved domains. Follow
`UNIBRIDGE_PILOT_DOMAIN_UTA.md` §4 for `mavs.uta.edu`. You need one tester with a real UTA
student address who agrees to help. First confirm what UTA does with student addresses after
graduation (§3 of that document).

## Step 10. Monitoring (20 minutes)

Why: you should hear about an outage before testers do. Operations runbook §1:
- UptimeRobot: monitor `https://staging.unibridge.org/robots.txt` (no login needed).
- Render → each service → **Log Streams** to a log service (optional on staging; *needed at
  launch*).

## Step 11. Backup and restore drill (45 minutes)

Why: a backup you've never restored is a guess. *When: before launch; doing it on staging is the
point.* Operations runbook §3: restore the database to a point in time as a **new** database,
point a copy of the API at it, check it, delete it. Write down how long it took.

## Step 12. Smoke test with testers (1–2 hours)

Use only test accounts you control. The full list is the staging checklist in the readiness report
§9; the essentials:
- sign up (Gmail and Outlook addresses), confirm, sign in, reset the password;
- onboarding, profile, privacy settings;
- verify the UTA tester's school email;
- two testers connect, message, block, report; you handle the report as a moderator;
- delete a test account;
- the X-Forwarded-For test (guide §3.10).

## What this costs

| | Staging (this guide) |
| --- | --- |
| Render: 4 services × $7 + PostgreSQL $6 | ~$34/month while running (suspend services between sessions) |
| Postmark developer plan | $0 (100 emails/month) |
| Domain | ~$10–15/year |
| Monitoring | $0 |

## What can wait until public launch

- Production services and database (a separate set, with fresh secrets).
- Postmark paid plan (production volume), log retention service, Pro workspace if chosen.
- Legal review of the policies and the retention decision (they block **launch**, not staging).
