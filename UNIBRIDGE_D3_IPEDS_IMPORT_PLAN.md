# UniBridge · D3 plan: importing authoritative IPEDS institution records

Prepared 2026-11-28 on `redesign`, after D2 (`44788d7`). **Approved, implemented and committed 2026-11-28** (decisions in §13, outcome at the end). It builds on the D2 schema (`UNIBRIDGE_D2_SCHEMA_PROPOSAL.md`) and decisions PD-1 to PD-15 (`UNIBRIDGE_PRODUCTION_DATA_AND_VERIFICATION_PLAN.md`).

**Goal:** a staff-run, reviewable, reversible import of the official U.S. Department of Education directory of postsecondary institutions. It publishes real colleges and universities, including community colleges, with full provenance. It never approves an email domain, and never writes a fictional record.

---

## 1. Source acquisition and validation

**Source:** IPEDS "Institutional Characteristics — Directory information" (`HD<year>`), from the NCES IPEDS Data Center's complete data files. Each release is a ZIP holding the CSV plus a data dictionary.

The exact download URL, file names and column list are **confirmed against the release's own dictionary when we acquire it**, never assumed from this plan.

**Release choice:** the most recent **final** release, which NCES marks as revised (`_rv` files) once final; provisional only if approved (D3-3).

**Acquisition procedure** (documented in the runbook; done by a person, not by the application):
1. Download the ZIP over HTTPS from nces.ed.gov into a working directory outside the repository.
2. Record the source URL, the download date, the file names and the **SHA-256** of the ZIP and of the CSV. NCES doesn't publish checksums, so a second person downloads independently and the checksums must match.
3. Keep the original ZIP in the project's evidence storage (not git) for as long as the run is in the database.

**Validation by the importer, before anything is written:**
- **Size and encoding:**
  - the file is under 50 MB;
  - IPEDS files have historically been Windows-1252 or Latin-1, so the encoding is detected and recorded;
  - any undecodable byte stops the run.
- **Header:** every required column is present, with a clear error naming any that's missing.
  - **Required:** `UNITID`, `INSTNM`, `IALIAS`, `CITY`, `STABBR`, `WEBADDR`, `OPEID`, `SECTOR`, `ICLEVEL`, `CONTROL`, `DEGGRANT`, `CYACTIVE`, `CLOSEDAT`, `NEWID`, `DEATHYR`, `F1SYSTYP`, `F1SYSNAM`, `F1SYSCOD`.
  - **Optional, if present:** `ACT`, `HBCU`, `TRIBAL`, `C21BASIC`.
- **Rows:**
  - `UNITID` is a positive integer and unique within the file;
  - names are non-empty and at most 200 characters after trimming;
  - `STABBR` is a known U.S. state, D.C. or territory code;
  - coded fields hold only dictionary values, with IPEDS's `-1`, `-2` and `-3` meaning not reported or not applicable;
  - `OPEID` is 6 to 8 digits.

  Invalid rows are **reported, never guessed at**. A run with any invalid in-scope row stops unless the staff member passes `--skip-invalid`, and the skipped rows are listed in the report.
- **Website (`WEBADDR`):** parsed as a host, optionally with a path.
  - It is stored as `https://<host>` only if it's a syntactically valid public host name.
  - IP addresses, `localhost`, `javascript:`, `data:` and anything with credentials or a port are never stored.
  - The university page shows this link, so this is a security check, not just tidiness.

---

## 2. Scope (PD-1)

**Included:**
- active (`CYACTIVE = 1`, not closed);
- degree-granting (`DEGGRANT = 1`);
- in the 50 states, D.C. and the U.S. territories;
- every sector, public and private, 2-year and 4-year: `ICLEVEL` 1 or 2, plus level-3 institutions that grant degrees.

**Reported, but not imported:**
- non-degree-granting institutions (a possible later expansion);
- administrative system offices (`SECTOR = 0`);
- out-of-scope locations.

**Decision D3-1:** whether "territories" includes the freely associated states (`FM`, `MH`, `PW`), which IPEDS lists but which aren't U.S. territories.

The dry run reports exact counts. This plan doesn't estimate them.

---

## 3. Stable UNITID matching

- **`ipeds_unitid` is the only match key.**
  - It is unique (D2 constraint), and a row's UNITID never changes once set.
  - Names, cities and slugs are never used to match.
- **New UNITID:** insert a `draft` institution with:
  - `data_source = official`;
  - `source_release`, `source_imported_at` and `import_run_id`;
  - `publication_status = draft`, inactive.
