import json
from datetime import UTC, date, datetime, timedelta
from urllib.parse import quote

import pytest

from app.models import Analysis, Job, Niche, Post, PostTag, ThemeSnapshot
from app.models.analysis import PainPoint
from app.models.post import Comment
from app.models.theme_snapshot import Theme
from app.services import aggregations

MONDAY = datetime(2026, 11, 2, 12, 0, tzinfo=UTC)  # a Monday


@pytest.fixture
async def data(user_a):
    """A niche with 6 posts over two weeks and an analysis with two pain points."""
    niche = await Niche(user_id=user_a.id, name="n", subreddits=["SideProject"]).insert()
    job = await Job(user_id=user_a.id, niche_id=niche.id, kind="analyze").insert()
    offsets = [0, 1, 2, 7, 8, 9]  # days after MONDAY: three in week one, three in week two
    posts = [
        await Post(
            niche_id=niche.id,
            reddit_id=f"r{i}",
            subreddit="SideProject",
            title=f"post {i}",
            body="b" * 800,
            score=i,
            num_comments=i,
            created_utc=MONDAY + timedelta(days=d),
            top_comments=[Comment(body="nice", score=2)],
        ).insert()
        for i, d in enumerate(offsets)
    ]
    analysis = await Analysis(
        niche_id=niche.id,
        job_id=job.id,
        model="m",
        post_count=6,
        pain_points=[
            PainPoint(
                label="Slow setup",
                category="Frustration",
                severity=7,
                mentions=4,
                example_post_ids=[posts[0].id],
            ),
            PainPoint(
                label="Too pricey",
                category="Cost",
                severity=5,
                mentions=2,
                example_post_ids=[posts[5].id],
            ),
            PainPoint(
                label="Crashes a lot",
                category="Frustration",
                severity=9,
                mentions=1,
                example_post_ids=[],
            ),
        ],
    ).insert()
    tag_plan = {"Slow setup": [0, 1, 3, 4], "Too pricey": [2, 5], "Crashes a lot": [4]}
    for label, idx in tag_plan.items():
        for i in idx:
            await PostTag(
                niche_id=niche.id,
                post_id=posts[i].id,
                analysis_id=analysis.id,
                label=label,
                created_utc=posts[i].created_utc,
            ).insert()
    return niche, analysis, posts


async def get(client, path, **params):
    return await client.get(path, params=params)


async def test_latest_analysis_sorted_by_mentions(make_client, user_a, data):
    niche, analysis, _ = data
    async with make_client(user_a) as client:
        resp = await get(client, f"/niches/{niche.id}/analysis/latest")
    body = resp.json()
    assert resp.status_code == 200 and body["id"] == str(analysis.id)
    assert [p["label"] for p in body["pain_points"]] == [
        "Slow setup",
        "Too pricey",
        "Crashes a lot",
    ]
    assert body["post_count"] == 6


async def test_latest_analysis_picks_the_newest(make_client, user_a, data):
    niche, old, _ = data
    newer = await Analysis(
        niche_id=niche.id,
        job_id=old.job_id,
        model="m2",
        post_count=1,
        pain_points=[],
        created_at=old.created_at + timedelta(hours=1),
    ).insert()
    async with make_client(user_a) as client:
        body = (await get(client, f"/niches/{niche.id}/analysis/latest")).json()
    assert body["id"] == str(newer.id) and body["model"] == "m2"


async def test_endpoints_404_before_any_analysis(make_client, user_a):
    niche = await Niche(user_id=user_a.id, name="n", subreddits=["abc"]).insert()
    async with make_client(user_a) as client:
        for path in ("analysis/latest", "trends", "categories", "pain-points/x/posts"):
            assert (await get(client, f"/niches/{niche.id}/{path}")).status_code == 404, path


async def test_trends_group_by_week_starting_monday(make_client, user_a, data):
    niche, _, _ = data
    async with make_client(user_a) as client:
        rows = (await get(client, f"/niches/{niche.id}/trends", label="Slow setup")).json()
    assert [(r["label"], r["period"][:10], r["mentions"]) for r in rows] == [
        ("Slow setup", "2026-11-02", 2),
        ("Slow setup", "2026-11-09", 2),
    ]


