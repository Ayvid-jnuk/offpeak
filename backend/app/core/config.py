"""
Application configuration.

All secrets/config are read from environment variables (see .env.example).
Nothing sensitive is hardcoded here.
"""
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    APP_NAME: str = "OffPeak"
    ENV: str = "development"

    # Swappable data layer: defaults to local Postgres for the hackathon,
    # but any SQLAlchemy-compatible URL (incl. SQLite for quick local dev) works.
    DATABASE_URL: str = "postgresql+psycopg2://postgres:offpeak_dev@localhost:5432/offpeak"

    JWT_SECRET: str = "dev-secret-change-me-in-prod-please"
    JWT_ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 60 * 24 * 7  # 7 days, fine for a demo

    # ------------------------------------------------------------------
    # Staging-only simulation guard (Phase 0 remains BLOCKED).
    # No real PSP, settlement, payout or production money movement exists.
    # ------------------------------------------------------------------
    PAYMENT_SIMULATION_ENABLED: bool = True
    PAYMENT_SIMULATION_ALLOWED_ENVS: list[str] = ["development", "staging", "test", "local"]
    SIMULATION_LABEL: str = "SIMULATED — NO REAL MONEY MOVED"
    SIMULATED_WEBHOOK_SECRET: str = "dev-simulated-webhook-secret-change-me"
    # Server-side signing for versioned offer quotes (not a payment secret).
    QUOTE_SIGNING_SECRET: str = "dev-quote-signing-secret-change-me"
    QUOTE_TTL_SECONDS: int = 300
    DEFAULT_CURRENCY: str = "NPR"
    MAX_SIMULATED_BILL_CENTS: int = 100_000_000  # NPR 1,000,000.00 in paisa

    # Business rules — kept in config so they're easy to tune/replace.
    # Backlog §3.1 / §0 decisions remain UNRESOLVED; 15% is the provisional
    # performance-plan staging default, not an approved commercial term.
    PERFORMANCE_COMMISSION_RATE: str = "0.15"
    PLATFORM_COMMISSION_RATE: str = "0.15"  # legacy alias; prefer PERFORMANCE_COMMISSION_RATE
    ANNUAL_PLAN_FEE_CENTS: int = 0  # TBD — not an approved annual price
    LOYALTY_POINTS_PER_DOLLAR: int = 1
    LOYALTY_POINTS_PER_CREDIT: int = 500
    LOYALTY_CREDIT_VALUE_CENTS: int = 1000  # NPR 10.00 per 500 points (staging demo value)
    LOYALTY_REWARD_DEFAULT_BUDGET_CENTS: int = 500_000  # NPR 5,000.00 illustrative staging budget

    # Demo/dev-mode OTP. In production this would be swapped for a real
    # SMS provider (Twilio etc.) behind the same service interface.
    OTP_DEV_MODE: bool = True
    OTP_STATIC_CODE: str = "123456"

    CORS_ORIGINS: list[str] = ["http://localhost:3000", "http://127.0.0.1:3000"]


settings = Settings()
