import httpx
import pytest

from app.services import archive
from app.services.archive import ArchiveError, ArchiveSource


def source(handler, **kw) -> ArchiveSource:
    client = httpx.AsyncClient(
        transport=httpx.MockTransport(handler), base_url="https://archive.test"
    )
    return ArchiveSource(client, min_interval=0, **kw)


@pytest.fixture(autouse=True)
def no_sleep(monkeypatch):
    sleeps = []

    async def fake_sleep(seconds):
        sleeps.append(seconds)

    monkeypatch.setattr(archive.asyncio, "sleep", fake_sleep)
    return sleeps


ROW = {
    "id": "abc",
    "subreddit": "SideProject",
    "title": "Hello",
    "selftext": "[removed]",
    "score": 5,
    "num_comments": 2,
    "created_utc": 1_797_000_000,
}


async def test_fetch_posts_sends_bounded_query_and_parses():
    seen = {}

    def handler(request):
        seen.update(request.url.params)
        return httpx.Response(200, json={"data": [ROW]})

    from datetime import UTC, datetime

    posts = await source(handler).fetch_posts(
        "SideProject", datetime(2026, 11, 1, tzinfo=UTC), datetime(2026, 12, 1, tzinfo=UTC), 100
    )
    assert seen["subreddit"] == "SideProject" and seen["sort"] == "desc" and seen["limit"] == "100"
    assert "after" in seen and "before" in seen
    assert posts[0].reddit_id == "abc" and posts[0].body == "" and posts[0].score == 5
    assert posts[0].created_utc.tzinfo is not None


async def test_top_comments_skip_removed_and_sort_by_score():
    rows = [
        {"body": "meh", "score": 1},
        {"body": "[deleted]", "score": 99},
        {"body": "great", "score": 10},
        {"body": "ok", "score": 5},
    ]
    handler = lambda request: httpx.Response(200, json={"data": rows})  # noqa: E731
    comments = await source(handler).fetch_top_comments("abc", limit=2)
    assert [c.body for c in comments] == ["great", "ok"]


async def test_retries_rate_limit_and_honours_reset_header(no_sleep):
    responses = [
        httpx.Response(422, json={"error": "Timeout"}, headers={"x-ratelimit-reset": "7"}),
        httpx.Response(200, json={"data": [ROW]}),
    ]
    handler = lambda request: responses.pop(0)  # noqa: E731
    from datetime import UTC, datetime

    posts = await source(handler).fetch_posts("SideProject", datetime.now(UTC), None, 100)
    assert len(posts) == 1
    assert 8 in no_sleep  # waited the advertised reset time + 1s


async def test_gives_up_after_repeated_failures():
    handler = lambda request: httpx.Response(500, text="boom")  # noqa: E731
    from datetime import UTC, datetime

    with pytest.raises(ArchiveError):
        await source(handler).fetch_posts("SideProject", datetime.now(UTC), None, 100)


async def test_client_errors_are_not_retried():
    calls = []

    def handler(request):
        calls.append(1)
        return httpx.Response(400, text="bad request")

    from datetime import UTC, datetime

    with pytest.raises(ArchiveError):
        await source(handler).fetch_posts("SideProject", datetime.now(UTC), None, 100)
    assert len(calls) == 1


async def test_a_pause_interrupts_a_rate_limit_wait(no_sleep):
    from app.worker.handlers import JobPaused

    calls = {"requests": 0, "waits": 0}

    def handler(request):
        calls["requests"] += 1
        return httpx.Response(422, json={"error": "Timeout. Maybe slow down a bit"})

    async def on_wait():
        calls["waits"] += 1
        if calls["waits"] == 1:
            raise JobPaused

    with pytest.raises(JobPaused):
        await source(handler, on_wait=on_wait)._get("/api/posts/search", {})

    assert calls["requests"] == 1  # it didn't sit out the backoff and try again
    assert sum(no_sleep) == 0  # it stopped before sleeping out any of the wait
