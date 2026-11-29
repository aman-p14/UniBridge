# UniBridge · Production university data and email verification plan

Drafted 2026-11-28 on `redesign` (after `3a0de7a`). **Architecture and the D1–D7 sequence approved on 2026-11-28, with the decisions in §9.** D1 was approved and committed on 2026-11-28 (§5). PD-13 to PD-15 were approved the same day. Every later batch needs approval before work starts.

## Goal

At launch, the directory lists real U.S. colleges and universities, including community colleges, from an authoritative source, with no fictional records. Publishing an institution in the directory is separate from trusting its email domains. Once staff approve a domain, with documented evidence that the institution issues addresses there, members verify automatically with a secure email code. No individual staff step is needed per member.

The claim we make stays exactly as strong as the evidence. A verified badge means "this member controlled an address at *domain* on *date*". It does not mean we confirmed they are a current student.

---

## 1. What exists today

Inspected: `backend/app/models/university.py`, `models/membership.py`, `services/verification.py`, `services/identity.py`, `services/catalog.py`, `services/eligibility.py`, `scripts/seed.py`, `scripts/seed_data.py`, migrations `0001` to `0005`, and the university and badge components in `frontend/`.

### Already sound, keep as is

| Area | Current behaviour |
| --- | --- |
| Accepted domains | `university_email_domains(university_id, domain UNIQUE, allow_subdomains)`. |
| Domain matching | Exact match, or a true subdomain only when the row opts in (`identity.domain_matches`). `evilutdallas.edu` and `utdallas.edu.evil.com` never match. |
| Address validation | Strict: ASCII only, no quoted local parts, no domain literals. The domain is compared as IDNA/ASCII in lower case. |
| Address storage | Never stored. Each membership keeps `verified_domain` and an HMAC of the canonical address. The email outbox clears `to_email` and the encrypted body once sent. |
| One address, one account | `UNIQUE (university_id, verified_email_hash)` per university. Addresses from deleted or banned accounts can't be reused. |
| Code flow | A link token plus a 6-digit code, both hashed. Attempts are spent with a guarded update before comparison, a new request supersedes older ones, codes last 30 minutes, and there are 5 attempts. |
| Rate limits | Per user and per address on start, and per user on confirm. |
| Validity | Verification lasts 365 days. Alumni keep a past verification, shown with its date. |
| Domain changes | A domain removed mid-flow is rejected again at confirmation, which re-checks it. |
| Badge copy | "Verified *domain* email", never "verified student". |
| Discovery | Only trusted-verified public enrolled or alumni memberships count as verified contributors. Counts under 5 are hidden. |
| Records in use | Universities in use are deactivated, never deleted (`ON DELETE RESTRICT`). |

### Gaps for production

| # | Gap | Where |
| --- | --- | --- |
| G-1 | All 10 universities, their majors, their courses and their domains are `demo_seed`. Some domains (for example `mavs.uta.edu`, `eid.utexas.edu`, `cougarnet.uh.edu`) were never checked against the institutions. | `scripts/seed_data.py` |
| G-2 | `python -m app.scripts.seed` without `--demo` still inserts the demo universities, majors and courses. Only demo **accounts** are refused in production. | `scripts/seed.py` `seed_reference` |
| G-3 | Nothing stops `demo_seed` rows from existing in a production database. | (none) |
| G-4 | No source identifiers (IPEDS UNITID, OPEID), institution level (2-year or 4-year), control (public or private) or operating status. | `universities` |
| G-5 | Domains have no provenance, review state or evidence, and `domain` is globally unique. A domain shared by a community-college district or a university system can belong to only one institution. | `university_email_domains` |
| G-6 | No importer, no record of import runs, no way to compare against a new release. | (none) |
| G-7 | No staff tools for universities or domains ("Not built" in the private beta checklist). Members have no way to report a missing domain. | `api/v1/admin.py` |
| G-8 | The `official` label reads "From official university sources" and "From the university's catalog", which would be wrong for federal directory data. | `frontend/lib/labels.ts`, `university-detail.tsx` |
| G-9 | The helper text says verified students "verified a university email **as a current student or alum**". That overstates the evidence: the email is verified, but the relationship is self-reported. | `university-detail.tsx:49` |
| G-10 | Search covers the name, short name, city and state, but not official aliases. Copy and filters assume "universities", with no level or control filter. | `universities.search_vector`, directory UI |

---

## 2. Authoritative sources

