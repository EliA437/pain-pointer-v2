from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=BACKEND_DIR / ".env", env_file_encoding="utf-8", extra="ignore"
    )

    mongodb_uri: str
    mongodb_db: str = "pain-pointer"
    jwt_secret: str
    google_client_id: str = ""
    google_client_secret: str = ""
    # Public read-only mode: no sign-in, everything is served as demo_owner_email's data.
    demo_mode: bool = False
    demo_owner_email: str = ""
    api_url: str = "http://localhost:8000"
    frontend_url: str = "http://localhost:5173"
    openai_api_key: str = ""
    openai_model: str = ""
    sqs_queue_url: str = ""
    aws_region: str = "us-east-1"
    aws_endpoint_url: str | None = None
    archive_base_url: str = "https://arctic-shift.photon-reddit.com"
    archive_min_interval: float = 1.0
    # Also fetch top comments for the busiest posts. Much slower (the archive rate-limits
    # comment lookups) and the analysis works from the posts themselves, so it's off by default.
    collect_comments: bool = False
    # Pause a running job when the open site hasn't pinged for this long (0 disables).
    job_heartbeat_timeout: int = 120

    @property
    def secure_cookies(self) -> bool:
        return self.api_url.startswith("https://")


@lru_cache
def get_settings() -> Settings:
    return Settings()
