"""Public university Q&A: questions, answers, helpful votes, accepted answers, saved questions,
and a member's public contributions.

Policy (docs/architecture.md D47-D52):

* **Reading is public.** Anyone can read visible questions and answers; hidden, removed or
  deleted posts answer 404 like a missing one (authors still see their own hidden or removed
  posts, marked as such). Authors appear as ``PublicAuthor`` (no id or headline unless you may
  open the profile; never for signed-out visitors; masked when suspended or hidden by
  moderators).
* **Posting** needs a verified, unrestricted account (route guard). A question belongs to an
  active university; a course must be one of its courses. Duplicate submissions (same text
  within ``DUPLICATE_WINDOW``) are refused, serialized per author by an advisory lock.
* **Academic context** is shown only with per-post consent and only from a *public*
  affiliation with the question's university. "Verified" comes only from institutional
  verification (``AffiliationBadge.verified``); an accepted answer is the asker's choice, not
  a verification.
* **Blocks:** while either member blocks the other, neither sees the other's questions or
  answers when signed in (lists, counts, detail = 404), so neither can answer, vote on, accept,
  save or report the other's posts, and no notification crosses the block. Signed-out reading
  stays public: the block stops contact, it doesn't make public posts secret.
* **Votes:** one helpful vote per member per answer (primary key), not on your own answer;
  totals are counted per page, never stored.
* **Accepted answer:** chosen by the asker, not their own answer, one per question (partial
  unique index), only a visible answer (CHECK). Swapping happens in one transaction under the
  question's row lock; hiding, removing or deleting an answer clears it in the same write.
* **Ownership:** only authors edit (while visible) or delete (soft delete) their posts. A deleted
  question takes its answers out of view with it.

Nothing here commits; the route does.
"""

from __future__ import annotations

import hashlib
import uuid
from collections.abc import Sequence
from datetime import UTC, datetime, timedelta

from sqlalchemy import and_, delete, exists, func, or_, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.sql.elements import ColumnElement

from app.core.enums import ContentStatus, NotificationType, QuestionCategory, UserStatus
from app.core.exceptions import BadRequestError, ConflictError, ForbiddenError, NotFoundError
from app.models.notification import Notification
from app.models.profile import StudentProfile
from app.models.qa import Answer, AnswerVote, Question
from app.models.saved import SavedQuestion
from app.models.university import Course, Major, University
from app.models.user import User, UserPreferences
from app.schemas.common import PublicAuthor
from app.schemas.questions import (
    ANSWERS_PAGE,
    EXCERPT_LENGTH,
    AcceptState,
    AnswerCreate,
    AnswerOut,
    AnswerSnippet,
    AnswerUpdate,
    AnswerViewer,
    Contributions,
    QuestionCard,
    QuestionCreate,
    QuestionDetail,
    QuestionSort,
    QuestionUpdate,
    QuestionViewer,
    VoteState,
)
from app.schemas.refs import CourseRef, MajorRef, UniversityRef
from app.services.blocks import is_blocked_between, not_blocked_clause
from app.services.email import question_answered_email
from app.services.notifications import notify, notify_question_answered
from app.services.profiles import PROFILE_NOT_FOUND
from app.services.universities import contains_pattern
from app.services.user_summaries import (
    build_public_authors,
    choose_affiliation,
    public_affiliations,
)
from app.services.visibility import can_view_profile
from app.utilities.pagination import PageParams, paginate_scalars

QUESTION_NOT_FOUND = "We couldn't find that question."
ANSWER_NOT_FOUND = "We couldn't find that answer."
MODERATED = "A moderator hid this post, so it can't be edited."
DUPLICATE_WINDOW = timedelta(minutes=10)
ANSWER_ENTITY = "answer"
QUESTION_ENTITY = "question"


# --- Visibility -------------------------------------------------------------------------------


def _visible_questions(viewer_id: uuid.UUID | None) -> list[ColumnElement[bool]]:
    clauses: list[ColumnElement[bool]] = [
        Question.status == ContentStatus.VISIBLE,
        Question.deleted_at.is_(None),
    ]
    if viewer_id is not None:
        clauses.append(not_blocked_clause(viewer_id, Question.author_id))
    return clauses


def _visible_answers(viewer_id: uuid.UUID | None) -> list[ColumnElement[bool]]:
    clauses: list[ColumnElement[bool]] = [
        Answer.status == ContentStatus.VISIBLE,
        Answer.deleted_at.is_(None),
    ]
    if viewer_id is not None:
        clauses.append(not_blocked_clause(viewer_id, Answer.author_id))
    return clauses


