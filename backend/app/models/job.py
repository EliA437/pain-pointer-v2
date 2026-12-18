from datetime import datetime
from typing import Any, Literal

from beanie import Document, PydanticObjectId
from pydantic import Field
from pymongo import ASCENDING, DESCENDING, IndexModel

from app.models.common import utcnow

JobKind = Literal["collect", "analyze", "themes"]
JobStatus = Literal["queued", "running", "paused", "complete", "failed"]

JOB_RETENTION_SECONDS = 30 * 24 * 60 * 60


class Job(Document):
    user_id: PydanticObjectId
    niche_id: PydanticObjectId
    kind: JobKind
    status: JobStatus = "queued"
    progress: int = 0
    total: int = 0
    error: str | None = None
    attempts: int = 0
    # Pause/resume: handlers save their position in `checkpoint` so a resumed job skips
    # finished work; `pause_requested` and `last_seen_at` (the browser heartbeat) stop it.
    pause_requested: bool = False
    last_progress_at: datetime | None = None  # last time the worker made progress
    last_seen_at: datetime = Field(default_factory=utcnow)
    checkpoint: dict[str, Any] = Field(default_factory=dict)
    input_tokens: int = 0
    output_tokens: int = 0
    created_at: datetime = Field(default_factory=utcnow)
    started_at: datetime | None = None
    finished_at: datetime | None = None

    class Settings:
        name = "jobs"
        indexes = [
            IndexModel([("user_id", ASCENDING), ("created_at", DESCENDING)]),
            IndexModel([("finished_at", ASCENDING)], expireAfterSeconds=JOB_RETENTION_SECONDS),
            # At most one queued/running job per niche and kind; makes the 409 check atomic.
            IndexModel(
                [("niche_id", ASCENDING), ("kind", ASCENDING)],
                unique=True,
                partialFilterExpression={"status": {"$in": ["queued", "running"]}},
            ),
        ]
