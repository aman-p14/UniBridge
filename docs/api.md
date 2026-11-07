# UniBridge API Design (`/api/v1`)

Interactive docs: `http://localhost:8000/docs` (Swagger UI), `/redoc`, schema at `/openapi.json`.
The frontend's TypeScript types are generated from that schema (`frontend/lib/api/schema.d.ts`,
`npm run gen:api`). Implementation rules live in [`backend-conventions.md`](backend-conventions.md).

## Conventions

* **Auth**: session cookie (`ub_session` in dev; `__Host-ub_session` when secure). Unsafe methods
  with a session must send `X-CSRF-Token: <value of the ub_csrf / __Host-ub_csrf cookie>`, which is
  compared with the server-side session value. All unsafe requests also pass an Origin allow-list
  check (`Sec-Fetch-Site` fallback; `Origin: null` rejected).
* **Bodies**: JSON only, at most 64 KiB, and every string has explicit limits. Text is
  normalized: control, bidi and zero-width characters are stripped; names and headlines block
  impersonation terms and badge glyphs. URLs are https-only.
* **Errors** always use one envelope:
  `{"error": {"code": "not_found", "message": "…", "details": null, "request_id": "…"}}`.
  Codes: `bad_request` 400 · `invalid_token` 400 · `invalid_email` 400 · `not_authenticated` 401 ·
  `invalid_credentials` 401 · `forbidden` 403 · `csrf_failed` 403 · `forbidden_origin` 403 ·
  `email_not_verified` 403 · `account_restricted` 403 · `account_suspended` 403 ·
  `reauth_required` 403 · `not_found` 404 · `method_not_allowed` 405 · `conflict` 409 (plus
  specific codes) · `payload_too_large` 413 · `validation_error` 422 (`details: [{field, message,
  type}]`, never echoing input) · `rate_limited` 429 (`Retry-After`) · `internal_error` 500.
* **Pagination**: directories and search use `?limit=20&offset=0` → `{items,total,limit,offset}`
  (limit ≤ 100; people endpoints cap offset at 500). Live feeds use cursors →
  `{items,next_cursor,has_more}`: conversations, notifications, and messages (by `seq`).
