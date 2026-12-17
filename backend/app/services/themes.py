from datetime import UTC, datetime, timedelta
from typing import Any

from pydantic import BaseModel, Field

from app.models import Job, Niche, Post, ThemeSnapshot
from app.models.theme_snapshot import Theme
from app.services.analyzer import format_numbered
from app.services.llm import get_openai_client, parse_structured, record_usage
from app.worker.handlers import advance

MAX_POSTS = 100
MAX_THEMES = 5

THEMES_INSTRUCTIONS = (
    f"You read the last day of Reddit posts from one niche community and name the top "
    f"{MAX_THEMES} themes people are talking about. For each theme give a short title, a "
    f"one-sentence summary, and the numbers of the posts that belong to it."
)


class ThemeOut(BaseModel):
    title: str = Field(description="max 6 words")
    summary: str
    post_indices: list[int]


class ThemesResult(BaseModel):
    themes: list[ThemeOut] = Field(max_length=MAX_THEMES)


async def run_themes(job: Job, client: Any = None) -> None:
    niche = await Niche.get(job.niche_id)
    if niche is None:
        raise ValueError("Niche no longer exists")
    await Job.find_one(Job.id == job.id).update({"$set": {"progress": 0, "total": 1}})

    now = datetime.now(UTC)
    posts = (
        await Post.find(Post.niche_id == niche.id, Post.created_utc >= now - timedelta(hours=24))
        .sort("-created_utc")
        .limit(MAX_POSTS)
        .to_list()
    )
    themes: list[Theme] = []
    if posts:
        result, usage = await parse_structured(
            client or get_openai_client(),
            instructions=THEMES_INSTRUCTIONS,
            input=format_numbered(posts),
            schema=ThemesResult,
        )
        await record_usage(job, usage)
        for t in result.themes[:MAX_THEMES]:
            count = len({i for i in t.post_indices if 0 <= i < len(posts)})
            themes.append(Theme(title=t.title.strip(), summary=t.summary.strip(), post_count=count))

    today = now.date()
    snapshot = await ThemeSnapshot.find_one(
        ThemeSnapshot.niche_id == niche.id, ThemeSnapshot.date == today
    )
    if snapshot is None:
        assert niche.id is not None
        await ThemeSnapshot(niche_id=niche.id, date=today, themes=themes).insert()
    else:
        snapshot.themes = themes
        await snapshot.save()
    await advance(job)
