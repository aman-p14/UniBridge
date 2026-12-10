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

## 5. Evidence prepared for 20 institutions (2026-12-09; nothing approved)

Each row is what the institution's **own** pages say, read on 2026-12-09. A row is a candidate for
staff review in Admin → Email domains, never an approval: approving needs the administrator
workflow of §4, the evidence entered as "Student IT documentation", and a passkey. A website
address, a guessed pattern, `.edu`, a third-party list or MX records are never evidence.

"Shared" means faculty and staff (and sometimes alumni) use the same domain: a verification there
proves only that the member controls a mailbox at the institution, which the badge says, and
never that they are a student. No row establishes current enrollment.

| Institution (UNITID) | Student domain(s) | Evidence (official page) | What it establishes | Shared? / after graduation | Proposed status |
| --- | --- | --- | --- | --- | --- |
| The University of Texas at Arlington (228769) | `mavs.uta.edu` | oit.uta.edu/services/email/ | "NetID@mavs.uta.edu (student account)"; staff use `uta.edu` | Student-only; post-graduation not stated | **Pilot: ready for review** (§4) |
| The University of Texas at Dallas (228787) | `utdallas.edu` | oit.utdallas.edu (NetID; "Change your UTD email address") | Every account has netid@ and a personalized address at `utdallas.edu` | Shared with faculty/staff | Ready for review (shared) |
| The University of Texas at Austin (228778) | `my.utexas.edu` | tech.utexas.edu/initiatives/official-student-email | Official student address EID@my.utexas.edu (Microsoft 365) | Student-only; `eid.utexas.edu` forwards and isn't a mailbox | Ready for review |
| Texas A&M University–College Station (228723) | `tamu.edu` (mailbox `email.tamu.edu`) | service.tamu.edu KB 680 / 366 | Students: NetID@tamu.edu, delivered to NetID@email.tamu.edu | Shared with faculty/staff | Ready for review (shared) |
| University of Houston (225511) | `cougarnet.uh.edu` | uh.edu/infotech/services/accounts/email/student-email/ | Students' mailbox @cougarnet.uh.edu, created within 48 h of admission; `uh.edu` alias forwards | Created at admission (admitted ≠ enrolled) | Ready for review |
| The University of Texas at San Antonio (229027) | `my.utsa.edu` | onestop.utsa.edu/registration/student-records/utsaemail/ | Official student address @my.utsa.edu | Student-only; post-graduation not stated | Ready for review |
| University of North Texas (227216) | `my.unt.edu` | it.unt.edu/helpdesk/eagleconnect.html | EagleConnect FirstLast@my.unt.edu | Alumni keep it **18 months** after graduation | Ready for review |
| Texas Tech University (229115) | `ttu.edu` | askit.ttu.edu KB0024604; ttu.edu/it4researchers/email.php | TechMail @ttu.edu via eRaider | Shared with faculty/staff (and TTUHSC aliases) | Ready for review (shared) |
| Texas State University (228459) | `txstate.edu` | itac.txstate.edu/support/netid/faqs.html | BobcatMail NetID@txstate.edu | Shared with faculty/staff | Ready for review (shared) |
| Rice University (227757) | `rice.edu` | kb.rice.edu/65783, kb.rice.edu/64781 | NetID@rice.edu for every user | Shared; student accounts active **1 year** after graduation | Ready for review (shared) |
| Baylor University (223232) | `baylor.edu` | its.web.baylor.edu/bearid | Bear ID forms the address @baylor.edu | Shared; one term after graduation (page several years old) | Needs a current page |
| Southern Methodist University (228246) | `smu.edu`, `mail.smu.edu` | smu.edu/oit/services/email/student-config; blog.smu.edu (2026-01) | Students: user@smu.edu; @mail.smu.edu interchangeable | Shared; **students keep the account after graduation** | Ready for review (shared, both domains) |
| The University of Texas at El Paso (228796) | `miners.utep.edu` | utep.edu/technologysupport/ServiceCatalog/ACCT_Email_Student.html | Students get an @miners.utep.edu Office 365 account | Student-only | Ready for review |
| The University of Texas Rio Grande Valley (227368) | `utrgv.edu` | only a form showing "jane.doe@utrgv.edu" | Not established for students specifically | Unknown | **Leave unverified**: no IT page found |
| Dallas College (224615) | `student.dallascollege.edu`, `student.dcccd.edu` | ecampus.dallascollege.edu/ecampus-help.html; Workday login page | Official pages disagree on the current domain | Dual-credit students: `hs.dallascollege.edu` | **Needs institutional confirmation** |
| Tarrant County College District (228547) | `my.tccd.edu` | tccd.edu/services/support-services/tech-support/password-reset/ | Students sign in with firstname.lastname@my.tccd.edu | Student-only (page about two years old) | Ready for review |
| Houston Community College (225423) | `student.hccs.edu` | hccs.edu/current-students/technology-support/student-emaileagle-id/ | W-number@student.hccs.edu, created after registering for a class | Available **1 year** from enrollment | Ready for review |
| Massachusetts Institute of Technology (166683) | `mit.edu` | ist.mit.edu/start/kerberos | Kerberos username@mit.edu for every member | Shared with faculty/staff | Ready for review (shared) |
| Stanford University (243744) | `stanford.edu` | uit.stanford.edu/service/accounts/sunetids; admit.stanford.edu | SUNetID@stanford.edu | Shared; **120-day** grace after graduation | Ready for review (shared) |
| Harvard University (166027) | `college.harvard.edu` | fas.harvard.edu IT FAQ (old page); dso.college.harvard.edu | Harvard College students use @college.harvard.edu; graduate schools use other domains | College only (old source) | Needs a current page; graduate domains separate |

Summary: 16 ready for staff review (8 of them on domains shared with faculty/staff), 3 need a
current or consistent institutional page (Baylor, Dallas College, Harvard), 1 left unverified
(UTRGV). None is approved; the import's 3,576 website hosts remain unreviewed candidates.

**Onboarding further institutions.** Members at an institution without an approved domain can
still use everything that doesn't depend on verification (browse, ask, answer, connect within
the usual rules) and can press "Ask UniBridge to review this domain"; requests collect in Admin →
Email domains → Requests and are worked in order of demand. Each approval needs one official
institutional page and a staff review; no national dataset of student email domains exists.
