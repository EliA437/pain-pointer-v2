import re
from datetime import datetime

from beanie import PydanticObjectId
from pydantic import BaseModel, Field, field_validator

SUBREDDIT_RE = re.compile(r"^[A-Za-z0-9_]{3,21}$")
MAX_SUBREDDITS = 5


def _clean_subreddits(values: list[str]) -> list[str]:
    seen: dict[str, str] = {}
    for raw in values:
        name = raw.strip().removeprefix("r/").removeprefix("/r/")
        if not SUBREDDIT_RE.match(name):
            raise ValueError(f"Invalid subreddit name: {raw!r}")
        seen.setdefault(name.lower(), name)
    return list(seen.values())


class NicheCreate(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    subreddits: list[str] = Field(min_length=1, max_length=MAX_SUBREDDITS)

    @field_validator("name")
    @classmethod
    def strip_name(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("Name cannot be blank")
        return v

    @field_validator("subreddits")
    @classmethod
    def validate_subreddits(cls, v: list[str]) -> list[str]:
        return _clean_subreddits(v)


class NicheUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=80)
    subreddits: list[str] | None = Field(default=None, min_length=1, max_length=MAX_SUBREDDITS)

    @field_validator("subreddits")
    @classmethod
    def validate_subreddits(cls, v: list[str] | None) -> list[str] | None:
        return None if v is None else _clean_subreddits(v)


class NicheOut(BaseModel):
    id: PydanticObjectId
    name: str
    subreddits: list[str]
    created_at: datetime
