import hmac
import secrets

from fastapi import APIRouter, HTTPException, Request, Response, status
from fastapi.responses import RedirectResponse
from pymongo.errors import DuplicateKeyError

from app.core.config import get_settings
from app.core.security import (
    SESSION_COOKIE,
    SESSION_DAYS,
    STATE_COOKIE,
    create_session_token,
    create_state_token,
    read_state_token,
)
from app.models import User
from app.services import google_oauth

router = APIRouter(prefix="/auth", tags=["auth"])


@router.get("/google/login")
async def google_login() -> RedirectResponse:
    settings = get_settings()
    if settings.demo_mode:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Sign-in is disabled in demo mode")
    state = secrets.token_urlsafe(32)
    response = RedirectResponse(google_oauth.build_authorize_url(state))
    response.set_cookie(
        STATE_COOKIE,
        create_state_token(state),
        max_age=600,
        httponly=True,
        secure=settings.secure_cookies,
        samesite="lax",
        path="/auth",
    )
    return response


@router.get("/google/callback")
async def google_callback(
    request: Request, code: str | None = None, state: str | None = None
) -> RedirectResponse:
    settings = get_settings()
    expected = read_state_token(request.cookies.get(STATE_COOKIE, ""))
    if not code or not state or not expected or not hmac.compare_digest(state, expected):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Invalid sign-in state")
    try:
        identity = await google_oauth.fetch_identity(code)
    except google_oauth.GoogleAuthError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc

    user = await User.find_one(User.google_sub == identity.sub)
    try:
        if user is None:
            user = await User(
                google_sub=identity.sub, email=identity.email, name=identity.name
            ).insert()
        elif (user.email, user.name) != (identity.email, identity.name):
            user.email, user.name = identity.email, identity.name
            await user.save()
    except DuplicateKeyError as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, "Email already in use") from exc

    assert user.id is not None
    response = RedirectResponse(settings.frontend_url)
    response.set_cookie(
        SESSION_COOKIE,
        create_session_token(user.id),
        max_age=SESSION_DAYS * 24 * 3600,
        httponly=True,
        secure=settings.secure_cookies,
        samesite="lax",
        path="/",
    )
    response.delete_cookie(STATE_COOKIE, path="/auth")
    return response


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
async def logout() -> Response:
    response = Response(status_code=status.HTTP_204_NO_CONTENT)
    response.delete_cookie(SESSION_COOKIE, path="/")
    return response