- **Known UNITID:** compare each field the importer owns, and record changed ones in `directory_import_changes` with their previous values.
  - **Fields the importer owns:** name, aliases, city, state, website, level, control, degree-granting, OPEID, group, operating status, closed date, merged-into.
  - **Fields it never changes:** `overview`, `logo_url`, `slug`, `is_active` (publication is a separate step, §6), and anything staff set by hand.
- **Existing records without a UNITID** (demo in development, `admin` or `user_submitted`):
  - never merged automatically;
  - a probable match on normalized name plus state is **reported** as "possible duplicate";
  - staff link it explicitly with `link --university <id> --unitid <n>`, which is recorded as a change and checks that the target has no UNITID.
  - In production these records shouldn't exist anyway (the D1 gate).
- **Slugs:** created once, from the name, for example `the-university-of-texas-at-dallas`.
  - On a collision, the state is added, then the city, then the UNITID.
  - A slug never changes afterwards, so links keep working.
  - The slug rule is decision D3-5.

---

## 4. Community colleges, systems and districts

- **Institutions vs groups:**
  - every UNITID is an institution, including each college of a community-college district that IPEDS lists separately;
  - systems and districts become `institution_groups` (kind `system` or `district`), keyed by `F1SYSCOD`, named from `F1SYSNAM`, with `F1SYSTYP = 1`;
  - colleges link to their group through `group_id`;
  - a group is **never** listed as an institution.
- **Kind:** IPEDS doesn't separate "system" from "district". It's derived as `district` when every member is a public 2-year institution, otherwise `system`, and staff can change it (decision D3-2).
- **Branch campuses:** IPEDS lists only campuses that report separately. A campus that reports under its parent has no UNITID and doesn't appear. The directory states this rather than inventing campus records (decision D3-4).
- **Copy:** the directory says "colleges and universities" (D5), and two-year colleges are labelled "Community college" or "2-year college" from `ICLEVEL` and `SECTOR`, never guessed from the name.

---

## 5. Closures, mergers and name changes

| Change in the file | What the importer does | What members see |
|---|---|---|
| Closed (`CYACTIVE ≠ 1`, `CLOSEDAT` or `DEATHYR` set) | `operating_status = closed`, `closed_on` set (the year end when only the year is known, flagged), and withdrawn from active listing if published. **Never deleted.** | Affiliations stay attached and readable on profiles ("closed in 2025"). The school isn't listed in search, and no new affiliations can be added. |
| Merged (`NEWID` names another UNITID) | `operating_status = merged`, `merged_into_id` set once the successor exists (in the same run or already). Otherwise reported as "successor not found" and left open. | The page links to the successor. Affiliations stay, and are **not** moved automatically: a member chooses, because their relationship was with the old institution. |
| Renamed (same UNITID, new `INSTNM`) | `name` updated and the old name added to `aliases`, so search still finds it. The slug is unchanged. | The new name, and the old name still searchable. |
| Reopened or restored | `operating_status = open`, with a recorded change. Republication is staff's decision. | Unchanged until republished. |
| Missing from the new release | **Nothing changes automatically.** It's reported as "not in this release" for staff review, because absence isn't proof of closure. | Unchanged. |

Every one of these is a recorded change with previous values, so rollback restores it exactly.

---

## 6. Provenance and publication approval

- **Import and publication are separate steps.** `apply` writes drafts and updates; `publish` makes institutions visible.
- **Source validation:**
  - per release, a staff member reviews the dry-run report and a random sample;
  - the sample is 50 institutions with at least 15 community colleges, each checked against College Navigator;
  - the result is recorded with `validate --run <id> --sample-report <file>`;
  - that sets `source_validated_at`, `source_validated_by_id` and `source_release` on the run's institutions in one audited transaction. The D2 constraint requires these fields before an official record can be published.
- **`publish --run <id>`:**
  - publishes the run's validated, open, in-scope drafts: `publication_status = published`, `is_active = true`;
  - it uses the D2 publication rules, which never publish demo or member-suggested records in staging or production;
  - everything is audited (`university.published`), with counts in the run.
- **Overview text (PD-6):** generated only from imported fields, for example "Public 2-year college in Mesa, Arizona" or "Private non-profit 4-year university in Houston, Texas".
  - It is never written by hand and never carries claims.
  - It is labelled with the source release.
  - It is stored as a derived value and regenerated on every import.
