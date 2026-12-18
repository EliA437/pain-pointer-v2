import pytest
from fastapi.routing import APIRoute

from app.api.deps import require_writable
from app.core.config import get_settings
from app.models import Niche


@pytest.fixture
def demo(user_a):
    settings = get_settings()
    settings.demo_mode, settings.demo_owner_email = True, user_a.email
    yield user_a
    settings.demo_mode, settings.demo_owner_email = False, ""


async def test_demo_serves_owner_data_without_sign_in(make_client, demo):
    niche = await Niche(user_id=demo.id, name="Indie hackers", subreddits=["SideProject"]).insert()
    async with make_client() as client:
        me = (await client.get("/me")).json()
        assert me["demo"] is True
        assert [n["id"] for n in (await client.get("/niches")).json()] == [str(niche.id)]


async def test_demo_blocks_every_write(make_client, demo):
    niche = await Niche(user_id=demo.id, name="Indie hackers", subreddits=["SideProject"]).insert()
    async with make_client() as client:
        body = {"name": "x", "subreddits": ["y"]}
        assert (await client.post("/niches", json=body)).status_code == 403
        assert (await client.patch(f"/niches/{niche.id}", json={"name": "z"})).status_code == 403
        assert (await client.delete(f"/niches/{niche.id}")).status_code == 403
        job = {"niche_id": str(niche.id), "kind": "analyze"}
        assert (await client.post("/jobs", json=job)).status_code == 403
        assert (await client.get("/auth/google/login")).status_code == 403
    assert await Niche.count() == 1


async def test_demo_without_data_is_unavailable(make_client):
    settings = get_settings()
    settings.demo_mode, settings.demo_owner_email = True, "nobody@example.com"
    try:
        async with make_client() as client:
            assert (await client.get("/me")).status_code == 503
    finally:
        settings.demo_mode, settings.demo_owner_email = False, ""


# Write routes that are safe on the public demo (they change nothing or only the caller's cookie).
DEMO_SAFE_WRITES = {("POST", "/auth/logout")}


def test_every_write_route_is_blocked_in_demo(app):
    """A new POST/PATCH/PUT/DELETE route must declare `dependencies=[Writable]`."""
    unguarded = []
    for route in app.routes:
        if not isinstance(route, APIRoute):
            continue
        guarded = any(d.call is require_writable for d in route.dependant.dependencies)
        for method in route.methods & {"POST", "PUT", "PATCH", "DELETE"}:
            if not guarded and (method, route.path) not in DEMO_SAFE_WRITES:
                unguarded.append(f"{method} {route.path}")
    assert not unguarded, f"Add dependencies=[Writable] to: {unguarded}"


async def test_demo_mode_does_not_try_to_create_indexes(monkeypatch):
    """The demo's database user is read-only, so startup must not ask for createIndex."""
    from app.core import db

    seen = {}

    async def fake_init_beanie(**kwargs):
        seen.update(kwargs)

    monkeypatch.setattr(db, "init_beanie", fake_init_beanie)
    settings = get_settings()
    settings.demo_mode = True
    try:
        client = await db.init_db(uri="mongodb://unused")
        await client.close()
        assert seen["skip_indexes"] is True
        settings.demo_mode = False
        client = await db.init_db(uri="mongodb://unused")
        await client.close()
        assert seen["skip_indexes"] is False  # the real app still creates its indexes
    finally:
        settings.demo_mode = False
