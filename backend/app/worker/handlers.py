from collections.abc import Awaitable, Callable

from app.models import Job
from app.models.job import JobKind

Handler = Callable[[Job], Awaitable[None]]

# One handler per job kind. Handlers must be safe to run twice for the same job.
HANDLERS: dict[JobKind, Handler] = {}


async def advance(job: Job, by: int = 1, total: int | None = None) -> None:
    """Record progress so the UI's progress bar moves."""
    update: dict[str, dict[str, int]] = {"$inc": {"progress": by}}
    if total is not None:
        update["$set"] = {"total": total}
    await Job.find_one(Job.id == job.id).update(update)
