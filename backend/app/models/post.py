from datetime import datetime

from beanie import Document, PydanticObjectId
from pydantic import BaseModel, Field
from pymongo import ASCENDING, DESCENDING, IndexModel

from app.models.common import utcnow


class Comment(BaseModel):
    body: str
    score: int


class Post(Document):
    niche_id: PydanticObjectId
    reddit_id: str
    subreddit: str
    title: str
    body: str = ""
    score: int = 0
    num_comments: int = 0
    created_utc: datetime
    top_comments: list[Comment] = Field(default_factory=list, max_length=5)
    fetched_at: datetime = Field(default_factory=utcnow)

    class Settings:
        name = "posts"
        indexes = [
            IndexModel([("niche_id", ASCENDING), ("reddit_id", ASCENDING)], unique=True),
            # _id breaks ties between posts created in the same second, for stable pagination.
            IndexModel([("niche_id", ASCENDING), ("created_utc", DESCENDING), ("_id", DESCENDING)]),
        ]
