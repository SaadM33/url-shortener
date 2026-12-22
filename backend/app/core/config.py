from pathlib import Path

from pydantic import field_validator
from pydantic_settings import BaseSettings

# the single .env at the repo root (absent inside containers, which get env vars instead)
ENV_FILE = Path(__file__).resolve().parents[3] / ".env"


class Settings(BaseSettings):

    DATABASE_URL: str

    JWT_KEY: str

    TOKEN_EXPIRE_MINUTES: int = 30

    RESET_TOKEN_EXPIRE_MINUTES: int = 30

    # new accounts must click the emailed link before they can create links
    REQUIRE_EMAIL_VERIFICATION: bool = True
    VERIFY_TOKEN_EXPIRE_MINUTES: int = 24 * 60

    # the shared demo account (create it with `make demo`); .local can't be registered
    DEMO_EMAIL: str = "demo@rift.local"

    COOKIE_NAME: str = "jwt_token"
    COOKIE_SECURE: bool = False
    COOKIE_SAMESITE: str = "lax"

    # Background job that deletes links whose expires_at passed long ago.
    # Links that only hit their click limit are kept (they have no expiry time).
    CLEANUP_ENABLED: bool = True
    CLEANUP_INTERVAL_MINUTES: int = 60
    EXPIRED_LINK_RETENTION_DAYS: int = 30

    # Vercel sets VERCEL=1 itself. Nothing runs between requests there, so a daily
    # cron calls /internal/cleanup instead, sending CRON_SECRET as a bearer token.
    VERCEL: bool = False
    CRON_SECRET: str = ""

    # Rate limits (requests per minute), kept in Redis when REDIS_URL is set,
    # otherwise in this process's memory; see app/core/ratelimit.py
    REDIS_URL: str = ""
    RATE_LIMIT_ENABLED: bool = True
    RATE_LOGIN_PER_MIN: int = 10  # per client IP
    RATE_REGISTER_PER_MIN: int = 5  # per client IP
    RATE_CREATE_URL_PER_MIN: int = 30  # per user
    RATE_FORGOT_PER_MIN: int = 3  # per client IP
    RATE_RESEND_VERIFY_PER_MIN: int = 2  # per user

    # Outgoing email. With SMTP_HOST unset, emails are printed to the server log
    # instead of sent (handy locally; Mailpit works too: host localhost, port 1025).
    SMTP_HOST: str | None = None
    SMTP_PORT: int = 587
    SMTP_USER: str | None = None
    SMTP_PASSWORD: str | None = None
    SMTP_STARTTLS: bool = True
    SMTP_FROM: str = "no-reply@localhost"

    # Google OAuth is optional; endpoints return 503 until these are set
    GOOGLE_CLIENT_ID: str | None = None
    GOOGLE_CLIENT_SECRET: str | None = None
    GOOGLE_REDIRECT_URI: str = "http://localhost:8100/auth/google/callback"
    FRONTEND_URL: str = "http://localhost:3100"

    @field_validator("DATABASE_URL")
    @classmethod
    def use_psycopg(cls, url: str) -> str:
        # hosts like Neon hand out plain postgresql:// URLs; name the driver we install
        return url.replace("postgresql://", "postgresql+psycopg://", 1)

    class Config:
        env_file = ENV_FILE
        extra = "ignore"  # the shared .env also holds frontend and compose settings


settings = Settings()
