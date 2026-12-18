from datetime import date, datetime

from beanie import PydanticObjectId
from pydantic import BaseModel

from app.models.analysis import Category


class PainPointOut(BaseModel):
    label: str
    category: Category
    severity: int
    mentions: int
    example_post_ids: list[PydanticObjectId]


class AnalysisOut(BaseModel):
    id: PydanticObjectId
    job_id: PydanticObjectId
    model: str
    post_count: int
    created_at: datetime
    pain_points: list[PainPointOut]


class NicheStats(BaseModel):
    post_count: int
    last_collected_at: datetime | None


class CommentOut(BaseModel):
    body: str
    score: int


class PostOut(BaseModel):
    id: PydanticObjectId
    reddit_id: str
    subreddit: str
    title: str
    body: str
    score: int
    num_comments: int
    created_utc: datetime
    url: str
    top_comments: list[CommentOut]


class PostPage(BaseModel):
    items: list[PostOut]
    next_cursor: str | None


class TrendPoint(BaseModel):
    label: str
    period: datetime
    mentions: int


class CategoryCount(BaseModel):
    category: Category
    mentions: int
    pain_points: int


class ThemeItem(BaseModel):
    title: str
    summary: str
    post_count: int


class ThemesOut(BaseModel):
    date: date
    themes: list[ThemeItem]