def _excerpt(body: str) -> str:
    text = " ".join(body.split())
    return text if len(text) <= EXCERPT_LENGTH else text[: EXCERPT_LENGTH - 1].rstrip() + "…"


def can_participate(user: User | None) -> bool:
    """Verified and unrestricted (suspended accounts can't be signed in at all)."""
    return (
        user is not None
        and user.is_email_verified
        and user.effective_status(datetime.now(UTC)) is not UserStatus.RESTRICTED
    )


async def _readable_question(
    db: AsyncSession,
    viewer: User | None,
    question_id: uuid.UUID,
    *,
    for_update: bool = False,
    own_moderated: bool = True,
) -> Question:
    """The question if ``viewer`` may read it (authors also read their own hidden or removed
    questions when ``own_moderated``); otherwise 404, identical to a missing id."""
    stmt = select(Question).where(Question.id == question_id, Question.deleted_at.is_(None))
    if for_update:
        stmt = stmt.with_for_update()
    question = (
        await db.execute(stmt.execution_options(populate_existing=True))
    ).scalar_one_or_none()
    if question is None:
        raise NotFoundError(QUESTION_NOT_FOUND)
    is_author = viewer is not None and question.author_id == viewer.id
    if is_author:
        if own_moderated or question.status is ContentStatus.VISIBLE:
            return question
        raise NotFoundError(QUESTION_NOT_FOUND)
    if question.status is not ContentStatus.VISIBLE:
        raise NotFoundError(QUESTION_NOT_FOUND)
    if (
        viewer is not None
        and question.author_id is not None
        and await is_blocked_between(db, viewer.id, question.author_id)
    ):
        raise NotFoundError(QUESTION_NOT_FOUND)
    return question


async def _readable_answer(
    db: AsyncSession, viewer: User, answer_id: uuid.UUID, *, own_moderated: bool = False
) -> tuple[Answer, Question]:
    """A visible answer of a question the viewer may read (404 otherwise)."""
    answer = (
        await db.execute(
            select(Answer)
            .where(Answer.id == answer_id, Answer.deleted_at.is_(None))
            .execution_options(populate_existing=True)
        )
    ).scalar_one_or_none()
    if answer is None:
        raise NotFoundError(ANSWER_NOT_FOUND)
    try:
        question = await _readable_question(db, viewer, answer.question_id, own_moderated=False)
    except NotFoundError as exc:
        raise NotFoundError(ANSWER_NOT_FOUND) from exc
    is_author = answer.author_id == viewer.id
    if answer.status is not ContentStatus.VISIBLE and not (is_author and own_moderated):
        raise NotFoundError(ANSWER_NOT_FOUND)
    if (
        not is_author
        and answer.author_id is not None
        and await is_blocked_between(db, viewer.id, answer.author_id)
    ):
        raise NotFoundError(ANSWER_NOT_FOUND)
    return answer, question


# --- Batch lookups (a fixed number of queries per page) ------------------------------------


async def _authors(
    db: AsyncSession,
    viewer_id: uuid.UUID | None,
    posts: Sequence[tuple[uuid.UUID | None, uuid.UUID | None, bool]],
) -> dict[tuple[uuid.UUID, uuid.UUID | None, bool], PublicAuthor]:
    """``PublicAuthor`` per (author, post university, consent): academic context only with
    consent, and only the author's public affiliation with that university."""
    ids = {author for author, _, _ in posts if author is not None}
    if not ids:
        return {}
    identities = await build_public_authors(db, ids, viewer_id=viewer_id, university_id=None)
    affiliations = await public_affiliations(db, ids)
    result: dict[tuple[uuid.UUID, uuid.UUID | None, bool], PublicAuthor] = {}
    for author, university, share in posts:
        if author is None or author not in identities:
            continue
        base = identities[author]
        context = (
            choose_affiliation(affiliations.get(author, []), university)
            if share and not base.masked and university is not None
            else None
        )
        result[(author, university, share)] = base.model_copy(update={"academic_context": context})
    return result


def _author(
    authors: dict[tuple[uuid.UUID, uuid.UUID | None, bool], PublicAuthor],
    author_id: uuid.UUID | None,
    university_id: uuid.UUID | None,
    share: bool,
) -> PublicAuthor | None:
    return authors.get((author_id, university_id, share)) if author_id is not None else None


async def _universities(
    db: AsyncSession, ids: set[uuid.UUID | None]
) -> dict[uuid.UUID, UniversityRef]:
    wanted = {i for i in ids if i is not None}
    if not wanted:
        return {}
    rows = (await db.execute(select(University).where(University.id.in_(wanted)))).scalars()
    return {u.id: UniversityRef.model_validate(u) for u in rows}


