from datetime import datetime

from beanie import Document
from pydantic import Field
from pymongo import IndexModel

from app.models.common import utcnow


class User(Document):
    google_sub: str
    email: str
    name: str = ""
    created_at: datetime = Field(default_factory=utcnow)

    class Settings:
        name = "users"
        indexes = [
            IndexModel([("google_sub", 1)], unique=True),
            IndexModel([("email", 1)], unique=True),
        ]
