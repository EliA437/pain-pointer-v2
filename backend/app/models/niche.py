from datetime import datetime

from beanie import Document, PydanticObjectId
from pydantic import Field
from pymongo import ASCENDING, DESCENDING, IndexModel

from app.models.common import utcnow


class Niche(Document):
    user_id: PydanticObjectId
    name: str
    subreddits: list[str] = Field(default_factory=list, max_length=5)
    created_at: datetime = Field(default_factory=utcnow)

    class Settings:
        name = "niches"
        indexes = [IndexModel([("user_id", ASCENDING), ("created_at", DESCENDING)])]
