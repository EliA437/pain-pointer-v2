import asyncio

from fastapi import APIRouter, status

from app.api.deps import CurrentUser, OwnedNiche, Writable
from app.models import Analysis, Job, Niche, Post, PostTag, ThemeSnapshot
from app.schemas.niche import NicheCreate, NicheOut, NicheUpdate

router = APIRouter(prefix="/niches", tags=["niches"])


def _out(niche: Niche) -> NicheOut:
    assert niche.id is not None
    return NicheOut(
        id=niche.id, name=niche.name, subreddits=niche.subreddits, created_at=niche.created_at
    )


@router.post(
    "", response_model=NicheOut, status_code=status.HTTP_201_CREATED, dependencies=[Writable]
)
async def create_niche(body: NicheCreate, user: CurrentUser) -> NicheOut:
    assert user.id is not None
    niche = await Niche(user_id=user.id, name=body.name, subreddits=body.subreddits).insert()
    return _out(niche)


@router.get("", response_model=list[NicheOut])
async def list_niches(user: CurrentUser) -> list[NicheOut]:
    niches = await Niche.find(Niche.user_id == user.id).sort("-created_at").to_list()
    return [_out(n) for n in niches]


@router.get("/{niche_id}", response_model=NicheOut)
async def get_niche(niche: OwnedNiche) -> NicheOut:
    return _out(niche)


@router.patch("/{niche_id}", response_model=NicheOut, dependencies=[Writable])
async def update_niche(body: NicheUpdate, niche: OwnedNiche) -> NicheOut:
    if body.name is not None:
        niche.name = body.name.strip()
    if body.subreddits is not None:
        niche.subreddits = body.subreddits
    await niche.save()
    return _out(niche)


@router.delete("/{niche_id}", status_code=status.HTTP_204_NO_CONTENT, dependencies=[Writable])
async def delete_niche(niche: OwnedNiche) -> None:
    await asyncio.gather(
        *(
            model.find(model.niche_id == niche.id).delete()
            for model in (Post, PostTag, Analysis, ThemeSnapshot, Job)
        )
    )
    await niche.delete()