- **Attribution:** each page shows "Source: U.S. Department of Education, IPEDS *release*", with a link to the NCES release page (`source_url`).

---

## 7. Idempotency and rollback

- **Checksum gate (D2):** the same file can be applied once. A re-run of the same release, with the same checksum, after a rollback is allowed and produces the same result.
- **Dry run first, always:**
  - `dry-run` writes a `dry_run` run with the full report and **no other rows**;
  - `apply --from-dry-run <id>` refuses unless the file's checksum matches the dry run's and nothing relevant changed since.
- **One transaction per apply,** with a statement timeout sized from the dry run. A failure leaves nothing applied and records a `failed` run.
- **Older releases:** `--allow-older` is needed to apply a release older than the last one applied.
- **Rollback (`rollback --run <id>`),** in one transaction, refused if a later applied run changed the same rows (roll that one back first):
  - updated rows get their previous values back;
  - inserted institutions with no affiliations, saved items, questions or other references are withdrawn (`publication_status = withdrawn`, inactive), **never deleted**. Referenced ones stay, withdrawn, for review;
  - groups created by the run are unlinked;
  - domains the run only discovered are dismissed (D3-6), and none can have been approved by the run;
  - the run is marked `rolled_back`, with who and when.
- **Running against a deployed database** needs `--apply` and typing the release name to confirm, and prints the target host and database name with the password hidden. A database whose name looks like a development or demo one is refused (the inverse of the D1 guard).
- **Who can run it:** only an existing administrator, given as `--actor-email` and verified like `create_admin`. The CLI never creates accounts or prints credentials.

---

## 8. Dry-run reporting and coverage counts

The report is written as JSON (stored on the run) and as a readable summary:
- **File:** release, file names, checksums, encoding, total rows.
- **Scope:** in scope and excluded, with each reason counted (non-degree, inactive or closed, system office, out of scope, invalid).
- **Changes:** to insert, to update (counted per field), to close, to merge (and "successor not found"), renamed, reopened, unchanged, and "not in this release".
- **Breakdown:** by state or territory, level (4-year, 2-year, less than 2-year), control (public, private non-profit, private for-profit) and sector, with community colleges counted separately.
- **Groups:** systems and districts created or updated, and member counts.
- **Conflicts:**
  - duplicate UNITIDs;
  - slug collisions and how each was resolved;
  - possible duplicates of non-IPEDS records;
  - invalid website hosts;
  - a merge target outside scope.
- **Email-domain coverage (PD-9):**
  - discovered website hosts, of which `.edu` and non-`.edu`;
  - institutions with **at least one approved domain**, which is 0 on a first import by design;
  - pending candidates.

  This is the input for setting the coverage target. **No domain is approved by an import.**
- **Sample:** 50 random in-scope rows with their source values, for the validation step.

---

## 9. No automatic approval of student-email domains

- **Each website host becomes at most a `discovered` candidate:** `source = ipeds_website`, linked to the run, with a **proposed** association to its institution.
  - The importer can't create anything else: the D2 trigger refuses a new domain that isn't `discovered` or `pending_review`, and refuses any approval without evidence.
  - Consumer providers and public suffixes are skipped (D2 blocklist).
- **Shared website hosts:** a host used by several institutions, such as a district site, creates one candidate with proposed associations to each institution, plus a note.
  - Whether it is a shared mailbox domain is decided only in D4 review, with evidence.
- **Tests assert** that after an apply, `email_domains` contains no `approved` rows written by the run and every association it created is `proposed`.

---

## 10. Search performance at directory scale

- **Indexes already present:**
  - `search_vector` (GIN, including `aliases`);
  - trigram indexes on `name` and `short_name`;
  - `(country, state)`.
- **Added in D3:**
  - `(publication_status, institution_level, control)`, partial on published rows, for the D5 filters;
  - a trigram index on `aliases` if the measurements show alias search needs it.
- **Measurement before D3 is approved as done:**
  - load the dry-run data into a disposable database (not production);
  - run `EXPLAIN (ANALYZE, BUFFERS)` for typeahead, full-text search, state and level filters, and the default directory sort;
  - target: **p95 under 200 ms locally** for the API call, and no sequential scans on the hot paths.
- **Verified-member counts:** directory cards compute verified-member counts per page of results; this is checked to stay one query per page.
- **Pagination:** unchanged (offset with a cap). Keyset pagination is considered only if measurements need it.
- **Results:** in the D3 report, with the query plans attached.

---

## 11. No fictional production catalog records

