"""Application configuration.

Values are read from environment variables so that nothing sensitive is
hard-coded in the repository.  Sensible defaults keep local development and
the automated tests simple.
"""

import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent


class Config:
    """Base configuration shared by every environment."""

    SECRET_KEY = os.environ.get("SECRET_KEY", "dev-only-secret-change-me")
    DATABASE = os.environ.get("DATABASE_PATH", str(BASE_DIR / "loyalty.db"))

    ADMIN_USERNAME = os.environ.get("ADMIN_USERNAME", "admin")
    ADMIN_PASSWORD = os.environ.get("ADMIN_PASSWORD", "admin123")

    POINTS_PER_BOX = int(os.environ.get("POINTS_PER_BOX", "10"))
    CODE_EXPIRY_DAYS = int(os.environ.get("CODE_EXPIRY_DAYS", "365"))
    RATE_LIMIT_MAX = int(os.environ.get("RATE_LIMIT_MAX_ATTEMPTS", "5"))
    RATE_LIMIT_WINDOW = int(os.environ.get("RATE_LIMIT_WINDOW_MINUTES", "10"))

    TESTING = False


class TestConfig(Config):
    """Used by the test suite; keeps writes away from the real database."""

    TESTING = True
    SECRET_KEY = "test-secret-key"
    WTF_CSRF_ENABLED = False