| Need | Source | Why | Notes |
| --- | --- | --- | --- |
| Institution list, names, location, website, level, control, status | **IPEDS Institutional Characteristics, Directory file (`HD<year>`)**, National Center for Education Statistics, U.S. Department of Education | The federal register of postsecondary institutions. It has a stable `UNITID` and covers 2-year and 4-year, public and private institutions. Bulk CSV, no account or key needed. | Released yearly, with provisional and then final versions. Fields used: `UNITID`, `OPEID`, `INSTNM`, `IALIAS`, `CITY`, `STABBR`, `WEBADDR`, `SECTOR`, `ICLEVEL`, `CONTROL`, `DEGGRANT`, `CYACTIVE`, `CLOSEDAT`, `NEWID`/`DEATHYR` (mergers), `F1SYSNAM` (system). The exact column list is confirmed against the release's data dictionary at import time, not assumed. |
| Programs offered (optional, D6) | **IPEDS Completions (`C<year>_A`)** with the **CIP 2020** taxonomy (NCES) | Programs that actually awarded degrees, keyed by `UNITID` and 6-digit CIP code. | This is "awarded a degree in that year", not a full catalog, and the label must say so. |
| Cross-check | **College Navigator** (NCES) | Manual spot checks before launch. | Not imported. |
| Evidence for a domain under review | `.edu` registry WHOIS (EDUCAUSE), the institution's own IT or email pages, and DNS MX records | `.edu` is restricted to U.S. postsecondary institutions, so the registrant is evidence of ownership. | Used per domain by staff, not as a bulk feed. |

**Not used as a source of truth:**
- community lists of university domains, whose quality varies and which may include non-student domains;
- the College Scorecard API, which needs an API key and is derived from IPEDS anyway;
- scraped university websites;
- logos, because of trademarks: none are imported, and initials stay.

**Course catalogs:** there is no national authoritative source. Production starts with **no seeded courses**. Members add them through the existing submit-and-moderate flow (`data_source = user_submitted`, hidden until approved).

**Overview text:** IPEDS has no descriptive text. Production shows either nothing or a sentence built only from imported fields (decision PD-6), never written prose.

---

## 3. Email-domain rules

### What a verification proves

Control of a mailbox at an approved domain at a point in time. Schools also give addresses to staff, faculty, applicants and admitted students, and some keep them for life. So:
- The relationship (prospective, applied, admitted, enrolled, alumni) stays **self-reported**. It is shown next to the badge, never as part of it.
- A verification never confirms current enrollment, graduation, identity or institutional endorsement. D1 made all copy say this.
- Badge copy stays "Verified *domain* email · *month year*".

### Directory publication is not domain trust

- Importing an institution publishes it in the directory. It grants **no** email-domain trust.
- IPEDS website domains (`WEBADDR`) are imported only as **discovered** candidates.
- **Nothing becomes trusted automatically**, even an exact `.edu` domain unique to one institution (PD-2).

### Domain lifecycle

| State | Accepted for verification? | Entered by | Effect on existing verifications |
| --- | --- | --- | --- |
| `discovered` | No | Importer (from IPEDS `WEBADDR`), or a member's "my school uses this domain" request | None |
| `pending_review` | No | Staff pick a discovered domain up, or add one, and attach evidence | None |
| `approved` | **Yes**, automatically, with the secure code flow | Staff, with documented evidence (below) | n/a |
| `retired` | No | Staff, with a reason (the school stopped issuing it) | **Kept.** Historical badges stay and expire on schedule. Renewal on that domain is impossible. |
| `revoked` | No | Staff, for a security problem or a wrong institution association | **Every verification made through it is suspended**: its badge is hidden, and it doesn't count as verified anywhere. Each one goes to a staff review queue to restore or clear it (PD-4). |

**Allowed transitions:**
- `discovered → pending_review → approved`;
- `approved → retired`;
- `approved → revoked`;
- `pending_review → discovered` (rejected, with a reason).

`retired` and `revoked` are final. Re-adding a domain creates a new review with new evidence. Every transition is audited.

### Evidence required for approval

Approval needs at least one **institution-authored** source that shows the institution issues addresses at this domain to its students or members:
- the institution's own IT, email or account-setup page (URL plus capture date), or
- written confirmation from the institution.

Supporting evidence can be added, but **can't approve a domain on its own**:
- the `.edu` registrant from EDUCAUSE WHOIS;
- DNS MX records;
- the IPEDS website match.

