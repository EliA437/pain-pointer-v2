from datetime import datetime

from beanie import PydanticObjectId
from pydantic import BaseModel

from app.models.job import JobKind, JobStatus


class JobCreate(BaseModel):
    niche_id: PydanticObjectId
    kind: JobKind


class QueueInfo(BaseModel):
    """Why a queued job has not started yet. Other users' details are never exposed."""

    ahead: int  # queued or running jobs created before this one, across all users
    running_kind: JobKind | None
    running_niche: str | None  # only set when the running job belongs to the requesting user
    running_progress: int | None  # percent complete of the running job


class JobOut(BaseModel):
    id: PydanticObjectId
    niche_id: PydanticObjectId
    kind: JobKind
    status: JobStatus
    progress: int
    total: int
    error: str | None
    attempts: int
    pause_requested: bool
    input_tokens: int
    output_tokens: int
    created_at: datetime
    started_at: datetime | None
    finished_at: datetime | None
    queue: QueueInfo | None = None
