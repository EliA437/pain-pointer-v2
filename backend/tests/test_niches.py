from app.models import Niche, Post


def payload(**overrides):
    return {"name": "Indie hackers", "subreddits": ["SideProject", "indiehackers"], **overrides}


async def test_requires_sign_in(make_client):
    async with make_client() as client:
        assert (await client.get("/niches")).status_code == 401
        assert (await client.post("/niches", json=payload())).status_code == 401


async def test_niche_crud(make_client, user_a):
    async with make_client(user_a) as client:
        created = await client.post("/niches", json=payload())
        assert created.status_code == 201
        niche_id = created.json()["id"]

        assert (await client.get(f"/niches/{niche_id}")).json()["name"] == "Indie hackers"
        assert len((await client.get("/niches")).json()) == 1

        patched = await client.patch(f"/niches/{niche_id}", json={"name": "Founders"})
        assert patched.json()["name"] == "Founders"
        assert patched.json()["subreddits"] == ["SideProject", "indiehackers"]

        assert (await client.delete(f"/niches/{niche_id}")).status_code == 204
        assert (await client.get(f"/niches/{niche_id}")).status_code == 404


async def test_list_is_newest_first(make_client, user_a):
    async with make_client(user_a) as client:
        await client.post("/niches", json=payload(name="first"))
        await client.post("/niches", json=payload(name="second"))
        names = [n["name"] for n in (await client.get("/niches")).json()]
    assert names == ["second", "first"]


async def test_user_cannot_access_another_users_niche(make_client, user_a, user_b):
    async with make_client(user_a) as alice, make_client(user_b) as bob:
        niche_id = (await alice.post("/niches", json=payload())).json()["id"]

        assert (await bob.get(f"/niches/{niche_id}")).status_code == 404
        assert (await bob.patch(f"/niches/{niche_id}", json={"name": "x"})).status_code == 404
        assert (await bob.delete(f"/niches/{niche_id}")).status_code == 404
        assert (await bob.get("/niches")).json() == []
        assert (await alice.get(f"/niches/{niche_id}")).status_code == 200


async def test_subreddit_validation(make_client, user_a):
    async with make_client(user_a) as client:
        bad_name = await client.post("/niches", json=payload(subreddits=["no spaces!"]))
        too_short = await client.post("/niches", json=payload(subreddits=["ab"]))
        too_many = await client.post(
            "/niches", json=payload(subreddits=[f"sub{i}abc" for i in range(6)])
        )
        empty = await client.post("/niches", json=payload(subreddits=[]))
        ok = await client.post("/niches", json=payload(subreddits=["r/SideProject", "sideproject"]))
    assert bad_name.status_code == too_short.status_code == too_many.status_code == 422
    assert empty.status_code == 422
    assert ok.status_code == 201
    assert ok.json()["subreddits"] == ["SideProject"]


async def test_delete_removes_the_niches_posts(make_client, user_a):
    from datetime import UTC, datetime

    async with make_client(user_a) as client:
        niche_id = (await client.post("/niches", json=payload())).json()["id"]
        niche = await Niche.get(niche_id)
        await Post(
            niche_id=niche.id,
            reddit_id="abc",
            subreddit="SideProject",
            title="t",
            created_utc=datetime.now(UTC),
        ).insert()
        await client.delete(f"/niches/{niche_id}")
    assert await Post.find_all().count() == 0