Evidence rows record the kind, URL or reference, capture date, staff member and notes. A domain can't move to `approved` without a qualifying evidence row. This is enforced in the service, not just in the UI.

### Several domains, shared domains, systems and districts

- **An institution may have several approved domains**, for example a main domain plus a student-mail domain.
- **A domain may be associated with several institutions**, for a community-college district or a university system. This happens only after explicit review that records the association scope (PD-3).
- **The scope is recorded on each verification.** A verification through a shared domain proves the system or district email, **not the campus**:
  - the badge reads "Verified *domain* email (shared by *system or district*)";
  - the campus stays self-reported;
  - it doesn't count toward a single campus's verified-contributor count or its "verified only" filter (PD-13).
- **Institutions are distinct from systems and districts.** A system or district is its own record (from IPEDS system fields, or added by staff), not a university row, and is never listed as an institution.

### Always rejected, at any state

- Free and consumer mail providers. A maintained list goes in code, including `gmail.com`, `outlook.com`, `hotmail.com`, `yahoo.com`, `icloud.com`, `aol.com` and `proton.me`.
- Bare public suffixes (`edu`, `us`, `k12.*.us`).
- IP literals, and domains of more than 253 characters.
- Suffix or substring matching. The existing `domain_matches` rule is kept and tested.

### Matching

- Unchanged, except that only `approved` domains associated with the membership's institution count, at start and again at confirmation.
- Subdomains stay opt-in per domain.
- The registration hint (`/email-domains/check`) uses approved domains only.

### Members reporting a missing domain

- From the verification screen: "my school uses *domain*". Only the **domain** is stored, never the member's address.
- It creates a `discovered` entry for review, is rate-limited, and the member is notified when it's decided.

---

## 4. Required migrations (D2; none in D1)

All migrations are additive and reversible with a working `downgrade`, and are covered by `tests/test_migrations.py`.
- No verification record or affiliation is deleted.
- Data moves by copy: the old table is dropped only after the copy, and `downgrade` restores it.

| Migration | Changes |
| --- | --- |
| `0006_directory_provenance` | **`institution_groups`** (systems and districts): `id`, `name`, `kind ENUM(system, district)`, `ipeds_system_code NULL`, `source`, `source_release`.<br><br>**`universities`** gains:<br>• `ipeds_unitid INTEGER UNIQUE NULL` (stable, never reused)<br>• `opeid VARCHAR(8) NULL`<br>• `institution_level ENUM(four_year, two_year, less_than_two_year) NULL`<br>• `control ENUM(public, private_nonprofit, private_for_profit) NULL`<br>• `is_degree_granting BOOL NULL`<br>• `aliases TEXT NULL`<br>• `group_id UUID NULL` (FK to `institution_groups`)<br>• `operating_status ENUM(open, closed, merged) NOT NULL DEFAULT 'open'`<br>• `closed_on DATE NULL`<br>• `merged_into_id UUID NULL`<br>• `source_release VARCHAR(40) NULL`<br>• `source_imported_at TIMESTAMPTZ NULL`<br>• `import_run_id UUID NULL`<br><br>`search_vector` is rebuilt to include `aliases`. |
| `0007_directory_import_runs` | **`directory_import_runs`**: `id`, `source`, `release`, `file_name`, `file_sha256`, `dry_run`, `started_by_id`, `started_at`, `finished_at`, `status`, `counts JSONB`, and `diff JSONB` (previous values, used for rollback). |
| `0008_email_domains` | **`email_domains`**:<br>• `id`, `domain UNIQUE`<br>• `status ENUM(discovered, pending_review, approved, retired, revoked)`<br>• `allow_subdomains`<br>• `source ENUM(ipeds_website, staff, member_request, legacy)`<br>• `reviewed_by_id`, `approved_at`, `retired_at`, `revoked_at`<br>• `status_reason TEXT`<br>• `import_run_id`<br><br>**`email_domain_institutions`**: `domain_id`, `university_id` (primary key), `scope ENUM(institution, shared)`, `group_id NULL`, `added_by_id`, `added_at`.<br><br>**`email_domain_evidence`**: `id`, `domain_id`, `kind ENUM(institution_page, institution_confirmation, whois_registrant, mx_record, ipeds_website)`, `reference`, `captured_at`, `added_by_id`, `notes`.<br><br>**Copy existing `university_email_domains` rows:** each becomes `source = legacy`, status `approved`, with no evidence. That keeps development and test databases working; production has none because of the D1 gate. Then drop the old table; `downgrade` recreates and refills it. The D7 launch check fails on any `legacy` domain in production. |
| `0009_membership_verification_scope` | **`university_memberships`** gains:<br>• `verified_domain_id UUID NULL` (FK to `email_domains`, `SET NULL`)<br>• `verification_scope ENUM(institution, shared) NULL`<br>• `verification_suspended_at TIMESTAMPTZ NULL`<br>• `verification_suspension_reason ENUM(domain_revoked, domain_misassociated) NULL`<br><br>Existing `verified_domain`, `verified_email_hash` and dates are untouched. Backfill `verified_domain_id` by domain where it matches. |
| `0010_domain_requests` | **`domain_requests`**: `id`, `user_id` (`CASCADE`), `university_id`, `domain`, `status ENUM(open, accepted, rejected)`, `created_at`, `decided_at`, `decided_by_id`. No address and no free text. |
| `0011_programs` (only with D6) | `majors.cip_code VARCHAR(7) UNIQUE NULL`. `university_majors` gains `last_awarded_year SMALLINT NULL` and `source_release`. |

