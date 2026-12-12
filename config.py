import os
from dotenv import load_dotenv

load_dotenv()


def _normalize_database_url(url: str) -> str:
    if url.startswith("postgres://"):
        return url.replace("postgres://", "postgresql://", 1)
    return url


class Config:
    SECRET_KEY = os.getenv("SECRET_KEY", "dev-secret-change-me-in-production")
    SQLALCHEMY_DATABASE_URI = _normalize_database_url(
        os.getenv("DATABASE_URL", "sqlite:///outboxflow.db")
    )
    SQLALCHEMY_TRACK_MODIFICATIONS = False

    # Google OAuth 2.0
    GOOGLE_CLIENT_ID = os.getenv("GOOGLE_CLIENT_ID", "").strip()
    GOOGLE_CLIENT_SECRET = os.getenv("GOOGLE_CLIENT_SECRET", "").strip()

    # Demo login enabled automatically when Google OAuth is not configured,
    # or explicitly controlled via ENABLE_DEMO_LOGIN=true/false
    ENABLE_DEMO_LOGIN = os.getenv(
        "ENABLE_DEMO_LOGIN",
        "true" if not os.getenv("GOOGLE_CLIENT_ID", "").strip() else "false",
    ).lower() in ("1", "true", "yes")

    # SMTP Email Delivery
    SMTP_HOST = os.getenv("SMTP_HOST", "").strip()
    SMTP_PORT = int(os.getenv("SMTP_PORT", "587"))
    SMTP_USER = os.getenv("SMTP_USER", "").strip()
    SMTP_PASS = os.getenv("SMTP_PASS", "").strip()
    SMTP_USE_TLS = os.getenv("SMTP_USE_TLS", "true").lower() in ("1", "true", "yes")
    DEFAULT_FROM_NAME = os.getenv("DEFAULT_FROM_NAME", "OutboxFlow").strip()

    # Default Slack Integration (can also be configured per-user in the UI)
    DEFAULT_SLACK_WEBHOOK_URL = os.getenv("SLACK_WEBHOOK_URL", "").strip()
    DEFAULT_SLACK_BOT_TOKEN = os.getenv("SLACK_BOT_TOKEN", "").strip()
    DEFAULT_SLACK_CHANNEL = os.getenv("SLACK_CHANNEL", "").strip()

    # Scheduler polling interval in seconds
    SCHEDULER_INTERVAL_SECONDS = int(os.getenv("SCHEDULER_INTERVAL_SECONDS", "5"))
    APP_BASE_URL = os.getenv("APP_BASE_URL", "http://localhost:5000").rstrip("/")
