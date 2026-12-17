from typing import Any, Literal

from beanie import PydanticObjectId

from app.models import Analysis, Post, PostTag, ThemeSnapshot
from app.services.pagination import after_cursor, encode_cursor

Bucket = Literal["day", "week", "month"]
NEWEST_FIRST = {"created_utc": -1, "_id": -1}


async def latest_analysis(niche_id: PydanticObjectId) -> Analysis | None:
    return await Analysis.find(Analysis.niche_id == niche_id).sort("-created_at").first_or_none()


def trends_pipeline(
    analysis_id: PydanticObjectId, label: str | None, bucket: Bucket
) -> list[dict[str, Any]]:
    match: dict[str, Any] = {"analysis_id": analysis_id}
    if label is not None:
        match["label"] = label
    truncate: dict[str, Any] = {"date": "$created_utc", "unit": bucket}
    if bucket == "week":
        truncate["startOfWeek"] = "monday"
    return [
        {"$match": match},
        {
            "$group": {
                "_id": {"label": "$label", "period": {"$dateTrunc": truncate}},
                "mentions": {"$sum": 1},
            }
        },
        {"$sort": {"_id.period": 1, "_id.label": 1}},
        {"$project": {"_id": 0, "label": "$_id.label", "period": "$_id.period", "mentions": 1}},
    ]


async def trends(
    analysis_id: PydanticObjectId, label: str | None, bucket: Bucket
) -> list[dict[str, Any]]:
    return await PostTag.aggregate(trends_pipeline(analysis_id, label, bucket)).to_list()


def categories_pipeline(analysis_id: PydanticObjectId) -> list[dict[str, Any]]:
    return [
        {"$match": {"_id": analysis_id}},
        {"$unwind": "$pain_points"},
        {
            "$group": {
                "_id": "$pain_points.category",
                "mentions": {"$sum": "$pain_points.mentions"},
                "pain_points": {"$sum": 1},
            }
        },
        {"$sort": {"mentions": -1, "_id": 1}},
        {"$project": {"_id": 0, "category": "$_id", "mentions": 1, "pain_points": 1}},
    ]


async def categories(analysis_id: PydanticObjectId) -> list[dict[str, Any]]:
    return await Analysis.aggregate(categories_pipeline(analysis_id)).to_list()


def tagged_posts_pipeline(
    analysis_id: PydanticObjectId, label: str, cursor: str | None, limit: int
) -> list[dict[str, Any]]:
    return [
        {"$match": {"analysis_id": analysis_id, "label": label, **after_cursor(cursor)}},
        {"$sort": NEWEST_FIRST},
        {"$limit": limit + 1},  # one extra row tells us whether another page exists
        {
            "$lookup": {
                "from": Post.get_settings().name,
                "localField": "post_id",
                "foreignField": "_id",
                "as": "post",
            }
        },
        {"$unwind": "$post"},
        {"$project": {"tag_id": "$_id", "created_utc": 1, "post": 1, "_id": 0}},
    ]


async def tagged_posts(
    analysis_id: PydanticObjectId, label: str, cursor: str | None, limit: int
) -> tuple[list[dict[str, Any]], str | None]:
    rows = await PostTag.aggregate(
        tagged_posts_pipeline(analysis_id, label, cursor, limit)
    ).to_list()
    next_cursor = None
    if len(rows) > limit:
        rows = rows[:limit]
        next_cursor = encode_cursor(rows[-1]["created_utc"], rows[-1]["tag_id"])
    return [r["post"] for r in rows], next_cursor


async def niche_posts(
    niche_id: PydanticObjectId, cursor: str | None, limit: int
) -> tuple[list[Post], str | None]:
    rows = (
        await Post.find({"niche_id": niche_id, **after_cursor(cursor)})
        .sort("-created_utc", "-_id")
        .limit(limit + 1)
        .to_list()
    )
    next_cursor = None
    if len(rows) > limit:
        rows = rows[:limit]
        assert rows[-1].id is not None
        next_cursor = encode_cursor(rows[-1].created_utc, rows[-1].id)
    return rows, next_cursor


async def themes_for(niche_id: PydanticObjectId, day: Any = None) -> ThemeSnapshot | None:
    if day is not None:
        return await ThemeSnapshot.find_one(
            ThemeSnapshot.niche_id == niche_id, ThemeSnapshot.date == day
        )
    return (
        await ThemeSnapshot.find(ThemeSnapshot.niche_id == niche_id).sort("-date").first_or_none()
    )
