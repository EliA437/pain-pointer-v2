from collections.abc import Awaitable, Callable
from datetime import UTC, datetime, timedelta
from typing import Any

from app.core.config import get_settings
from app.models import Job
from app.models.job import JobKind

Handler = Callable[[Job], Awaitable[None]]

# One handler per job kind. Handlers must be safe to run twice for the same job.
HANDLERS: dict[JobKind, Handler] = {}


async def advance(job: Job, by: int = 1, total: int | None = None) -> None:
    """Record progress so the UI's progress bar moves."""
    update: dict[str, dict[str, Any]] = {
        "$inc": {"progress": by},
        "$set": {"last_progress_at": datetime.now(UTC)},
    }
    if total is not None:
        update["$set"]["total"] = total
    await Job.find_one(Job.id == job.id).update(update)


class JobPaused(Exception):
    """Raised by a handler to stop cleanly; the job can be resumed from its checkpoint."""


async def should_pause(job: Job) -> bool:
    """True if the user paused the job or the open site stopped sending heartbeats."""
    doc = await Job.get_pymongo_collection().find_one(
        {"_id": job.id}, {"pause_requested": 1, "last_seen_at": 1}
    )
    if doc is None or doc.get("pause_requested"):
        return True
    timeout = get_settings().job_heartbeat_timeout
    seen = doc.get("last_seen_at")
    if timeout and seen is not None:
        if seen.tzinfo is None:
            seen = seen.replace(tzinfo=UTC)
        return bool(datetime.now(UTC) - seen > timedelta(seconds=timeout))
    return False


async def pause_point(job: Job) -> None:
    """Call between steps: raises JobPaused if the job should stop here."""
    if await should_pause(job):
        raise JobPaused


async def save_checkpoint(job: Job, **fields: object) -> None:
    await Job.get_pymongo_collection().update_one(
        {"_id": job.id}, {"$set": {f"checkpoint.{k}": v for k, v in fields.items()}}
    )
