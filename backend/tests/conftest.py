import os
from collections.abc import AsyncIterator, Callable, Iterator

# Tests never read real credentials: these are set before the app is imported.
os.environ.update(
    MONGODB_URI="mongodb://unused",
    MONGODB_DB="painpointer_test",
    JWT_SECRET="test-secret-test-secret-test-secret",
    GOOGLE_CLIENT_ID="test-client-id",
    GOOGLE_CLIENT_SECRET="test-client-secret",
    API_URL="http://localhost:8000",
    FRONTEND_URL="http://localhost:5173",
)

import pytest  # noqa: E402
import pytest_asyncio  # noqa: E402
from httpx import ASGITransport, AsyncClient  # noqa: E402
from testcontainers.community.mongodb import MongoDbContainer  # noqa: E402

from app.core.db import init_db  # noqa: E402
from app.core.security import SESSION_COOKIE, create_session_token  # noqa: E402
from app.main import create_app  # noqa: E402
from app.models import ALL_MODELS, User  # noqa: E402


@pytest.fixture(scope="session")
def mongo_url() -> Iterator[str]:
    with MongoDbContainer("mongo:8") as mongo:
        yield mongo.get_connection_url()


@pytest_asyncio.fixture(scope="session")
async def app(mongo_url: str):  # type: ignore[no-untyped-def]
    client = await init_db(uri=mongo_url, db_name="painpointer_test")
    application = create_app()
    application.state.mongo = client
    yield application
    await client.close()


@pytest_asyncio.fixture(autouse=True)
async def clean_db(app) -> AsyncIterator[None]:  # type: ignore[no-untyped-def]
    yield
    for model in ALL_MODELS:
        await model.delete_all()


@pytest_asyncio.fixture
async def make_client(app) -> AsyncIterator[Callable[..., AsyncClient]]:  # type: ignore[no-untyped-def]
    clients: list[AsyncClient] = []

    def factory(user: User | None = None) -> AsyncClient:
        client = AsyncClient(transport=ASGITransport(app=app), base_url="http://localhost:8000")
        if user is not None:
            assert user.id is not None
            client.cookies.set(SESSION_COOKIE, create_session_token(user.id))
        clients.append(client)
        return client

    yield factory
    for c in clients:
        await c.aclose()


async def _user(sub: str) -> User:
    return await User(google_sub=sub, email=f"{sub}@example.com", name=sub).insert()


@pytest_asyncio.fixture
async def user_a() -> User:
    return await _user("alice")


@pytest_asyncio.fixture
async def user_b() -> User:
    return await _user("bob")
