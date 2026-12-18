import logging
from datetime import UTC, datetime

from beanie import PydanticObjectId
from fastapi import APIRouter, HTTPException, status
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


@router.post(
    "/jobs", response_model=JobOut, status_code=status.HTTP_202_ACCEPTED, dependencies=[Writable]
)
async def create_job(body: JobCreate, user: CurrentUser) -> JobOut:
    assert user.id is not None
    niche = await get_owned_niche(body.niche_id, user)
    assert niche.id is not None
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
