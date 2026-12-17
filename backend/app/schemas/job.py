from datetime import datetime

from beanie import PydanticObjectId
from pydantic import BaseModel

from app.models.job import JobKind, JobStatus


class JobCreate(BaseModel):
    niche_id: PydanticObjectId
    kind: JobKind


class JobOut(BaseModel):
    id: PydanticObjectId
    niche_id: PydanticObjectId
    kind: JobKind
    status: JobStatus
    progress: int
    total: int
    error: str | None
    attempts: int
    input_tokens: int
    output_tokens: int
    created_at: datetime
    started_at: datetime | None
    finished_at: datetime | None
