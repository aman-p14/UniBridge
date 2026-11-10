# UniBridge Architecture & Delivery Plan

Companion documents:

- [`data-model.md`](data-model.md): PostgreSQL schema, ER diagram, relationships, trade-offs
- [`api.md`](api.md): REST conventions and the full endpoint catalog
- [`backend-conventions.md`](backend-conventions.md): implementation rules every module follows
- [`frontend.md`](frontend.md): routes, layouts, components, design tokens
- [`product-spec.md`](product-spec.md): the original specification (source of truth for requirements)

The design went through an independent review covering spec coverage, security and privacy, and
data model and backend feasibility (about 75 findings). The decisions below incorporate those
findings.

---

## 1. Product requirements (condensed)

UniBridge connects **prospective, applying, admitted, enrolled and alumni students** so that a
student can *find the right person for a specific need and have a safe, meaningful conversation*.

| Before enrollment (discovery) | After enrollment (campus networking) |
| --- | --- |
| Search universities and read sourced facts, clearly separated from student opinion | Find classmates by major, courses, interests, skills, goals |
| Find verified current students and alumni relevant to a specific question | Find study partners, project teammates, mentors |
| Read and ask public, structured Q&A | Answer prospective students' questions |
| Request a connection, then message after acceptance | Manage requests, availability, privacy |

Non-negotiables taken from the spec:
- a real FastAPI + PostgreSQL backend and real auth;
- no fake data presented as real (no fabricated testimonials, stats, endorsements, ratings or badges);
- privacy by default;
- object-level authorization everywhere;
- an 18+ pilot policy.

## 2. Decisions

