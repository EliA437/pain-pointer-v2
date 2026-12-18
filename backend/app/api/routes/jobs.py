import logging
from datetime import UTC, datetime, timedelta
from typing import Any

from beanie import PydanticObjectId
from fastapi import APIRouter, HTTPException, status
from pymongo import ReturnDocument
from pymongo.errors import DuplicateKeyError

from app.api.deps import CurrentUser, OwnedNiche, Writable, get_owned_niche
from app.models import Job, Niche
from app.schemas.job import JobCreate, JobOut, QueueInfo
from app.services import queue

router = APIRouter(tags=["jobs"])
log = logging.getLogger(__name__)

RECENT_JOBS_LIMIT = 20


def job_out(job: Job) -> JobOut:
    assert job.id is not None
    return JobOut.model_validate({**job.model_dump(), "id": job.id})


ACTIVE = ["queued", "running"]


def _jobs() -> Any:
    return Job.get_pymongo_collection()


async def _enqueue(job: Job) -> None:
    try:
        await queue.send_job(job.id)
    except Exception as exc:
        log.exception("Could not enqueue job %s", job.id)
        # Put it back so the user can try Resume again; nothing was lost.
        await _jobs().update_one({"_id": job.id}, {"$set": {"status": "paused"}})
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "Queue unavailable") from exc


async def _resume(job_filter: dict[str, Any]) -> Job | None:
    """Move a paused job back to queued (keeping its checkpoint) and enqueue it."""
    try:
        doc = await _jobs().find_one_and_update(
            {**job_filter, "status": "paused"},
            {
                "$set": {
                    "status": "queued",
                    "pause_requested": False,
                    "last_seen_at": datetime.now(UTC),
                    "error": None,
                }
            },
            return_document=ReturnDocument.AFTER,
        )
    except DuplicateKeyError as exc:
        raise HTTPException(
            status.HTTP_409_CONFLICT, "Another job of this kind is already queued or running"
        ) from exc
    if doc is None:
        return None
    job: Job = Job.model_validate(doc)
    await _enqueue(job)
    return job


@router.post("/jobs/heartbeat", status_code=status.HTTP_204_NO_CONTENT, dependencies=[Writable])
async def heartbeat(user: CurrentUser) -> None:
    """The open site pings this; jobs whose site went quiet get paused by the worker."""
    await _jobs().update_many(
        {"user_id": user.id, "status": {"$in": ACTIVE}},
        {"$set": {"last_seen_at": datetime.now(UTC)}},
    )
    await _settle_orphans({"user_id": user.id})  # heals a pause whose worker is gone


# A running job with no progress for this long has lost its worker (or its queue message).
ORPHAN_AFTER = timedelta(minutes=3)


async def _settle_orphans(job_filter: dict[str, Any]) -> None:
    """Finish pausing jobs that were asked to pause but whose worker is gone."""
    cutoff = datetime.now(UTC) - ORPHAN_AFTER
    await _jobs().update_many(
        {
            **job_filter,
            "status": "running",
            "pause_requested": True,
            "$or": [
                {"last_progress_at": {"$lt": cutoff}},
                {"last_progress_at": None, "started_at": {"$lt": cutoff}},
            ],
        },
        {"$set": {"status": "paused", "pause_requested": False}},
    )


async def _pause(job_filter: dict[str, Any]) -> None:
    # Not started yet: pause right away. Running: the worker stops at its next step.
    await _jobs().update_many(
        {**job_filter, "status": "queued"}, {"$set": {"status": "paused", "pause_requested": False}}
    )
    await _jobs().update_many(
        {**job_filter, "status": "running"}, {"$set": {"pause_requested": True}}
    )
    await _settle_orphans(job_filter)


@router.post("/jobs/pause", status_code=status.HTTP_204_NO_CONTENT, dependencies=[Writable])
async def pause_all(user: CurrentUser) -> None:
    """Called with a beacon when the tab closes or reloads."""
    await _pause({"user_id": user.id})


@router.post("/jobs/{job_id}/pause", response_model=JobOut, dependencies=[Writable])
async def pause_job(job_id: PydanticObjectId, user: CurrentUser) -> JobOut:
    await _pause({"_id": job_id, "user_id": user.id})
    return await get_job(job_id, user)


@router.post("/jobs/{job_id}/resume", response_model=JobOut, dependencies=[Writable])
async def resume_job(job_id: PydanticObjectId, user: CurrentUser) -> JobOut:
    job = await _resume({"_id": job_id, "user_id": user.id})
    if job is None:
        existing = await get_job(job_id, user)  # 404 if it isn't theirs
        detail = (
            "Still pausing, try again in a moment"
            if existing.status == "running"
            else ("Only paused jobs can be resumed")
        )
        raise HTTPException(status.HTTP_409_CONFLICT, detail)
    return job_out(job)


@router.post(
    "/jobs", response_model=JobOut, status_code=status.HTTP_202_ACCEPTED, dependencies=[Writable]
)
async def create_job(body: JobCreate, user: CurrentUser) -> JobOut:
    assert user.id is not None
    niche = await get_owned_niche(body.niche_id, user)
    assert niche.id is not None
    # Starting a kind that is paused continues it instead of starting over.
    resumed = await _resume({"niche_id": niche.id, "user_id": user.id, "kind": body.kind})
    if resumed is not None:
        return job_out(resumed)
    job = Job(user_id=user.id, niche_id=niche.id, kind=body.kind)
    try:
        await job.insert()
    except DuplicateKeyError as exc:
        raise HTTPException(
            status.HTTP_409_CONFLICT, f"A {body.kind} job is already queued or running"
        ) from exc
    try:
        await queue.send_job(job.id)
    except Exception as exc:
        log.exception("Could not enqueue job %s", job.id)
        job.status, job.error, job.finished_at = (
            "failed",
            "Could not enqueue job",
            datetime.now(UTC),
        )
        await job.save()
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "Queue unavailable") from exc
    return job_out(job)


@router.get("/jobs/{job_id}", response_model=JobOut)
async def get_job(job_id: PydanticObjectId, user: CurrentUser) -> JobOut:
    job = await Job.find_one(Job.id == job_id, Job.user_id == user.id)
    if job is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Job not found")
    return job_out(job)


@router.get("/niches/{niche_id}/jobs", response_model=list[JobOut])
async def list_niche_jobs(niche: OwnedNiche, user: CurrentUser) -> list[JobOut]:
    jobs = (
        await Job.find(Job.niche_id == niche.id)
        .sort("-created_at")
        .limit(RECENT_JOBS_LIMIT)
        .to_list()
    )
    out = [job_out(j) for j in jobs]
    waiting = [o for o in out if o.status == "queued"]
    if waiting:
        running = await Job.find_one(Job.status == "running")
        running_niche = None
        running_progress = None
        if running is not None:
            running_progress = round(running.progress / running.total * 100) if running.total else 0
            if running.user_id == user.id:
                owned = await Niche.get(running.niche_id)
                running_niche = owned.name if owned else None
        for o in waiting:
            ahead = await Job.find(
                {"status": {"$in": ["queued", "running"]}, "created_at": {"$lt": o.created_at}}
            ).count()
            o.queue = QueueInfo(
                ahead=ahead,
                running_kind=running.kind if running else None,
                running_niche=running_niche,
                running_progress=running_progress,
            )
    return out
