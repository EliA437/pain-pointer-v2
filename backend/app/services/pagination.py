"""Keyset pagination over (created_utc, _id), newest first.

Offsets (skip) get slower on every page; a cursor jumps straight to the right spot in the
index. Reddit timestamps are only second-precise, so _id breaks ties and keeps the order stable.
"""

import base64
import binascii
from datetime import UTC, datetime
from typing import Any

from beanie import PydanticObjectId


class InvalidCursor(ValueError):
    pass


def encode_cursor(created_utc: datetime, doc_id: PydanticObjectId) -> str:
    millis = int(created_utc.timestamp() * 1000)
    return base64.urlsafe_b64encode(f"{millis}_{doc_id}".encode()).decode()


def decode_cursor(cursor: str) -> tuple[datetime, PydanticObjectId]:
    try:
        millis, oid = base64.urlsafe_b64decode(cursor.encode()).decode().split("_", 1)
        return datetime.fromtimestamp(int(millis) / 1000, tz=UTC), PydanticObjectId(oid)
    except (ValueError, binascii.Error, UnicodeDecodeError) as exc:
        raise InvalidCursor("Invalid cursor") from exc


def after_cursor(cursor: str | None) -> dict[str, Any]:
    """MongoDB filter for 'everything older than the cursor'. Empty for the first page."""
    if cursor is None:
        return {}
    created_utc, doc_id = decode_cursor(cursor)
    return {
        "$or": [
            {"created_utc": {"$lt": created_utc}},
            {"created_utc": created_utc, "_id": {"$lt": doc_id}},
        ]
    }
