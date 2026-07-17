"""Backward-compatible import path; new code should import from app.config."""

from app.config import Environment, Settings, get_settings

__all__ = ["Environment", "Settings", "get_settings"]
