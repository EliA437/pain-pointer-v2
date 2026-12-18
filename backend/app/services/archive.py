"""Reddit posts and comments from the Arctic Shift public archive (no API key needed)."""

import asyncio
import logging
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any, Protocol

import httpx

from app.core.config import get_settings
from app.models.post import Comment

log = logging.getLogger(__name__)

PAGE_SIZE = 100
MAX_ATTEMPTS = 5
MAX_BACKOFF_SECONDS = 60
WAIT_SLICE_SECONDS = 2
REMOVED = {"[removed]", "[deleted]", ""}


class ArchiveError(Exception):
    pass


@dataclass
class RawPost:
    reddit_id: str
    subreddit: str
    title: str
    body: str
    score: int
    num_comments: int
    created_utc: datetime


class PostSource(Protocol):
    async def fetch_posts(
        self, subreddit: str, after: datetime, before: datetime | None, limit: int
    ) -> list[RawPost]: ...

    async def fetch_top_comments(self, reddit_id: str, limit: int = 5) -> list[Comment]: ...

    async def aclose(self) -> None: ...


class ArchiveSource:
    """Polite client: one request at a time, spaced out, retried with backoff."""

    def __init__(
        self,
        client: httpx.AsyncClient | None = None,
        min_interval: float | None = None,
        on_wait: Callable[[], Awaitable[None]] | None = None,
    ) -> None:
        settings = get_settings()
        self._client = client or httpx.AsyncClient(base_url=settings.archive_base_url, timeout=30)
        self._min_interval = settings.archive_min_interval if min_interval is None else min_interval
        self._lock = asyncio.Lock()
        self._last_request = 0.0
        # Called every couple of seconds while waiting out a rate limit. It may raise to
        # abort the wait (the collector uses it so a pause doesn't sit through a backoff).
        self._on_wait = on_wait

    async def _backoff_sleep(self, seconds: float) -> None:
        if self._on_wait is None:
            await asyncio.sleep(seconds)
            return
        remaining = seconds
        while remaining > 0:
            await self._on_wait()
            step = min(WAIT_SLICE_SECONDS, remaining)
            await asyncio.sleep(step)
            remaining -= step

    async def aclose(self) -> None:
        await self._client.aclose()

    async def _get(self, path: str, params: dict[str, Any]) -> list[dict[str, Any]]:
        last_error = "unknown error"
        for attempt in range(MAX_ATTEMPTS):
            async with self._lock:
                wait = self._min_interval - (time.monotonic() - self._last_request)
                if wait > 0:
                    await asyncio.sleep(wait)
                try:
                    resp = await self._client.get(path, params=params)
                except httpx.TransportError as exc:
                    resp, last_error = None, f"network error: {exc}"
                self._last_request = time.monotonic()
            if resp is not None:
                if resp.status_code == 200:
                    data = resp.json().get("data")
                    return data if isinstance(data, list) else []
                last_error = f"HTTP {resp.status_code}: {resp.text[:120]}"
                if resp.status_code not in (422, 429) and resp.status_code < 500:
                    break  # a real client error, retrying won't help
            delay = _backoff(attempt, resp)
            log.warning("Archive request failed (%s); retrying in %.0fs", last_error, delay)
            await self._backoff_sleep(delay)
        raise ArchiveError(f"Archive request failed: {last_error}")

    async def fetch_posts(
        self, subreddit: str, after: datetime, before: datetime | None, limit: int = PAGE_SIZE
    ) -> list[RawPost]:
        params: dict[str, Any] = {
            "subreddit": subreddit,
            "after": int(after.timestamp()),
            "limit": limit,
            "sort": "desc",
        }
        if before is not None:
            params["before"] = int(before.timestamp())
        rows = await self._get("/api/posts/search", params)
        return [_to_post(row) for row in rows]

    async def fetch_top_comments(self, reddit_id: str, limit: int = 5) -> list[Comment]:
        rows = await self._get("/api/comments/search", {"link_id": reddit_id, "limit": 100})
        comments = [
            Comment(body=str(r["body"]), score=int(r.get("score") or 0))
            for r in rows
            if str(r.get("body", "")).strip() not in REMOVED
        ]
        comments.sort(key=lambda c: c.score, reverse=True)
        return comments[:limit]


def _backoff(attempt: int, resp: httpx.Response | None) -> float:
    reset = resp.headers.get("x-ratelimit-reset") if resp is not None else None
    if reset and reset.isdigit():
        return float(min(int(reset) + 1, MAX_BACKOFF_SECONDS))
    return float(min(2 ** (attempt + 1), MAX_BACKOFF_SECONDS))


def _to_post(row: dict[str, Any]) -> RawPost:
    body = str(row.get("selftext") or "")
    return RawPost(
        reddit_id=str(row["id"]),
        subreddit=str(row["subreddit"]),
        title=str(row["title"]),
        body="" if body.strip() in REMOVED else body,
        score=int(row.get("score") or 0),
        num_comments=int(row.get("num_comments") or 0),
        created_utc=datetime.fromtimestamp(int(row["created_utc"]), tz=UTC),
    )
