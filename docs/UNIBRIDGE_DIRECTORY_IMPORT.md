# UniBridge Directory Import (official IPEDS data)

How the university directory is filled with official U.S. data, what that data does and doesn't
contain, and the results of a full local rehearsal on 2026-12-07. Design background (decisions
D3-1 to D3-8) lives in the local design notes; this document is the operating procedure.

## 1. Source

| | |
| --- | --- |
| Publisher | National Center for Education Statistics (NCES), U.S. Department of Education |
| Dataset | IPEDS "Institutional Characteristics: Directory information" (HD) complete data file |
| Release in use | **HD2023** (the 2023-24 directory), **final** |
| Download | `https://nces.ed.gov/ipeds/complete-data-files/HD2023.zip` (the link the NCES listing points to; the older `/ipeds/datacenter/data/HD2023.zip` path serves an earlier build) |
| Integrity | ZIP SHA-256 `7865dec01a81ec0550aba7d862a49983de8bce45a603aee45af36e6c9692110b`; `hd2023.csv` SHA-256 `2abdc272f96708e87a7c0a59b01d79855b1ef1ccdd155d861467b88505fa933d`. Identical on the original two independent downloads and on the download of 2026-12-07 (server `Last-Modified: Mon, 09 Feb 2026`) |
| Why not newer | NCES lists collection year 2023-24 as **Final** and 2024-25 as **Provisional** (IPEDS Access database listing, `nces.ed.gov/ipeds/use-the-data/download-access-database`, read 2026-12-07). A provisional release is never imported as final (decision D3-3). Re-check before each import |

NCES doesn't publish checksums: whoever imports downloads the file, a second person downloads it
independently, and the two SHA-256 values must match before the import.

## 2. What IPEDS provides, and what it doesn't

**Imported from IPEDS HD** (columns `UNITID INSTNM IALIAS CITY STABBR WEBADDR OPEID ICLEVEL
CONTROL SECTOR DEGGRANT CYACTIVE CLOSEDAT DEATHYR NEWID HBCU TRIBAL F1SYSCOD F1SYSNAM F1SYSTYP`):

- name, aliases (and former names across releases), city, state, website;
- IPEDS UNITID and OPEID identifiers;
- level (four-year, two-year), control (public, private nonprofit, private for-profit),
  degree-granting status;
- operating status: open, closed (with date), merged into another institution;
- HBCU and tribal-college designations (with the designation year);
- system or district (as institution groups);
- a one-line factual overview built only from the fields above
  (e.g. "Public 4-year institution in Arlington, Texas.").

**Not in IPEDS HD, and never invented.** Each needs its own authoritative source before it is
shown:

