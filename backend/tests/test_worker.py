import asyncio
import json
from datetime import UTC, datetime, timedelta

import pytest

from app.models import Job, Niche
from app.worker import handlers, processor


@pytest.fixture(autouse=True)
def no_handlers(monkeypatch):
    monkeypatch.setattr(handlers, "HANDLERS", {})
    monkeypatch.setattr(processor, "HANDLERS", handlers.HANDLERS)
    monkeypatch.setattr(processor, "retry_delay", lambda _attempts: 0)


async def queued_job(user, sqs, kind="collect") -> Job:
    client, url = sqs
    niche = await Niche(user_id=user.id, name="n", subreddits=["SideProject"]).insert()
    job = await Job(user_id=user.id, niche_id=niche.id, kind=kind).insert()
    client.send_message(QueueUrl=url, MessageBody=json.dumps({"job_id": str(job.id)}))
    return job


def next_message(sqs):
    client, url = sqs
    msgs = client.receive_message(QueueUrl=url, WaitTimeSeconds=2, VisibilityTimeout=30).get(
        "Messages", []
    )
    return msgs[0] if msgs else None


def queue_depth(sqs) -> int:
    client, url = sqs
    attrs = client.get_queue_attributes(QueueUrl=url, AttributeNames=["All"])["Attributes"]
    return int(attrs["ApproximateNumberOfMessages"]) + int(
        attrs["ApproximateNumberOfMessagesNotVisible"]
    )


async def test_successful_job_completes_and_message_is_deleted(user_a, sqs):
    calls = []

    async def collect(job):
        calls.append(job.id)
        await handlers.advance(job, 3, total=3)

    handlers.HANDLERS["collect"] = collect
    job = await queued_job(user_a, sqs)

    outcome = await processor.process_message(sqs[0], sqs[1], next_message(sqs))

    assert outcome == "done" and calls == [job.id]
    saved = await Job.get(job.id)
    assert saved.status == "complete" and saved.progress == 3 and saved.total == 3
    assert saved.started_at and saved.finished_at and saved.error is None
    assert queue_depth(sqs) == 0


async def test_duplicate_delivery_runs_handler_once(user_a, sqs):
    calls = []

    async def collect(job):
        calls.append(job.id)

    handlers.HANDLERS["collect"] = collect
    job = await queued_job(user_a, sqs)
    first = next_message(sqs)
    # The same job arrives a second time (SQS delivers at-least-once).
    sqs[0].send_message(QueueUrl=sqs[1], MessageBody=first["Body"])

    assert await processor.process_message(sqs[0], sqs[1], first) == "done"
    duplicate = next_message(sqs)
    assert await processor.process_message(sqs[0], sqs[1], duplicate) == "skipped"

    assert calls == [job.id]
    assert queue_depth(sqs) == 0


async def test_concurrent_workers_cannot_both_claim_a_job(user_a, sqs):
    job = await queued_job(user_a, sqs)
    results = await asyncio.gather(*(processor.claim_job(job.id) for _ in range(5)))
    assert sum(r is not None for r in results) == 1
    assert (await Job.get(job.id)).attempts == 1


async def test_failure_is_retried_then_marked_failed(user_a, sqs):
    async def collect(job):
        raise ValueError("reddit exploded")

    handlers.HANDLERS["collect"] = collect
    job = await queued_job(user_a, sqs)

    outcomes = []
    for _ in range(3):
        outcomes.append(await processor.process_message(sqs[0], sqs[1], next_message(sqs)))
        if outcomes[-1] == "retry":
            assert (await Job.get(job.id)).status == "queued"

    assert outcomes == ["retry", "retry", "failed"]
    saved = await Job.get(job.id)
    assert saved.status == "failed" and saved.attempts == 3
    assert "reddit exploded" in saved.error
    assert saved.finished_at is not None


async def test_retry_can_succeed(user_a, sqs):
    state = {"n": 0}

    async def collect(job):
        state["n"] += 1
        if state["n"] == 1:
            raise ValueError("flaky")

    handlers.HANDLERS["collect"] = collect
    job = await queued_job(user_a, sqs)

    assert await processor.process_message(sqs[0], sqs[1], next_message(sqs)) == "retry"
    assert await processor.process_message(sqs[0], sqs[1], next_message(sqs)) == "done"
    assert (await Job.get(job.id)).status == "complete"


async def test_kind_without_handler_fails(user_a, sqs):
    job = await queued_job(user_a, sqs, kind="themes")
    outcome = await processor.process_message(sqs[0], sqs[1], next_message(sqs))
    assert outcome == "retry"
    assert "No handler" in (await Job.get(job.id)).error


async def test_job_abandoned_by_a_dead_worker_is_taken_over(user_a, sqs):
    job = await queued_job(user_a, sqs)
    long_ago = datetime.now(UTC) - timedelta(seconds=processor.VISIBILITY_TIMEOUT + 60)
    await Job.find_one(Job.id == job.id).update(
        {"$set": {"status": "running", "started_at": long_ago, "attempts": 1}}
    )
    claimed = await processor.claim_job(job.id)
    assert claimed is not None and claimed.attempts == 2


async def test_running_job_is_not_stolen(user_a, sqs):
    job = await queued_job(user_a, sqs)
    await processor.claim_job(job.id)
    assert await processor.claim_job(job.id) is None


async def test_message_for_deleted_job_is_dropped(user_a, sqs):
    job = await queued_job(user_a, sqs)
    await job.delete()
    outcome = await processor.process_message(sqs[0], sqs[1], next_message(sqs))
    assert outcome == "skipped"
    assert queue_depth(sqs) == 0
