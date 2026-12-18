from typing import Annotated

from beanie import PydanticObjectId
from fastapi import Depends, HTTPException, status

from app.core.config import get_settings
from app.core.security import get_current_user
from app.models import Niche, User


def require_writable() -> None:
    """Block anything that changes data or spends money (jobs, OpenAI, SQS) in demo mode."""
    if get_settings().demo_mode:
        raise HTTPException(
            status.HTTP_403_FORBIDDEN,
            "Read-only demo. Clone the repo to run it yourself.",
        )


Writable = Depends(require_writable)
CurrentUser = Annotated[User, Depends(get_current_user)]


async def get_owned_niche(niche_id: PydanticObjectId, user: CurrentUser) -> Niche:
    """Load a niche only if it belongs to the signed-in user (404 otherwise)."""
    niche = await Niche.find_one(Niche.id == niche_id, Niche.user_id == user.id)
    if niche is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Niche not found")
    return niche


OwnedNiche = Annotated[Niche, Depends(get_owned_niche)]