async def test_trends_all_labels_and_day_bucket(make_client, user_a, data):
    niche, _, _ = data
    async with make_client(user_a) as client:
        weekly = (await get(client, f"/niches/{niche.id}/trends")).json()
        daily = (
            await get(client, f"/niches/{niche.id}/trends", label="Too pricey", bucket="day")
        ).json()
        bad = await get(client, f"/niches/{niche.id}/trends", bucket="year")
    assert sum(r["mentions"] for r in weekly) == 7
    assert {r["label"] for r in weekly} == {"Slow setup", "Too pricey", "Crashes a lot"}
    assert [r["period"][:10] for r in daily] == ["2026-11-04", "2026-11-11"]
    assert bad.status_code == 422


async def test_categories(make_client, user_a, data):
    niche, _, _ = data
    async with make_client(user_a) as client:
        rows = (await get(client, f"/niches/{niche.id}/categories")).json()
    assert rows == [
        {"category": "Frustration", "mentions": 5, "pain_points": 2},
        {"category": "Cost", "mentions": 2, "pain_points": 1},
    ]


async def test_pain_point_posts_newest_first_with_url_and_preview(make_client, user_a, data):
    niche, _, posts = data
    async with make_client(user_a) as client:
        resp = await get(client, f"/niches/{niche.id}/pain-points/{quote('Slow setup')}/posts")
    page = resp.json()
    assert [p["reddit_id"] for p in page["items"]] == ["r4", "r3", "r1", "r0"]
    first = page["items"][0]
    assert first["id"] == str(posts[4].id) and first["url"] == "https://www.reddit.com/comments/r4"
    assert len(first["body"]) == 500 and first["top_comments"] == [{"body": "nice", "score": 2}]
    assert page["next_cursor"] is None


async def test_pain_point_posts_paginate_without_gaps_or_repeats(make_client, user_a, data):
    niche, _, _ = data
    seen, cursor = [], None
    async with make_client(user_a) as client:
        while True:
            params = {"limit": 3, **({"cursor": cursor} if cursor else {})}
            page = (
                await get(client, f"/niches/{niche.id}/pain-points/Slow%20setup/posts", **params)
            ).json()
            seen += [p["reddit_id"] for p in page["items"]]
            cursor = page["next_cursor"]
            if not cursor:
                break
    assert seen == ["r4", "r3", "r1", "r0"]


async def test_unknown_pain_point_and_bad_cursor(make_client, user_a, data):
    niche, _, _ = data
    async with make_client(user_a) as client:
        missing = await get(client, f"/niches/{niche.id}/pain-points/Nope/posts")
        bad = await get(
            client, f"/niches/{niche.id}/pain-points/Slow%20setup/posts", cursor="garbage"
        )
        bad_posts = await get(client, f"/niches/{niche.id}/posts", cursor="garbage")
    assert missing.status_code == 404 and bad.status_code == 422 and bad_posts.status_code == 422


async def test_pain_point_labels_may_contain_slashes(make_client, user_a, data):
    niche, analysis, posts = data
    analysis.pain_points.append(
        PainPoint(
            label="AI/ML setup", category="Other", severity=3, mentions=1, example_post_ids=[]
        )
    )
    await analysis.save()
    await PostTag(
        niche_id=niche.id,
        post_id=posts[0].id,
        analysis_id=analysis.id,
        label="AI/ML setup",
        created_utc=posts[0].created_utc,
    ).insert()
    async with make_client(user_a) as client:
        resp = await get(
            client, f"/niches/{niche.id}/pain-points/{quote('AI/ML setup', safe='/')}/posts"
        )
    assert resp.status_code == 200 and len(resp.json()["items"]) == 1


async def test_raw_posts_page_through_with_ties_in_the_same_second(make_client, user_a):
    niche = await Niche(user_id=user_a.id, name="n", subreddits=["abc"]).insert()
    same_second = MONDAY
    for i in range(7):
        await Post(
            niche_id=niche.id,
            reddit_id=f"t{i}",
            subreddit="abc",
            title="t",
            created_utc=same_second,
        ).insert()
    await Post(
        niche_id=niche.id,
        reddit_id="newest",
        subreddit="abc",
        title="t",
        created_utc=same_second + timedelta(hours=1),
    ).insert()
    seen, cursor = [], None
    async with make_client(user_a) as client:
        while True:
            page = (
                await get(
                    client,
                    f"/niches/{niche.id}/posts",
                    limit=3,
                    **({"cursor": cursor} if cursor else {}),
                )
            ).json()
            seen += [p["reddit_id"] for p in page["items"]]
            cursor = page["next_cursor"]
            if not cursor:
                break
    assert seen[0] == "newest" and sorted(seen) == sorted(["newest", *[f"t{i}" for i in range(7)]])
    assert len(seen) == len(set(seen)) == 8  # nothing skipped, nothing repeated


