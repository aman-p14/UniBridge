# Backend Implementation Conventions

Every backend module follows these rules. They encode decisions from the design review
(`docs/architecture.md` §2, decisions D1–D40). When in doubt, read the foundation code they
reference; it is the canonical example.

## 1. Layout & ownership

```text
app/api/v1/<area>.py      Router: HTTP concerns only (params, guards, status codes, commit)
app/schemas/<area>.py     Pydantic request/response models (never return ORM objects)
app/services/<area>.py    Business logic + queries (no HTTP objects, never commits)
app/repositories/*.py     Only for complex reusable SQL (e.g. discovery/matching queries)
tests/test_<area>*.py     pytest + httpx tests for the area
```

* **Models and migrations are frozen** for feature work (`app/models/*`, `alembic/versions/*`).
  If you truly need a schema change, stop and report it instead of editing.
* **Do not edit shared foundation files** (`app/core/*`, `app/db/*`, `app/api/dependencies.py`,
  `app/main.py`, `app/api/v1/router.py`, `tests/conftest.py`, `tests/factories.py`,
  `app/services/{accounts,sessions,email,notifications,blocks,visibility,user_summaries,
  membership_reads,identity,audit}.py`) unless your task explicitly says so. Additive helpers
  for your area go in your own service module or `tests/helpers_<area>.py`.
* Every router module exposes `router = APIRouter(tags=[...])`; it is already registered
  in `app/api/v1/router.py` under `/api/v1`.

## 2. Routes

* Paths have **no trailing slash**: `@router.get("/universities")`.
* **UUID path params use the Starlette convertor**: `"/conversations/{conversation_id:uuid}"`
  with `conversation_id: uuid.UUID` in the signature. Declare static routes
  (`/conversations/unread-count`) *before* parameterized siblings anyway.
* Always set `response_model=` (or a return annotation) and an explicit `status_code` for
  creates (201) and no-content actions (204, `Response(status_code=204)`).
* Use `summary=` on every route; it becomes the OpenAPI operation summary the frontend reads.
* `DELETE` requests never carry a body. Use `POST /resource/delete`-style actions instead when
  a body is needed (e.g. `POST /users/me/delete {password}`).

## 3. Guards (`app/api/dependencies.py`)

| Alias | Meaning | Use for |
| --- | --- | --- |
| `CurrentUser` | signed in; CSRF checked on unsafe methods | own account/settings/data |
| `CurrentAuth` | as above, plus the `UserSession` (`ctx.user`, `ctx.session`) | logout, sessions, re-auth |
| `VerifiedUser` | + email verified + not restricted | **every social write** AND **every endpoint returning other members' data** (search, recommendations, profiles, university student lists) |
| `OptionalUser` | user or None (never raises) | public GETs that personalize (`is_saved`) |
| `ModeratorUser` / `AdminUser` | platform roles | `/admin/*` |
| `require_recent_reauth(ctx)` | password confirmed in the last 10 min | role changes, email reveal |

Object-level authorization (owner, participant, author, recipient) is always checked in the
service. A missing object and a forbidden object both return **404** unless the caller is
legitimately allowed to know it exists.

## 4. Transactions

* One `AsyncSession` per request (`db: DbSession`). **Services never commit**; they `flush()`
  when they need generated values. **The route calls `await db.commit()` once**, after all
  writes. A request that writes without committing fails tests (`has_uncommitted_writes`).
* Inserts that can race on a unique key go in a SAVEPOINT and map violations to stable errors:
  ```python
  try:
      async with db.begin_nested():
          db.add(row); await db.flush()
  except IntegrityError as exc:
      raise conflict_from_integrity_error(exc) from exc   # app.core.db_errors
  ```
  Or use `insert(...).on_conflict_do_nothing(...)` / `on_conflict_do_update(...)` (for partial
  unique indexes pass `index_where=text("<same predicate>")`).
* **State transitions are single guarded statements**, never read-check-write:
  `update(ConnectionRequest).where(id == x, status == PENDING, recipient_id == me).values(...).returning(...)`.
  0 rows means 404 (not yours) or 409 (`request_not_pending`, `already_*`).
* **Single-use tokens and attempt counters**: consume atomically with
  `UPDATE ... WHERE token_hash = :h AND used_at IS NULL AND expires_at > now() RETURNING ...`;
  for 6-digit codes, increment `attempts` with a guarded UPDATE (`attempts < max`) *and commit
  it* before comparing the code, so failures count.
* Account deletion and other bulk deletes use Core `delete(Model).where(...)` so database FK
  actions do the work (never `session.delete(user)`).
* Relationships are `lazy="raise"`: load with `selectinload`/`joinedload` or explicit joins.
  `expire_on_commit=False`, so objects stay readable after commit.

## 5. Abuse controls

