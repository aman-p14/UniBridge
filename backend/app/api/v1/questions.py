"""University Q&A (``/questions*``, ``/answers*``, ``/saved/questions``,
``/profiles/{id}/contributions``).

Reading is public (signed-in viewers get personal state). Asking, answering, editing and voting
need ``VerifiedUser`` (verified email, not restricted); suspended accounts can't be signed in.
Deleting your own post or unsaving only needs a session. Rules: ``app.services.questions``.
"""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Query, Response, status

from app.api.dependencies import CurrentUser, DbSession, OptionalUser, VerifiedUser
from app.core import rate_limit
from app.core.enums import QuestionCategory
from app.core.exceptions import NotAuthenticatedError
from app.schemas.common import Page
from app.schemas.questions import (
    AcceptState,
    AnswerCreate,
    AnswerOut,
    AnswerUpdate,
    Contributions,
    QuestionCard,
    QuestionCreate,
    QuestionDetail,
    QuestionSort,
    QuestionUpdate,
    VoteState,
)
from app.services import questions as qa_service
from app.utilities.pagination import PageParams

router = APIRouter(tags=["questions"])

MAX_OFFSET = 1000


def _page(
    limit: Annotated[int, Query(ge=1, le=50, description="Page size")] = 20,
    offset: Annotated[int, Query(ge=0, le=MAX_OFFSET, description="Items to skip")] = 0,
) -> PageParams:
    return PageParams(limit=limit, offset=offset)


@router.get("/questions", response_model=Page[QuestionCard], summary="List and search questions")
async def list_questions(
    db: DbSession,
    viewer: OptionalUser,
    q: Annotated[
        str | None, Query(max_length=200, description="Words in the title or text")
    ] = None,
    university_id: uuid.UUID | None = None,
    university: Annotated[str | None, Query(max_length=120, description="University slug")] = None,
    category: Annotated[list[QuestionCategory] | None, Query(max_length=15)] = None,
    sort: QuestionSort | None = None,
    unanswered: bool = False,
    mine: bool = False,
    limit: Annotated[int, Query(ge=1, le=50)] = 20,
    offset: Annotated[int, Query(ge=0, le=MAX_OFFSET)] = 0,
) -> Page[QuestionCard]:
    """Public. ``sort``: ``newest`` (default), ``activity``, ``helpful``, ``answers``, or
    ``relevant`` (the default with ``q``). ``mine`` needs a session and includes your
    questions that moderators hid (marked by ``status``)."""
    if mine and viewer is None:
        raise NotAuthenticatedError()
    params = _page(limit, offset)
    items, total = await qa_service.list_questions(
        db,
        viewer,
        q=(q or "").strip() or None,
        university_id=university_id,
        university_slug=university,
        categories=list(dict.fromkeys(category or [])),
        sort=sort,
        unanswered=unanswered,
        mine=mine,
        params=params,
    )
    return Page[QuestionCard](items=items, total=total, limit=params.limit, offset=params.offset)


@router.post(
    "/questions",
    response_model=QuestionDetail,
    status_code=status.HTTP_201_CREATED,
    summary="Ask a question",
)
async def create_question(
    data: QuestionCreate, db: DbSession, user: VerifiedUser
) -> QuestionDetail:
    """About a real, active university (you don't need to attend it). The same title again
    within 10 minutes is refused (409 ``duplicate_question``, with its id)."""
    await rate_limit.check("question_user", user.id)
    question = await qa_service.create_question(db, user, data)
    await db.commit()
    return question


@router.get(
    "/questions/{question_id:uuid}", response_model=QuestionDetail, summary="Get a question"
)
async def get_question(
    question_id: uuid.UUID, db: DbSession, viewer: OptionalUser
) -> QuestionDetail:
    """Public. Hidden, removed or deleted questions are 404 (authors still see their own hidden
    ones). Includes the first answers; more via ``GET /questions/{id}/answers``."""
    return await qa_service.get_question(db, viewer, question_id)


@router.patch(
    "/questions/{question_id:uuid}", response_model=QuestionDetail, summary="Edit my question"
)
async def update_question(
    question_id: uuid.UUID, data: QuestionUpdate, db: DbSession, user: VerifiedUser
) -> QuestionDetail:
    """Author only (403 ``not_author``). Not while hidden by moderators (409
    ``content_moderated``). Sets ``edited_at``."""
    await rate_limit.check("content_edit_user", user.id)
    question = await qa_service.update_question(db, user, question_id, data)
    await db.commit()
    return question


@router.delete(
    "/questions/{question_id:uuid}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete my question",
)
async def delete_question(question_id: uuid.UUID, db: DbSession, user: CurrentUser) -> Response:
    """Author only. Soft delete: the question and its answers disappear everywhere."""
    await qa_service.delete_question(db, user, question_id)
    await db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get(
    "/questions/{question_id:uuid}/answers", response_model=Page[AnswerOut], summary="List answers"
)
async def list_answers(
    question_id: uuid.UUID,
    db: DbSession,
    viewer: OptionalUser,
    limit: Annotated[int, Query(ge=1, le=50)] = 30,
    offset: Annotated[int, Query(ge=0, le=MAX_OFFSET)] = 0,
) -> Page[AnswerOut]:
    """Public. Accepted first, then most helpful, then oldest."""
    params = _page(limit, offset)
    items, total = await qa_service.list_answers(db, viewer, question_id, params)
    return Page[AnswerOut](items=items, total=total, limit=params.limit, offset=params.offset)