async def test_themes_by_date_and_latest(make_client, user_a):
    niche = await Niche(user_id=user_a.id, name="n", subreddits=["abc"]).insert()
    for d, title in ((date(2026, 12, 1), "old"), (date(2026, 12, 3), "new")):
        await ThemeSnapshot(
            niche_id=niche.id, date=d, themes=[Theme(title=title, summary="s", post_count=2)]
        ).insert()
    async with make_client(user_a) as client:
        latest = (await get(client, f"/niches/{niche.id}/themes")).json()
        old = (await get(client, f"/niches/{niche.id}/themes", date="2026-12-01")).json()
        missing = await get(client, f"/niches/{niche.id}/themes", date="2026-12-02")
    assert latest["date"] == "2026-12-03" and latest["themes"][0]["title"] == "new"
    assert old["themes"][0] == {"title": "old", "summary": "s", "post_count": 2}
    assert missing.status_code == 404


async def test_all_insight_endpoints_are_owner_only(make_client, user_a, user_b, data):
    niche, _, _ = data
    paths = [
        "analysis/latest",
        "trends",
        "categories",
        "themes",
        "posts",
        "pain-points/Slow%20setup/posts",
    ]
    async with make_client(user_b) as bob, make_client() as anon:
        for path in paths:
            assert (await get(bob, f"/niches/{niche.id}/{path}")).status_code == 404, path
            assert (await get(anon, f"/niches/{niche.id}/{path}")).status_code == 401, path


async def explain(model, pipeline) -> str:
    cmd = {
        "explain": {"aggregate": model.get_settings().name, "pipeline": pipeline, "cursor": {}},
        "verbosity": "executionStats",
    }
    return json.dumps(await model.get_pymongo_collection().database.command(cmd), default=str)


async def test_queries_use_indexes_instead_of_collection_scans(data):
    niche, analysis, _ = data
    plans = {
        "trends": await explain(
            PostTag, aggregations.trends_pipeline(analysis.id, "Slow setup", "week")
        ),
        "trends (all labels)": await explain(
            PostTag, aggregations.trends_pipeline(analysis.id, None, "week")
        ),
        "pain point posts": await explain(
            PostTag, aggregations.tagged_posts_pipeline(analysis.id, "Slow setup", None, 20)
        ),
        "latest analysis": await explain(
            Analysis,
            [{"$match": {"niche_id": niche.id}}, {"$sort": {"created_at": -1}}, {"$limit": 1}],
        ),
        "raw posts": await explain(
            Post,
            [
                {"$match": {"niche_id": niche.id}},
                {"$sort": aggregations.NEWEST_FIRST},
                {"$limit": 21},
            ],
        ),
    }
    for name, plan in plans.items():
        assert "IXSCAN" in plan, name
    # No stage of the heavier queries may scan the whole collection.
    for name in ("trends", "pain point posts", "raw posts"):
        assert '"stage": "COLLSCAN"' not in plans[name], name


async def test_stats_counts_posts_and_reports_last_collection(make_client, user_a):
    from app.models import Niche, Post

    niche = await Niche(user_id=user_a.id, name="n", subreddits=["SideProject"]).insert()
    async with make_client(user_a) as client:
        empty = (await client.get(f"/niches/{niche.id}/stats")).json()
        assert empty == {"post_count": 0, "last_collected_at": None}

        for i in range(3):
            await Post(
                niche_id=niche.id,
                reddit_id=f"p{i}",
                subreddit="SideProject",
                title="t",
                created_utc=datetime.now(UTC),
            ).insert()
        stats = (await client.get(f"/niches/{niche.id}/stats")).json()
    assert stats["post_count"] == 3 and stats["last_collected_at"] is not None
