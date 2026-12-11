# Setting up UniBridge staging: the owner's checklist

**For:** the project owner, doing this for the first time. **Goal:** a private staging copy of
UniBridge on Render and Postmark (the minimum configuration, "A"), where you and a few testers
check every journey before anyone else is invited. Nothing here is public, and no step asks you
to put a secret anywhere except Render's environment settings and your password manager.

Technical reference: `UNIBRIDGE_DEPLOYMENT_GUIDE.md` (§ numbers below). Prices were read on
2026-12-07 (`UNIBRIDGE_PRODUCTION_READINESS_REPORT.md` §7); check them before paying.

**Running total for staging:** about **$34–35 a month** while running (four services at $7,
PostgreSQL at $6, storage $0.30/GB), **$0** for Postmark's developer plan, **about $10–15 a year**
for the domain, **$0** for monitoring.

Each step lists **You do** · **Commands** (already in the repository) · **Dashboard** · **Cost** ·
**Done when**. "Operator shell" means your own computer in `UniBridge/backend` after
`source .venv/bin/activate`.

---

### Step 1. Create the accounts

- **You do:** create accounts at a domain registrar (e.g. Cloudflare), **Render** (render.com),
  **Postmark** (postmarkapp.com) and **UptimeRobot**; turn on two-factor authentication on each;
  make a password-manager entry "UniBridge staging".
- **Commands:** none. **Dashboard:** Render → a **Hobby** workspace.
- **Cost:** $0. **Done when:** you can sign in to all four with two-factor authentication.

### Step 2. Choose and register the domain

