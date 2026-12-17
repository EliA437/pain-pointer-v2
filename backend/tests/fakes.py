from datetime import UTC, datetime
from types import SimpleNamespace
from typing import Any

from app.models.post import Comment
from app.services.archive import RawPost


class FakeOpenAI:
    """Stands in for AsyncOpenAI: `responses.parse` answers via a function of (schema, input)."""

    def __init__(self, answer):
        self.calls: list[tuple[type, str]] = []
        self._answer = answer
        self.responses = SimpleNamespace(parse=self._parse)

    async def _parse(self, *, model, instructions, input, text_format, **_: Any):
        self.calls.append((text_format, input))
        return SimpleNamespace(
            output_parsed=self._answer(text_format, input),
            usage=SimpleNamespace(input_tokens=100, output_tokens=20),
        )


class FakeSource:
    """In-memory post source. `pages[sub]` is a list of posts, newest first."""

    def __init__(
        self, posts: dict[str, list[RawPost]], comments: dict[str, list[Comment]] | None = None
    ):
        self.posts = posts
        self.comments = comments or {}
        self.comment_requests: list[str] = []
        self.closed = False

    async def fetch_posts(self, subreddit, after, before, limit):
        rows = [
            p
            for p in self.posts.get(subreddit, [])
            if p.created_utc >= after and (before is None or p.created_utc < before)
        ]
        return rows[:limit]

    async def fetch_top_comments(self, reddit_id, limit=5):
        self.comment_requests.append(reddit_id)
        return self.comments.get(reddit_id, [])[:limit]

    async def aclose(self):
        self.closed = True


def raw_post(
    reddit_id: str, *, sub="SideProject", age_hours=1, comments=0, score=1, body=""
) -> RawPost:
    created = datetime.now(UTC).timestamp() - age_hours * 3600
    return RawPost(
        reddit_id=reddit_id,
        subreddit=sub,
        title=f"title {reddit_id}",
        body=body,
        score=score,
        num_comments=comments,
        created_utc=datetime.fromtimestamp(int(created), tz=UTC),
    )