- The importer writes only rows parsed from the official file, as `data_source = official`. It never writes majors, courses, people or activity (PD-5 and PD-7).
- The D1 gate still passes after an import, and is part of the D3 acceptance checks in staging.
- **Test fixtures (PD-11):**
  - a small extract of **genuine rows** from the acquired release, committed under `backend/tests/fixtures/ipeds/` with the release name, source URL and checksum of the original file;
  - covering a 4-year public university, a community college in a district, a private non-profit, a for-profit, a closed and a merged institution, a renamed one, a territory, and a non-`.edu` website;
  - fictional people are never added to these fixtures.
- The E2E and visual-review databases keep their demo data, isolated as today.

---

## 12. Batches inside D3

| Step | Content | Tests |
|---|---|---|
| D3a | File validation, parsing, scope rules, dry-run report (no writes besides the dry-run row) | Header and row validation, encodings, website sanitization, scope counts, the report on the real-row fixture |
| D3b | Apply with UNITID matching, groups, closures, mergers and renames, discovered domains; rollback | Idempotency, the checksum gate, every change type, no deletions, no approvals, rollback exactness, refusal when a later run changed the same rows |
| D3c | `link`, `validate` and `publish`, derived overview, attribution, search indexes and measurement | Publication rules (including deployed environments), the audit trail, performance plans |

Each step is one commit with tests. Nothing runs against staging until D7.

---

## 13. Decisions (approved 2026-11-28)

| # | Decision |
|---|---|
| D3-1 | **Approved.** Active, degree-granting institutions in the 50 states, D.C. and the U.S. territories. The Federated States of Micronesia (FM), the Marshall Islands (MH) and Palau (PW) are **excluded** from the launch scope, and are reported explicitly as excluded. |
| D3-2 | **Modified.** No assumption that a public two-year group is a district. Groups come only from explicit IPEDS system identifiers (`F1SYSTYP`, `F1SYSCOD`, `F1SYSNAM`). A group's kind is `system` unless a staff member records it as a district. Where the source only *suggests* a district relationship, it is reported as a **candidate for staff review**. No parent-child relationship or campus is invented. |
| D3-3 | **Approved.** The latest officially available **final** IPEDS directory release. The exact file, release year, final or provisional status, URL and SHA-256 are confirmed from the official NCES pages. The newest provisional release is never assumed to be final. |
| D3-4 | **Approved.** No branch-campus records are invented. A UNITID can be a reporting institution with several locations, and that distinction is kept ("may report for several locations"). |
| D3-5 | **Approved with rules.** A new institution's slug is deterministic and permanent: normalized name plus UNITID (for example `university-of-example-123456`). Slugs are unique, existing slugs never change automatically, a rename keeps the URL and adds the old name to the searchable aliases, existing UniBridge slugs stay intact, and nothing is matched or merged by name alone. |
| D3-6 | **Approved.** `discovered → rejected`, with an audited reason, through a narrowly scoped migration. A rollback dismisses only domain candidates owned exclusively by the reverted import (discovered by it, still `discovered`, with no evidence, no other association and no member request). It never rejects, revokes or modifies an independently approved or reviewed domain or association. |
| D3-7 | **Approved.** Official HBCU and tribal-college indicators are stored with their source year. Missing and not-applicable values are explicit (`unknown`), never inferred. |
| D3-8 | **Approved.** A staff-only CLI. No public upload endpoint or admin import screen in D3. |

---

## D3 outcome (approved 2026-11-28)

**Source** (confirmed on the official NCES pages):
- **Release:** IPEDS HD2023, the 2023-24 directory, "updated January 2026". NCES lists Institutional Characteristics *final* releases for 2008-09 to 2023-24. HD2025 (2025-26) is provisional, and HD2024 has no final release listed, so neither is used (D3-3).
- **Download:** `https://nces.ed.gov/ipeds/complete-data-files/HD2023.zip`, which is the link the listing points to.
- **Checksums:**
  - ZIP SHA-256 `7865dec01a81ec0550aba7d862a49983de8bce45a603aee45af36e6c9692110b`, the same on two independent downloads;
  - `hd2023.csv` SHA-256 `2abdc272f96708e87a7c0a59b01d79855b1ef1ccdd155d861467b88505fa933d`.
- **Warning:** the older path `/ipeds/datacenter/data/HD2023.zip` serves a **different, earlier build** (September 2025). Use only the linked path.

**Full-file dry run** (disposable database):

