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
| Programs per institution | Imported from IPEDS Completions (§3.3), reviewed before publication | Awards reported for one year, not current availability |
| Courses | Not imported; none published | Members add courses; moderators approve them (Admin → Courses) |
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

### 3.3 Academic programs (IPEDS Completions), imported 2026-12-09

**Source.** IPEDS Completions `C2023_A` (awards conferred July 2022 to June 2023), part of the
2023-24 collection that NCES lists as **Final** (2024-25 is Provisional). Archive
`https://nces.ed.gov/ipeds/complete-data-files/C2023_A.zip`, SHA-256
`7319183cc51750c2ec39f2f419a54b16e26a81b464d5e407e1adf880e4fa3758`. It holds `c2023_a.csv` and
NCES's revised `c2023_a_rv.csv` (168 more rows, 681 changed counts at 58 institutions); the
importer uses the revised file when present. Program names come from NCES's CIP 2020 list
(`CIPCode2020.csv`, SHA-256 `6cf0882c…6b2657`, bundled as `backend/app/data/cip2020_titles.csv`).

**What a record means.** One row per institution (UNITID), 6-digit CIP 2020 program and award
level (IPEDS AWLEVEL), with first- and second-major award counts. A row means the institution
**reported** awards in that program and level for that year; 62,252 rows report zero awards
(institution-reported zeros, flag `R`, never imputed). It is **not** evidence that the program
admits students today, and programs too new to have graduates are missing. The university page
says so, shows the award year and source, and uses CIP titles (not the institution's wording).

**Mapping to UniBridge.**

| UniBridge | From the data |
| --- | --- |
| `university_programs` (new, migration 0021) | Every program row, with CIP code, CIP title, award level, award counts, release, award year and import run |
| Undergraduate / graduate | Award levels 20, 21, 2, 3, 4, 5 are undergraduate (certificates, associate's, bachelor's); 6, 7, 8, 17, 18, 19 graduate |
| `university_majors` (existing; `data_source = official`) | Rebuilt at publication from published associate's and bachelor's programs through a reviewed CIP→major crosswalk (`app/services/program_majors.py`): 28 of the 29 majors are mapped by exact codes or 4-digit series; "Arts and Technology" has no unambiguous CIP equivalent and isn't mapped. UT Austin and UT Dallas report Computer Science under 11.0101, which is why that code maps to Computer Science |
| Members' own majors (onboarding, profiles) | Unchanged: self-reported from the neutral list; never restricted to the institution's programs |

**The crosswalk (reviewed 2026-12-11).** Counts are directory institutions (HD2023 scope) with an
associate's or bachelor's program at those codes in C2023_A. The review removed four mappings that
would have put a different kind of program under a major's name: Accounting no longer includes
52.0302 Accounting Technology/Technician and Bookkeeping; Finance no longer includes 52.0803
Banking and Financial Support Services or 52.0809 Credit Management; Public Health no longer
includes 51.2205 Health/Medical Physics, 51.2211 Health Services Administration or 51.2213 Patient
Safety and Healthcare Quality; Architecture no longer includes 04.0200 Pre-Architecture Studies.
Computer Science includes 11.0101 because UT Austin, UT Dallas and others report their Computer
Science degrees under it; at associate's level that code also covers general computing degrees,
which the filter's wording ("associate's or bachelor's degrees reported") makes clear.

| Major | CIP 2020 codes (6-digit, or a whole 4-digit series) | Institutions linked (bachelor's / associate's only) |
| --- | --- | --- |
| Computer Science | 11.0101, 11.0701 | 1,663 (1,189 / 474) |
| Software Engineering | 14.0903 | 113 (104 / 9) |
| Computer Engineering | 14.0901, 14.0902, 14.0999 | 317 (306 / 11) |
| Electrical Engineering | 14.10xx (all) | 444 (394 / 50) |
| Mechanical Engineering | 14.19xx (all) | 437 (398 / 39) |
| Aerospace Engineering | 14.02xx (all) | 74 (74 / 0) |
| Civil Engineering | 14.08xx (all) | 324 (304 / 20) |
| Biomedical Engineering | 14.05xx (all) | 204 (195 / 9) |
| Data Science | 30.70xx (all) | 159 (143 / 16) |
| Mathematics | 27.01xx (all), 27.03xx (all) | 1,533 (1,255 / 278) |
| Physics | 40.08xx (all) | 949 (775 / 174) |
| Chemistry | 40.05xx (all) | 1,375 (1,158 / 217) |
| Biology | 26.0101 | 1,697 (1,363 / 334) |
| Neuroscience | 26.15xx (all) | 300 (298 / 2) |
| Psychology | 42.0101, 42.27xx (all) | 1,704 (1,425 / 279) |
| Economics | 45.06xx (all) | 905 (778 / 127) |
| Political Science | 45.10xx (all) | 1,296 (1,104 / 192) |
| Finance | 52.0801, 52.0804, 52.0806, 52.0807, 52.0808, 52.0810, 52.0899 | 761 (737 / 24) |
| Accounting | 52.0301, 52.0303, 52.0304, 52.0305, 52.0399 | 1,512 (1,160 / 352) |
| Business Administration | 52.0101, 52.0201 | 2,535 (1,623 / 912) |
| Marketing | 52.14xx (all) | 1,052 (848 / 204) |
| Nursing | 51.38xx (all) | 2,115 (1,233 / 882) |
| Kinesiology | 31.0505 | 802 (604 / 198) |
| Public Health | 51.2201, 51.2202, 51.2206, 51.2207, 51.2208, 51.2209, 51.2210, 51.2212, 51.2214, 51.2299 | 571 (489 / 82) |
| Architecture | 04.0201, 04.0202, 04.0299 | 113 (100 / 13) |
| Communication | 09.0100, 09.0101 | 1,127 (894 / 233) |
| English | 23.0101, 23.1404 | 1,518 (1,287 / 231) |
| History | 54.01xx (all) | 1,467 (1,252 / 215) |
| Arts and Technology | none | 0: no CIP 2020 code means this specific interdisciplinary major; the nearest codes (50.0102 Digital Arts, 50.0401 Design and Visual Communications, 11.0803 Computer Graphics) each describe something narrower or different, so mapping any of them would put unrelated programs under this name |

**Workflow** (same shape and safeguards as the directory; staff tools → Directory → Programs):
dry run (report only) → apply (background job, drafts) → review of a 30-institution stratified
sample (accept/hold, recorded in `directory_review_decisions`) → publish (fresh passkey step-up;
the publication preview's token must match) → withdraw if needed. The database refuses
publication without a decision for every sampled institution, publication of a held
institution's programs, edits to a reviewed row's official values, and any write outside an
administrator's staff session (`unibridge_program_guard`, `unibridge_program_publication_check`).
A newer release withdraws the same institutions' older rows; it never overwrites them. The same
release can't be applied twice; rollback deletes drafts only.

**Production-like rehearsal (2026-12-09).** Fresh PostgreSQL 18 database bootstrapped as in
production (deployed, separate role logins, taxonomy only), HD2023 published first, then the
official `C2023_A.zip` through the staff API via the web origin, by fictional administrators
with passkeys:

| Measure | Result |
| --- | --- |
| Rows read / total rows skipped / invalid | 303,460 / 20,582 (2-digit CIP totals) / **0** |
| Institutions in the file | 5,960: 4,001 matched to the directory, 1,959 not in it (outside the directory's scope: non-degree-granting, closed, administrative units, etc.) |
| Directory institutions with programs | **4,001 of 4,016**; 15 without (UConn's four regional campuses and Oregon State–Cascades report under their main campus; others reported no 2022-23 completions, e.g. The King's College and Chatfield College, which may have closed since) |
| Program records | **253,153**: 178,533 undergraduate, 74,620 graduate; 1,583 distinct CIP codes. Bachelor's 81,443 · associate's 45,418 · undergraduate certificates 51,672 · master's 42,371 · doctoral 14,797 · graduate certificates 17,452 |
| Duplicates | 0 (the unique key institution + CIP + level + release; duplicate file rows would be counted invalid) |
| Timing | Dry run 1.8 s; apply 13.7 s; publication 8.2 s; staff API memory 224 MiB after the import |
| Idempotency | Second dry run: 0 new, 0 changed, 253,153 unchanged. Second apply: refused (`import_already_applied`) |
| Review | 29 of 30 sampled institutions cross-checked against College Scorecard fields of study (4-digit CIP × credential): **every** program with awards that we show is listed there (Scorecard lists more because it pools years). Frontier Community College isn't in Scorecard (it reports under its district's OPEID): **held**, its 50 rows stay unpublished |
| Publication | 253,103 published at 4,000 institutions; 27,561 official major links (before the 2026-12-11 crosswalk review, which removed some technician and neighbouring codes) |
| Discovery | UTA page: 185 programs for 2022-23 with level filter and search; major filter: Computer Science 1,663 institutions (77 Texas four-year, including UTA, UT Dallas, UT Austin, Texas A&M); Nursing 2,114; Business Administration 2,535 |

**Spot checks against the institutions' own pages (2026-12-09).** Computer Science bachelor's:
UT Dallas (catalog.utdallas.edu), Texas A&M (catalog.tamu.edu), MIT (catalog.mit.edu, 6-3),
Stanford (bulletin.stanford.edu), Harvard (seas.harvard.edu), UTA (CSE department page): present
in both. Registered Nursing associate's: Tarrant County College and Dallas College program pages:
present in both. UT Austin's and Santa Monica College's catalog URLs tried were not found; not
verified. Representative counts: UTA 185 (64 bachelor's), UT Dallas 172, UT Austin 386, Texas A&M
493, MIT 122, Harvard 470 (197 with zero awards, including Extension School programs), Stanford
241, Tarrant County College 134, Santa Monica College 133 (1 bachelor's), Navarro College 74
(IPEDS lists it as 4-year, but it reported no bachelor's awards in 2022-23).

**Limitations to keep in mind.** One award year per release; programs without graduates are
absent; CIP titles are federal classifications, not program names; a CIP code can cover several
of an institution's programs (and the reverse); certificates include short workforce programs;
completions say nothing about admission, capacity or online availability. No national source
lists courses: courses come from members and are approved by moderators (`course_review`).

## 4. Production procedure (directory; programs follow with §4.1)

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

### 4.1 Programs, after the directory is published

1. On the NCES pages, check the newest **final** Completions release (`C<year>_A`, same
   collection year as the directory). Download the ZIP twice independently; compare SHA-256.
2. Back up (operations runbook §3).
3. Admin → Directory → Programs: upload `C<year>_A.zip` with the release name (`C2023_A`). Read
   the report (invalid rows, unmatched institutions, institutions without programs). Apply.
4. Review: for each sampled institution compare its program list with College Navigator
   ("Programs/Majors") or the institution's catalog; accept, or hold with a note.
5. Publish (passkey). Spot-check a few university pages and the major filter.
6. Next year: import the next final release the same way; it withdraws the older rows of the
   institutions it covers. To undo a publication, Withdraw (rows are kept).

## 5. School email domains after the import

The import proposes each institution's website host (e.g. `uta.edu`) as a *candidate* and links it
to the institution as *proposed*. Nothing is trusted: members can't verify at any domain until an
administrator approves the domain **and** its link to the institution. Student mail often lives on
a different domain from the website (UTA: `mavs.uta.edu`), which staff add by hand. The review
procedure and the UTA evidence are in `UNIBRIDGE_PILOT_DOMAIN_UTA.md`.