- **You do:** pick and buy the name (e.g. `unibridge.org`). Staging is `staging.<domain>`;
  production later uses `<domain>`. Buy it first: staff passkeys are bound to the domain (one made
  on `onrender.com` won't work later), and email can't be authenticated without your own domain.
- **Dashboard:** registrar → register; enable auto-renew and the registrar lock.
- **Cost:** ~$10–15/year. **Done when:** the domain shows as active.

### Step 3. DNS records (filled in during Steps 5 and 9)

- **You do:** in the registrar's DNS page add, when the dashboards show them:
  `CNAME staging → <target Render shows for unibridge-web>` (Step 5); Postmark's **DKIM**
  `TXT <selector>._domainkey`, **Return-Path** `CNAME pm-bounces → pm.mtasv.net`, and **DMARC**
  `TXT _dmarc` = `v=DMARC1; p=none; rua=mailto:<monitored inbox>` (Step 9).
- **Commands:** after Step 10, in the worker's Shell:
  `python -m app.scripts.check_email_config --dns --dkim-selector <selector>`.
- **Cost:** $0. **Done when:** Render shows the custom domain verified and Postmark shows DKIM and
  Return-Path verified.

### Step 4. Generate the secrets (on your computer)

- **You do:** generate, copy each line into the password manager, delete the file. Never paste
  these into a chat, an email or GitHub.
- **Commands:**
  ```bash
  cd UniBridge/backend && source .venv/bin/activate
  python -m app.scripts.generate_secrets > ~/unibridge-staging.secrets.env
  ```
  It writes `SECRET_KEY`, `PROXY_SHARED_SECRET`, `EMAIL_ENCRYPTION_KEYS`,
  `EMAIL_SUPPRESSION_KEYS`, `STAFF_ATTESTATION_KEYS`, `EMAIL_WEBHOOK_CREDENTIALS`,
  `STAGING_ACCESS_CREDENTIALS` and the five database role passwords, each checked with the app's
  own parsers. Production later gets its own set.
- **Cost:** $0. **Done when:** the values are stored and the file is deleted.

### Step 5. Connect GitHub and apply `render.yaml`

- **You do:** Render → **New → Blueprint** → connect GitHub → the UniBridge repository, branch
  `main` (after the release pull request is merged). Render reads `render.yaml`:
  **unibridge-web** (web, the only public service), **unibridge-api** and **unibridge-staff-api**
  (private services), **unibridge-email-worker** (worker), **unibridge-db** (PostgreSQL 18,
  private network only). Deploys are manual (`autoDeployTrigger: "off"`).
- **Dashboard, in the Blueprint preview:** staging plans: every service `0.5c-512mb`, the database
  `0.1c-256mb` (the template says `0.5c-1g` for production; change it here). For each
  `sync: false` variable, paste the value from the password manager; for the four
  `DATABASE_URL`/`MAILER_DATABASE_URL` values enter `postgresql+asyncpg://placeholder` for now
  (Step 6). Set `ENVIRONMENT=staging` on all four services (the template says `production`).
  Then unibridge-web → **Settings → Custom Domains** → add `staging.<domain>` and create the
  CNAME (Step 3); Render issues HTTPS.
- **Cost:** billing starts: ~$34–35/month. **Done when:** the five resources exist and the custom
  domain shows a certificate.

### Step 6. PostgreSQL roles, schema and migrations (guide §3.3–3.5)

- **You do:** unibridge-db → **Access Control** → add your computer's IP address (temporarily).
- **Commands** (operator shell; `ADMIN_URL` is the database's **External URL**, kept in your shell
  only):
  ```bash
  psql "$ADMIN_URL" -v ON_ERROR_STOP=1 -f db/roles.sql
  for role in unibridge_migrator unibridge_app unibridge_staff unibridge_mailer unibridge_maintenance; do
    psql "$ADMIN_URL" -c "\\password $role"      # type each password from Step 4 when asked
  done
  psql "$ADMIN_URL" -v ON_ERROR_STOP=1 -f db/database.sql
  export MIGRATION_DATABASE_URL='postgresql+asyncpg://unibridge_migrator:<password>@<external host>:5432/<db>?ssl=require'
  DATABASE_URL="$MIGRATION_DATABASE_URL" ENVIRONMENT=development alembic upgrade head
  DATABASE_URL="$MIGRATION_DATABASE_URL" ENVIRONMENT=development alembic current   # 0021 (head)
  DATABASE_URL="$MIGRATION_DATABASE_URL" python -m app.scripts.seed --taxonomy-only
  ```
- **Dashboard:** replace the placeholders, using the database's **Internal** host
  (`postgresql+asyncpg://<role>:<password>@<internal host>:5432/<db>`): unibridge-api
  `DATABASE_URL` → `unibridge_app`; unibridge-staff-api `DATABASE_URL` → `unibridge_staff`;
  worker `DATABASE_URL` → `unibridge_app` and `MAILER_DATABASE_URL` → `unibridge_mailer`. Add
  `DB_MAX_OVERFLOW=5` on the staff API and the worker. Keep your IP allowed until Step 11.
- **Cost:** included. **Done when:** `alembic current` prints `0021 (head)` and the seed prints
  the counts of majors, interests and skills.

### Step 7. Configure the four services (guide §4)

- **Dashboard:**
  - **unibridge-web:** `API_PROXY_TARGET` and `API_INTERNAL_URL` =
    `http://<unibridge-api internal address>` (its **Connect → Internal** tab);
    `STAFF_API_PROXY_TARGET` = `http://<unibridge-staff-api internal address>`;
    `NEXT_PUBLIC_SITE_URL=https://staging.<domain>`; `NEXT_PUBLIC_SUPPORT_EMAIL=<monitored inbox>`;
    `API_PROXY_SECRET` = the `PROXY_SHARED_SECRET` value. Leave `TRUSTED_PROXY_HOPS` empty until
    Step 19.
  - **Both APIs:** `FRONTEND_URL` and `CORS_ORIGINS` = `https://staging.<domain>`;
    `ALLOWED_HOSTS` = that service's internal host name; `SUPPORT_EMAIL` = the monitored inbox.
  - **Staff API:** `STAFF_ORIGINS=https://staging.<domain>`, `STAFF_RP_ID=staging.<domain>`.
- **Commands:** none; every service refuses to start with a missing or unsafe value and names it
  in its log.
- **Cost:** included. **Done when:** every variable is set (nothing deployed yet).

### Step 8. Protected staging access

- **Dashboard:** unibridge-web → `STAGING_ACCESS_CREDENTIALS` = the Step 4 value
  (`staging:<password>`). Staging refuses to start without it; production refuses to start with
  it. `robots.txt` disallows everything on staging, but the password is the protection.
- **Cost:** $0. **Done when (after Step 10):** `https://staging.<domain>` asks for a user name and
  password; `https://staging.<domain>/robots.txt` shows `Disallow: /`.

### Step 9. Postmark and the sending domain (guide §3.8)

- **You do:** Postmark → create the server **"UniBridge staging"** (its default transactional
  stream is `outbound`) → **Sender Signatures → Add Domain** `<domain>` → publish its DKIM and
  Return-Path records (Step 3) → wait for "Verified". **Webhooks** → add
  `https://staging.<domain>/api/v1/email/events/postmark`, **Basic auth** = the user and password
  in `EMAIL_WEBHOOK_CREDENTIALS`, events **Bounce** and **Spam complaint**.
- **Dashboard (Render), on the public API, staff API and worker:** `SMTP_HOST=smtp.postmarkapp.com`;
  `SMTP_USERNAME` and `SMTP_PASSWORD` = the server API token; `EMAIL_PROVIDER_SERVER_ID` = the
  server ID; `EMAIL_FROM="UniBridge <no-reply@<domain>>"`. The template already sets
  `EMAIL_BACKEND=smtp`, `SMTP_PORT=587`, `SMTP_STARTTLS=true` and `EMAIL_PROVIDER=postmark`.
- **Commands:** worker Shell (after Step 10): `python -m app.scripts.check_email_config`.
- **Cost:** $0 (developer plan, 100 emails/month; Basic is $15/month for 10,000 at launch).
- **Done when:** Postmark shows the domain verified and `check_email_config` reports no problem.

### Step 10. Deploy and run the launch gate (guide §3.5–3.6)

- **You do:** **Manual Deploy**, in order: unibridge-api, unibridge-staff-api,
  unibridge-email-worker, unibridge-web.
- **Commands:** in each Python service's **Shell** tab: `python -m app.scripts.check_production_data`
  → `No demo or fictional data found.` From your computer:
  `curl -u staging:<password> https://staging.<domain>/api/v1/health` →
  `{"status":"ok","database":"ok"}`.
- **Cost:** included. **Done when:** all four deploys are Live, the gate passes three times, and
  the worker log shows `email_worker_started`.

### Step 11. Administrators and passkeys (guide §3.7)

- **You do:** register on staging with your own email and confirm it (the first real email
  test). A second, trusted administrator does the same.
- **Commands** (operator shell, with `STAFF_ATTESTATION_KEYS` exported to the staff API's value):
  ```bash
  export DATABASE_URL="$MIGRATION_DATABASE_URL"
  python -m app.scripts.staff_access keys                    # once
  python -m app.scripts.create_admin --email <your email>
  python -m app.scripts.staff_access enroll --email <your email>   # prints a 24-hour link
  python -m app.scripts.create_admin --list
  ```
  Open the link on the device you'll use for staff work, create the passkey, sign in at
  `https://staging.<domain>/admin`. Repeat for the second administrator (confirm their identity
  first and send their link by a channel other than email). Then remove your IP address from the
  database's Access Control.
- **Cost:** $0. **Done when:** both administrators reach Admin with their passkeys.

### Step 12. Import the official directory (`UNIBRIDGE_DIRECTORY_IMPORT.md` §4)

- **You do:** download `https://nces.ed.gov/ipeds/complete-data-files/HD2023.zip` on two
  networks (or two people), and check both with `shasum -a 256 HD2023.zip` =
  `7865dec01a81ec0550aba7d862a49983de8bce45a603aee45af36e6c9692110b`. Admin → Directory → Imports
  → upload with release `HD2023` → read the report → **Apply** (passkey).
- **Commands** (operator shell, your IP allowed again, read-only):
  ```bash
  DATABASE_URL="$MIGRATION_DATABASE_URL" python -m app.scripts.import_ipeds report --run <run id> --json > report.json
  SCORECARD_API_KEY=<free key from api.data.gov/signup> python -m app.scripts.ipeds_sample_check \
    --source scorecard --report report.json --out sample-check.csv
  ```
- **Cost:** $0. **Done when:** the run shows 4,016 drafts and 0 published, and `sample-check.csv`
  lists the 50 sampled institutions.

### Step 13. Import the official program data (`UNIBRIDGE_DIRECTORY_IMPORT.md` §3.3, §4.1)

- **You do:** after the directory is published (Step 14), download
  `https://nces.ed.gov/ipeds/complete-data-files/C2023_A.zip`, check SHA-256
  `7319183cc51750c2ec39f2f419a54b16e26a81b464d5e407e1adf880e4fa3758`. Admin → Directory →
  **Programs** → upload with release `C2023_A` → read the report (rehearsal: 253,153 records at
  4,001 institutions, 0 invalid) → **Apply** (passkey).
- **Cost:** $0. **Done when:** the run shows its drafts and 0 published.

### Step 14. Review and publish

- **You do:** *Directory:* a decision for each of the 50 sampled institutions (accept, or hold
  with a note, using `sample-check.csv`), **Validate**, **Publish**. *Programs:* for each of the
  30 sampled institutions compare with College Navigator's Programs/Majors or the institution's
  catalog; hold anything you can't confirm (it stays unpublished); **Publish**.
- **Cost:** $0. **Done when:** `/universities` shows 4,016 institutions; UTA's page lists its
  programs for 2022-23; the Major filter returns results.

### Step 15. Approve UTA's student domain (`UNIBRIDGE_PILOT_DOMAIN_UTA.md` §4)

- **You do:** first record what UTA does with student addresses after graduation (still
  unconfirmed; ask UTA OIT). Admin → Email domains → add `mavs.uta.edu` for The University of
  Texas at Arlington → **Start review** → evidence "Student IT documentation", reference
  `https://oit.uta.edu/services/email/` → **Approve** (passkey) → approve the **link** to UTA.
  Never approve `uta.edu` (faculty and staff).
- **Cost:** $0. **Done when:** UTA's page lists `mavs.uta.edu` under Email verification.

### Step 16. Real registration and university email

- **You do:** with test accounts you control: register with a Gmail and an Outlook address (the
  email arrives outside spam; the link signs you in); reset a password. A consenting UTA student
  tester adds UTA as a current student, enters their `@mavs.uta.edu` address, types the emailed
  code, and sees "Verified mavs.uta.edu email" on their profile.
- **Dashboard:** Postmark → **Activity**: each message "Delivered".
- **Cost:** within the free 100 emails. **Done when:** every message arrived and the badge shows.
  This is the first proof of external delivery.

### Step 17. Monitoring and alerts (operations runbook §1)

- **You do:** UptimeRobot → HTTP(s) monitor on `https://staging.<domain>/robots.txt` (open without
  the staging password), every 5 minutes, alerts to your email or phone. If your plan supports
  HTTP basic authentication, add `/api/v1/health` with the staging credentials. Optional on
  staging: Render → each service → **Log Streams**.
- **Cost:** $0. **Done when:** suspending unibridge-web for a few minutes produces an alert.

### Step 18. Backup and restore drill (operations runbook §3)

- **You do:** note the time; unibridge-db → **Recovery** → restore to a point in time as a
  **new** database; connect with its External URL (IP allowed) and check
  `DATABASE_URL=<its migrator URL> ENVIRONMENT=development alembic current` (0021) and
  `select count(*) from universities;` (4,016); delete the copy; write down how long it took.
- **Cost:** cents (the temporary database is billed while it exists). **Done when:** the copy had
  the same revision and counts, and the time is recorded.

### Step 19. Hosted staging checklist (readiness report §10)

- **You do / Commands:**
  - X-Forwarded-For test (guide §3.10): 31 forged sign-ins must end with a 429; if they don't, set
    `TRUSTED_PROXY_HOPS=1` on unibridge-web, redeploy, wait 15 minutes and repeat.
  - Postmark test bounce and spam complaint suppress the address (email runbook).
  - A moderator account can't open administrator pages.
  - Two testers connect, message, block and report; a moderator resolves the report.
  - A student submits a course; it appears in Admin → Courses; once approved, on the university page.
  - Delete a test account.
  - Response times with the real directory (the load tool is for local, disposable databases only):
    `for p in / /universities "/universities?q=texas" /api/v1/universities?q=arlington; do curl -u staging:<password> -s -o /dev/null -w "%{http_code} %{time_total}s $p\n" "https://staging.<domain>$p"; done`
    (each should answer 200 in well under a second once warm).
  - Redeploy the worker: `email_worker_stopped`, then `email_worker_started`.
- **Cost:** $0. **Done when:** every item of readiness report §10 is ticked. Only then plan
  production (separate services, database and secrets).

## What can wait until public launch

Production resources (fresh secrets; PostgreSQL on a Pro workspace for 7-day recovery), the
Postmark Basic plan, log retention, legal review of the policies, the data-retention decision,
and domain approvals beyond the pilot.