| Measure | Count |
|---|---|
| Raw records | 6,163 |
| Valid | 6,163 |
| In scope | 4,016 |
| Excluded | 2,147 |

Excluded:
- 1,948 not degree-granting;
- 95 closed, combined or inactive;
- 71 administrative units;
- 29 child campuses;
- 4 in the freely associated states (FM 1, MH 2, PW 1).

In scope:
- **by sector:**

  | Sector | 4-year | 2-year |
  |---|---|---|
  | Public | 818 | 793 (community colleges) |
  | Private non-profit | 1,618 | 84 |
  | Private for-profit | 326 | 377 |

- 102 HBCUs and 35 tribal colleges;
- territories: PR 80, GU 3, AS 1, MP 1, VI 1.

Also:
- **groups:** 280 IPEDS organizations covering 1,537 in-scope members, of which 7 are district candidates for review;
- **conflicts:** 0;
- **email-domain candidates:** 3,576 hosts (3,427 `.edu`, 122 shared by several institutions), with **0 approved**.

**Real-data findings, now handled:**
- `CLOSEDAT = 00/00/0000` means an unknown date.
- Closure dates are written `mm/dd/yyyy`, not the dictionary's stated `mmddyyyy`.
- Website fragments can contain free text.
- `ACT = M` (closed this year) has `CYACTIVE = 1`, so it is treated as closed.

> **Source, not live data.** The directory imported in testing is the **IPEDS HD2023 release** (2023-24), as published by NCES. It is not live institutional data: names, websites and statuses are as each institution reported them for 2023-24.

> **Source validation: NOT COMPLETED.** The required check of 50 institutions (at least 15 community colleges) against College Navigator **has not been done**. The disposable-database tests used a placeholder sample report, which is **test evidence only and must not authorize production publication**. A person must complete the check in D7, on staging, before any official record is published there or in production.

**Import, rollback and idempotency** (disposable databases, PostgreSQL 18 and 16):
- **Apply:** 4,016 drafts created in 12.5 s; 280 groups; 3,576 discovered domains; 4,016 proposed links; 0 approved.
- **Same file twice:**
  - a second apply is refused;
  - a fresh dry run shows 0 new, 0 updated and 4,016 unchanged;
  - the rows are byte-identical.
- **Rollback in 9.5 s,** with independent data present (an affiliation, a saved institution, and a staff-approved domain and link with evidence):
  - 4,016 institutions withdrawn, none deleted;
  - 280 groups removed;
  - 3,575 candidates dismissed;
  - the independent data untouched.
- **Re-import after rollback:** the same 4,016 records come back as drafts, with no duplicates.
- **Migration 0010:** its downgrade is refused while imported details exist.
- **Launch gate (D1):** passes after the import.

**Search** (full directory published; in-process API calls, 60 runs each):

| Query | p95 |
|---|---|
| Default list | 11.1 ms |
| Typeahead and full text | 10.8–17.0 ms |
| State filters | 16.8–17.0 ms |
| Sort by email-verified members | 15.4 ms |
| Deep page (offset 4,000) | 30.6 ms |

The target was under 200 ms. Full-text search uses the GIN index. The other paths are sequential scans the planner chose at this size, each under 3 ms. No extra trigram index is needed.

**Tests:**

| Check | Result |
|---|---|
| pytest, PostgreSQL 18 | 622/622, including 42 importer tests on 29 genuine HD2023 rows |
| pytest, PostgreSQL 16 | 622/622 |
| Ruff | clean |
| Vitest | 233/233 |
| Lint and TypeScript | clean |
| Chrome E2E | 85/85 |
| Firefox and phone E2E | 30/30 |

The API contract is unchanged (an OpenAPI snapshot test).

**Organizations (D3-2).** The 280 groups stay **neutral** (`organization`):
- none is labelled a district because its members are public two-year institutions;
- the 7 name-based district suggestions are kept for staff review;
- no parent-child relationships are created.

**Rediscovering dismissed candidates: moved to D4.**
- Today a re-import leaves a candidate that a rollback dismissed as `rejected`.
- Doing this safely needs:
  - new transitions `rejected → discovered` (domain) and `removed → proposed` (link);
  - a durable marker that the dismissal was automatic and caused only by rollback of the domain's original import;
  - trigger changes, so that rediscovery is refused after any staff review, rejection, revocation or independent evidence.
- That is a change to D2's security triggers, so it is specified in the D4 plan rather than added to D3. A staff decision is never overridden by an import.
