from urllib.parse import parse_qs, urlparse

from app.core.security import SESSION_COOKIE, STATE_COOKIE
from app.models import User
from app.services import google_oauth


async def test_me_requires_sign_in(make_client):
    async with make_client() as client:
        assert (await client.get("/me")).status_code == 401


async def test_me_rejects_garbage_cookie(make_client):
    async with make_client() as client:
        client.cookies.set(SESSION_COOKIE, "not-a-jwt")
        assert (await client.get("/me")).status_code == 401


async def test_me_returns_signed_in_user(make_client, user_a):
    async with make_client(user_a) as client:
        resp = await client.get("/me")
    assert resp.status_code == 200
    assert resp.json()["email"] == "alice@example.com"


async def test_login_redirects_to_google_with_state(make_client):
    async with make_client() as client:
        resp = await client.get("/auth/google/login")
    assert resp.status_code == 307
    url = urlparse(resp.headers["location"])
    query = parse_qs(url.query)
    assert url.netloc == "accounts.google.com"
    assert query["client_id"] == ["test-client-id"]
    assert query["redirect_uri"] == ["http://localhost:8000/auth/google/callback"]
    assert STATE_COOKIE in resp.headers["set-cookie"]
    assert "HttpOnly" in resp.headers["set-cookie"]


async def test_callback_rejects_wrong_state(make_client):
    async with make_client() as client:
        await client.get("/auth/google/login")
        resp = await client.get("/auth/google/callback", params={"code": "x", "state": "wrong"})
    assert resp.status_code == 400


async def test_callback_without_state_cookie_is_rejected(make_client):
    async with make_client() as client:
        resp = await client.get("/auth/google/callback", params={"code": "x", "state": "y"})
    assert resp.status_code == 400


async def test_callback_signs_user_in_and_upserts(make_client, monkeypatch):
    async def fake_identity(code: str) -> google_oauth.GoogleIdentity:
        return google_oauth.GoogleIdentity(sub="g-123", email="new@example.com", name="New Person")

    monkeypatch.setattr(google_oauth, "fetch_identity", fake_identity)

    async with make_client() as client:
        login = await client.get("/auth/google/login")
        state = parse_qs(urlparse(login.headers["location"]).query)["state"][0]
        resp = await client.get("/auth/google/callback", params={"code": "c", "state": state})
        assert resp.status_code == 307
        assert resp.headers["location"] == "http://localhost:5173"
        cookie = next(h for h in resp.headers.get_list("set-cookie") if SESSION_COOKIE in h)
        assert "HttpOnly" in cookie and "samesite=lax" in cookie.lower()
        assert (await client.get("/me")).json()["email"] == "new@example.com"

        # Signing in again reuses the same user instead of creating a duplicate.
        login = await client.get("/auth/google/login")
        state = parse_qs(urlparse(login.headers["location"]).query)["state"][0]
        await client.get("/auth/google/callback", params={"code": "c", "state": state})

    assert await User.find(User.google_sub == "g-123").count() == 1


async def test_logout_clears_cookie(make_client, user_a):
    async with make_client(user_a) as client:
        resp = await client.post("/auth/logout")
        assert resp.status_code == 204
    cleared = resp.headers["set-cookie"].lower()
    assert f"{SESSION_COOKIE}=" in cleared and "max-age=0" in cleared