async def _question_stats(
    db: AsyncSession, viewer_id: uuid.UUID | None, question_ids: Sequence[uuid.UUID]
) -> dict[uuid.UUID, tuple[int, int, bool, datetime | None]]:
    """(answer count, helpful votes, has accepted answer, latest answer time) per question,
    over the answers this viewer can see."""
    if not question_ids:
        return {}
    votes = (
        select(AnswerVote.answer_id, func.count().label("n"))
        .group_by(AnswerVote.answer_id)
        .subquery()
    )
    rows = await db.execute(
        select(
            Answer.question_id,
            func.count(Answer.id),
            func.coalesce(func.sum(votes.c.n), 0),
            func.bool_or(Answer.is_accepted),
            func.max(Answer.created_at),
        )
        .outerjoin(votes, votes.c.answer_id == Answer.id)
        .where(Answer.question_id.in_(question_ids), *_visible_answers(viewer_id))
        .group_by(Answer.question_id)
    )
    return {
        qid: (int(count), int(helpful), bool(accepted), latest)
        for qid, count, helpful, accepted, latest in rows.all()
    }


async def _saved_ids(
    db: AsyncSession, viewer_id: uuid.UUID | None, question_ids: Sequence[uuid.UUID]
) -> set[uuid.UUID]:
    if viewer_id is None or not question_ids:
        return set()
    rows = await db.execute(
        select(SavedQuestion.question_id).where(
            SavedQuestion.user_id == viewer_id, SavedQuestion.question_id.in_(question_ids)
        )
    )
    return set(rows.scalars())


async def _cards(
    db: AsyncSession, viewer_id: uuid.UUID | None, questions: Sequence[Question]
) -> list[QuestionCard]:
    ids = [q.id for q in questions]
    stats = await _question_stats(db, viewer_id, ids)
    saved = await _saved_ids(db, viewer_id, ids)
    universities = await _universities(db, {q.university_id for q in questions})
    authors = await _authors(
        db, viewer_id, [(q.author_id, q.university_id, q.share_academic_context) for q in questions]
    )
    cards = []
    for q in questions:
        count, helpful, accepted, latest = stats.get(q.id, (0, 0, False, None))
        cards.append(
            QuestionCard(
                id=q.id,
                title=q.title,
                excerpt=_excerpt(q.body),
                category=q.category,
                university=universities.get(q.university_id) if q.university_id else None,
                author=_author(authors, q.author_id, q.university_id, q.share_academic_context),
                answer_count=count,
                helpful_count=helpful,
                has_accepted_answer=accepted,
                created_at=q.created_at,
                edited_at=q.edited_at,
                last_activity_at=max(q.created_at, latest) if latest else q.created_at,
                is_saved=q.id in saved,
                status=q.status,
            )
        )
    return cards


async def _answer_outs(
    db: AsyncSession, viewer: User | None, question: Question, answers: Sequence[Answer]
) -> list[AnswerOut]:
    ids = [a.id for a in answers]
    helpful = (
        dict(
            (
                await db.execute(
                    select(AnswerVote.answer_id, func.count())
                    .where(AnswerVote.answer_id.in_(ids))
                    .group_by(AnswerVote.answer_id)
                )
            ).all()
        )
        if ids
        else {}
    )
    voted = (
        set(
            (
                await db.execute(
                    select(AnswerVote.answer_id).where(
                        AnswerVote.answer_id.in_(ids), AnswerVote.user_id == viewer.id
                    )
                )
            ).scalars()
        )
        if ids and viewer is not None
        else set()
    )
    authors = await _authors(
        db,
        viewer.id if viewer else None,
        [(a.author_id, question.university_id, a.share_academic_context) for a in answers],
    )
    eligible = can_participate(viewer)
    asker = viewer is not None and question.author_id == viewer.id
    outs = []
    for a in answers:
        mine = viewer is not None and a.author_id == viewer.id
        visible = a.status is ContentStatus.VISIBLE and question.status is ContentStatus.VISIBLE
        outs.append(
            AnswerOut(
                id=a.id,
                question_id=a.question_id,
                body=a.body,
                author=_author(
                    authors, a.author_id, question.university_id, a.share_academic_context
                ),
                share_academic_context=a.share_academic_context,
                is_accepted=a.is_accepted,
                accepted_at=a.accepted_at,
                helpful_count=int(helpful.get(a.id, 0)),
                created_at=a.created_at,
                edited_at=a.edited_at,
                status=a.status,
                viewer=AnswerViewer(
                    is_author=mine,
                    voted=a.id in voted,
                    can_vote=eligible and visible and not mine,
                    can_edit=eligible and visible and mine,
                    can_accept=eligible and visible and asker and not mine,
                ),
            )
        )
    return outs


