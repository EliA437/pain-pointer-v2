from fastapi import APIRouter

from app.api.deps import CurrentUser
from app.core.config import get_settings
from app.schemas.user import UserOut

router = APIRouter(tags=["auth"])


@router.get("/me", response_model=UserOut)
async def me(user: CurrentUser) -> UserOut:
    assert user.id is not None
    return UserOut(id=user.id, email=user.email, name=user.name, demo=get_settings().demo_mode)