`DataSource` keeps its values. Imported institutions use `official` with `source_url` pointing to the NCES release page.

---

## 5. Implementation batches

Each batch is one commit with a checkpoint, and nothing is deployed.

### D1 · Production data guards and truthful copy (no schema change). **Approved and committed 2026-11-28**

**What changed:**
- **A `staging` environment.**
  - It gets the same strict configuration checks and secure defaults as production: secure cookies, docs off, no dev endpoints, no retained email bodies.
  - The web app's build guard covers it too.
- **Demo data is written only in development or test, and only to a local database** (loopback host or a Unix socket) whose name doesn't look deployed (`prod`, `staging`, `live`).
  - The seed checks this **before connecting**.
  - Each function that writes demo rows checks its own database target again.
  - `--taxonomy-only` (major names, interests, skills, but no institutions, people or activity) is the only seed mode allowed in staging or production.
- **Launch gate and readiness.**
  - `python -m app.scripts.check_production_data` exits 1 if the database holds `demo_seed` universities, domains, programmes or courses, demo accounts, accounts at reserved example or test domains, or affiliations, questions, answers, connections or messages from those accounts.
  - In staging and production, the readiness probe returns 503 for as long as any of these exists.
  - Output is counts only.
- **Copy.**
  - No listing is called "the university's catalog".
  - The `official` label reads "From a published official source".
  - Counts and labels use the concise "email-verified member" (for example "3 email-verified members", "Most email-verified members"). Explanations keep saying in full that verification proves control of a mailbox at the school's domain, nothing more.
  - Verification copy says "school email", not "university email", because community and technical colleges verify too.
  - Every explanation of verification says it doesn't confirm enrollment, graduation, identity or endorsement.
  - `tests/d1-truthful-copy.test.tsx` scans user-facing source and fails on overclaiming phrases ("verified student", "university's catalog", "university email").

**D1 results**

| Check | Result |
| --- | --- |
| pytest | 479/479 (38 new) |
| Ruff | clean |
| Vitest | 233/233 |
| Lint | clean |
| TypeScript | clean |
| `next build` | passed |
| Chrome end-to-end | 85/85 |
| Firefox and phone end-to-end | 30/30 |
| After the wording refinement | affected specs (journeys A and C, public) 12/12 |

**Refusals shown with real commands**
- staging and production, with and without `--demo`;
- a remote host;
- a local database named like production.

The launch gate exits 1 on the E2E database and 0 on an empty one.

**D1 limits**
- The checks rely on demo rows being labelled. Hand-entered fictional data that looks real can't be detected.
- An SSH tunnel to a remote database looks local.
- The visual-review seeding writes some rows directly in SQL with only a database-name check. Hardening it is part of D2.

### D2 · Schema (migrations 0006 to 0009). **Approved and committed 2026-11-28**