def _answers_stmt(viewer: User | None, question_id: uuid.UUID):
    """Visible answers (plus the viewer's own hidden ones): accepted first, then most helpful,
    then oldest; ``id`` breaks ties so pages never overlap."""
    votes = (
        select(func.count())
        .where(AnswerVote.answer_id == Answer.id)
        .correlate(Answer)
        .scalar_subquery()
    )
    visible = and_(*_visible_answers(viewer.id if viewer else None))
    own = and_(Answer.author_id == viewer.id, Answer.deleted_at.is_(None)) if viewer else None
    return (
        select(Answer)
        .where(Answer.question_id == question_id, or_(visible, own) if own is not None else visible)
        .order_by(Answer.is_accepted.desc(), votes.desc(), Answer.created_at.asc(), Answer.id.asc())
    )


# --- Reading ----------------------------------------------------------------------------------


async def list_questions(
    db: AsyncSession,
    viewer: User | None,
    *,
    q: str | None,
    university_id: uuid.UUID | None,
    university_slug: str | None,
    categories: Sequence[QuestionCategory],
    sort: QuestionSort | None,
    unanswered: bool,
    mine: bool,
    params: PageParams,
) -> tuple[list[QuestionCard], int]:
    """Bounded, stably ordered pages (``id`` breaks every tie). ``mine`` lists your own
    questions, including ones moderators hid (marked), but not deleted ones."""
    viewer_id = viewer.id if viewer else None
    stmt = select(Question)
    if mine:
        assert viewer is not None  # the route requires a session
        stmt = stmt.where(Question.author_id == viewer.id, Question.deleted_at.is_(None))
    else:
        stmt = stmt.where(*_visible_questions(viewer_id))
    if university_id is not None:
        stmt = stmt.where(Question.university_id == university_id)
    if university_slug:
        stmt = stmt.where(
            Question.university_id.in_(
                select(University.id).where(University.slug == university_slug)
            )
        )
    if categories:
        stmt = stmt.where(Question.category.in_(categories))
    if unanswered:
        stmt = stmt.where(
            ~exists().where(Answer.question_id == Question.id, *_visible_answers(viewer_id))
        )
    query = func.websearch_to_tsquery("english", q) if q else None
    if query is not None:
        stmt = stmt.where(
            or_(
                Question.search_vector.op("@@")(query),
                Question.title.ilike(contains_pattern(q or ""), escape="\\"),
            )
        )
    sort = sort or (QuestionSort.RELEVANT if q else QuestionSort.NEWEST)
    visible_answer = and_(Answer.question_id == Question.id, *_visible_answers(viewer_id))
    match sort:
        case QuestionSort.RELEVANT if query is not None:
            order = [func.ts_rank(Question.search_vector, query).desc()]
        case QuestionSort.ACTIVITY:
            latest = select(func.max(Answer.created_at)).where(visible_answer).correlate(Question)
            order = [
                func.greatest(
                    Question.created_at,
                    func.coalesce(latest.scalar_subquery(), Question.created_at),
                ).desc()
            ]
        case QuestionSort.ANSWERS:
            order = [
                select(func.count())
                .where(visible_answer)
                .correlate(Question)
                .scalar_subquery()
                .desc()
            ]
        case QuestionSort.HELPFUL:
            helpful = (
                select(func.count())
                .select_from(AnswerVote)
                .join(Answer, Answer.id == AnswerVote.answer_id)
                .where(visible_answer)
                .correlate(Question)
                .scalar_subquery()
            )
            order = [helpful.desc()]
        case _:
            order = []
    stmt = stmt.order_by(*order, Question.created_at.desc(), Question.id.desc())
    rows, total = await paginate_scalars(db, stmt, params)
    return await _cards(db, viewer_id, rows), total


