"""Uvicorn entry point. Tests import the factory without loading user settings."""

from .api import create_app

app = create_app()