### Core
| # | Decision | Why |
| --- | --- | --- |
| D1 | **Opaque server-side sessions** in Postgres; token in an HttpOnly cookie (`__Host-ub_session` when secure); only a SHA-256 hash is stored. Idle timeout 14 days, absolute lifetime 30 days | Instant revocation (logout, reset, suspension, deletion); nothing in `localStorage` |
| D2 | CSRF protection: a per-session token is exposed in a readable cookie and echoed in `X-CSRF-Token`, then compared with the **server-side** value in constant time. Every unsafe request also passes an Origin allow-list (`Sec-Fetch-Site` fallback, `Origin: null` rejected). JSON-only bodies, `SameSite=Lax` | Defense in depth, including login CSRF |
| D3 | The browser talks only to the Next.js origin. **`proxy.ts`** forwards `/api/v1/*` to FastAPI, stripping client `X-Forwarded-*` and adding `X-UB-Client-IP` plus a shared `X-UB-Proxy-Secret`. FastAPI trusts the IP header only when the secret matches | First-party cookies, and rate-limit keys a client can't forge |
| D4 | Offset pagination for directories and search; **cursor** pagination for live feeds (messages by `seq`, conversations, notifications); a unique tiebreaker in every ORDER BY | Stable pages; no duplicates or skips in feeds |
| D5 | Matching score computed **in SQL** over the whole eligible set (weights bound from settings), ordered `score DESC, user_id`. `services/matching.py` is the reference implementation that builds reasons and explanations for the returned page, with a parity test | Correct ranking at any scale, plus one tested formula |
| D6 | **Transactional email outbox**: `FOR UPDATE SKIP LOCKED` with a lease, at-least-once delivery, retries with backoff. Subject and bodies are **encrypted at rest**; address and content are scrubbed on terminal states; rows are pruned after 14 days | Reliable, private, no Redis or Celery |
| D7 | Rate limits are Postgres fixed-window counters (UNLOGGED table, atomic upsert) **committed independently** of the request; checks run before expensive work | Failed logins and wrong codes always count |
| D8 | Messaging MVP: REST plus polling (built; see D41–D46). Ordering and unread counts use a per-conversation **`seq`** allocated under the conversation row lock (commit order, not clock order). Stretch: WebSockets via `LISTEN/NOTIFY` | Correct sync, no lost messages |
| D9 | Every university, major and course has `data_source` + `source_url`; the UI labels demo or unsourced facts | "Do not generate fictional factual claims" |
| D10 | Institutional addresses are never stored. Memberships keep the verified domain plus an **HMAC of the canonical address** (lower-case, `+tag` removed); outbox copies are encrypted, then scrubbed | Data minimization; one mailbox verifies one account per university |
| D11 | The badge says *what and when* ("Verified utdallas.edu email · Mar 2026"). Verification expires after 365 days. For **alumni a past verification still counts**, labelled with its date. Unverified relationships are "self-reported" | A university email isn't permanent proof of status |
| D12 | Visibility: `members` (verified-email accounts) / `university` (viewer has **verified** enrolled or alumni evidence at one of the owner's universities) / `connections`. Separate `discoverable` opt-in (default off). Memberships are **private by default** except the primary enrolled or alumni one. `course_visibility` (default `university`) governs courses; `term` is never shown | Self-declared memberships can't unlock private profiles |
| D13 | Account deletion runs as Core `DELETE users`, so FK actions cascade personal data and SET NULL community content. Conversations left without participants are deleted. `delete_content=true` hard-deletes the user's answers; for their questions it deletes ones with no other answers and **redacts** those that have them (title and body replaced, `removed`, author nulled). Staff must be demoted first. Sanctioned users leave only HMAC identifiers. A receipt email is queued with `user_id=NULL` | Verifiable erasure without destroying other people's contributions |
| D14 | Account email verification is required for social writes *and* for viewing other members' data (search, profiles) | Anti-spam and anti-scraping |
| D15 | Registration requires an explicit **18+ attestation** plus terms acceptance (timestamps stored); no date of birth is collected | Pilot policy; data minimization |
| D16 | UUIDv7 primary keys (app-generated) | Index locality |
| D17 | Enums are `VARCHAR` + named CHECK constraints; enum arrays get explicit CHECKs. Changes need a hand-written migration (recipe in data-model.md) | Easy evolution; DB-level validation |
| D18 | No file uploads in the MVP (initials avatars) | Avoids upload risks until storage and scanning exist |
| D19 | Demo data: `users.is_demo`, demo accounts created only by `seed --demo` (refused in production). Demo memberships are **unverified** and excluded from public counts and metrics | No fabricated verification |
| D20 | Contexts: many memberships per user; `user_preferences.active_membership_id` (composite FK keeps it within the user's own memberships) selects the dashboard | Context switching without new accounts |

### From the design review
| # | Decision |
| --- | --- |
| D21 | Registration returns **202 in every case** (no account enumeration); the email link verifies *and* signs in. Login runs a dummy Argon2 check for unknown emails and checks status only after the password matches |
| D22 | `users.email_canonical` (Gmail dots and `+tags` removed) is unique: one inbox, one account |
| D23 | Single-use tokens and verification attempts are consumed with guarded `UPDATE … RETURNING`. Reset links put the token in the **URL fragment**; token pages send `Referrer-Policy: no-referrer` |
| D24 | Institutional email: strict ASCII validation, exact domain match or an opt-in subdomain (never suffix or substring). A new request supersedes old ones; per-address limits; the conflict check happens only at confirm time; confirm checks ownership and still-accepted domain; `university_id` is immutable |
| D25 | Admin domain rules reject public suffixes, free-mail providers and domains overlapping another university's. Deleting a domain can revoke verifications made through it |
| D26 | Field-level privacy: aggregate counts cover discoverable members only and are suppressed below 5. Hidden attributes never influence filters, scores or explanations. `is_international` is display-only |
| D27 | Q&A authors use `PublicAuthor`: logged-out viewers never get IDs. Academic context is **opt-in per post** and comes only from a public membership at the question's university. Answers are labelled "Student experience, not official information" |
| D28 | Blocks hide each side's content and profile from the other; lists render blocked users as masked placeholders. Blocking (one transaction, under the per-pair advisory lock shared with connection send/accept) cancels pending requests both ways, removes the connection (request kept as `removed` by the blocker), and deletes saved-profile rows and notifications between the pair; unblocking restores none of it. Errors never reveal a block (`unavailable`, generic 404); nobody can list who blocked them |
| D29 | Connection request anti-spam: visibility plus `accepts_*` checks shared with `can_request`, cool-downs (30 days after decline, 7 after cancel, 30 after the other member removed the connection), pending cap 25, incoming cap 20 per day, guarded transitions; accept is atomic (`ON CONFLICT`); removal keeps the request as `removed` (who and when) |
| D30 | Reports: `open ⇄ in_review → resolved \| resolved_no_action \| dismissed`; one active report per reporter and target; a server-built evidence snapshot (accounts: name, headline, bio) visible to staff only, every detail view audited. Reports never sanction automatically. A message report targets the conversation with 1–20 selected messages, explicit consent, and admin-only evidence access with a stated reason (built: D44). Evidence is purged 12 months after resolution (job not built yet) |
| D31 | Auto-hide counts only **trusted** reporters (verified evidence, or account ≥ 7 days old with prior activity and no dismissed reports), applies to questions and answers only, and is reversed when reports are dismissed. **Not built**: post reports are stored with `counts_toward_auto_hide = false` and only staff hide posts (D52) |
| D32 | Staff hierarchy: moderators can't act on staff (or see reports about staff); staff can't act on themselves; moderators restrict/suspend for at most 30 days, admins up to 365 or indefinitely (`disable`); a sanction set by an admin can only be changed by an admin; the last admin can't be demoted; role changes require an admin who has re-authenticated in the last 10 minutes. Staff powers need a verified, active account. The first admin is created only via CLI (`python -m app.scripts.create_admin`, existing verified accounts only, audited). Every staff action writes `moderation_actions` + append-only `audit_logs` |
| D33 | Audit and moderation attribution are FK-less UUIDs plus a role snapshot, so they survive account deletion. Sanctioned users who delete their account leave HMAC identifiers (`sanctioned_identifiers`) that are checked at registration and verification |
| D34 | Catalog FKs referenced by user data use **ON DELETE RESTRICT**. Universities are deactivated rather than deleted; majors, courses and skills are merged. User-submitted courses start hidden until approved. Non-curated skills are suggested to others only once curated or used by ≥ 3 members |
| D35 | `pg_trgm` trigram indexes power typeahead (universities, majors, skills, courses, names); full-text `tsvector` powers Q&A and profile search |
| D36 | Text hygiene: NFC/NFKC normalization; control, bidi and zero-width characters stripped; reserved terms and badge glyphs rejected in names and headlines; URLs https-only |
| D37 | Request bodies capped at 64 KiB. Argon2 runs under a concurrency semaphore. People endpoints are rate-limited and cap offset at 500 |
| D38 | Every API response is `private, no-store` with `Vary: Cookie`. SSR fetches of public data never forward cookies |
| D39 | Production refuses to start without `SECRET_KEY` (≥ 32 chars), `PROXY_SHARED_SECRET`, explicit `ALLOWED_HOSTS`, secure cookies and real email. Dev endpoints are mounted only in development and test when explicitly enabled |
| D40 | `metrics_daily` stores nightly aggregate snapshots (no user ids), so metrics history survives deletions |

### Direct messaging (built 2026-10-20; report: `UNIBRIDGE_MESSAGING_IMPLEMENTATION_REPORT.md`)

| # | Decision | Why |
| --- | --- | --- |
| D41 | **Who can send**: both members of a *live connection*, neither blocking the other, the sender verified and not restricted, the other member present, not suspended and not hidden by moderators. Pending, declined, canceled and removed requests grant nothing. Checked in `services/messaging.py` on every send, never in the browser. Refusals: `not_connected` (connection removed) or `unavailable` (block, suspension, moderation or deleted account: one answer, so a block looks like any other restriction); a restricted viewer reads `restricted`. Reading needs a verified email but works while restricted (it's your own correspondence, and you can report from it) | Eligibility can't be bypassed through the API, and refusals reveal nothing about blocks |
| D42 | **One conversation per pair, history kept**: created on accept (or first open, atomically), reused after a removal and reconnection. After a removal, block, suspension or account deletion, both participants can still read the history; nothing new can be added. A deleted sender's messages stay with `sender_id = NULL`; the conversation goes when no participant is left (D13). Blocking deletes no messages (they're evidence). Unread counts and badges leave out conversations whose other member is unavailable | Correspondence and report evidence survive; no badge moves because of someone you can't reach |
| D43 | **Delivery**: REST for every write and read, polling for live updates: the open conversation every 4 s (`after_seq`), the inbox every 15 s, the unread badge every 30 s; paused while the tab is hidden, caught up on focus and reconnect. The thread poll and sends surface network errors (`networkMode: "always"`). Clients merge by `seq`, so overlapping polls or retries never show duplicates. SSE and WebSockets were not chosen: the Next.js proxy doesn't stream, multiple API workers would need `LISTEN/NOTIFY` fan-out, and polling meets the MVP need with no new infrastructure | Simple, stateless, multi-worker safe; a message is stored before any client is told it was sent |
| D44 | **Message reports**: through the existing `POST /reports` (`target_type=conversation`, 1–20 messages *the other member* sent, explicit consent). Only participants can report; the snapshot keeps exactly the chosen messages. Staff see the report in the normal queue, but its detail never carries the text: only an admin can read it (`POST /admin/reports/{id}/evidence` with a stated reason, audited as `report.message_evidence_viewed`). No staff endpoint lists or opens conversations | Narrow, audited access to the most private data, inside the existing moderation workflow |
| D45 | **Idempotency and races**: the client sends a `client_message_id` (UUID) per message and reuses it on retry; `UNIQUE (conversation, sender, client_message_id)` stores one row and a retry gets the stored message (HTTP 200, no second notification). A send takes the per-pair advisory lock (shared with block and accept) and `FOR KEY SHARE` on the connection row (a concurrent removal waits), then allocates `seq` under the conversation row lock. The database also enforces: canonical, non-self `direct_key`; sender ∈ participants (composite FK); non-blank bodies; `seq > 0` | Double clicks, retries, reconnects and simultaneous sends can't duplicate or reorder messages, nor slip past a block |
| D46 | **Notifications and privacy**: one unread `new_message` notification per conversation (a count), cleared once nothing is unread; at most one email per conversation per 6 h, honoring `email_messages`, never to a suspended account. No message text in notifications, emails, logs or error strings (`hide_parameters=True` on the engine). Rendered as plain text only. Rate limits: 20 messages a minute and 120 an hour per sender | Bursts don't flood anyone; message text only ever reaches the two participants (and an admin reviewing a report) |

### University Q&A (built 2026-10-21; report: `UNIBRIDGE_QA_IMPLEMENTATION_REPORT.md`)

| # | Decision | Why |
| --- | --- | --- |
| D47 | **Access and visibility**: reading is public (SSR-friendly); asking, answering, editing and voting need a verified, unrestricted account (`VerifiedUser`); questions must be about an active university, which the asker needn't attend. Hidden, removed and deleted posts answer the same 404 as a missing id, except that authors still see their own hidden or removed posts, marked. Authors appear as `PublicAuthor` (D27): no ids for signed-out viewers, masked when suspended or hidden. Academic context needs per-post consent *and* a public affiliation with the question's university; only `verified` (a confirmed university email) is shown as verified, everything else says "Self-reported". Author and verification fields from the client are ignored | Open reading with accountable writing; nobody is labelled a verified student because of a profile choice |
| D48 | **Blocking**: signed in, a blocked pair (either direction) don't see each other's questions or answers: left out of lists, counts and sorts, and 404 on detail. So neither can answer, vote on, accept, save or report the other's posts, and no notification crosses a block. Signed-out reading stays public (blocking isn't a way to unpublish) | Same "invisible to each other" rule as D28, with no new mechanism |
| D49 | **Helpful votes**: one per member and answer (`answer_votes` primary key), never on your own answer, idempotent in both directions (`ON CONFLICT DO NOTHING`). Counts are aggregated per page at read time from visible answers; there is no karma, leaderboard or denormalized counter | Can't be inflated by retries or concurrency; nothing to drift |
| D50 | **Accepted answer**: chosen only by the asker, never their own answer; one per question (partial unique index) and only while the answer is visible and not deleted (CHECK). Accepting another answer clears and sets under the question's row lock (`FOR UPDATE`); hiding, removing or deleting an accepted answer clears it in the same write. Labelled "Accepted by the person who asked", never "correct" or "official" | Atomic swaps under concurrency; the label claims no more than what happened |
| D51 | **Notifications**: one unread `question_answered` notification per question (a count; unique partial index + upsert), email at most once per question per 6 h honoring `email_answers`, without the answer's text. Acceptance notifies the answerer in-app only (`answer_marked_helpful`, replaced on re-accept). Never to yourself | Busy questions don't flood the asker; no user text in email |
| D52 | **Abuse controls**: posts are reported through `POST /reports` (staff-only snapshot; reporting never hides anything). Staff hide, remove or restore posts (`/admin/content/{type}/{id}/actions` or the report decisions `hide_content`/`remove_content`): not their own posts, moderators not staff members' posts, each step a `moderation_actions` row plus a `content.*` audit entry and a generic notice to the author. Rate limits per account: 10 questions, 30 answers, 120 votes and 60 edits an hour; the same title or answer again within 10 minutes is refused under a per-author advisory lock. Lists cap `limit` at 50 and `offset` at 1000; search is `tsvector` (title A, body B) OR a trigram title match | Spam and double submits are bounded; moderation is reversible, attributable and consistent with D30–D32 |

## 3. System architecture

```mermaid
flowchart LR
  subgraph Browser
    UI[Next.js client components<br/>TanStack Query]
  end
  subgraph Next["Next.js (Vercel / Node)"]
    RSC[Server components<br/>public SSR pages]
    PX["proxy.ts<br/>/api/v1/* → FastAPI<br/>+ client IP + proxy secret"]
  end
  subgraph API["FastAPI modular monolith"]
    R[Routers /api/v1] --> S[Services] --> DB[(PostgreSQL 18)]
    S --> OB[(email_outbox<br/>encrypted)]
    W[Worker<br/>outbox + retention + metrics] --> OB
    W --> SMTP[(SMTP / console)]
    W --> DB
  end
  UI -- "same-origin fetch + cookies" --> PX --> R
  RSC -- "API_INTERNAL_URL (no cookies)" --> R
```

* **Modular monolith**: one FastAPI app, one database, domain modules with clear seams.
* **Request lifecycle**: request-id/security-header middleware → trusted host → body limit →
  Origin check → CORS → router → dependencies (`get_db`, auth incl. CSRF, guards) → service →
  Pydantic response (never ORM objects).
* **Transactions**: one session per request, and the route commits once. Security counters
  commit independently; uncommitted writes are detected (they raise in tests).
* **Worker** (`python -m app.workers.email_worker`, or in-process with `RUN_EMAIL_WORKER=true`):
  outbox delivery and maintenance every 10 minutes (expired sessions and tokens, rate-limit
  buckets, outbox pruning) plus the §12 retention jobs (`app/services/retention.py`: report
  evidence and deleted Q&A text), which are a **dry run until `RETENTION_PURGE_ENABLED=true`**.
  Nightly metrics snapshots (`metrics_daily`) are not built.
* **Serving**: `python -m app` (uvicorn with a 75 s keep-alive, longer than the proxy's).

## 4. Security & privacy model

Summarized in D1–D3, D7, D10–D14, D21–D39 and D41–D46. Additional notes:
* **Authorization layers**: authentication → platform role → account state (`email_not_verified`,
  `account_restricted`, timed `status_until`) → **object-level checks in services**.
* **Never exposed**: password hashes; session or CSRF tokens (beyond the user's own cookie);
  other users' account emails (admins only, via audited reveal); institutional addresses (never
  stored); private profile fields; private memberships.
* **Abuse controls**: rate limits on auth, verification, people search and profile views,
  requests, messages, posts and reports. Pending-request and incoming caps, cool-downs, trusted
  auto-hide, restricted and suspended states.
* **Compliance**: we make no regulatory compliance claims. Legal pages ship as clearly marked drafts.

## 5. Discovery & matching engine

**Eligibility** (SQL, always):
- candidate ≠ viewer;
- effectively active, email-verified, non-demo, profile `visible`;
- `discoverable = true`;
- `visible_to_viewer_clause`;
- no block either way;
- when a university context is given, a **public** membership at that university.

Recommendations additionally require `accepts_connection_requests` (and
`accepts_prospective_questions` when the viewer is prospective relative to the candidate), plus
trusted verification of the candidate's membership in that university (unless
`RECOMMENDATIONS_REQUIRE_VERIFIED=false`, a dev convenience).

**Score** (weights from `MATCH_WEIGHT_*`):

| Component | Default | Earned when |
| --- | --- | --- |
| Same major | 30 | Candidate's public membership major ∈ viewer's majors (membership majors ∪ intended majors) |
| Relevant course experience | 30 | `min(1, overlap/2)` × weight; overlap = candidate's completed or current courses (only if course visibility allows the viewer) ∩ viewer's current or planned courses (or the course filter) |
| Shared interests | 20 | `min(1, shared/3)` × weight |
| Similar academic journey | 20 | Transfer↔transfer (10), transferred from the viewer's current university (5), mentorship complement, i.e. seeking↔offering (5), same academic year (5); capped at 20 |

Results carry `match_score` (used only to order results; the frontend never shows the number,
and it is explicitly *not* a compatibility percentage), structured `match_reasons`, and a sentence such as *"Recommended because you both
study Computer Science, share an interest in Artificial Intelligence, and this student has
transfer experience."*

## 6. Messaging, notifications & email

* **Accept → conversation**: in one transaction, the guarded status UPDATE, `INSERT connections …
  ON CONFLICT DO NOTHING`, `INSERT conversations … ON CONFLICT (direct_key) DO UPDATE`,
  participants `ON CONFLICT DO NOTHING` (`messaging.ensure_direct_conversation`, also used by
  `POST /conversations`). The originating request is pinned at the top of the thread while the
  connection lasts.
* **Send** (D41, D45): participant → replay check → rate limits → pair lock → replay re-check →
  `FOR KEY SHARE` on the connection → eligibility (`not_connected` | `unavailable`) → `seq` under
  the conversation row lock → insert → coalesced notification. All in the request's transaction.
* **Sync** (D43): `GET …/messages` (latest page), `?before_seq=` (older), `?after_seq=` (newer,
  repeat while `has_more`). `POST …/read {up_to_seq}` is monotonic and capped at the last message.
* **Notifications** (in-app): request received/accepted, new message (one unread per conversation,
  DB-enforced, linking to `/messages/{id}`), answers to your question (one unread per question, D51),
  your answer accepted,
  verification completed, security alerts, moderation notices. `data` holds IDs only; titles and
  names are rendered at read time.
* **Email** (outbox, honoring preferences): request received and accepted, new message (one per
  conversation per 6 h), new answer (one per question per 6 h), plus transactional email (verification, reset, email change,
  security alerts). No user-written text is ever included.

## 7. User journeys

1. **Prospective student**: Landing → *Find Your University* → university page (facts with source
   labels, public Q&A, student experiences, "N verified students") → Get started → register (18+)
   → "check your inbox" → verify link (signs in) → onboarding (goals → universities considered +
   intended majors → academic info → interests → connection preferences → privacy) → prospective
   dashboard → student profile → *Request connection* (reason + intro + question) → accepted →
   conversation (pinned request context) → "Was this helpful?"
2. **Enrolled student**: Register (nudged to use a personal email) → onboarding (current university =
   enrolled, major, year, courses, skills) → *Verify university email* (code or link) → badge →
   enable discovery → campus dashboard → accept requests → message → answer questions.
3. **Alumni / mentor**: relationship = alumni → mentorship *offering* → alumni dashboard (mentorship
   requests, unanswered career questions). A past verification keeps counting (dated badge).
4. **Status change**: prospective → applied → admitted → enrolled → alumni on the same membership
   row; no new account.
5. **Moderator / admin**: reports queue → evidence (message evidence: admins only, reason-gated
   and audited) → hide/remove content, restrict/suspend (timed) → resolve. Every action is audited.

## 8. Information architecture

```text
Public                     Authenticated (app shell)            Admin (moderator/admin)
/                          /dashboard   (context switcher)      /admin            metrics
/how-it-works              /students    recommendations+search  /admin/reports    queue + detail
/universities              /students/[id]                       /admin/users      restrict/suspend/roles
/universities/[slug]       /connections requests + list         /admin/universities  directory + domains
/universities/[slug]/      /messages, /messages/[id]            /admin/catalog    pending courses/skills
   courses/[courseId]      /questions/ask                       /admin/moderation history + audit
/questions                 /notifications
/questions/[id]            /profile, /profile/edit
/login /register           /saved
/forgot-password           /settings/{account,affiliations,privacy,notifications,blocked}
/reset-password            /onboarding
/verify-email              /verify-university
/confirm-email-change
/terms /privacy /guidelines
```

## 9. MVP scope vs future

**MVP (this build)**: everything in the endpoint catalog except the "Stretch" section, including
the conversation-feedback prompt (needed for the meaningful-connection metric).

**Stretch (after MVP is green)**: WebSocket real-time delivery.

**Future**:
- course communities, study groups, hackathon/project teams, clubs, events;
- alternate verification (SSO/SAML, document review);
- avatar uploads with scanning;
- university comparisons;
- OAuth sign-in;
- two-factor auth for staff;
- data export;
- AI features (natural-language matching, question routing, sourced research assistant,
  consented summaries): always opt-in, never touching private messages, never on the core path;
- partnerships and premium (never selling data, no payments in the MVP).

## 10. Implementation milestones

| Milestone | Content | Exit criteria |
| --- | --- | --- |
| M0 Planning | These documents plus the design review | Done |
| M1 Foundation | Config, DB, all models, migration (+ drift test), security, errors, logging, limits, outbox, test harness, seed | ✅ 27 tests green, zero drift |
| M2–M6 Backend features | Auth & accounts · universities & verification · profiles & discovery · networking · Q&A & notifications · safety & admin (parallel, each with tests) | All area tests green; ruff clean |
| M7 Frontend foundation | Next.js 16, tokens, shadcn/ui, typed client from OpenAPI, `proxy.ts`, auth, layouts | Type-check and build |
| M8 Frontend features | All pages wired to real endpoints, with loading/empty/error states | Type-check, lint, unit tests |
| M9 End-to-end | Playwright critical scenario (spec §23), run in CI | Passing |
| M10 Hardening | Security, privacy, spec and accessibility reviews → fixes | Findings resolved |
| M11 Ops & docs | CI, README, deployment guide, launch checklist | Documented, verified where the environment allows |

## 11. Metrics definitions (`/admin/metrics`)

All are aggregates; no message content; demo accounts are excluded. Windows default to 30 days.

| Metric | Definition |
| --- | --- |
| Registrations | Users created in the window |
| Completed onboardings | Users with `onboarding_completed_at` in the window |
| Verified students | Distinct users with a currently valid verified enrolled membership |
| Active university communities | Universities with ≥ 3 distinct trusted-verified members active in the window, or ≥ 1 question answered in the window |
| Questions created / answered | Questions created; questions that received a first visible answer in the window |
| Median response time | Median of (first visible answer − question created) for questions answered in the window; also the median request response time (`responded_at − created_at`) |
| Connection requests sent / accepted | Requests created; requests accepted (acceptance rate = accepted ÷ responded) |
| Conversations started | Conversations whose first message falls in the window |
| Conversations reported useful | Feedback rows with `is_useful=true` in the window |
| Meaningful connections | Accepted requests with ≥ 1 message from each participant after `responded_at` and ≥ 1 `is_useful=true` feedback |
| Weekly active users | Distinct users in `user_activity_days` in the last 7 days |
| Retention (D30) | Of users registered 30–60 days ago, the share active in the last 30 days |
| Abuse report rate | Reports per 100 weekly active users |

## 12. Data retention

| Data | Retention |
| --- | --- |
| Sessions | Until expiry (30 days max), or 7 days after revocation |
| Auth tokens / verification requests | 1 day after expiry |
| Email outbox | Content and address scrubbed on delivery or failure; rows deleted after 14 days |
| Rate-limit buckets | 2 days |
| Soft-deleted questions and answers | Title and body replaced after 30 days unless an open or in-review report is about them (same job and switch as report evidence) |
| Report evidence | Purged 12 months after resolution, kept while the same member has another open or in-review report (no separate escalation flag exists); the report, outcome, notes and audit trail stay. Job built 2026-10-22, dry run until `RETENTION_PURGE_ENABLED=true` |
| Activity days | Kept for retention metrics; deleted with the account |
| Sanctioned identifiers | HMAC only; until their optional expiry |
| Backups | Erasure horizon equals the managed provider's backup window (to be documented per deployment) |