async def get_question(
    db: AsyncSession, viewer: User | None, question_id: uuid.UUID
) -> QuestionDetail:
    question = await _readable_question(db, viewer, question_id)
    viewer_id = viewer.id if viewer else None
    answers = list(
        (await db.execute(_answers_stmt(viewer, question.id).limit(ANSWERS_PAGE + 1))).scalars()
    )
    has_more = len(answers) > ANSWERS_PAGE
    answers = answers[:ANSWERS_PAGE]
    [card] = await _cards(db, viewer_id, [question])
    major = await db.get(Major, question.major_id) if question.major_id else None
    course = await db.get(Course, question.course_id) if question.course_id else None
    accepted = next(
        (a.id for a in answers if a.is_accepted and a.status is ContentStatus.VISIBLE), None
    )
    if accepted is None and card.has_accepted_answer:  # accepted answer beyond the first page
        accepted = (
            await db.execute(
                select(Answer.id).where(
                    Answer.question_id == question.id,
                    Answer.is_accepted,
                    *_visible_answers(viewer_id),
                )
            )
        ).scalar_one_or_none()
    is_author = viewer is not None and question.author_id == viewer.id
    visible = question.status is ContentStatus.VISIBLE
    return QuestionDetail(
        id=question.id,
        title=question.title,
        body=question.body,
        category=question.category,
        university=card.university,
        major=MajorRef.model_validate(major) if major else None,
        course=CourseRef.model_validate(course) if course else None,
        author=card.author,
        share_academic_context=question.share_academic_context,
        status=question.status,
        created_at=question.created_at,
        edited_at=question.edited_at,
        answer_count=card.answer_count,
        accepted_answer_id=accepted,
        answers=await _answer_outs(db, viewer, question, answers),
        answers_has_more=has_more,
        viewer=QuestionViewer(
            is_author=is_author,
            is_saved=card.is_saved,
            can_answer=visible and can_participate(viewer),
            can_edit=visible and is_author and can_participate(viewer),
        ),
    )


async def list_answers(
    db: AsyncSession, viewer: User | None, question_id: uuid.UUID, params: PageParams
) -> tuple[list[AnswerOut], int]:
    question = await _readable_question(db, viewer, question_id)
    rows, total = await paginate_scalars(db, _answers_stmt(viewer, question.id), params)
    return await _answer_outs(db, viewer, question, rows), total


# --- Writing questions ----------------------------------------------------------------------


async def _author_lock(db: AsyncSession, user_id: uuid.UUID, kind: str) -> None:
    """Serialize one member's submissions of one kind, so a double-click can't slip two
    identical posts past the duplicate check."""
    digest = hashlib.sha256(f"qa:{kind}:{user_id}".encode()).digest()
    await db.execute(
        select(func.pg_advisory_xact_lock(int.from_bytes(digest[:8], "big", signed=True)))
    )


async def _share_default(db: AsyncSession, user_id: uuid.UUID, requested: bool | None) -> bool:
    if requested is not None:
        return requested
    preference = await db.scalar(
        select(UserPreferences.show_academic_context).where(UserPreferences.user_id == user_id)
    )
    return bool(preference)


async def create_question(db: AsyncSession, user: User, data: QuestionCreate) -> QuestionDetail:
    university = await db.get(University, data.university_id)
    if university is None or not university.is_active:
        raise BadRequestError("Choose a valid university.", code="invalid_university")
    if data.major_id is not None and await db.get(Major, data.major_id) is None:
        raise BadRequestError("Choose a valid major.", code="invalid_major")
    if data.course_id is not None:
        course = await db.get(Course, data.course_id)
        if (
            course is None
            or course.university_id != university.id
            or course.status is not ContentStatus.VISIBLE
        ):
            raise BadRequestError("Choose a course from this university.", code="invalid_course")
    await _author_lock(db, user.id, "question")
    duplicate = await db.scalar(
        select(Question.id).where(
            Question.author_id == user.id,
            Question.university_id == university.id,
            Question.title == data.title,
            Question.deleted_at.is_(None),
            Question.created_at > func.now() - DUPLICATE_WINDOW,
        )
    )
    if duplicate is not None:
        raise ConflictError(
            "You just asked this question. Open it instead of posting it again.",
            code="duplicate_question",
            details={"question_id": str(duplicate)},
        )
    question = Question(
        author_id=user.id,
        university_id=university.id,
        major_id=data.major_id,
        course_id=data.course_id,
        category=data.category,
        title=data.title,
        body=data.body,
        share_academic_context=await _share_default(db, user.id, data.share_academic_context),
    )
    db.add(question)
    await db.flush()
    await db.refresh(question)
    return await get_question(db, user, question.id)


async def _own_question(db: AsyncSession, user: User, question_id: uuid.UUID) -> Question:
    question = await _readable_question(db, user, question_id, for_update=True)
    if question.author_id != user.id:
        raise ForbiddenError(
            "Only the person who asked can change this question.", code="not_author"
        )
    return question


