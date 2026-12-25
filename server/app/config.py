"""Settings, read from the environment. Real values live only on the server."""

from functools import lru_cache
from pathlib import Path

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    app_name: str = "EarlyBird"
    environment: str = "production"  # "development" relaxes nothing except email delivery

    # The API and worker sign in with a role that row-level security applies to.
    database_url: str = "postgresql+psycopg://app:app@localhost:5432/app"
    # Only migrations use the owner role.
    migration_database_url: str = ""

    allowed_email_domain: str = "iiitkottayam.ac.in"
    session_days: int = 30
    code_minutes: int = 20

    resume_dir: Path = Path("data/resumes")
    resume_max_bytes: int = 5 * 1024 * 1024
    # Fernet key (cryptography.fernet.Fernet.generate_key()). Resumes are encrypted with it.
    resume_key: SecretStr = SecretStr("")

    # Outgoing email. With no host, messages are kept in memory and a line is logged.
    smtp_host: str = ""
    smtp_port: int = 587
    smtp_user: str = ""
    smtp_password: SecretStr = SecretStr("")
    mail_from: str = "tracker@example.org"
    admin_alert_email: str = ""

    # Shared mailbox that receives forwarded job alerts. Empty means the feature is off.
    alert_mailbox: str = ""  # e.g. tracker.alerts@gmail.com
    alert_mailbox_password: SecretStr = SecretStr("")
    alert_imap_host: str = "imap.gmail.com"

    # Keys for search services. A source without its key is skipped, not failed.
    jsearch_api_key: SecretStr = SecretStr("")
    adzuna_app_id: str = ""
    adzuna_app_key: SecretStr = SecretStr("")
    kaggle_username: str = ""
    kaggle_key: SecretStr = SecretStr("")

    scan_hour_ist: int = 7
    scan_minute_ist: int = 0
    scan_user_agent: str = "OpeningsTrackerBot/0.1"

    trusted_proxy: bool = Field(
        default=False, description="Read the caller's address from X-Forwarded-For"
    )


@lru_cache
def get_settings() -> Settings:
    return Settings()
