from typing import Any

import certifi
from beanie import init_beanie
from pymongo import AsyncMongoClient

from app.core.config import get_settings
from app.models import ALL_MODELS


async def init_db(uri: str | None = None, db_name: str | None = None) -> AsyncMongoClient[Any]:
    settings = get_settings()
    uri = uri or settings.mongodb_uri
    # Atlas needs TLS; use certifi's CA bundle so it works on any machine.
    tls_ca = certifi.where() if uri.startswith("mongodb+srv://") else None
    client: AsyncMongoClient[Any] = AsyncMongoClient(uri, tz_aware=True, tlsCAFile=tls_ca)
    await init_beanie(
        database=client[db_name or settings.mongodb_db],
        document_models=ALL_MODELS,
        # The public demo connects with a read-only user and the real app already created the
        # indexes, so it must not try to (that needs write access).
        skip_indexes=settings.demo_mode,
    )
    return client
