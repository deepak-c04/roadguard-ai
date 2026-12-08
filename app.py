"""Vercel's FastAPI entrypoint. Local Docker continues to use backend.main:app."""
from backend.main import app

__all__ = ["app"]