| Data | Status | Where it could come from |
| --- | --- | --- |
| Majors / programs offered per institution | Not imported; none published. University pages say "No majors listed yet" | IPEDS Completions (CIP codes, §3.3), pending a decision; or the institution's own catalog |
| Courses | Not imported; none published | The institution's own course catalog only |
| School email domains | **Candidates only** (from the website host); never approved by an import | Staff review with institution-authored evidence (§5) |
| Logos, photos, rankings, costs, admission rates | Not shown | Out of scope (logos aren't used at all) |

## 3. Local rehearsal (2026-12-07)

An isolated database (`unibridge_directory_rc`), bootstrapped like production (`database.sql`,
migrations to 0020, reference lists only via `seed --taxonomy-only`, no demo data), with a
fictional administrator as the recorded actor:

| Step | Result |
| --- | --- |
| Dry run | 6,163 records read, **0 invalid, 0 conflicts**; **4,016 in scope**; 2,147 excluded with a reason each: 1,948 not degree-granting, 95 closed/combined/inactive, 71 administrative units, 29 child campuses reported with their main campus, 4 in the freely associated states (outside the launch scope) |
| In scope | 2,762 four-year, 1,254 two-year (793 public community colleges); 102 HBCUs, 35 tribal colleges; 280 systems/districts (7 district candidates for staff review) |
| Apply | 4,016 inserted as **drafts** in 58 s; 3,576 email-domain candidates discovered, **0 approved** |
| Duplicates | 0 duplicate UNITIDs, 0 duplicate slugs |
| Completeness | name, city, state, website, level and control present for all 4,016; OPEID missing for 25 |
| Idempotency | A second dry run of the same file: **0 new, 0 updated, 4,016 unchanged** |
| Review gate | `validate` and `publish` refused: "50 sampled institutions have no reviewer decision yet". Nothing published, nothing visible to members |
| Database guards | An active institution must be published, and an official published one must be validated (check constraints); even the schema owner can't skip review |
| Search (real data, read-only) | Name, short-name and full-text matching over 4,016 records answered in ≤ 43 ms per query; state filter accepts "Texas" and "TX" (244 each); level, control and HBCU filters correct |
| Sample check | The 50 sampled institutions against **College Scorecard** (U.S. Department of Education API): **43 match**, 6 with one differing field (1 alias, 1 type, 2 websites, 1 operating status, 1 location; no name differs), 1 not found in Scorecard. Expected between two snapshots; each needs a reviewer decision. The College Navigator source stalled (its server didn't answer automated requests), so use Scorecard (`--source scorecard`, an api.data.gov key) |
| Example | The University of Texas at Arlington: UNITID 228769, Arlington, TX, `https://www.uta.edu`, four-year public, draft |

Search-quality observations: "university of texas" ranks other Texas institutions above UT
campuses; "texas a&m" ranks satellite campuses above the main campus (product tuning, not changed
during the freeze). Fixed on 2026-12-09: an exact official alias ("MIT", "FSC") now ranks its
institution first (it was 14th, on page 2); an exact name still ranks above another institution's
identical alias.

### 3.1 Full publication rehearsal (2026-12-09)

A fresh disposable PostgreSQL 18 database, bootstrapped like production (`roles.sql`,
`database.sql`, migrations as `unibridge_migrator`, marked **deployed**, `seed --taxonomy-only`,
each service logged in as its own role) with the public API, staff API, email worker (real SMTP to
a local capture server) and web tier. Two fictional administrators, registered and confirmed by
email, enrolled with passkeys, did every step through the staff service via the web origin:

| Step | Result |
| --- | --- |
| Release check | NCES listing re-read 2026-12-09: 2023-24 **Final** (March 2026), 2024-25 **Provisional** (March 2026). HD2023 is still the newest final release; the 2026-12-09 download matched the SHA-256 in §1 |
| Dry run, apply | 4,016 drafts, 280 groups, 3,576 domain candidates, 0 domains approved, 0 published |
| Validate before review | Refused (409 `review_incomplete`, 50 undecided) |
| Sample check | 43 match, 5 discrepancies, 2 not in College Scorecard. Every one explained (below); 50 of 50 decided "accept" with the explanation as the note |
| Validate, preview, publish | 4,016 validated; preview: 4,016 would publish, 0 blocked, 0 held; **4,016 published** |
| Public reach | Signed out, through the web origin: total 4,016; paging (100 per page) reaches 4,016 distinct institutions; the directory page reads "4016 universities", 12 per page |
| Searchability | Each of the 4,016 searched by its own name: all found; 3,974 ranked first, the other 42 on the first page (shared or near-identical names) |
| Filters | `state=TX` and `state=Texas` both 244 (equal to the database count); level and control combine correctly |

The seven sample-check differences, checked against the official HD2024 file (provisional,
`HD2024.zip` SHA-256 `b03acd261382fc92fe793aecac084820eec7a0e543dc9541c271b55d712331d3`), which
College Scorecard already reflects:

| UNITID | Institution | Difference | Explanation |
| --- | --- | --- | --- |
| 141802 | Kauai Community College | alias KCC vs KauCC | HD2024 alias; nothing else differs |
| 141990 | Windward Community College | alias WCC vs WinCC | HD2024 alias |
| 210304 | Warner Pacific University | Scorecard alias "Warner Pacific College ADP" | Alias only |
| 498076 | Galen Health Institutes-Sarasota | Scorecard alias "Galen College of Nursing" | HD2024 alias |
| 420398 | Northwest Vista College | HD2023 2-year; Scorecard 4-year | HD2024 reports bachelor's degrees (ICLEVEL 1, HLOFFER 5): a real change after HD2023. Correct for HD2023; the next final release updates it |
| 439394 | East West College of Natural Medicine | not in Scorecard | Graduate-only (INSTCAT 1, UGOFFER 2): outside Scorecard's undergraduate scope. Open in HD2023 and HD2024 |
| 486433 | Presidio Graduate School | not in Scorecard | Graduate-only, as above. Open in HD2023 and HD2024 |

The rehearsal of 2026-12-07 reported a different mix (6 discrepancies, 1 unavailable): Scorecard
changes between reads, so the decisions must be made from the report of the run being reviewed.

### 3.2 Coverage: what the 4,016 are

All open, degree-granting, Title IV institutions in IPEDS HD2023 in the 50 states, DC, Puerto
Rico (80), Guam (3), the U.S. Virgin Islands, American Samoa and the Northern Mariana Islands (1
each), 56 jurisdictions in all. 1,611 public, 1,702 private non-profit, 703 for-profit; 2,762
four-year, 1,254 two-year. Graduate-only institutions are included.

Not included, by design: 1,948 non-degree-granting institutions (certificate-only schools), 95
closed, combined or inactive, 71 administrative units, 29 child campuses that IPEDS reports with
their main campus (they appear as part of the parent), 4 in the freely associated states. Branch
campuses that report separately (e.g. Galen Health Institutes-Sarasota) are separate entries; a
multi-campus district that reports once (e.g. Tarrant County College District) is one entry.

So the 4,016 are **the whole intended scope** as defined (degree-granting U.S. institutions in
HD2023), not a sample. Caveats: it is a 2023-24 snapshot (closures, openings and level changes
since then arrive with the next final release); "4-year" follows IPEDS (an institution offering
any bachelor's degree, so Santa Monica College and Navarro College show as 4-year).

### 3.3 Majors and programs: an official source exists, not imported

The IPEDS Completions file (`C2023_A.zip`, SHA-256
`7319183cc51750c2ec39f2f419a54b16e26a81b464d5e407e1adf880e4fa3758`) lists, per institution, every
CIP program and award level with at least one completion in 2022-23. For example, UTA: 185
program/award-level combinations, 64 bachelor's programs; UT Austin 108 bachelor's; Morehouse 27;
Tarrant County College 0 bachelor's, 121 combinations in total. Using it would need an importer and a
reviewed crosswalk from CIP codes to UniBridge's 29 shared majors, which is new development and
is awaiting an owner decision. It wouldn't list new programs that have no graduates yet. No national
source lists courses.

## 4. Production procedure

Deployed databases refuse the development staff sessions the command-line importer uses, so in
staging and production every writing step happens in the staff tools, signed in with a passkey.

1. **Check the release** on the NCES pages (§1): the newest *final* HD release. Download it; a
   second person downloads it independently; compare SHA-256.
2. **Back up**: note the point-in-time recovery timestamp and take a logical backup (operations
   runbook §3).
3. **Import**: Admin → Directory → Imports → upload `hdYYYY.csv` with the release name
   (e.g. `HD2023`). Review the dry run (counts, exclusions, changes, conflicts). Apply.
4. **Sample check**: download the run's report, then
   `python -m app.scripts.import_ipeds report --run <id> --json > report.json` and
   `SCORECARD_API_KEY=<api.data.gov key> python -m app.scripts.ipeds_sample_check --source scorecard --report report.json --out sample-check.csv`
   (read-only: compares the 50 sampled institutions with College Scorecard in one request; a free
   key comes from api.data.gov/signup. The College Navigator source, the default, stalled in the
   rehearsal).
5. **Review**: in the run's review, record a decision for every sampled institution, attach the CSV
   as evidence, and resolve the district candidates. Then **Validate** and **Publish**.
6. **Verify**: re-run `python -m app.scripts.check_production_data` in each service's shell; spot-
   check a few universities on the public site.
7. **Roll back** if something is wrong: the run can be rolled back from its page (audited).

Repeat for each new final release; the import is idempotent and records closures, mergers and
renames.

## 5. School email domains after the import

The import proposes each institution's website host (e.g. `uta.edu`) as a *candidate* and links it
to the institution as *proposed*. Nothing is trusted: members can't verify at any domain until an
administrator approves the domain **and** its link to the institution. Student mail often lives on
a different domain from the website (UTA: `mavs.uta.edu`), which staff add by hand. The review
procedure and the UTA evidence are in `UNIBRIDGE_PILOT_DOMAIN_UTA.md`.
