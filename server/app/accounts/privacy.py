"""The privacy policy people accept when they sign up."""

from pathlib import Path

from app.config import get_settings

# Raise this with every change to privacy_policy.md that alters what people agree to.
VERSION = "1"

_FILE = Path(__file__).with_name("privacy_policy.md")


def text() -> str:
    settings = get_settings()
    filled = _FILE.read_text(encoding="utf-8")
    for name, value in {
        "app_name": settings.app_name,
        "allowed_email_domain": settings.allowed_email_domain,
        "session_days": settings.session_days,
    }.items():
        filled = filled.replace(f"{{{name}}}", str(value))
    return filled
