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
| Majors / programs offered per institution | Not imported; none published | IPEDS Completions (CIP codes) is a separate dataset, not in scope; or the institution's own catalog |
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

Search-quality observations (product tuning, not defects; not changed during the freeze):
"MIT" doesn't rank the Massachusetts Institute of Technology first (aliases aren't weighted);
"university of texas" ranks other Texas institutions above UT campuses; "texas a&m" ranks
satellite campuses above the main campus.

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
