from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    APP_ENV: str = "development"
    APP_NAME: str = "PrismBI"
    LOG_LEVEL: str = "INFO"

    JWT_SECRET_KEY: str = "change-me-to-a-long-random-secret-key-in-production"
    JWT_ALGORITHM: str = "HS256"
    JWT_ACCESS_TOKEN_EXPIRE_MINUTES: int = 480

    ENCRYPTION_KEY: str = "ZmDfcTF7_60GrrY167zsiPd67pEvs0aGOv2oasOM1Pg="

    SEED_ADMIN_USERNAME: str = "admin"
    SEED_ADMIN_PASSWORD: str = "Admin@BankFlow2026"
    SEED_ADMIN_EMAIL: str = "admin@bankflow.local"

    DATABASE_URL: str = "postgresql+psycopg://bankflow:bankflow_dev_password@postgres:5432/bankflow"
    REDIS_URL: str = "redis://redis:6379/0"
    CELERY_BROKER_URL: str = "amqp://bankflow:bankflow_mq_password@rabbitmq:5672//"
    CELERY_RESULT_BACKEND: str = "redis://redis:6379/1"

    REPORT_STORAGE_DIR: str = "/data/reports"
    MAX_PREVIEW_ROWS: int = 500
    MAX_EXPORT_ROWS: int = 100000
    QUERY_TIMEOUT_SECONDS: int = 30

    SMTP_HOST: str = "localhost"
    SMTP_PORT: int = 587
    SMTP_USERNAME: str = ""
    SMTP_PASSWORD: str = ""
    SMTP_USE_TLS: bool = True
    SMTP_FROM_EMAIL: str = "reports@bankflow.local"

    CORS_ORIGINS: list[str] = ["http://localhost", "http://localhost:5173", "http://127.0.0.1"]

    LOGIN_MAX_FAILURES: int = 5
    LOGIN_LOCKOUT_MINUTES: int = 15

    # Read-only PostgreSQL role for the bundled demo and uploaded-dataset connections.
    REPORT_READER_USER: str = "bankflow_reader"
    REPORT_READER_PASSWORD: str = "bankflow_reader_dev_password"

    AUDIT_HMAC_KEY: str = ""

    # Comma-separated. Empty means unrestricted in development and blocked in production.
    DELIVERY_ALLOWED_EMAIL_DOMAINS: str = ""
    DELIVERY_ALLOWED_SFTP_HOSTS: str = ""

    STALE_EXECUTION_MINUTES: int = 30

    def production_config_errors(self) -> list[str]:
        """Settings that must not keep their public defaults in production."""
        fields = type(self).model_fields
        errors = [
            f"{name} still has its published default value"
            for name in ("JWT_SECRET_KEY", "ENCRYPTION_KEY", "SEED_ADMIN_PASSWORD", "REPORT_READER_PASSWORD")
            if getattr(self, name) == fields[name].default
        ]
        if "bankflow_dev_password" in self.DATABASE_URL or "bankflow_mq_password" in self.CELERY_BROKER_URL:
            errors.append("Database or broker still uses the development password")
        if len(self.JWT_SECRET_KEY) < 32:
            errors.append("JWT_SECRET_KEY must be at least 32 characters")
        if not self.AUDIT_HMAC_KEY:
            errors.append("AUDIT_HMAC_KEY is required")
        return errors


@lru_cache
def get_settings() -> Settings:
    return Settings()
