import json

from beanie import PydanticObjectId

from app.models import Job
from app.services import queue


async def make_niche(client) -> str:
    resp = await client.post("/niches", json={"name": "n", "subreddits": ["SideProject"]})
    return resp.json()["id"]


def received(sqs):
    client, url = sqs
    return client.receive_message(QueueUrl=url, WaitTimeSeconds=1, MaxNumberOfMessages=10).get(
        "Messages", []
    )


async def test_create_job_returns_202_and_enqueues(make_client, user_a, sqs):
    async with make_client(user_a) as client:
        niche_id = await make_niche(client)
        resp = await client.post("/jobs", json={"niche_id": niche_id, "kind": "collect"})
    assert resp.status_code == 202
    body = resp.json()
    assert body["status"] == "queued" and body["kind"] == "collect"
    messages = received(sqs)
    assert [json.loads(m["Body"]) for m in messages] == [{"job_id": body["id"]}]


async def test_duplicate_active_job_is_refused(make_client, user_a, sqs):
    async with make_client(user_a) as client:
        niche_id = await make_niche(client)
        first = await client.post("/jobs", json={"niche_id": niche_id, "kind": "collect"})
        second = await client.post("/jobs", json={"niche_id": niche_id, "kind": "collect"})
        other_kind = await client.post("/jobs", json={"niche_id": niche_id, "kind": "analyze"})
    assert first.status_code == 202
    assert second.status_code == 409
    assert other_kind.status_code == 202
    assert await Job.find_all().count() == 2


async def test_new_job_allowed_once_previous_finished(make_client, user_a, sqs):
    async with make_client(user_a) as client:
        niche_id = await make_niche(client)
        first = await client.post("/jobs", json={"niche_id": niche_id, "kind": "collect"})
        await Job.find_one(Job.id == PydanticObjectId(first.json()["id"])).update(
            {"$set": {"status": "complete"}}
        )
        again = await client.post("/jobs", json={"niche_id": niche_id, "kind": "collect"})
    assert again.status_code == 202


async def test_cannot_start_job_on_someone_elses_niche(make_client, user_a, user_b, sqs):
    async with make_client(user_a) as alice, make_client(user_b) as bob:
        niche_id = await make_niche(alice)
        resp = await bob.post("/jobs", json={"niche_id": niche_id, "kind": "collect"})
    assert resp.status_code == 404
    assert await Job.find_all().count() == 0
    assert received(sqs) == []


async def test_get_job_and_list_are_owner_only(make_client, user_a, user_b, sqs):
    async with make_client(user_a) as alice, make_client(user_b) as bob:
        niche_id = await make_niche(alice)
        job_id = (await alice.post("/jobs", json={"niche_id": niche_id, "kind": "collect"})).json()[
            "id"
        ]
        assert (await alice.get(f"/jobs/{job_id}")).json()["id"] == job_id
        assert len((await alice.get(f"/niches/{niche_id}/jobs")).json()) == 1
        assert (await bob.get(f"/jobs/{job_id}")).status_code == 404
        assert (await bob.get(f"/niches/{niche_id}/jobs")).status_code == 404


async def test_job_is_marked_failed_when_queue_is_down(make_client, user_a, sqs, monkeypatch):
    async def broken(_job_id):
        raise ConnectionError("sqs unreachable")

    monkeypatch.setattr(queue, "send_job", broken)
    async with make_client(user_a) as client:
        niche_id = await make_niche(client)
        resp = await client.post("/jobs", json={"niche_id": niche_id, "kind": "collect"})
        assert resp.status_code == 503
        # The failed job no longer blocks a retry.
        monkeypatch.undo()
        retry = await client.post("/jobs", json={"niche_id": niche_id, "kind": "collect"})
    assert retry.status_code == 202
    statuses = sorted(j.status for j in await Job.find_all().to_list())
    assert statuses == ["failed", "queued"]


async def test_requires_sign_in(make_client):
    async with make_client() as client:
        assert (await client.post("/jobs", json={})).status_code == 401


async def test_queued_job_reports_what_is_ahead_of_it(make_client, user_a, user_b, sqs):
    async with make_client(user_a) as alice, make_client(user_b) as bob:
        a_niche = await make_niche(alice)
        b_niche = await make_niche(bob)
        first = await bob.post("/jobs", json={"niche_id": b_niche, "kind": "collect"})
        await Job.find_one(Job.id == PydanticObjectId(first.json()["id"])).update(
            {"$set": {"status": "running", "progress": 35, "total": 70}}
        )
        await alice.post("/jobs", json={"niche_id": a_niche, "kind": "analyze"})
        jobs = (await alice.get(f"/niches/{a_niche}/jobs")).json()
    queue_info = jobs[0]["queue"]
    assert queue_info["ahead"] == 1
    assert queue_info["running_kind"] == "collect"
    assert queue_info["running_progress"] == 50
    assert queue_info["running_niche"] is None  # belongs to another user, so it stays private
