import json
from datetime import UTC, datetime, timedelta

import pytest

from app.core.config import get_settings
from app.models import Analysis, Job, Niche, Post
from app.services import analyzer, collector
from app.services.analyzer import BatchResult, MergedGroup, MergeResult, PainPointOut
from app.worker import handlers, processor
from app.worker.handlers import JobPaused, should_pause
from tests.fakes import FakeOpenAI, FakeSource, raw_post
from tests.test_analyzer import seed
from tests.test_worker import next_message, queue_depth, queued_job


class PausingSource(FakeSource):
    """Asks for a pause as soon as it is asked for the given subreddit."""

    def __init__(self, *args, pause_on: str, job_id, **kwargs):
        super().__init__(*args, **kwargs)
        self.pause_on, self.job_id, self.fetched = pause_on, job_id, []

    async def fetch_posts(self, subreddit, after, before, limit):
        if subreddit not in self.fetched:
            self.fetched.append(subreddit)
        if subreddit == self.pause_on:
            await Job.get_pymongo_collection().update_one(
                {"_id": self.job_id}, {"$set": {"pause_requested": True}}
            )
        return await super().fetch_posts(subreddit, after, before, limit)


async def test_collect_pauses_then_resumes_without_redoing_finished_subreddits(user_a):
    niche = await Niche(user_id=user_a.id, name="n", subreddits=["A", "B"]).insert()
    job = await Job(user_id=user_a.id, niche_id=niche.id, kind="collect").insert()
    posts = {"A": [raw_post("a1", sub="A")], "B": [raw_post("b1", sub="B")]}

    first = PausingSource(posts, pause_on="B", job_id=job.id)
    with pytest.raises(JobPaused):
        await collector.run_collect(job, first)
    saved = await Job.get(job.id)
    assert saved.checkpoint == {"done_subreddits": 1}
    assert {p.reddit_id for p in await Post.find(Post.niche_id == niche.id).to_list()} == {"a1"}

    await Job.get_pymongo_collection().update_one(
        {"_id": job.id}, {"$set": {"pause_requested": False}}
    )
    second = FakeSource(posts)
    fetched = []
    original = second.fetch_posts

    async def spy(subreddit, *args):
        fetched.append(subreddit)
        return await original(subreddit, *args)

    second.fetch_posts = spy
    await collector.run_collect(await Job.get(job.id), second)

    assert set(fetched) == {"B"}  # A was not fetched again
    assert {p.reddit_id for p in await Post.find(Post.niche_id == niche.id).to_list()} == {
        "a1",
        "b1",
    }
    done = await Job.get(job.id)
    assert done.progress == done.total  # the bar kept its place and ended at 100%


async def test_quiet_browser_pauses_the_job(user_a):
    _, job, _ = await seed(user_a)
    settings = get_settings()
    assert not await should_pause(job)

    old = datetime.now(UTC) - timedelta(seconds=settings.job_heartbeat_timeout + 5)
    await Job.get_pymongo_collection().update_one({"_id": job.id}, {"$set": {"last_seen_at": old}})
    assert await should_pause(job)

    settings.job_heartbeat_timeout = 0  # 0 turns the heartbeat check off (API-only use)
    try:
        assert not await should_pause(job)
    finally:
        settings.job_heartbeat_timeout = 120


def answer(schema, text):
    if schema is BatchResult:
        label = "Slow setup" if "post 0" in text else "Onboarding is slow"
        return BatchResult(
            pain_points=[
                PainPointOut(label=label, category="Frustration", severity=5, post_indices=[0, 1])
            ]
        )
    return MergeResult(
        groups=[
            MergedGroup(
                label="Slow onboarding",
                category="Frustration",
                source_labels=["Slow setup", "Onboarding is slow"],
            )
        ]
    )


async def test_analysis_resume_reuses_paid_for_batches(user_a, monkeypatch):
    monkeypatch.setattr(analyzer, "BATCH_SIZE", 2)
    niche, job, posts = await seed(user_a, count=4)
    ordered = (
        await Post.find(Post.niche_id == niche.id)
        .sort("-num_comments", "-score")
        .limit(400)
        .to_list()
    )
    saved_first = BatchResult(
        pain_points=[
            PainPointOut(
                label="Slow setup", category="Frustration", severity=5, post_indices=[0, 1]
            )
        ]
    )
    checkpoint = {
        "post_ids": [str(p.id) for p in ordered],
        "batches": {"0": saved_first.model_dump(mode="json")},
    }
    await Job.get_pymongo_collection().update_one(
        {"_id": job.id}, {"$set": {"checkpoint": checkpoint}}
    )

    client = FakeOpenAI(answer)
    await analyzer.run_analysis(await Job.get(job.id), client)

    batch_calls = [c for c in client.calls if c[0] is BatchResult]
    assert len(batch_calls) == 1  # batch 0 came from the checkpoint
    assert await Analysis.find_one(Analysis.niche_id == niche.id) is not None


async def test_analysis_ignores_checkpoint_when_posts_changed(user_a, monkeypatch):
    monkeypatch.setattr(analyzer, "BATCH_SIZE", 2)
    niche, job, _ = await seed(user_a, count=4)
    stale = {"post_ids": ["not-the-same-posts"], "batches": {"0": {"pain_points": []}}}
    await Job.get_pymongo_collection().update_one({"_id": job.id}, {"$set": {"checkpoint": stale}})

    client = FakeOpenAI(answer)
    await analyzer.run_analysis(await Job.get(job.id), client)

    assert len([c for c in client.calls if c[0] is BatchResult]) == 2  # nothing was reused


