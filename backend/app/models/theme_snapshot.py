from datetime import date

from beanie import Document, PydanticObjectId
from pydantic import BaseModel, Field
from pymongo import ASCENDING, IndexModel


class Theme(BaseModel):
    title: str
    summary: str = ""
    post_count: int = 0


class ThemeSnapshot(Document):
    niche_id: PydanticObjectId
    date: date
    themes: list[Theme] = Field(default_factory=list)

    class Settings:
        name = "theme_snapshots"
        indexes = [IndexModel([("niche_id", ASCENDING), ("date", ASCENDING)], unique=True)]
