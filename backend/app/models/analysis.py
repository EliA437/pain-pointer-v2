from datetime import datetime
from typing import Literal

from beanie import Document, PydanticObjectId
from pydantic import BaseModel, Field
from pymongo import ASCENDING, DESCENDING, IndexModel

from app.models.common import utcnow

Category = Literal[
    "Frustration", "How-to", "Broken", "Feature request", "Complaint", "Cost", "Other"
]


class PainPoint(BaseModel):
    label: str
    category: Category
    severity: int = Field(ge=1, le=10)
    mentions: int
    example_post_ids: list[PydanticObjectId] = Field(default_factory=list)


class Analysis(Document):
    niche_id: PydanticObjectId
    job_id: PydanticObjectId
    model: str
    post_count: int
    pain_points: list[PainPoint] = Field(default_factory=list)
    created_at: datetime = Field(default_factory=utcnow)

    class Settings:
        name = "analyses"
        indexes = [IndexModel([("niche_id", ASCENDING), ("created_at", DESCENDING)])]
