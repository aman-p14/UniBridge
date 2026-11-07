"""Account-level user endpoints (``/users/me/*``)."""

from __future__ import annotations

from fastapi import APIRouter, Response, status

from app.api.dependencies import CurrentUser, DbSession
from app.core import rate_limit
from app.schemas.auth import DeleteAccountRequest
from app.services import account_deletion
from app.services.sessions import clear_auth_cookies

router = APIRouter(tags=["users"])


@router.post(
    "/users/me/delete",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete my account",
)
async def delete_my_account(
    body: DeleteAccountRequest, db: DbSession, user: CurrentUser
) -> Response:
    """Permanently delete the account (password required). Staff must be demoted first."""
    await rate_limit.check("delete_account_user", user.id)
    await account_deletion.delete_account(
        db, user, password=body.password, delete_content=body.delete_content
    )
    await db.commit()
    response = Response(status_code=status.HTTP_204_NO_CONTENT)
    clear_auth_cookies(response)
    return response
