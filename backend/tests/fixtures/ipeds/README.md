# IPEDS test fixture (PD-11)

`hd2023.csv` holds **29 genuine rows, copied verbatim** (all 74 columns, unmodified) from the
official NCES IPEDS directory file. They were chosen to cover the importer's cases: a public
4-year HBCU, a private non-profit, members of two community-college districts and of a university
system (and its system office), for-profit 4-year and 2-year institutions, a tribal college,
Puerto Rico and Guam, all of the freely associated states (FM, MH, PW), a non-degree
institution, a child campus, a closure, a closure with an unknown date, a merger and its
successor, websites with fragments and free text, aliases with separators, and two institutions
sharing one website host.

| | |
|---|---|
| Release | IPEDS Institutional Characteristics, Directory information, 2023-24 (HD2023), final (NCES lists Institutional Characteristics final releases for 2008-09 to 2023-24; this file is marked "updated January 2026") |
| Source page | https://nces.ed.gov/ipeds/datacenter/DataFiles.aspx |
| Download | https://nces.ed.gov/ipeds/complete-data-files/HD2023.zip (downloaded 2026-11-28, twice, identical) |
| HD2023.zip SHA-256 | `7865dec01a81ec0550aba7d862a49983de8bce45a603aee45af36e6c9692110b` |
| hd2023.csv SHA-256 (inside the zip) | `2abdc272f96708e87a7c0a59b01d79855b1ef1ccdd155d861467b88505fa933d` |
| Dictionary | https://nces.ed.gov/ipeds/complete-data-files/HD2023_Dict.zip, SHA-256 `11ec52daa38e39fd78bc0f2c18e8232b3c92e1ac0fdef7bed3f06391424c79c5` |

The file is UTF-8 here (the original has a byte-order mark). Tests that simulate a *later*
release (renames, closures, mergers) derive a modified copy in a temporary directory at test
time; this fixture itself is never edited. No fictional people or activity are ever added here.