async def update_question(
    db: AsyncSession, user: User, question_id: uuid.UUID, data: QuestionUpdate
) -> QuestionDetail:
    question = await _own_question(db, user, question_id)
    if question.status is not ContentStatus.VISIBLE:
        raise ConflictError(MODERATED, code="content_moderated")
    fields = data.model_dump(exclude_unset=True, exclude_none=True)
    if fields:
        for name, value in fields.items():
            setattr(question, name, value)
        question.edited_at = datetime.now(UTC)
        await db.flush()
    return await get_question(db, user, question.id)


async def delete_question(db: AsyncSession, user: User, question_id: uuid.UUID) -> None:
    """Soft delete: the question and its answers leave every list and page; the rows stay for
    reports and moderation history (purged later by retention)."""
    question = await _own_question(db, user, question_id)
    question.deleted_at = datetime.now(UTC)
    await db.flush()


# --- Answers ----------------------------------------------------------------------------------


async def create_answer(
    db: AsyncSession, user: User, question_id: uuid.UUID, data: AnswerCreate
) -> AnswerOut:
    question = await _readable_question(db, user, question_id, own_moderated=False)
    await _author_lock(db, user.id, "answer")
    duplicate = await db.scalar(
        select(Answer.id).where(
            Answer.question_id == question.id,
            Answer.author_id == user.id,
            Answer.body == data.body,
            Answer.deleted_at.is_(None),
            Answer.created_at > func.now() - DUPLICATE_WINDOW,
        )
    )
    if duplicate is not None:
        raise ConflictError(
            "You already posted this answer.",
            code="duplicate_answer",
            details={"answer_id": str(duplicate)},
        )
    answer = Answer(
        question_id=question.id,
        author_id=user.id,
        body=data.body,
        share_academic_context=await _share_default(db, user.id, data.share_academic_context),
    )
    db.add(answer)
    await db.flush()
    await db.refresh(answer)
    if question.author_id is not None and question.author_id != user.id:
        await notify_question_answered(
            db,
            asker_id=question.author_id,
            answerer_id=user.id,
            question_id=question.id,
            answer_id=answer.id,
            email=question_answered_email(
                await _display_name(db, question.author_id), str(question.id)
            ),
        )
    [out] = await _answer_outs(db, user, question, [answer])
    return out


async def _display_name(db: AsyncSession, user_id: uuid.UUID) -> str:
    return (
        await db.scalar(
            select(StudentProfile.display_name).where(StudentProfile.user_id == user_id)
        )
    ) or ""


async def _own_answer(
    db: AsyncSession, user: User, answer_id: uuid.UUID
) -> tuple[Answer, Question]:
    answer, question = await _readable_answer(db, user, answer_id, own_moderated=True)
    if answer.author_id != user.id:
        raise ForbiddenError("Only the author can change this answer.", code="not_author")
    return answer, question


async def update_answer(
    db: AsyncSession, user: User, answer_id: uuid.UUID, data: AnswerUpdate
) -> AnswerOut:
    answer, question = await _own_answer(db, user, answer_id)
    if answer.status is not ContentStatus.VISIBLE:
        raise ConflictError(MODERATED, code="content_moderated")
    fields = data.model_dump(exclude_unset=True, exclude_none=True)
    if fields:
        for name, value in fields.items():
            setattr(answer, name, value)
        answer.edited_at = datetime.now(UTC)
        await db.flush()
    [out] = await _answer_outs(db, user, question, [answer])
    return out


async def delete_answer(db: AsyncSession, user: User, answer_id: uuid.UUID) -> None:
    """Soft delete; an accepted answer stops being accepted in the same write."""
    answer, _ = await _own_answer(db, user, answer_id)
    await db.execute(
        update(Answer)
        .where(Answer.id == answer.id)
        .values(deleted_at=func.now(), is_accepted=False, accepted_at=None)
        .execution_options(synchronize_session=False)
    )


# --- Votes and accepted answers ---------------------------------------------------------------


async def _vote_state(db: AsyncSession, user_id: uuid.UUID, answer_id: uuid.UUID) -> VoteState:
    count, mine = (
        await db.execute(
            select(func.count(), func.count().filter(AnswerVote.user_id == user_id)).where(
                AnswerVote.answer_id == answer_id
            )
        )
    ).one()
    return VoteState(answer_id=answer_id, helpful_count=int(count), voted=bool(mine))


async def vote(db: AsyncSession, user: User, answer_id: uuid.UUID) -> VoteState:
    """Idempotent: a second vote (double click, retry, concurrent request) changes nothing."""
    answer, _ = await _readable_answer(db, user, answer_id)
    if answer.author_id == user.id:
        raise BadRequestError("You can't vote for your own answer.", code="cannot_vote_own_answer")
    await db.execute(
        insert(AnswerVote).values(answer_id=answer.id, user_id=user.id).on_conflict_do_nothing()
    )
    return await _vote_state(db, user.id, answer.id)