Approved decisions D2-1 to D2-8 (2026-11-28). The implementation, migration safety results and tests are in the D2 report; the design is in `UNIBRIDGE_D2_SCHEMA_PROPOSAL.md`. Changes from the proposal:
- **The database itself enforces evidence:** a domain or association can be approved only with qualifying evidence, except a marked `demo_seed` fixture.
- **One live record per domain:** retired and revoked records stay, and the name can be reviewed again later.
- **Associations follow their university:** they cascade with it, as the pre-D2 table did. The app never deletes universities.
- After the review:
  - the demo exemption is closed in deployed environments;
  - re-reviewed domains start from nothing;
  - shared domains count as an institutional email but never as campus-specific;
  - the D4 copy for pending claims is fixed;
  - an alumni re-verification policy is proposed.

  Details are in the proposal's "Final decisions". Tested on PostgreSQL 16 (the CI service) and 18.


- Models, migrations and migration tests in both directions, with copy-based data movement as in §4.
- Verification reads `email_domains` and `email_domain_institutions`. Legacy rows behave exactly as today.
- **Tests:**
  - migration upgrade and downgrade on a populated database;
  - every non-`approved` state is rejected at start and at confirm;
  - a domain revoked between start and confirm is rejected;
  - all existing verification and security tests are unchanged.

### D3 · IPEDS importer (CLI, staff-run)

- `python -m app.scripts.import_ipeds --file HD<year>.csv --release "HD<year> (final)" [--apply]`.
  - The default is a **dry run** that prints a diff.
  - `--apply` records a `directory_import_runs` row with the previous values of every changed row, so the run can be rolled back.
- **Matching:**
  - by `ipeds_unitid` only, never by name;
  - the slug is set once and never changes;
  - renames update `name` and keep the slug.
- **Closed and merged institutions** are deactivated and linked, never deleted. Affiliations stay attached.
- **Systems and districts** come from the IPEDS system fields as `institution_groups`, never as institutions.
- **Scope** per PD-1: active, degree-granting, in all 50 states, D.C. and U.S. territories, public and private.
- **Domains:** website domains are recorded as **`discovered` only**. The importer can't approve anything.
- **Safety:**
  - checks the file's SHA-256 and required columns;
  - refuses an older release unless `--allow-older` is given;
  - running the same release twice changes nothing;
  - refuses demo databases and deployed databases together: on a deployed database it requires `--apply` plus typing the release name to confirm;
  - never touches `user_submitted` rows except to link duplicates for review.
- **Tests:** use real public IPEDS rows (PD-11) covering:
  - a 4-year and a 2-year public institution;
  - a private non-profit;
  - a closed and a merged institution;
  - a system member;
  - a non-`.edu` website;
  - a renamed institution.

  Assertions cover idempotency, dry run versus apply, no deletions, slug stability, and that no domain is approved.

### D4 · Domain review, evidence, revocation and member requests

- Staff API and `/admin` screens to:
  - review discovered domains;
  - attach evidence;
  - approve (the service refuses without qualifying evidence);
  - associate an approved domain with several institutions as `shared`, with a system or district;
  - retire;
  - revoke.

  Every action is audited.
- **Revocation** suspends every verification made through the domain and opens a review queue (restore, or clear with a reason). Suspension is reversible and deletes nothing.
- **Shared-scope badges and counts** per §3 and PD-13.
- The member "my school uses this domain" request.
- **Tests:**
  - staff roles only;
  - approval without evidence is refused;
  - revocation suspends and hides badges everywhere: profiles, cards, counts, filters, messages;
  - restoring reinstates;
  - retirement keeps history;
  - a shared verification never counts as campus-verified;
  - consumer providers are always rejected;
  - the existing security, privacy, blocking and messaging suites are unchanged.

### D5 · Directory experience at national scale

- Filters: state, 2-year or 4-year, public or private.
- Copy says "colleges and universities" where it means both.
- Each page has a source line with the IPEDS release, plus closed or merged status with a link to the successor.
- Empty states for a school with no verified emails yet and for a school with no courses.
- Overview text is built only from imported fields (PD-6).
- Search under 200 ms p95 at full directory size.
- axe, hydration and narrow-screen checks.

### D6 · Programs from IPEDS Completions (optional, later; PD-5)

- CIP titles become the global list of majors; per-institution programs are those that awarded at least one degree in the release year.
- Label: "Programs that awarded degrees in *year* (IPEDS)".
- No other programme, course or professor data is added.

### D7 · Launch rehearsal (needs the staging environment; PD-12)

- Full import into staging, with the D1 gate passing.
- Reconcile counts with the source file.
- Spot-check 50 institutions against College Navigator, including at least 15 community colleges.
- Review evidence for the launch region's domains.
- Practise the rollback.
- Confirm verification email reaches a sample of real school domains (B-5).

---

