import logging
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime, timedelta

from pymongo import UpdateOne

from app.models import Job, Niche, Post
from app.models.post import Comment
from app.services.archive import PAGE_SIZE, ArchiveSource, PostSource, RawPost
from app.worker.handlers import advance, pause_point, save_checkpoint

log = logging.getLogger(__name__)

WINDOW_DAYS = 30
MAX_POSTS_PER_SUBREDDIT = 300
COMMENT_POSTS_PER_SUBREDDIT = 40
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


async def run_collect(job: Job, source: PostSource | None = None) -> None:
    niche = await Niche.get(job.niche_id)
    if niche is None:
        raise ValueError("Niche no longer exists")
    owns_source = source is None
    source = source or ArchiveSource()
    since = datetime.now(UTC) - timedelta(days=WINDOW_DAYS)
    # Each subreddit is WINDOW_DAYS day-fetches plus up to COMMENT_POSTS comment lookups.
    steps_per_subreddit = WINDOW_DAYS + COMMENT_POSTS_PER_SUBREDDIT
    try:
        # A resumed job skips the subreddits it already finished.
        finished = int(job.checkpoint.get("done_subreddits", 0))
        await Job.find_one(Job.id == job.id).update(
            {
                "$set": {
                    "progress": steps_per_subreddit * finished,
                    "total": steps_per_subreddit * len(niche.subreddits),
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
            posts = await fetch_subreddit_posts(source, subreddit, since, on_step=step)
            busiest = sorted(
                (p for p in posts if p.num_comments > 0),
                key=lambda p: p.num_comments,
                reverse=True,
            )[:COMMENT_POSTS_PER_SUBREDDIT]
            comments: dict[str, list[Comment]] = {}
            for post in busiest:
                await pause_point(job)
                comments[post.reddit_id] = await source.fetch_top_comments(post.reddit_id)
                await advance(job)
            if posts:
                await Post.get_pymongo_collection().bulk_write(
                    [_upsert(niche, p, comments.get(p.reddit_id)) for p in posts], ordered=False
                )
            log.info("Collected %d posts from r/%s", len(posts), subreddit)
            # Skipped comment lookups still count, so the bar ends exactly at 100%.
            await Job.find_one(Job.id == job.id).update(
                {"$set": {"progress": steps_per_subreddit * (done + 1)}}
            )
            await save_checkpoint(job, done_subreddits=done + 1)
    finally:
        if owns_source:
            await source.aclose()
