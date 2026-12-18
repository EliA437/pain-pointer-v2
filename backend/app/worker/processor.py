import asyncio
import json
import logging
from datetime import UTC, datetime, timedelta
from typing import Any, Literal

from beanie import PydanticObjectId
from pymongo import ReturnDocument

from app.models import Job
from app.services.queue import MAX_RECEIVE_COUNT, VISIBILITY_TIMEOUT
from app.worker.handlers import HANDLERS, JobPaused

log = logging.getLogger(__name__)

MAX_ATTEMPTS = MAX_RECEIVE_COUNT
Outcome = Literal["done", "retry", "failed", "skipped", "paused"]


def retry_delay(attempts: int) -> int:
    return min(30 * attempts, 300)


async def claim_job(job_id: PydanticObjectId) -> Job | None:
    """Atomically move a job to running. Returns None if someone else has it or it's finished.

    A job already marked running is only taken over once its visibility timeout has
    passed, which means the worker that held it died.
    """
    now = datetime.now(UTC)
    stale = now - timedelta(seconds=VISIBILITY_TIMEOUT)
    doc = await Job.get_pymongo_collection().find_one_and_update(
        {
            "_id": job_id,
            "$or": [
                {"status": "queued"},
                {"status": "running", "started_at": {"$lt": stale}},
            ],
        },
        {
            "$set": {"status": "running", "started_at": now, "last_progress_at": now},
            "$inc": {"attempts": 1},
        },
        return_document=ReturnDocument.AFTER,
    )
    return Job.model_validate(doc) if doc else None


async def _finish(job_id: PydanticObjectId, **fields: Any) -> None:
    await Job.get_pymongo_collection().update_one(
        {"_id": job_id, "status": "running"},
        {"$set": {**fields, "finished_at": datetime.now(UTC)}},
    )


async def _record_failure(job: Job, exc: Exception) -> Outcome:
    error = f"{type(exc).__name__}: {exc}"[:500]
    if job.attempts >= MAX_ATTEMPTS:
        await _finish(job.id, status="failed", error=error)  # type: ignore[arg-type]
        return "failed"
    # Back to queued so the redelivered message can claim it again.
    await Job.get_pymongo_collection().update_one(
        {"_id": job.id, "status": "running"},
        {"$set": {"status": "queued", "error": error}},
    )
    return "retry"


async def process_message(sqs: Any, queue_url: str, message: dict[str, Any]) -> Outcome:
    """Handle one SQS message. The message is deleted only when the job is settled."""
    job_id = PydanticObjectId(json.loads(message["Body"])["job_id"])
    receipt = message["ReceiptHandle"]

    async def delete() -> None:
        await asyncio.to_thread(sqs.delete_message, QueueUrl=queue_url, ReceiptHandle=receipt)

    job = await claim_job(job_id)
    if job is None:
        # Finished, running elsewhere, or deleted: a duplicate delivery. Drop it.
        existing = await Job.get(job_id)
        if existing is None or existing.status in ("complete", "failed", "paused"):
            await delete()
        return "skipped"

    try:
        handler = HANDLERS.get(job.kind)
        if handler is None:
            raise RuntimeError(f"No handler registered for {job.kind!r} jobs")
        await handler(job)
    except JobPaused:
        # Settled for now: resuming sends a fresh message, so this one is deleted.
        await Job.get_pymongo_collection().update_one(
            {"_id": job.id, "status": "running"},
            {"$set": {"status": "paused", "pause_requested": False}, "$inc": {"attempts": -1}},
        )
        await delete()
        return "paused"
    except Exception as exc:
        log.exception("Job %s failed (attempt %s)", job.id, job.attempts)
        outcome = await _record_failure(job, exc)
        # Leave the message on the queue: it reappears after the delay and, after
        # the last attempt, SQS moves it to the dead-letter queue.
        delay = retry_delay(job.attempts) if outcome == "retry" else 0
        await asyncio.to_thread(
            sqs.change_message_visibility,
            QueueUrl=queue_url,
            ReceiptHandle=receipt,
            VisibilityTimeout=delay,
        )
        return outcome

    await _finish(job.id, status="complete", error=None, checkpoint={})  # type: ignore[arg-type]
    await delete()
    return "done"