async def test_worker_marks_paused_job_and_settles_the_message(user_a, sqs, monkeypatch):
    monkeypatch.setattr(handlers, "HANDLERS", {})
    monkeypatch.setattr(processor, "HANDLERS", handlers.HANDLERS)

    async def collect(job):
        raise JobPaused

    handlers.HANDLERS["collect"] = collect
    job = await queued_job(user_a, sqs)

    outcome = await processor.process_message(sqs[0], sqs[1], next_message(sqs))

    assert outcome == "paused"
    saved = await Job.get(job.id)
    assert saved.status == "paused" and saved.attempts == 0  # a pause is not a failed attempt
    assert queue_depth(sqs) == 0


def sent(sqs):
    client, url = sqs
    msgs = client.receive_message(QueueUrl=url, WaitTimeSeconds=1, MaxNumberOfMessages=10)
    return [json.loads(m["Body"])["job_id"] for m in msgs.get("Messages", [])]


async def test_pause_and_resume_endpoints(make_client, user_a, sqs):
    async with make_client(user_a) as client:
        niche = (
            await client.post("/niches", json={"name": "n", "subreddits": ["SideProject"]})
        ).json()
        job = (await client.post("/jobs", json={"niche_id": niche["id"], "kind": "collect"})).json()
        sent(sqs)  # drain the original message

        paused = await client.post(f"/jobs/{job['id']}/pause")
        assert paused.json()["status"] == "paused"  # it hadn't started, so it pauses at once

        resumed = await client.post(f"/jobs/{job['id']}/resume")
        assert resumed.status_code == 200 and resumed.json()["status"] == "queued"
        assert sent(sqs) == [job["id"]]  # a fresh message was sent

        # Only paused jobs can be resumed.
        assert (await client.post(f"/jobs/{job['id']}/resume")).status_code == 409


async def test_starting_a_paused_kind_resumes_it(make_client, user_a, sqs):
    async with make_client(user_a) as client:
        niche = (
            await client.post("/niches", json={"name": "n", "subreddits": ["SideProject"]})
        ).json()
        body = {"niche_id": niche["id"], "kind": "collect"}
        job = (await client.post("/jobs", json=body)).json()
        await client.post(f"/jobs/{job['id']}/pause")
        again = await client.post("/jobs", json=body)
    assert again.json()["id"] == job["id"] and again.json()["status"] == "queued"
    assert await Job.count() == 1


async def test_running_job_pause_is_requested_not_immediate(make_client, user_a):
    async with make_client(user_a) as client:
        niche = await Niche(user_id=user_a.id, name="n", subreddits=["a"]).insert()
        job = await Job(
            user_id=user_a.id, niche_id=niche.id, kind="collect", status="running"
        ).insert()
        await client.post(f"/jobs/{job.id}/pause")
        saved = await Job.get(job.id)
        assert (
            saved.status == "running" and saved.pause_requested
        )  # the worker stops at its next step
        assert (await client.post(f"/jobs/{job.id}/resume")).status_code == 409


async def test_heartbeat_and_beacon_pause(make_client, user_a):
    niche = await Niche(user_id=user_a.id, name="n", subreddits=["a"]).insert()
    job = await Job(user_id=user_a.id, niche_id=niche.id, kind="collect", status="queued").insert()
    stale = datetime.now(UTC) - timedelta(minutes=10)
    await Job.get_pymongo_collection().update_one(
        {"_id": job.id}, {"$set": {"last_seen_at": stale}}
    )
    async with make_client(user_a) as client:
        assert (await client.post("/jobs/heartbeat")).status_code == 204
        assert (await Job.get(job.id)).last_seen_at > stale
        assert (await client.post("/jobs/pause")).status_code == 204  # sent when the tab closes
    assert (await Job.get(job.id)).status == "paused"


async def test_cannot_touch_another_users_job(make_client, user_a, user_b):
    niche = await Niche(user_id=user_a.id, name="n", subreddits=["a"]).insert()
    job = await Job(user_id=user_a.id, niche_id=niche.id, kind="collect", status="paused").insert()
    async with make_client(user_b) as client:
        assert (await client.post(f"/jobs/{job.id}/resume")).status_code == 404
        await client.post("/jobs/pause")
    assert (await Job.get(job.id)).status == "paused"


async def test_pause_of_a_job_whose_worker_is_gone_settles_and_can_resume(make_client, user_a, sqs):
    niche = await Niche(user_id=user_a.id, name="n", subreddits=["SideProject"]).insert()
    long_ago = datetime.now(UTC) - timedelta(hours=5)
    job = await Job(
        user_id=user_a.id,
        niche_id=niche.id,
        kind="collect",
        status="running",
        started_at=long_ago,
    ).insert()
    async with make_client(user_a) as client:
        await client.post(f"/jobs/{job.id}/pause")
        assert (await Job.get(job.id)).status == "paused"  # no worker is coming to confirm it
        resumed = await client.post(f"/jobs/{job.id}/resume")
    assert resumed.json()["status"] == "queued"


async def test_heartbeat_heals_a_stuck_pausing_job_but_not_a_live_one(make_client, user_a):
    niche = await Niche(user_id=user_a.id, name="n", subreddits=["SideProject"]).insert()
    now = datetime.now(UTC)
    dead = await Job(
        user_id=user_a.id, niche_id=niche.id, kind="collect", status="running",
        pause_requested=True, last_progress_at=now - timedelta(minutes=10),
    ).insert()  # fmt: skip
    live = await Job(
        user_id=user_a.id, niche_id=niche.id, kind="analyze", status="running",
        pause_requested=True, last_progress_at=now - timedelta(seconds=5),
    ).insert()  # fmt: skip
    async with make_client(user_a) as client:
        await client.post("/jobs/heartbeat")
    assert (await Job.get(dead.id)).status == "paused"
    assert (await Job.get(live.id)).status == "running"  # its worker will stop at the next step
