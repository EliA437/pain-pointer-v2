"""Connects each job kind to the code that runs it."""

from app.services.analyzer import run_analysis
from app.services.collector import run_collect
from app.services.themes import run_themes
from app.worker.handlers import HANDLERS

HANDLERS.update({"collect": run_collect, "analyze": run_analysis, "themes": run_themes})
