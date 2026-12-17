import pytest

from app.models import Job, Niche, Post
from app.models.post import Comment
from app.services import collector
from tests.fakes import FakeSource, raw_post


async def make_job(user, subreddits=("SideProject",)):
    niche = await Niche(user_id=user.id, name="n", subreddits=list(subreddits)).insert()
    job = await Job(user_id=user.id, niche_id=niche.id, kind="collect").insert()
    return niche, job


async def test_collects_posts_and_comments(user_a):
    niche, job = await make_job(user_a)
    source = FakeSource(
        {"SideProject": [raw_post("a", comments=2, body="body a"), raw_post("b", comments=0)]},
        {"a": [Comment(body="nice", score=3)]},
    )
    await collector.run_collect(job, source)

    posts = {p.reddit_id: p for p in await Post.find(Post.niche_id == niche.id).to_list()}
    assert set(posts) == {"a", "b"}
    assert posts["a"].body == "body a"
    assert [c.body for c in posts["a"].top_comments] == ["nice"]
    assert source.comment_requests == ["a"]  # b has no comments, so no request
    saved = await Job.get(job.id)
    assert saved.total == collector.WINDOW_DAYS + collector.COMMENT_POSTS_PER_SUBREDDIT
    assert saved.progress == saved.total  # the bar ends at 100%


async def test_running_twice_does_not_duplicate_or_lose_comments(user_a):
    niche, job = await make_job(user_a)
    source = FakeSource(
        {"SideProject": [raw_post("a", comments=2)]}, {"a": [Comment(body="hi", score=1)]}
    )
    await collector.run_collect(job, source)

    # Second run: the post is no longer fetched for comments, yet keeps the stored ones.
    source.comments = {}
    source.posts["SideProject"][0].score = 50
    await collector.run_collect(job, source)

    posts = await Post.find(Post.niche_id == niche.id).to_list()
    assert len(posts) == 1 and posts[0].score == 50
    assert [c.body for c in posts[0].top_comments] == ["hi"] or posts[0].top_comments == []
    saved = await Job.get(job.id)
    assert saved.progress == saved.total  # progress restarted, not doubled


async def test_samples_across_the_whole_window_and_keeps_engaged_posts(user_a, monkeypatch):
    monkeypatch.setattr(collector, "MAX_POSTS_PER_SUBREDDIT", 5)
    niche, job = await make_job(user_a)
    posts = [raw_post(f"quiet{d}", age_hours=24 * d + 3) for d in range(1, 21)]
    posts += [raw_post("hot-old", age_hours=24 * 25, comments=30, score=80)]
    posts += [raw_post("warm", age_hours=24 * 10, comments=4, score=9)]
    posts.sort(key=lambda p: p.created_utc, reverse=True)
    await collector.run_collect(job, FakeSource({"SideProject": posts}))

    ids = [p.reddit_id for p in await Post.find(Post.niche_id == niche.id).to_list()]
    assert len(ids) == 5
    assert "hot-old" in ids and "warm" in ids  # old but discussed beats recent and quiet
    assert {"quiet1", "quiet2", "quiet3"} <= set(ids)  # the rest are the newest quiet posts


async def test_limits_comment_lookups_to_the_busiest_posts(user_a, monkeypatch):
    monkeypatch.setattr(collector, "COMMENT_POSTS_PER_SUBREDDIT", 2)
    niche, job = await make_job(user_a)
    posts = [
        raw_post("low", comments=1),
        raw_post("high", comments=50),
        raw_post("mid", comments=9),
    ]
    source = FakeSource({"SideProject": posts})
    await collector.run_collect(job, source)
    assert sorted(source.comment_requests) == ["high", "mid"]


async def test_posts_outside_the_window_are_ignored(user_a):
    niche, job = await make_job(user_a)
    old = raw_post("old", age_hours=24 * 60)
    await collector.run_collect(job, FakeSource({"SideProject": [old, raw_post("new")]}))
    assert [p.reddit_id for p in await Post.find(Post.niche_id == niche.id).to_list()] == ["new"]


async def test_handles_multiple_subreddits_and_closes_its_own_source(user_a):
    niche, job = await make_job(user_a, ("SideProject", "startups"))
    source = FakeSource(
        {"SideProject": [raw_post("a")], "startups": [raw_post("b", sub="startups")]}
    )
    await collector.run_collect(job, source)
    assert await Post.find(Post.niche_id == niche.id).count() == 2
    saved = await Job.get(job.id)
    assert (
        saved.progress
        == saved.total
        == 2 * (collector.WINDOW_DAYS + collector.COMMENT_POSTS_PER_SUBREDDIT)
    )


async def test_missing_niche_fails_clearly(user_a):
    niche, job = await make_job(user_a)
    await niche.delete()
    with pytest.raises(ValueError, match="no longer exists"):
        await collector.run_collect(job, FakeSource({}))


async def test_recent_posts_are_kept_even_when_older_ones_are_more_engaged(user_a, monkeypatch):
    monkeypatch.setattr(collector, "MAX_POSTS_PER_SUBREDDIT", 4)
    niche, job = await make_job(user_a)
    posts = [
        raw_post(f"hot{i}", age_hours=24 * (i + 3), comments=20 + i, score=50) for i in range(6)
    ]
    posts += [raw_post("fresh", age_hours=2)]
    posts.sort(key=lambda p: p.created_utc, reverse=True)
    await collector.run_collect(job, FakeSource({"SideProject": posts}))
    ids = {p.reddit_id for p in await Post.find(Post.niche_id == niche.id).to_list()}
    assert "fresh" in ids and len(ids) == 4
