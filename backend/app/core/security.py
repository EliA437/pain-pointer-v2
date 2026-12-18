from datetime import UTC, datetime, timedelta

import jwt
from beanie import PydanticObjectId
from fastapi import Cookie, HTTPException, status

from app.core.config import get_settings
from app.models import User

SESSION_COOKIE = "pp_session"
STATE_COOKIE = "pp_oauth_state"
SESSION_DAYS = 7
ALGORITHM = "HS256"


def create_session_token(user_id: PydanticObjectId) -> str:
    claims = {"sub": str(user_id), "exp": datetime.now(UTC) + timedelta(days=SESSION_DAYS)}
    return jwt.encode(claims, get_settings().jwt_secret, algorithm=ALGORITHM)


def create_state_token(state: str) -> str:
    claims = {"state": state, "exp": datetime.now(UTC) + timedelta(minutes=10)}
    return jwt.encode(claims, get_settings().jwt_secret, algorithm=ALGORITHM)


def read_state_token(token: str) -> str | None:
    try:
        claims = jwt.decode(token, get_settings().jwt_secret, algorithms=[ALGORITHM])
    except jwt.PyJWTError:
        return None
    state = claims.get("state")
    return state if isinstance(state, str) else None


async def get_current_user(
    pp_session: str | None = Cookie(default=None),
) -> User:
    settings = get_settings()
    if settings.demo_mode:
        demo_user = await User.find_one(User.email == settings.demo_owner_email)
        if demo_user is None:
            raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "Demo data is not set up")
        return demo_user
    unauthorized = HTTPException(status.HTTP_401_UNAUTHORIZED, "Not authenticated")
    if not pp_session:
        raise unauthorized
    try:
        claims = jwt.decode(pp_session, get_settings().jwt_secret, algorithms=[ALGORITHM])
        user_id = PydanticObjectId(claims["sub"])
    except (jwt.PyJWTError, KeyError, ValueError) as exc:
        raise unauthorized from exc
    user = await User.get(user_id)
    if user is None:
        raise unauthorized
    return user