## 6. Testing and isolated environments

| Environment | Database | Directory data |
| --- | --- | --- |
| Unit tests (pytest) | `unibridge_test` (per run) | Factories plus the D3 real-row IPEDS extract |
| E2E (Playwright) | `unibridge_e2e` | Current `demo_seed` set, unchanged, so existing journeys keep working |
| Visual review | `unibridge_visual_review` | Existing fictional people, labelled as such |
| Local development | `unibridge` | Untouched. Never modified without approval |
| Staging (new, D7) | Separate managed instance | Full IPEDS import, no demo rows |
| Production | Managed instance | IPEDS import only, enforced by the D1 readiness check |

- `start-api.sh` already refuses the development database. The importer gets the same guard, plus `--database-url` echoed back with the password removed.
- Existing security, privacy, blocking, reporting and moderation suites run unchanged in every batch.
- No batch weakens a test. Tests that depend on demo data stay pointed at the isolated databases.

---

## 7. Rollback

| Layer | How |
| --- | --- |
| Code | Each batch is one commit with a checkpoint, and `git revert` works per batch. D1 adds no schema, so reverting it is code-only. |
| Schema | Every migration has a tested `downgrade`. Data moves by copy, and `downgrade` restores the previous tables. |
| Import | Each run records previous values. Rolling a run back deactivates institutions it inserted that have no affiliations, restores the rows it updated, and discards domains it discovered that were never approved. It never deletes a row that anything references. |
| Domains | Retiring blocks new verifications. Revoking suspends existing ones for review, reversibly. Nothing is deleted. |
| Data loss guard | Back up before every production import, restorable as described in `UNIBRIDGE_DEPLOYMENT_READINESS.md` (B-6). |

## 8. Launch-readiness requirements

### Required pre-staging security task: database privilege separation (from the D4a review)

**This is not optional polish.** It must be completed and tested before staging is provisioned.

- [ ] Separate the schema-owner and migration credentials from the **runtime** database role.
- [ ] The deployed runtime role is **not** a superuser, owns no schema objects, and has only the DML grants it needs (no `CREATE`, `ALTER`, `DROP`, `TRUNCATE` or `TRIGGER`).
- [ ] Verify on PostgreSQL 16 that the runtime role **cannot** disable, drop or replace the security triggers and functions (lifecycle, evidence, append-only, acting role, read-only legacy table). It can only use them.
- [ ] Review how `unibridge.actor_role` and `unibridge.audit_maintenance` could be forged by arbitrary SQL with the runtime credentials, and document the trust boundary: the triggers guard against application bugs, not against SQL-capable attackers.
- [ ] Decide what additional protection privileged trust-changing operations need. Options include a separate privileged role or `SECURITY DEFINER` functions for trust decisions, signed decision records, and alerting on trust changes outside the API.
- [ ] Keep the launch-gate checks for persistent authorization-setting defaults (D4a) passing in staging and production.
- [ ] **D4d test clock:** the custom settings `unibridge.test_clock` and `unibridge.deployed` are forgeable by any SQL-capable role; only the database-name check and privilege separation protect deployed data. Before staging:
  - [ ] deployed databases are not named like test databases (`*_test`, `*_test_*`, `*_e2e`);
  - [ ] the runtime role can't rename databases, `ALTER DATABASE/ROLE … SET`, or replace `unibridge_test_clock_allowed()` and the verification triggers;
  - [ ] deployed readiness and `check_production_data` pass (they check all of the above that a connection can see).

### Required before public verification is enabled: linearize confirmations with the switch and revocations (from the D4c review)

**Not optional.** D4c checks the verification switch and the domain's approval when a confirmation starts, but doesn't lock against concurrent changes. A confirmation already in progress when an administrator pauses verification, or revokes the domain or link, can still commit a trusted claim a few milliseconds later.

**Desired behavior:** every outcome must equal some serial order of the operations:
- **Pause first:** the confirmation is refused and no claim is created.
- **Revocation first:** the confirmation is refused (domain not accepted) and no trusted claim is created.
- **Confirmation first:** the claim is created, a later pause leaves it untouched, and a later revocation suspends it.

