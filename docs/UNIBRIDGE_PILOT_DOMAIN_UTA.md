# Pilot school-email domain: The University of Texas at Arlington

**Status: evidence prepared, nothing approved.** This is the packet an administrator reviews before
deciding. Approving is a human decision in the staff tools; no import, script or document approves
a domain.

## 1. What a verification means

A member verifies by receiving a one-time code or link at an address on an approved domain. That
proves they could read mail at that address on that day. It does **not** prove they are currently
enrolled, have graduated, or who they are. The badge says exactly that ("Verified mavs.uta.edu
email · <date>"), and verifications expire after a year (alumni keep a labelled past
verification).

## 2. The institution

| | |
| --- | --- |
| Name | The University of Texas at Arlington |
| IPEDS UNITID | 228769 (HD2023, final) |
| Location | Arlington, TX (`701 S. Nedderman Drive, Arlington, TX 76019`, per `https://www.uta.edu/`) |
| Website | `https://www.uta.edu` (IPEDS and the official homepage agree) |
| Directory state | Imported as a draft; must be validated and published first (directory import §4) |

## 3. Domain evidence (read 2026-12-07)

| Domain | Use | Evidence | Kind in the staff tools |
| --- | --- | --- | --- |
| **`mavs.uta.edu`** | **Student accounts** (proposed for the pilot) | UTA Office of Information Technology, "Email" service page, `https://oit.uta.edu/services/email/`: "Common types of email accounts are: … `john.doe@uta.edu` (faculty and staff) … `NetID@mavs.uta.edu` (student account)". Also: "Email is a service offered to all students, faculty and staff at the University of Texas at Arlington." | **Student IT documentation** (qualifying: institution-authored) |
| `uta.edu` | Faculty and staff | Same page (`john.doe@uta.edu (faculty and staff)`). Already proposed by the IPEDS import from the website address | Not proposed for the student pilot |

Supporting checks the reviewer should add on the day of review (non-qualifying, but they catch a
misread page): the domain's MX records (`dig +short MX mavs.uta.edu`) and that `uta.edu` is a
registered `.edu` domain (EDUCAUSE whois).

**Not established by any official page we could read** (the UTA knowledge-base articles linked
from the OIT pages, e.g. "Student MavMail FAQ", need a browser and weren't readable):
- when a student address is created (at application, admission or enrollment);
- what happens to it after graduation or leaving (kept, deactivated, after how long).

Ask UTA OIT, or read the MavMail FAQ in a browser, before approval and record the answer as an
extra evidence item. Until it is known, the badge's wording (an address on that day, not
enrollment) is the only claim UniBridge makes, and that wording is already correct.

## 4. Administrator workflow

Signed in at `/admin` with a passkey (moderators prepare; only administrators decide):

1. **Create the candidate from a request.** The staff tools create candidates only from member
   requests:
   - a team member with a UTA affiliation (Settings → Affiliations) enters their `@mavs.uta.edu`
     address; because the domain isn't approved, the page offers **Ask UniBridge to review this
     domain** (only the domain is sent, never the address);
   - a moderator opens Admin → Domains → **Requests**, finds `mavs.uta.edu` for the University of
     Texas at Arlington, and chooses **Start a candidate**. It is created as *discovered*, linked
     to UTA as *proposed*, never trusted.
2. **Start review** on the domain page.
3. **Add evidence**: kind *Student IT documentation*, about the domain, reference the OIT page URL
   and the quoted sentence above, with the date read. Add the MX/.edu checks as supporting
   evidence. Approve stays disabled until qualifying evidence exists.
4. **Subdomain policy**: exact domain only (no subdomains of `mavs.uta.edu`).
5. **Approve the domain**: the confirmation dialog, then a passkey check if the last one was more
   than five minutes ago.
6. **Approve the link** to the University of Texas at Arlington (the domain grants nothing for an
   institution until its link is approved).
7. **Test** on staging with a real student address of a team member at UTA (with their consent):
   the code arrives, the badge shows `mavs.uta.edu` and the date only.
8. Everything above appears in the domain's history and the audit log. Revoking later shows an
   impact preview (the verifications it would suspend) before confirming.

### 4.1 Local end-to-end rehearsal (2026-12-09)

Run on a disposable, production-like database holding the published HD2023 directory, with real
SMTP delivery to a local capture server (no external email). The steps were done exactly as
above, by a fictional administrator with a passkey. The UTA OIT page was re-read the same day and
still names `NetID@mavs.uta.edu` for students.

| Check | Result |
| --- | --- |
| Before approval | `mavs.uta.edu` refused (`domain_not_accepted`); the member's review request accepted (202) |
| Evidence | An evidence reference containing an email address is refused; the OIT URL accepted |
| Domain approved, link not yet approved | Still refused: the domain grants nothing until its link is approved |
| After both | UTA's public page lists `mavs.uta.edu`; a fictional student starts (upper-case address accepted), the code arrives by email, verification succeeds |
| Refused addresses | `gmail.com`, `utexas.edu`, `uta.edu` (staff domain), `mavs.uta.edu.evil.test`, `mavs-uta.edu`, `xmavs.uta.edu`, `sub.mavs.uta.edu` (exact-domain policy), `x@mavs.uta.edu@gmail.com`, quoted local parts |
| Other university | A UT Dallas member can't use `mavs.uta.edu` |
| Codes | 5 wrong codes, then locked (429 `too_many_attempts`, even for the right code) until a new code is requested; an expired code and a used code are refused |
| Rate limit | Starting verifications: 6 accepted, then 429 |
| Tampering | Sending `verification_state` or `verified_domain` in a membership update is refused (422, unknown fields); nothing changed in the database |
| What's stored | The domain and a hash of the address, never the address itself; the badge reads "Verified mavs.uta.edu email · Dec 2026" |
| Revocation | Impact preview, then the member's verification is `suspended` and the badge disappears |

## 5. Other candidates (not in the pilot)

Other universities are prepared the same way, one domain at a time, only after the owner extends
the pilot. The import has already listed 3,576 candidate hosts; none is approved.