async def unvote(db: AsyncSession, user: User, answer_id: uuid.UUID) -> VoteState:
    """Idempotent."""
    answer, _ = await _readable_answer(db, user, answer_id)
    await db.execute(
        delete(AnswerVote)
        .where(AnswerVote.answer_id == answer.id, AnswerVote.user_id == user.id)
        .execution_options(synchronize_session=False)
    )
    return await _vote_state(db, user.id, answer.id)


async def accept(db: AsyncSession, user: User, answer_id: uuid.UUID) -> AcceptState:
    """The asker marks one answer as accepted (replacing any other, atomically)."""
    answer, question = await _readable_answer(db, user, answer_id)
    if question.author_id != user.id:
        raise ForbiddenError(
            "Only the person who asked can accept an answer.", code="not_question_author"
        )
    if answer.author_id == user.id:
        raise BadRequestError("You can't accept your own answer.", code="cannot_accept_own_answer")
    # Row lock on the question: two accepts (two tabs) are applied one after the other.
    await db.execute(select(Question.id).where(Question.id == question.id).with_for_update())
    current = await db.scalar(
        select(Answer.id).where(Answer.question_id == question.id, Answer.is_accepted)
    )
    if current == answer.id:
        return AcceptState(question_id=question.id, accepted_answer_id=answer.id)
    await db.execute(
        update(Answer)
        .where(Answer.question_id == question.id, Answer.is_accepted)
        .values(is_accepted=False, accepted_at=None)
        .execution_options(synchronize_session=False)
    )
    accepted = (
        await db.execute(
            update(Answer)
            .where(
                Answer.id == answer.id,
                Answer.status == ContentStatus.VISIBLE,
                Answer.deleted_at.is_(None),
            )
            .values(is_accepted=True, accepted_at=func.now())
            .returning(Answer.id)
            .execution_options(synchronize_session=False)
        )
    ).scalar_one_or_none()
    if accepted is None:  # hidden or deleted since it was read
        raise NotFoundError(ANSWER_NOT_FOUND)
    if answer.author_id is not None:
        # One "accepted" notification per answer: accepting again replaces the old one.
        await db.execute(
            delete(Notification)
            .where(
                Notification.user_id == answer.author_id,
                Notification.type == NotificationType.ANSWER_MARKED_HELPFUL,
                Notification.entity_id == answer.id,
            )
            .execution_options(synchronize_session=False)
        )
        await notify(
            db,
            user_id=answer.author_id,
            type_=NotificationType.ANSWER_MARKED_HELPFUL,
            actor_id=user.id,
            entity_type=ANSWER_ENTITY,
            entity_id=answer.id,
            data={"question_id": str(question.id)},
        )
    return AcceptState(question_id=question.id, accepted_answer_id=answer.id)


async def unaccept(db: AsyncSession, user: User, answer_id: uuid.UUID) -> AcceptState:
    answer, question = await _readable_answer(db, user, answer_id)
    if question.author_id != user.id:
        raise ForbiddenError(
            "Only the person who asked can change the accepted answer.", code="not_question_author"
        )
    await db.execute(select(Question.id).where(Question.id == question.id).with_for_update())
    await db.execute(
        update(Answer)
        .where(Answer.id == answer.id, Answer.is_accepted)
        .values(is_accepted=False, accepted_at=None)
        .execution_options(synchronize_session=False)
    )
    current = await db.scalar(
        select(Answer.id).where(Answer.question_id == question.id, Answer.is_accepted)
    )
    return AcceptState(question_id=question.id, accepted_answer_id=current)


# --- Saved questions --------------------------------------------------------------------------


async def save_question(db: AsyncSession, user: User, question_id: uuid.UUID) -> None:
    question = await _readable_question(db, user, question_id, own_moderated=False)
    await db.execute(
        insert(SavedQuestion)
        .values(user_id=user.id, question_id=question.id)
        .on_conflict_do_nothing()
    )


async def unsave_question(db: AsyncSession, user: User, question_id: uuid.UUID) -> None:
    await db.execute(
        delete(SavedQuestion)
        .where(SavedQuestion.user_id == user.id, SavedQuestion.question_id == question_id)
        .execution_options(synchronize_session=False)
    )


