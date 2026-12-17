from app.models.analysis import Analysis
from app.models.job import Job
from app.models.niche import Niche
from app.models.post import Post
from app.models.post_tag import PostTag
from app.models.theme_snapshot import ThemeSnapshot
from app.models.user import User

ALL_MODELS = [User, Niche, Post, Job, Analysis, PostTag, ThemeSnapshot]

__all__ = [
    "ALL_MODELS",
    "Analysis",
    "Job",
    "Niche",
    "Post",
    "PostTag",
    "ThemeSnapshot",
    "User",
]
