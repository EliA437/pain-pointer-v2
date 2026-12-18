import logging
import math
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime, timedelta
from itertools import accumulate
from typing import Any

from pymongo import UpdateOne

from app.core.config import get_settings
from app.models import Job, Niche, Post
from app.models.post import Comment
from app.services.archive import PAGE_SIZE, ArchiveSource, PostSource, RawPost
from app.worker.handlers import advance, pause_point, save_checkpoint

log = logging.getLogger(__name__)

WINDOW_DAYS = 14
OVERLAP_DAYS = 2  # a re-run re-fetches this much, so recent scores and comment counts refresh
MAX_POSTS_PER_SUBREDDIT = 300
COMMENT_POSTS_PER_SUBREDDIT = 15
RECENT_HOURS = 24
RECENT_KEEP = 100


def _engagement(post: RawPost) -> tuple[int, int]:
    return (post.num_comments, post.score)


def select_posts(posts: list[RawPost], now: datetime | None = None) -> list[RawPost]:
    """Keep the last day's posts (the daily themes need them), then the most-discussed ones,
    then fill up with the newest of the rest."""
    now = now or datetime.now(UTC)
    recent_cutoff = now - timedelta(hours=RECENT_HOURS)
    recent = sorted(
        (p for p in posts if p.created_utc >= recent_cutoff), key=lambda p: p.created_utc
    )
    recent = recent[::-1][:RECENT_KEEP]
    kept = {p.reddit_id for p in recent}
    older = [p for p in posts if p.reddit_id not in kept]
    engaged = sorted((p for p in older if p.num_comments > 0 or p.score > 1), key=_engagement)
    quiet = sorted(
        (p for p in older if p.num_comments == 0 and p.score <= 1), key=lambda p: p.created_utc
    )
    return (recent + engaged[::-1] + quiet[::-1])[:MAX_POSTS_PER_SUBREDDIT]


async def fetch_subreddit_posts(
    source: PostSource,
    subreddit: str,
    since: datetime,
    until: datetime | None = None,
    on_step: Callable[[], Awaitable[None]] | None = None,
) -> list[RawPost]:
    """Sample the whole window one day at a time.

    Busy subreddits post more than one page a day, so asking for "the newest N" would only
    cover a few hours. One page per day spreads the sample across the month.
    """
    posts: dict[str, RawPost] = {}
    day_end = until or datetime.now(UTC)
    while day_end > since:
        day_start = max(day_end - timedelta(days=1), since)
        for post in await source.fetch_posts(subreddit, day_start, day_end, PAGE_SIZE):
            posts.setdefault(post.reddit_id, post)
        if on_step:
            await on_step()
        day_end = day_start
    return select_posts(list(posts.values()))


def _upsert(niche: Niche, post: RawPost, comments: list[Comment] | None) -> UpdateOne:
    fields: dict[str, object] = {
        "subreddit": post.subreddit,
        "title": post.title,
        "body": post.body,
        "score": post.score,
        "num_comments": post.num_comments,
        "created_utc": post.created_utc,
        "fetched_at": datetime.now(UTC),
    }
    if comments is not None:  # keep comments from an earlier run when we didn't refetch them
        fields["top_comments"] = [c.model_dump() for c in comments]
    return UpdateOne(
        {"niche_id": niche.id, "reddit_id": post.reddit_id},
        {"$set": fields},
        upsert=True,
    )


def plan_collect(niche: Niche, now: datetime) -> dict[str, Any]:
    """Where each subreddit's fetch starts: the window start the first time, afterwards just a
    little before the last collection. Saved in the job's checkpoint so a restart keeps it."""
    window_start = now - timedelta(days=WINDOW_DAYS)
    since: dict[str, str] = {}
    for subreddit in niche.subreddits:
        last = niche.collected_through.get(subreddit.lower())
        start = max(window_start, last - timedelta(days=OVERLAP_DAYS)) if last else window_start
        since[subreddit] = start.isoformat()
    return {"until": now.isoformat(), "since": since}


def _steps(until: datetime, since: datetime) -> int:
    """Day fetches for this subreddit plus its comment lookups."""
    days = max(1, math.ceil((until - since).total_seconds() / 86400))
    return days + (COMMENT_POSTS_PER_SUBREDDIT if get_settings().collect_comments else 0)


async def _needing_comments(niche: Niche, posts: list[RawPost]) -> list[RawPost]:
    """The busiest posts that don't have comments stored yet (those keep what they have)."""
    if not get_settings().collect_comments:
        return []
    busiest = sorted(
        (p for p in posts if p.num_comments > 0), key=lambda p: p.num_comments, reverse=True
    )
    stored = (
        await Post.get_pymongo_collection()
        .find(
            {
                "niche_id": niche.id,
                "reddit_id": {"$in": [p.reddit_id for p in busiest]},
                "top_comments.0": {"$exists": True},
            },
            {"reddit_id": 1},
        )
        .to_list()
    )
    have = {doc["reddit_id"] for doc in stored}
    return [p for p in busiest if p.reddit_id not in have][:COMMENT_POSTS_PER_SUBREDDIT]


async def run_collect(job: Job, source: PostSource | None = None) -> None:
    niche = await Niche.get(job.niche_id)
    if niche is None:
        raise ValueError("Niche no longer exists")
    owns_source = source is None
    source = source or ArchiveSource(on_wait=lambda: pause_point(job))
    try:
        plan = job.checkpoint.get("plan")
        if plan is None:
            plan = plan_collect(niche, datetime.now(UTC))
            await save_checkpoint(job, plan=plan)
        until = datetime.fromisoformat(plan["until"])
        starts = {
            s: datetime.fromisoformat(plan["since"][s])
            if s in plan["since"]
            else until - timedelta(days=WINDOW_DAYS)
            for s in niche.subreddits
        }
        cumulative = list(accumulate(_steps(until, starts[s]) for s in niche.subreddits))

        # A restarted job skips the subreddits it already finished.
        finished = int(job.checkpoint.get("done_subreddits", 0))
        await Job.find_one(Job.id == job.id).update(
            {
                "$set": {
                    "progress": cumulative[finished - 1] if finished else 0,
                    "total": cumulative[-1] if cumulative else 0,
                }
            }
        )

        async def step() -> None:
            await pause_point(job)
            await advance(job)

        for done, subreddit in enumerate(niche.subreddits):
            if done < finished:
                continue
            await pause_point(job)
            posts = await fetch_subreddit_posts(
                source, subreddit, starts[subreddit], until=until, on_step=step
            )
            comments: dict[str, list[Comment]] = {}
            for post in await _needing_comments(niche, posts):
                await pause_point(job)
                comments[post.reddit_id] = await source.fetch_top_comments(post.reddit_id)
                await advance(job)
            if posts:
                await Post.get_pymongo_collection().bulk_write(
                    [_upsert(niche, p, comments.get(p.reddit_id)) for p in posts], ordered=False
                )
            log.info("Collected %d posts from r/%s", len(posts), subreddit)
            await Niche.get_pymongo_collection().update_one(
                {"_id": niche.id}, {"$set": {f"collected_through.{subreddit.lower()}": until}}
            )
            # Skipped comment lookups still count, so the bar ends exactly at 100%.
            await Job.find_one(Job.id == job.id).update({"$set": {"progress": cumulative[done]}})
            await save_checkpoint(job, done_subreddits=done + 1)
    finally:
        if owns_source:
            await source.aclose()