* Rate limits: `await rate_limit.check("<name>", subject)` with names from `LIMITS` in
  `app/core/rate_limit.py` (add a new name there if your area needs one; that file is
  shared, so add, don't change). Subjects: `client_ip(request)` for anonymous endpoints,
  `user.id` for authenticated ones, `keyed_digest(email, purpose="ratelimit")` for emails. Check
  limits **before** expensive work. Counters commit independently.
* Free text uses the schema types in `app/schemas/common.py`: `SingleLine(n)`, `MultiLine(n)`,
  `DisplayName`, `Headline`, `SafeUrl`. They strip control/invisible characters and block
  impersonation. Never accept raw `str` for user-visible text.
* Never put user-written text (messages, request notes, question bodies) into emails or
  notification `data`. Notification `data` holds IDs/counts only.

## 6. Privacy helpers (single sources of truth)

| Need | Use |
| --- | --- |
| Can viewer open this profile? | `visibility.can_view_profile(db, viewer_id, owner_id)` |
| Filter people lists in SQL | `visibility.visible_to_viewer_clause(viewer_id)` (needs joins to `UserPreferences` and `StudentProfile`) |
| Block checks | `blocks.is_blocked_between`, `blocks.not_blocked_clause`, `blocks.blocked_either_way_ids` |
| Trusted verification in SQL | `visibility.trusted_verification_clause(MembershipAlias)` |
| Active accounts in SQL | `identity.effectively_active_clause(now)` |
| Member shown on authenticated surfaces | `user_summaries.build_user_summaries(db, ids, viewer_id=me, university_id=...)` (blocked/hidden/suspended users come back `masked=True`) |
| Author of public Q&A | `user_summaries.build_public_authors(...)`; drop `academic_context` unless the post has `share_academic_context` |
| Own memberships | `membership_reads.list_user_memberships_out(db, user_id)` |
| Who is listed in discovery | `eligibility.discoverable_member_clause(now)`, `eligibility.verified_contributor_membership(alias)`; counts: `eligibility.verified_contributor_counts(...)`, `eligibility.suppress_small_count(n)` |
| Can sender request recipient? | `connection_rules.evaluate_requests(db, sender, ids)` → `{id: RequestEligibility(can_request, reason, can_ask_question, incoming_request_id, outgoing_request_id, connection_id)}`. Use it for `StudentCard`, `viewer_context`, `GET /connections/status/{id}` **and** request creation (`connections.state_from_eligibility` turns it into a `ConnectionState`) |
| Notifications | `notifications.notify(...)`, `notify_new_message(...)`, `mark_conversation_notifications_read(...)` |
| Email | `email.enqueue_email(...)` + templates in `app/services/email.py` |
| Audit | `audit.record_audit(db, actor_id=..., action="area.verb", target_type=..., target_id=..., details={...})` |

Rules:
* Only **public** memberships (`is_public`) ever appear in, or influence, anything another
  member sees: badges, filters, scores, explanations.
* Hidden attributes never leak through filters, scores, `match_reasons` or counts. Aggregate
  counts include only discoverable members and are suppressed below 5 ("Fewer than 5").
* Unverified relationships are "self-reported" (`AffiliationBadge.verified = false`).
* `is_international` is display-only (when set); it is never used in matching or filters.
* People endpoints cap offset at `settings.people_search_max_offset` (500).

## 7. Pagination & ordering

* Directory/search lists: `params: PageParamsDep` → `Page[T]` via `paginate_scalars` /
  `paginate_rows` (`app/utilities/pagination.py`). **Every ORDER BY ends with a unique
  tiebreaker** (`..., Model.id`).
* Live feeds (messages, conversations, notifications): cursors → `CursorPage[T]`.
  Messages use `seq` (`?before_seq=` / `?after_seq=`); conversations use
  `(last_message_at, id)`; notifications use `(created_at, id)` (`encode_cursor`/`decode_cursor`).

## 8. Errors

Raise `AppError` subclasses from `app/core/exceptions.py` (`NotFoundError`, `ForbiddenError`,
`ConflictError(code=...)`, `BadRequestError(code=...)`, `RateLimitedError`). Use the specific
`code=` values listed in `docs/api.md`; the frontend switches on them. Messages are friendly,
sentence-case and never echo input values or reveal whether hidden accounts exist.

## 9. Testing

* Run: `cd backend && TEST_DATABASE_URL=postgresql+asyncpg://unibridge:unibridge@localhost:5432/ub_test_<area> .venv/bin/pytest -q tests/test_<area>*.py`
  (use **your own** database name when running alongside other test runs; it is created
  automatically). Also run `.venv/bin/ruff check app tests` and `.venv/bin/ruff format app tests`.
* Fixtures: `db` (arrange/assert; call `db.expire_all()` before asserting on rows changed by
  requests), `client` (anonymous), `make_client(user)` (signed-in client with CSRF header).
  Factories: `tests/factories.py` (`create_user`, `create_discoverable_user`, `create_university`,
  `create_major`, `create_course`, `create_membership`, `create_interest`, `create_skill`,
  `add_interests`, `add_skills`, `add_courses`).
* Emails: assert on `EmailOutbox` rows (decrypt with `app.core.security.decrypt_text`) or the
  `/api/v1/dev/outbox` endpoint.
* Cover: happy path, validation, auth (401), guards (403 `email_not_verified`,
  `account_restricted`, roles), object-level authorization (another user's resource → 404),
  privacy (blocked/hidden/private data never returned), and the area's race-prone transitions.