**Mechanism to implement and test:**
- [ ] The switch is one serialization point. Starting and confirming take a transaction-scoped *shared* advisory lock on a fixed key, then read the switch. A switch change takes the *exclusive* lock before writing.
- [ ] A confirmation re-checks domain and link approval **after** taking `FOR SHARE` locks on the domain and association rows. Revoke, retire and link revoke already take `FOR UPDATE`. Under READ COMMITTED the confirmation then waits for an in-flight revocation and sees its result.
- [ ] Concurrency tests on PostgreSQL 16 and 18 with two connections, covering each interleaving (pause vs confirm, revoke vs confirm, link revoke vs confirm, retire vs confirm), asserting the serial outcomes above.
- [ ] A launch-gate check that verification starts paused in a fresh staging or production environment until this is done.


- [ ] D1 to D5 are merged and pass CI on GitHub Actions. CI has **not run yet** (B-7).
- [ ] `python -m app.scripts.check_production_data` exits 0 against production and staging, and the readiness probe is 200 there.
- [ ] Demo seeding is refused in staging and production. D1 tests cover this; repeat the check in the real environments.
- [ ] The directory is imported from a named, final IPEDS release, with its checksum recorded.
- [ ] Counts are reconciled, and the 50-institution spot check passed with no mismatches.
- [ ] Every approved domain has qualifying evidence, and no `legacy` domain exists in production.
- [ ] Domain coverage meets the target set after the D3 dry run (PD-9).
- [ ] Verification email is delivered to a sample of real school domains (B-5).
- [ ] Legal review covers the factual use of institution names and the data-source attribution (B-4). No logos are used.
- [ ] The privacy policy describes what verification stores: the domain, a keyed hash and dates.
- [ ] The rollback drill has been completed in staging.

## 9. Decisions

### Approved 2026-11-28

| # | Decision |
| --- | --- |
| PD-1 | Active, degree-granting institutions in the 50 states, D.C. and U.S. territories, public and private, **including community colleges**. Non-degree-granting technical institutions are a possible later expansion. |
| PD-2 | **Modified.** IPEDS website domains are imported only as `discovered` candidates, and nothing becomes trusted automatically. A five-state lifecycle applies: discovered, pending review, approved, retired, revoked. Approval needs documented evidence that the institution issues addresses at the domain. Once a domain is approved, eligible members verify automatically with secure codes. |
| PD-3 | Shared district and system domains only after explicit review. One domain can serve several institutions, without implying that a specific campus was verified. |
| PD-4 | **Modified.** Normal retirement keeps historical records. Revocation for security or a wrong association suspends the badges of affected verifications and puts each one under review. |
| PD-5 | IPEDS completions and programme data is a later, optional batch (D6). |
| PD-6 | Public summaries use imported factual fields only. No invented prose or claims. |
| PD-7 | Production courses start empty unless an independently verified source becomes available. |
| PD-8 | Launch is blocked if fictional or demo university, student, Q&A or activity data exists in production. Demo seed scripts can't run against staging or production. *(Implemented in D1.)* |
| PD-9 | The domain-coverage target is set after reviewing real import results. |
| PD-10 | Controlled, staff-run imports of official releases. |
| PD-11 | Genuine IPEDS rows in isolated test fixtures. Fictional test people and interactions stay isolated from production. |
| PD-12 | A separate staging environment is required before launch. |

### Approved 2026-11-28 (after D1)

| # | Decision |
| --- | --- |
| PD-13 | A shared district or system domain verifies the district or system **mailbox**, not a specific campus. Campus selection stays self-reported unless additional evidence validates it. Shared-scope verifications don't count toward a single campus's email-verified count or its "verified only" filter. |
| PD-14 | Approval requires documented evidence of institutional email use: official student IT documentation, or confirmation from an authorized institutional representative. Website matching, `.edu` registration and DNS information **alone are insufficient**. |
| PD-15 | Existing domain and verification records are preserved during migration, but unreviewed domain associations are **not automatically trusted in production**. Historical verification events are kept separate from currently trusted institutional claims, and existing accounts move over safely. This is defined in the D2 proposal. |

### Additional design requirements (2026-11-28)

- Track provenance and approval state for every production institution.
- Validate the source before an institution is published in production.
- Keep verified control of an institutional email separate from self-reported campus enrollment.
- Provide a safe migration path for existing university-domain records.
- Add independent database-target safeguards for the visual-review scripts that write directly through SQL.
- Keep current development and E2E behaviour.

## Not in this plan

- Logos and photos.
- Non-U.S. institutions.
- SSO or SAML verification with institutions.
- Document-based verification (student IDs, transcripts). We won't collect these.
- Any change to privacy, connection or messaging rules.
