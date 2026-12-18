from datetime import date
from typing import Annotated, Any

from fastapi import APIRouter, HTTPException, Query, status

from app.api.deps import OwnedNiche
from app.models import Analysis, Post
from app.schemas.insights import (
    AnalysisOut,
    CategoryCount,
    CommentOut,
    NicheStats,
    PainPointOut,
    PostOut,
    PostPage,
    ThemeItem,
    ThemesOut,
    TrendPoint,
)
from app.services import aggregations
from app.services.aggregations import Bucket
from app.services.pagination import InvalidCursor

router = APIRouter(prefix="/niches/{niche_id}", tags=["insights"])

BODY_PREVIEW = 500
Cursor = Annotated[str | None, Query(description="Opaque cursor from the previous page")]
PageSize = Annotated[int, Query(ge=1, le=100)]


def _post_out(post: Post | dict[str, Any]) -> PostOut:
    doc = post.model_dump() if isinstance(post, Post) else {**post, "id": post["_id"]}
    return PostOut(
        id=doc["id"],
        reddit_id=doc["reddit_id"],
        subreddit=doc["subreddit"],
        title=doc["title"],
        body=doc.get("body", "")[:BODY_PREVIEW],
        score=doc.get("score", 0),
        num_comments=doc.get("num_comments", 0),
        created_utc=doc["created_utc"],
        url=f"https://www.reddit.com/comments/{doc['reddit_id']}",
        top_comments=[CommentOut(**c) for c in doc.get("top_comments", [])],
    )


async def _require_analysis(niche_id: Any) -> Analysis:
    analysis = await aggregations.latest_analysis(niche_id)
    if analysis is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No analysis yet. Run an analysis first.")
    return analysis


@router.get("/analysis/latest", response_model=AnalysisOut)
async def latest_analysis(niche: OwnedNiche) -> AnalysisOut:
    analysis = await _require_analysis(niche.id)
    assert analysis.id is not None
    points = sorted(analysis.pain_points, key=lambda p: p.mentions, reverse=True)
    return AnalysisOut(
        id=analysis.id,
        job_id=analysis.job_id,
        model=analysis.model,
        post_count=analysis.post_count,
        created_at=analysis.created_at,
        pain_points=[PainPointOut(**p.model_dump()) for p in points],
    )


@router.get("/pain-points/{label:path}/posts", response_model=PostPage)
async def pain_point_posts(
    label: str, niche: OwnedNiche, cursor: Cursor = None, limit: PageSize = 20
) -> PostPage:
    analysis = await _require_analysis(niche.id)
    if label not in {p.label for p in analysis.pain_points}:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Pain point not found")
    assert analysis.id is not None
    try:
        posts, next_cursor = await aggregations.tagged_posts(analysis.id, label, cursor, limit)
    except InvalidCursor as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from exc
    return PostPage(items=[_post_out(p) for p in posts], next_cursor=next_cursor)


@router.get("/trends", response_model=list[TrendPoint])
async def trends(
    niche: OwnedNiche, label: str | None = None, bucket: Bucket = "week"
) -> list[TrendPoint]:
    analysis = await _require_analysis(niche.id)
    assert analysis.id is not None
    return [TrendPoint(**row) for row in await aggregations.trends(analysis.id, label, bucket)]


@router.get("/categories", response_model=list[CategoryCount])
async def categories(niche: OwnedNiche) -> list[CategoryCount]:
    analysis = await _require_analysis(niche.id)
    assert analysis.id is not None
    return [CategoryCount(**row) for row in await aggregations.categories(analysis.id)]


@router.get("/themes", response_model=ThemesOut)
async def themes(niche: OwnedNiche, date: date | None = None) -> ThemesOut:
    assert niche.id is not None
    snapshot = await aggregations.themes_for(niche.id, date)
    if snapshot is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No themes for that day")
    return ThemesOut(
        date=snapshot.date, themes=[ThemeItem(**t.model_dump()) for t in snapshot.themes]
    )


@router.get("/stats", response_model=NicheStats)
async def stats(niche: OwnedNiche) -> NicheStats:
    """How many posts are collected for this niche, and when they were last refreshed."""
    count = await Post.find(Post.niche_id == niche.id).count()
    newest = await Post.find(Post.niche_id == niche.id).sort("-fetched_at").first_or_none()
    return NicheStats(post_count=count, last_collected_at=newest.fetched_at if newest else None)


@router.get("/posts", response_model=PostPage)
async def posts(niche: OwnedNiche, cursor: Cursor = None, limit: PageSize = 20) -> PostPage:
    assert niche.id is not None
    try:
        rows, next_cursor = await aggregations.niche_posts(niche.id, cursor, limit)
    except InvalidCursor as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from exc
    return PostPage(items=[_post_out(p) for p in rows], next_cursor=next_cursor)
