from datetime import datetime

from beanie import Document, PydanticObjectId
from pymongo import ASCENDING, IndexModel


class PostTag(Document):
    niche_id: PydanticObjectId
    post_id: PydanticObjectId
    analysis_id: PydanticObjectId
    label: str
    created_utc: datetime

    class Settings:
        name = "post_tags"
        indexes = [
            IndexModel(
                [
                    ("analysis_id", ASCENDING),
                    ("label", ASCENDING),
                    ("created_utc", ASCENDING),
                    ("_id", ASCENDING),
                ]
            )
        ]