async def list_saved_questions(
    db: AsyncSession, user: User, params: PageParams
) -> tuple[list[QuestionCard], int]:
    """Most recently saved first; questions that are no longer visible to you drop out."""
    stmt = (
        select(Question)
        .join(SavedQuestion, SavedQuestion.question_id == Question.id)
        .where(SavedQuestion.user_id == user.id, *_visible_questions(user.id))
        .order_by(SavedQuestion.created_at.desc(), Question.id.desc())
    )
    rows, total = await paginate_scalars(db, stmt, params)
    return await _cards(db, user.id, rows), total


# --- A member's public contributions ----------------------------------------------------------


async def contributions(db: AsyncSession, viewer: User, user_id: uuid.UUID) -> Contributions:
    """Only for members whose profile you may open (else the same 404 as the profile)."""
    if not await can_view_profile(db, viewer.id, user_id):
        raise NotFoundError(PROFILE_NOT_FOUND)
    own_questions = select(Question).where(
        Question.author_id == user_id, *_visible_questions(viewer.id)
    )
    answered = (
        select(Answer)
        .join(Question, Question.id == Answer.question_id)
        .where(
            Answer.author_id == user_id,
            *_visible_answers(viewer.id),
            *_visible_questions(viewer.id),
        )
    )
    questions_count = await db.scalar(select(func.count()).select_from(own_questions.subquery()))
    answers_sub = answered.subquery()
    answers_count, accepted_count = (
        await db.execute(
            select(func.count(), func.count().filter(answers_sub.c.is_accepted)).select_from(
                answers_sub
            )
        )
    ).one()
    helpful = await db.scalar(
        select(func.count())
        .select_from(AnswerVote)
        .where(AnswerVote.answer_id.in_(select(answers_sub.c.id)))
    )
    recent_q = list(
        (
            await db.execute(
                own_questions.order_by(Question.created_at.desc(), Question.id.desc()).limit(5)
            )
        ).scalars()
    )
    recent_a = (
        await db.execute(
            select(Answer, Question)
            .join(Question, Question.id == Answer.question_id)
            .where(
                Answer.author_id == user_id,
                *_visible_answers(viewer.id),
                *_visible_questions(viewer.id),
            )
            .order_by(Answer.created_at.desc(), Answer.id.desc())
            .limit(5)
        )
    ).all()
    universities = await _universities(db, {q.university_id for _, q in recent_a})
    votes = (
        dict(
            (
                await db.execute(
                    select(AnswerVote.answer_id, func.count())
                    .where(AnswerVote.answer_id.in_([a.id for a, _ in recent_a]))
                    .group_by(AnswerVote.answer_id)
                )
            ).all()
        )
        if recent_a
        else {}
    )
    return Contributions(
        questions=int(questions_count or 0),
        answers=int(answers_count),
        accepted_answers=int(accepted_count),
        helpful_votes=int(helpful or 0),
        recent_questions=await _cards(db, viewer.id, recent_q),
        recent_answers=[
            AnswerSnippet(
                id=a.id,
                question_id=q.id,
                question_title=q.title,
                university=universities.get(q.university_id) if q.university_id else None,
                excerpt=_excerpt(a.body),
                is_accepted=a.is_accepted,
                helpful_count=int(votes.get(a.id, 0)),
                created_at=a.created_at,
            )
            for a, q in recent_a
        ],
    )


# --- Reports and moderation helpers -----------------------------------------------------------


async def report_evidence(
    db: AsyncSession, reporter: User, target_type: str, target_id: uuid.UUID
) -> tuple[uuid.UUID | None, dict[str, object]]:
    """``(author, evidence)`` for a report about a question or answer the reporter can read.
    The snapshot is exactly the reported text at report time (it may be edited later)."""
    captured = datetime.now(UTC).isoformat()
    if target_type == QUESTION_ENTITY:
        question = await _readable_question(db, reporter, target_id, own_moderated=False)
        author = question.author_id
        universities = await _universities(db, {question.university_id})
        university = universities.get(question.university_id) if question.university_id else None
        evidence: dict[str, object] = {
            "kind": "question",
            "question": {
                "id": str(question.id),
                "title": question.title,
                "body": question.body,
                "category": question.category.value,
                "university": university.name if university else None,
            },
            "captured_at": captured,
        }
    else:
        answer, question = await _readable_answer(db, reporter, target_id)
        author = answer.author_id
        evidence = {
            "kind": "answer",
            "answer": {
                "id": str(answer.id),
                "body": answer.body,
                "question_id": str(question.id),
                "question_title": question.title,
            },
            "captured_at": captured,
        }
    if author == reporter.id:
        raise BadRequestError("You can't report your own post.", code="cannot_report_self")
    return author, evidence