* **Caching**: every `/api/*` response is `Cache-Control: private, no-store`, `Vary: Cookie`.
* **Guards** (see conventions): `auth` · `verified` (verified email and not restricted; required
  for social writes and for any endpoint returning other members' data) · `mod` · `admin` ·
  `reauth` (password confirmed within 10 minutes).
* **Path params** that are ids use `{name:uuid}`.

## Shared shapes (`app/schemas/common.py`)

* `UserSummary {id, display_name, headline, is_demo, masked, affiliation: AffiliationBadge|null}`.
  `masked=true` → render "UniBridge member", with no link (blocked, hidden or suspended).
* `PublicAuthor {id|null, display_name, headline|null, is_demo, masked, profile_visible,
  academic_context: AffiliationBadge|null}`. Used for public Q&A; anonymous viewers never get `id`.
* `AffiliationBadge {university_id, university_name, university_short_name, university_slug,
  relationship, major_name, graduation_year, is_transfer, verified, verification_current,
  verified_domain, verified_at}`. Only *public* memberships are shown. `verified=false` means
  self-reported. Badge copy is "Verified utdallas.edu email · Mar 2026".
* `Page[T]`, `CursorPage[T]`.

## Endpoint catalog

### Health & dev
| Method | Path | Access | Notes |
| --- | --- | --- | --- |
| GET | `/health` | public | Liveness (root, outside `/api/v1`) |
| GET | `/api/v1/health` | public | Readiness (DB round-trip) |
| GET | `/dev/outbox?to=&limit=` | dev/test only | Mounted only when `ENABLE_DEV_ENDPOINTS=true` in development/test. Never proxied by the frontend |

### Auth & account (`auth.py`, `users.py`)
| Method | Path | Access | Notes |
| --- | --- | --- | --- |
| POST | `/auth/register` | public, rate-limited (IP) | `{email, password, display_name, age_confirmed: true, terms_accepted: true}` → **202** `{status: "verification_sent"}` in every case. New address: account created plus verification email. Existing address: "already registered" email. Sanctioned identifiers are treated like existing ones. No session is issued |
| POST | `/auth/verify-email` | public, rate-limited (IP) | `{token}` → consumes it atomically, sets `email_verified_at`, **signs in** (new session and cookies) → `Me` |
| POST | `/auth/resend-verification` | auth, rate-limited | 202 |
| POST | `/auth/login` | public, rate-limited (IP + email digest) | `{email, password}` → `Me` and cookies (new session every time). Unknown email runs a dummy Argon2 check. Status is checked only after the password matches: suspended → 403 `account_suspended`. Unverified accounts may sign in (social actions stay gated) |
| POST | `/auth/logout` | auth | 204, revokes session, clears cookies |
| GET | `/auth/me` | auth | `Me {id, email, role, status, email_verified, onboarding_completed, display_name, is_demo, created_at, active_membership_id, memberships: MembershipOut[]}`; refreshes the CSRF cookie |
| POST | `/auth/forgot-password` | public, rate-limited (IP + email digest) | 202 always; reset link uses the `#token=` fragment |
| POST | `/auth/reset-password` | public, rate-limited (IP) | `{token, password}` → 204. Atomic consume, other reset tokens invalidated, email marked verified, all sessions revoked, security email |
| POST | `/auth/change-password` | auth, rate-limited | `{current_password, new_password}` → 204. Revokes other sessions; security email |
| POST | `/auth/change-email` | auth, rate-limited | `{password, new_email}` → 202. Confirmation link to the new address, notice to the old one |
| POST | `/auth/confirm-email-change` | public, rate-limited (IP) | `{token}` → 204. Swaps email (canonical uniqueness enforced); security email; audited |
| POST | `/auth/reauth` | auth, rate-limited | `{password}` → 204. Sets `session.reauthenticated_at` |
| GET | `/auth/sessions` | auth | `[{id, user_agent, created_at, last_seen_at, current}]` |
| DELETE | `/auth/sessions/{session_id:uuid}` | auth (own) | 204 |
| POST | `/users/me/delete` | auth, rate-limited | `{password, delete_content: bool}` → 204. See D13 in the architecture doc. Staff must be demoted first (409 `staff_cannot_self_delete`). Sanctioned users leave HMAC identifiers |

`Me.memberships` uses `MembershipOut` (owner view incl. `verification_status`).

### Catalog (`catalog.py`)
| Method | Path | Access | Notes |
| --- | --- | --- | --- |
| GET | `/majors?q=` | public | Paged; trigram typeahead (`q` matches anywhere) |
| GET | `/interests` | public | Curated list grouped by category |
| GET | `/skills?q=` | public | Paged typeahead: curated skills, or skills used by ≥ 3 members. A viewer also sees skills they created |
| GET | `/courses?university_id=&q=` | public | Paged typeahead (`q` matches a `code_compact` prefix like "cs3345", a course-number prefix like "3345", or the title). Only `status=visible`, plus the viewer's own pending submissions |
| GET | `/courses/{course_id:uuid}` | public | `CourseDetail {course, university, question_count, student_count \| null (null when < 5)}` |
| GET | `/courses/{course_id:uuid}/students` | verified | Visible, discoverable members who list the course and whose course visibility allows the viewer (paged `StudentCard`) |
| POST | `/courses` | verified, rate-limited | `{university_id, subject, number, title}` (normalized: subject upper-cased, both trimmed) → 201. Requires an enrolled or alumni membership at that university. Creates `status=hidden`, `data_source=user_submitted` (visible only to the creator until a moderator approves it). Existing course → returns it (200) |
| GET | `/email-domains/check?email=` | public | `{institutional: bool, university: UniversityRef \| null}`. Registration hint to use a personal account email |

### Universities (`universities.py`)
| Method | Path | Access | Notes |
| --- | --- | --- | --- |
| GET | `/universities?q=&country=&state=&major_id=&has_contributors=&exclude_saved=&sort=relevance\|name\|contributors` | public (personalized if signed in) | Paged `UniversityCard {id, slug, name, short_name, city, state, country, data_source, verified_contributor_count, overview, website_url, logo_url, major_count, course_count, question_count, is_saved}`. Only `is_active` universities |
| POST | `/universities/suggestions` | verified, rate-limited | `{name, city?, state?, country, website_url?}` → 201 inactive `user_submitted` university, usable for the suggester's own membership while pending |
| GET | `/universities/{slug}` | public (personalized) | `UniversityDetail` plus `majors[]`, `counts {verified_contributors, questions, courses}`, `is_saved`, `my_membership` (owner view or null). Static sibling routes are declared before `{slug}` |
| GET | `/universities/{university_id:uuid}/students` | verified, rate-limited | Discovery search scoped to the university (same params as `/students/search`). Defaults to `verified_only=true` |
| GET | `/universities/{university_id:uuid}/questions` | public | Paged `QuestionCard` |
| GET | `/universities/{university_id:uuid}/courses?q=` | public | Paged `CourseCard {course, question_count, student_count \| null}` |
| GET | `/universities/{university_id:uuid}/experiences?category=` | public | Paged visible answers whose author has a trusted verified public membership here and consented to sharing context. Labelled "Student experience, not official information" |
| POST / DELETE | `/universities/{university_id:uuid}/save` | auth | 204, idempotent |

`verified_contributor_count` counts non-demo, active, email-verified, discoverable members with a
public, trusted-verified enrolled or alumni membership who accept requests. This is the same
predicate the students endpoint uses.

The card's catalog facts are the same numbers the detail page shows, read from the university's own
rows (nothing estimated): `major_count` (catalog majors), `course_count` (visible courses) and
`question_count` (visible, undeleted questions). `overview`, `website_url` and `logo_url` are the
university record's own fields; `logo_url` is null for every seeded university.

### Memberships & institutional verification (`memberships.py`)
| Method | Path | Access | Notes |
| --- | --- | --- | --- |
| GET | `/memberships` | auth | `MembershipOut[]` |
| POST | `/memberships` | auth | `{university_id, relationship, major_id?, minor_id?, start_year?, graduation_year?, is_transfer?, transferred_from_university_id?, is_public?, is_primary?}` → 201. `is_public` defaults to true only for an enrolled or alumni primary membership. Pending (inactive) universities are allowed only for their suggester |
| PATCH | `/memberships/{membership_id:uuid}` | owner | Relationship, major, years, transfer, visibility, primary (switch = two ordered UPDATEs). **`university_id` is immutable** |
| DELETE | `/memberships/{membership_id:uuid}` | owner | 204; promotes another membership to primary if needed |
| POST | `/memberships/{membership_id:uuid}/verify-email` | verified, owner, rate-limited (user + address hash) | `{email}` → `{verification_id, masked_email, expires_at}`. Strict validation and domain match (exact, or a subdomain only when allowed). Supersedes earlier pending requests. Always sends the code, even if the address is in use elsewhere (that check happens at confirm) |
| POST | `/verifications/confirm` | auth, rate-limited | `{token}` or `{verification_id, code}`. The verification must belong to the caller, the membership must still be at that university, and the domain must still be accepted. Atomic attempt consumption (max 5). The per-university HMAC conflict raises generic 409 `institutional_email_in_use`. Success → `MembershipOut` and a `verification_completed` notification |

### Profiles, preferences, onboarding (`profiles.py`)
| Method | Path | Access | Notes |
| --- | --- | --- | --- |
| GET | `/profiles/me` | auth | Full own profile: fields, interests, skills, courses (incl. `planned`), intended majors, memberships, `completion {percent, missing[]}` |
| PATCH | `/profiles/me` | auth | `display_name, headline, bio, pronouns, academic_year, is_international, mentorship, available_to_help, availability_note, connection_goals[], clubs[] (≤10×60), career_goals, projects[] (≤5 {name, description, url: SafeUrl})` |
| PUT | `/profiles/me/interests` | auth | `{interest_ids}` (≤20) |
| PUT | `/profiles/me/skills` | auth, rate-limited for new | `{skills: ["Python"…]}` (≤30). Unknown names create non-curated skills |
| PUT | `/profiles/me/courses` | auth | `{courses: [{course_id, status: completed\|current\|planned, term?}]}` (≤60) |
| PUT | `/profiles/me/intended-majors` | auth | `{major_ids}` (≤5) |
| GET | `/profiles/me/courses` | auth | My courses with `peer_count` (discoverable members with visible course data; null when < 5) |
| GET | `/profiles/{user_id:uuid}` | verified, rate-limited | `PublicProfile` (field allow-list below) plus `viewer_context {connection_status, connection_id, pending_request_id, request_direction, is_saved, can_request, cannot_request_reason, can_message, conversation_id}`; `can_message` is true only while connected (and not blocked), `conversation_id` is the pair's conversation if one exists (also after a removal). 404 when not visible |
| POST / DELETE | `/profiles/{user_id:uuid}/save` | verified | 204. Saving requires the profile to be visible |
| GET / PATCH | `/preferences` | auth | `discoverable, profile_visibility, course_visibility, accepts_connection_requests, accepts_prospective_questions, show_academic_context, email_*`, `active_membership_id` (must be the caller's) |
| POST | `/onboarding/complete` | auth | One transaction for all six steps: `goals[]`, `memberships[]` (also saves considered universities), `intended_major_ids[]`, academic fields, `courses[]`, `new_courses[]` (user-submitted, hidden), interests, skills, `connection_goals[]`, mentorship, preferences and per-membership visibility → `Me` |

**PublicProfile field allow-list**: `display_name, headline, bio, pronouns (if set), academic_year,
is_international (only if true), mentorship, available_to_help, availability_note,
connection_goals, clubs, career_goals, projects, interests, skills`, public affiliations, plus
`courses` (code, title, status) **only if** `course_visibility` allows the viewer. `term` and email
are never included.

### Discovery (`discovery.py`)
| Method | Path | Access | Notes |
| --- | --- | --- | --- |
| GET | `/students/search?q=&university_id=&major_id=&academic_year=&relationship=&course_id=&interest_ids=&skill_ids=&goals=&is_transfer=&mentorship=&available_to_help=&verified_only=&sort=relevance\|recent` | verified, rate-limited | Paged `StudentCard {user: UserSummary, academic_year, affiliation, shared_interests[], shared_courses[], match_score, match_reasons[], match_explanation, can_request, cannot_request_reason}`. Every membership filter runs inside **one** `EXISTS` over the same public membership row |
| GET | `/students/recommendations?university_id=&scope=active\|considered&limit=` | verified, rate-limited | Eligible, scored and explained. `scope=considered` covers all universities in the viewer's memberships and saved list |

Scoring runs in SQL over the whole eligible set (weights bound from settings) with
`ORDER BY score DESC, user_id`; in that default (relevance) order a text query `q` first lists
members whose display name *is* `q`, then names containing it, then other matches (fuzzy names,
headline, bio, clubs). `sort=recent` is purely `created_at DESC, user_id`.
`services/matching.py` is the reference implementation that
produces reasons and explanations for the returned page, and a parity test keeps the two in step.

### Connections (`connections.py`)
| Method | Path | Access | Notes |
| --- | --- | --- | --- |
| POST | `/connections/requests` | verified, rate-limited (40/day) | `{recipient_id, reason, message? (≤500, default ""), question? (≤500), university_id?}` → 201 `ConnectionRequestOut`. Same rules as `can_request` (`connection_rules.py`): recipient active, verified and visible to sender, no block either way, `accepts_connection_requests`, not connected, no pending request either way, cool-downs (30 days after decline, 7 after cancel, 30 after the recipient removed a connection with you), pending cap (25), recipient daily cap (20). Members you can't see → generic 404 `not_found` (same message as the profile endpoint). Other refusals → 409 with the reason as the code: `already_connected`, `request_pending`, `reverse_request_pending` (`details.request_id` = their request), `not_accepting_requests`, `cooldown`, `too_many_pending`, `try_later`; `cannot_request_self` 400. `reason=ask_question` or a `question` to a recipient who doesn't take questions from you → 400 `questions_not_accepted`; unknown `university_id` → 400 `invalid_university`. A concurrent duplicate (either direction) is stopped by the pending-pair unique index and answered with the same 409 codes. Notifies the recipient (in-app + email, deduplicated per request); an older request notification from the same sender is replaced |
| GET | `/connections/requests?direction=incoming\|outgoing&status=&reason=` | verified | `Page[ConnectionRequestOut {id, direction, status, reason, message, question, university: UniversityRef\|null, user: UserSummary (the other member), created_at, responded_at, connection_id}]`, newest first. `direction` required; `status` (default `pending`) and `reason` may repeat. Requests involving members blocked either way, suspended or hidden are left out |
| PATCH | `/connections/requests/{request_id:uuid}` | auth (accept: verified) | `{action: accept\|decline\|cancel}` → 200 `ConnectionRequestOut`. Accept/decline: the recipient; cancel: the sender (other member of the request → 403; anyone else or missing → 404). Guarded single-statement transitions: 409 `request_not_pending` once answered/canceled (double clicks and concurrent accepts create one connection). Accept atomically creates the connection plus a direct conversation (`ON CONFLICT`), marks the recipient's notification read and notifies the sender (in-app + email). Decline is silent. Cancel deletes the recipient's notification. A sender who was blocked, suspended or hidden since can't be accepted (404) |
| GET | `/connections?q=` | verified | `Page[ConnectionOut {id, user: UserSummary, created_at, conversation_id}]`, newest first; `q` filters by name (wildcards literal). Blocked, suspended and hidden members are left out |
| GET | `/connections/status/{user_id:uuid}` | verified | `ConnectionState {user_id, connection_status: none\|pending_outgoing\|pending_incoming\|connected, connection_id, pending_request_id, request_direction, can_request, cannot_request_reason, can_ask_question}`. Missing, hidden and blocked members all read as `none` / `unavailable` |
| DELETE | `/connections/{connection_id:uuid}` | member of the connection | 204. The other member isn't notified. The originating request becomes `removed` (`removed_at`, `removed_by_id`); 404 if it isn't yours or was already removed |

Student cards (`StudentCard`) carry the same state as `connection_status`, `pending_request_id`
and `connection_id`, next to `can_request` / `cannot_request_reason`.

### Messaging (`messages.py`)
Rules: `docs/architecture.md` D41–D46. Every `{conversation_id}` route answers **404** (same body
as a missing id) to anyone who isn't a participant. Reading needs a verified email (restricted
members can still read); opening and sending need `verified` (verified *and* not restricted).

| Method | Path | Access | Notes |
| --- | --- | --- | --- |
| GET | `/conversations?q=&cursor=&limit=` | auth + verified email | `CursorPage[ConversationSummary {id, other_user: UserSummary, last_message {seq, preview (≤140, one line), is_mine, created_at} \| null, last_message_at, unread_count, can_send, cannot_send_reason}]`. Only conversations with at least one message, ordered by `last_message_at DESC, id DESC` (cursor = that pair). `q` matches the other member's name, only for members available to you. `other_user` is masked (and `unread_count` 0) when that member is blocked either way, suspended, hidden or deleted |
| GET | `/conversations/unread-count` | auth + verified email | `{unread_conversations, unread_messages}`: messages from the other member after your read position, from members available to you. Declared before `{conversation_id:uuid}` |
| POST | `/conversations` | verified, rate-limited (60/h) | `{user_id}` → 200 `ConversationDetail`: the pair's conversation, created if missing (atomic, never a second one). Not connected (pending, declined, removed) → 409 `not_connected`; blocked either way, suspended, hidden or unknown → 404 (same as a private profile); yourself → 400 `cannot_message_self` |
| GET | `/conversations/{conversation_id:uuid}` | participant | `ConversationDetail` = summary + `last_message_seq`, `last_read_seq` (yours only), `context {reason, message, question, sent_by_me, created_at} \| null` (the accepted request, while connected), `created_at`. `cannot_send_reason`: `not_connected` \| `unavailable` \| `restricted` |
| GET | `/conversations/{conversation_id:uuid}/messages?before_seq=&after_seq=&limit=` | participant | `CursorPage[MessageOut {id, conversation_id, seq, sender_id (null once deleted), is_mine, body, created_at, client_message_id (yours only)}]`, always oldest first. No cursor: the latest `limit` (default 30, ≤ 100), `has_more` = older exist. `before_seq`: the page before it. `after_seq`: the page after it (sync/polling; repeat while `has_more`). `next_cursor` = the seq to continue from. Both cursors → 400 `invalid_cursor` |
| POST | `/conversations/{conversation_id:uuid}/messages` | participant, verified, rate-limited (20/min, 120/h) | `{body (1–4000 after cleaning), client_message_id: uuid}` → **201** `MessageOut` once stored. Same `client_message_id` again → **200** with the stored message (no duplicate, no second notification), even after messaging closed; with different text → 409 `client_message_id_reused`. Refusals: 409 `not_connected` \| `unavailable`. Notifies the other member (coalesced, D46). `sender_id` in the body is ignored |
| POST | `/conversations/{conversation_id:uuid}/read` | participant | `{up_to_seq ≥ 0}` → 200 `{last_read_seq, unread_count}`. Moves only your own position, never backwards, never past the last message. Clears the conversation's `new_message` notification once nothing is unread |

Not built: `POST /conversations/{id}/feedback` ("Was this helpful?", `conversation_feedback`),
message editing and deletion, attachments, typing indicators, read receipts.

### Questions & answers (`questions.py`)
Rules: `docs/architecture.md` D47–D52. Reading is public. Asking, answering, editing and
voting need `verified` (verified email *and* not restricted); suspended accounts have no
session. A question or answer that is hidden, removed or deleted answers **404** (same body as a
missing id), except that its author still sees their own hidden or removed post, marked by
`status`. Signed in, posts by members blocked either way are left out of every list and count
and answer 404 (signed-out reading stays public). Author and verification fields in request
bodies are ignored: the session decides who wrote a post.

`PublicAuthor {id?, display_name, headline?, is_demo, masked, profile_visible, academic_context?}`:
`id` only when the viewer may open the profile (never for signed-out visitors); masked
("UniBridge member") when the author is suspended or hidden; `null` once the account is
deleted. `academic_context` is an `AffiliationBadge` and appears only when the author consented
on that post (`share_academic_context`, default = the `show_academic_context` preference) **and**
has a public affiliation with the question's university. "Verified" means only
`academic_context.verified` (a confirmed university email); everything else is self-reported.

| Method | Path | Access | Notes |
| --- | --- | --- | --- |
| GET | `/questions?q=&university_id=&university=<slug>&category=…&sort=&unanswered=&mine=&limit=&offset=` | public (personalized) | Paged `QuestionCard {id, title, excerpt (≤220), category, university, author, answer_count, helpful_count, has_accepted_answer, created_at, edited_at, last_activity_at, is_saved, status}`. `q` (≤200): full-text match (`websearch_to_tsquery` on title A + body B) **or** a partial title match (trigram). `category` may repeat (≤15). `sort`: `newest` (default), `activity` (latest visible answer), `helpful` (votes on visible answers), `answers`, `relevant` (`ts_rank`, the default with `q`); `id` breaks every tie. `limit` ≤ 50, `offset` ≤ 1000. `mine=true` needs a session (401) and includes your hidden questions |
| POST | `/questions` | verified, rate-limited (10/h) | `{university_id, category, title (10–200, one line), body (20–5000), major_id?, course_id?, share_academic_context?}` → 201 `QuestionDetail`. The university must be active (`invalid_university` 400); a course must belong to it (`invalid_course`), a major must exist (`invalid_major`). The same title from you within 10 minutes → 409 `duplicate_question` with `details.question_id` (checked under a per-author lock, so double submits store one) |
| GET | `/questions/{question_id:uuid}` | public (personalized) | `QuestionDetail` = card fields + `body`, `major`, `course`, `share_academic_context`, `accepted_answer_id`, the first 30 `answers` (accepted first, then most helpful, then oldest), `answers_has_more`, `viewer {is_author, is_saved, can_answer, can_edit}` |
| PATCH | `/questions/{question_id:uuid}` | author, rate-limited (60/h) | `{title?, body?, category?, share_academic_context?}` → `QuestionDetail`, sets `edited_at`. Others → 403 `not_author`; hidden or removed → 409 `content_moderated` |
| DELETE | `/questions/{question_id:uuid}` | author | 204, soft delete (`deleted_at`); the question and its answers disappear for everyone |
| GET | `/questions/{question_id:uuid}/answers?limit=&offset=` | public (personalized) | Paged `AnswerOut {id, question_id, body, author, share_academic_context, is_accepted, accepted_at, helpful_count, created_at, edited_at, status, viewer {is_author, voted, can_vote, can_edit, can_accept}}`, same order as the detail |
| POST | `/questions/{question_id:uuid}/answers` | verified, rate-limited (30/h) | `{body (2–5000), share_academic_context?}` → 201 `AnswerOut`. Same text from you on the same question within 10 minutes → 409 `duplicate_answer`. Hidden question → 404. Notifies the asker (D51) |
| PATCH / DELETE | `/answers/{answer_id:uuid}` | author (PATCH rate-limited 60/h) | Edit (`edited_at`) / soft delete (204). Deleting an accepted answer clears the acceptance. `not_author` 403, `content_moderated` 409 |
| POST / DELETE | `/answers/{answer_id:uuid}/vote` | verified, rate-limited (120/h) | → `VoteState {answer_id, helpful_count, voted}`. One vote per member and answer (primary key), both directions idempotent. Your own answer → 400 `cannot_vote_own_answer` |
| POST / DELETE | `/answers/{answer_id:uuid}/accept` | the asker | → `AcceptState {question_id, accepted_answer_id}`. One accepted answer per question (partial unique index); accepting another swaps it atomically under the question's row lock. Not the asker → 403 `not_question_author`; your own answer → 400 `cannot_accept_own_answer`. Notifies the answerer (in-app) |
| POST / DELETE | `/questions/{question_id:uuid}/save` | auth | 204, idempotent. Only questions you can read (else 404) |
| GET | `/saved/questions` | auth | Paged `QuestionCard`; visibility and blocks re-applied at read time |
| GET | `/profiles/{user_id:uuid}/contributions` | verified, rate-limited with profile views | `Contributions {questions, answers, accepted_answers, helpful_votes, recent_questions (≤5 QuestionCard), recent_answers (≤5 AnswerSnippet)}` for members whose profile you may open (else the profile's 404). Plain counts, no ranking |

Not built: saving answers, answer comments, editing history, question following/subscriptions,
tags beyond categories, automatic hiding after several reports (D31).

### Saved
`GET /saved/universities` (`universities.py`), `/saved/questions` (`questions.py`),
`/saved/profiles` (`profiles.py`): auth, paged. Visibility is re-applied at read time: hidden
profiles are dropped, and only visible, non-deleted questions are returned.

### Notifications (`notifications.py`)
| Method | Path | Access | Notes |
| --- | --- | --- | --- |
| GET | `/notifications?unread_only=&cursor=` | auth | `CursorPage[{id, type, actor: UserSummary\|null, entity_type, entity_id, data, title, body, link, read_at, created_at}]`. `title`, `body` and `link` are rendered at read time from current data (connection request received → `/connections?tab=received`; accepted → the accepter's profile, or `/connections` when masked; new message → `/messages/{conversation_id}`, title "X sent you N new messages", never the text; question answered → `/questions/{id}`, "X answered your question" or "N new answers to your question"; answer accepted → `/questions/{id}#answer-{answer_id}`, "Your answer was accepted by the person who asked"; moderation notices for posts: "A moderator hid / removed one of your posts", "One of your posts is visible again") |
| GET | `/notifications/unread-count` | auth | `{count}` |
| PATCH | `/notifications/{notification_id:uuid}/read` | owner | 204 |
| POST | `/notifications/read-all` | auth | 204 |

### Safety (`safety.py`)
| Method | Path | Access | Notes |
| --- | --- | --- | --- |
| GET | `/blocks` | auth | Paged `BlockOut {user: UserSummary (unmasked for the blocker), created_at}`, newest first. Only your own blocks: no endpoint tells anyone who blocked them |
| POST | `/blocks` | auth, rate-limited (60/h) | `{user_id}` → 201 `BlockOut`. Idempotent (an existing block is returned unchanged). In one transaction under the pair lock: cancels pending requests both ways, removes the connection (its request becomes `removed` by the blocker), deletes saved-profile rows both ways and the notifications between the pair. `cannot_block_self` 400; unknown id 404. Open to any signed-in member, including unverified or restricted ones |
| DELETE | `/blocks/{user_id:uuid}` | auth | 204, idempotent. Lifts only your block; nothing blocking ended comes back |
| POST | `/reports` | auth + verified email (restricted members may still report), rate-limited (15/h) | `{target_type: user\|conversation\|question\|answer, target_id, reason, details? (≤1000), message_ids?, share_messages?}` → 201 `ReportReceipt {id, created_at}` (no status or outcome). **Posts** (`question`/`answer`): only posts you can read (else 404, also across a block); your own → 400 `cannot_report_self`; the snapshot keeps the post's text as reported (title, body, category, university or the answer and its question's title); the reported member is the author. Reporting never hides a post. **Messages** (`target_type=conversation`, `target_id` = the conversation): participants only (others 404, also after a block or removal), `message_ids` 1–20 messages *the other member* sent (`messages_required`, `invalid_messages` 400), `share_messages=true` (`consent_required` 400). The snapshot keeps exactly those messages; the reported member is the other participant. Reporting yourself 400 `cannot_report_self`; unknown account 404. The account may be hidden from you or have blocked you (same answer either way). One active (open or in review) report per reporter and target: 409 `report_already_open`. Stores a staff-only snapshot of the profile (name, headline, bio). The reporter gets a `report_received` notification; the reported member is never told. Reports never sanction anyone automatically |

Blocks are enforced everywhere members meet: search, recommendations, university and course
student lists, profiles (404, same body as a private profile), connection requests and
acceptance (404), connection status (`unavailable`), saved profiles, notifications (suppressed
and masked). Messaging applies the same rule (`available_member_clause` / pair lock): no sending, opening or
badge across a block, answered with the generic `unavailable` / 404.

### Admin (`admin.py`)
Every route checks the role itself (`ModeratorUser` = moderator or admin, `AdminUser` = admin; both
require a verified email and an active, unrestricted account). Staff shapes (`StaffUserRef`) show
real names (never masked) and **masked** emails.

| Method | Path | Access | Notes |
| --- | --- | --- | --- |
| GET | `/admin/overview` | mod | `{open_reports, in_review_reports, resolved_last_7_days, actions_last_7_days, recent_actions}` from live queries |
| GET | `/admin/reports?status=&reason=&target_user_id=&order=newest\|oldest` | mod | Paged `ReportCard`; `status` and `reason` may repeat. Moderators don't see reports about staff accounts (admins do) |
| GET | `/admin/reports/{report_id:uuid}` | mod | `ReportDetail`: reporter, details, evidence snapshot, notes, actions on the report, the account's recent history and report counts. **Every view writes a `report.viewed` audit entry**. Message reports carry only `evidence {kind: "messages", message_count, captured_at, purged}`, never the text. Post reports add `content {content_type, id, question_id, status, deleted, is_accepted}` (the post's current state) |
| POST | `/admin/reports/{report_id:uuid}/evidence` | **admin** | `{reason (3–1000)}` → `MessageEvidence {conversation_id, reported_member_name, messages [{id, seq, body, sent_at}], captured_at}`: exactly the reported messages. Audited as `report.message_evidence_viewed` with the reason. Not a message report → 400 `no_message_evidence`; purged → 409 `evidence_purged`; moderators → 403 |
| PATCH | `/admin/reports/{report_id:uuid}` | mod | `{status: in_review\|open}` → 204 (start or release a review). Closed → 409 `report_closed` |
| POST | `/admin/reports/{report_id:uuid}/notes` | mod | `{body (1–2000)}` → 201. Append-only (the database rejects UPDATE) |
| POST | `/admin/reports/{report_id:uuid}/decision` | mod | `{decision: dismiss\|no_action\|warn\|restrict\|suspend\|disable\|hide_content\|remove_content, reason (3–1000), duration_days?}` → `{status}` (`dismissed`, `resolved_no_action` or `resolved`). Row-locked: a second decision gets 409 `report_closed`. Account decisions follow the user-action rules below; a deleted account → 409 `target_unavailable`. `hide_content`/`remove_content` only on question and answer reports (else 400 `not_a_post`) and apply the content action below |
| POST | `/admin/content/{content_type: question\|answer}/{content_id:uuid}/actions` | mod | `{action: hide\|remove\|restore, reason (3–1000), report_id?}` → 201 `ModerationActionOut`. Hidden and removed posts disappear for everyone but their author; `restore` makes them visible again. Hiding or removing an accepted answer clears the acceptance. Not your own posts (403 `own_content`); moderators can't act on staff members' posts (403); already in that state → 409 `no_change`; deleted by the author → 404; `report_id` must be a report about this post (400 `invalid_report`). Writes a `moderation_actions` row and a `content.hide\|remove\|restore` audit entry; the author gets a generic in-app `moderation_notice` that never names a reporter |
| GET | `/admin/users?q=&status=&role=` | mod | Paged `StaffUserRef`; `q` matches names; admins can also look up an exact email. `status` is the effective status |
| GET | `/admin/users/{user_id:uuid}` | mod | `StaffUserDetail`: status, report counts (against and filed), last 50 moderation actions |
| POST | `/admin/users/{user_id:uuid}/actions` | mod | `{action: warn\|restrict\|suspend\|disable\|reinstate, reason, duration_days?, report_id?}` → 201 `ModerationActionOut`. Rules: nobody acts on themselves; moderators can't act on staff (403); `restrict`/`suspend` need `duration_days` (moderators ≤ 30, admins ≤ 365; `duration_not_allowed`); `disable` (indefinite suspension) is admin-only; a sanction set by an admin can only be changed by an admin (`admin_sanction`); `reinstate` on an active account → 409 `not_sanctioned`. Suspension and disabling revoke every session. The member gets a generic `moderation_notice` (in-app and, always, by email, with the support address) that never names a reporter |
| PATCH | `/admin/users/{user_id:uuid}/role` | admin + reauth (`POST /auth/reauth` within 10 min) | `{role}` → `StaffUserRef`. Not your own role (`cannot_change_own_role`); staff need a verified email; the last admin can't be demoted (`last_admin`). The first admin comes from the CLI: `python -m app.scripts.create_admin` |
| GET | `/admin/moderation/actions?target_user_id=&action=` | mod | Paged history (`moderation_actions`), newest first |
| GET | `/admin/audit-logs?action=&actor_id=` | admin | Paged; `action` is a prefix (`user.`, `report.`). Append-only: the database rejects UPDATE and DELETE |

**Planned, not implemented** (from the original design): `GET /admin/metrics`,
`POST /admin/users/{id}/reveal-email`, university, domain, major, interest and catalog
management (`/admin/universities*`, `/admin/domains*`, `/admin/majors*`, `/admin/interests`,
`/admin/catalog/*`). Staff can't list or open conversations (only reported messages, above).

### Stretch: real-time
`POST /realtime/ticket` (auth) → `{ticket}` is single-use, valid 60 s, and bound to the
session. `WS /api/v1/ws?ticket=` checks the Origin, fans out over Postgres `LISTEN/NOTIFY`,
closes on session revocation, and clients resync with `after_seq` on reconnect. Vercel can't
proxy WebSockets, so the browser connects to the API host directly.