@router.post(
    "/questions/{question_id:uuid}/answers",
    response_model=AnswerOut,
    status_code=status.HTTP_201_CREATED,
    summary="Answer a question",
)
async def create_answer(
    question_id: uuid.UUID, data: AnswerCreate, db: DbSession, user: VerifiedUser
) -> AnswerOut:
    """Notifies the asker (coalesced per question; email at most every 6 h, if enabled). The same
    answer again within 10 minutes is refused (409 ``duplicate_answer``)."""
    await rate_limit.check("answer_user", user.id)
    answer = await qa_service.create_answer(db, user, question_id, data)
    await db.commit()
    return answer


@router.patch("/answers/{answer_id:uuid}", response_model=AnswerOut, summary="Edit my answer")
async def update_answer(
    answer_id: uuid.UUID, data: AnswerUpdate, db: DbSession, user: VerifiedUser
) -> AnswerOut:
    await rate_limit.check("content_edit_user", user.id)
    answer = await qa_service.update_answer(db, user, answer_id, data)
    await db.commit()
    return answer


@router.delete(
    "/answers/{answer_id:uuid}", status_code=status.HTTP_204_NO_CONTENT, summary="Delete my answer"
)
async def delete_answer(answer_id: uuid.UUID, db: DbSession, user: CurrentUser) -> Response:
    """Author only. Soft delete; an accepted answer stops being accepted."""
    await qa_service.delete_answer(db, user, answer_id)
    await db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post(
    "/answers/{answer_id:uuid}/vote", response_model=VoteState, summary="Vote an answer helpful"
)
async def vote(answer_id: uuid.UUID, db: DbSession, user: VerifiedUser) -> VoteState:
    """Idempotent: one vote per member per answer. Not on your own answer (400
    ``cannot_vote_own_answer``)."""
    await rate_limit.check("vote_user", user.id)
    state = await qa_service.vote(db, user, answer_id)
    await db.commit()
    return state


@router.delete("/answers/{answer_id:uuid}/vote", response_model=VoteState, summary="Remove my vote")
async def unvote(answer_id: uuid.UUID, db: DbSession, user: CurrentUser) -> VoteState:
    """Idempotent."""
    state = await qa_service.unvote(db, user, answer_id)
    await db.commit()
    return state


@router.post(
    "/answers/{answer_id:uuid}/accept", response_model=AcceptState, summary="Accept an answer"
)
async def accept(answer_id: uuid.UUID, db: DbSession, user: VerifiedUser) -> AcceptState:
    """The question's author only (403 ``not_question_author``); not your own answer. Replaces
    any previously accepted answer atomically. Notifies the answer's author (in-app)."""
    state = await qa_service.accept(db, user, answer_id)
    await db.commit()
    return state


@router.delete(
    "/answers/{answer_id:uuid}/accept",
    response_model=AcceptState,
    summary="Clear the accepted answer",
)
async def unaccept(answer_id: uuid.UUID, db: DbSession, user: CurrentUser) -> AcceptState:
    state = await qa_service.unaccept(db, user, answer_id)
    await db.commit()
    return state


@router.post(
    "/questions/{question_id:uuid}/save",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Save a question",
)
async def save_question(question_id: uuid.UUID, db: DbSession, user: CurrentUser) -> Response:
    """Idempotent."""
    await qa_service.save_question(db, user, question_id)
    await db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.delete(
    "/questions/{question_id:uuid}/save",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Unsave a question",
)
async def unsave_question(question_id: uuid.UUID, db: DbSession, user: CurrentUser) -> Response:
    """Idempotent."""
    await qa_service.unsave_question(db, user, question_id)
    await db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get(
    "/saved/questions", response_model=Page[QuestionCard], summary="List my saved questions"
)
async def list_saved_questions(
    db: DbSession,
    user: CurrentUser,
    limit: Annotated[int, Query(ge=1, le=50)] = 20,
    offset: Annotated[int, Query(ge=0, le=MAX_OFFSET)] = 0,
) -> Page[QuestionCard]:
    """Most recently saved first. Questions no longer visible to you are left out."""
    params = _page(limit, offset)
    items, total = await qa_service.list_saved_questions(db, user, params)
    return Page[QuestionCard](items=items, total=total, limit=params.limit, offset=params.offset)


@router.get(
    "/profiles/{user_id:uuid}/contributions",
    response_model=Contributions,
    summary="A member's public Q&A contributions",
)
async def contributions(user_id: uuid.UUID, db: DbSession, viewer: VerifiedUser) -> Contributions:
    """Only for profiles you may open (the same 404 otherwise). Counts and recent posts you
    can see; no private affiliations (academic context only where the author shared it)."""
    await rate_limit.check("profile_view_user", viewer.id)
    return await qa_service.contributions(db, viewer, user_id)
