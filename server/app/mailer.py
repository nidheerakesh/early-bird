"""Outgoing email through an outside provider on port 587."""

import logging
import smtplib
import ssl
from email.message import EmailMessage

from app.config import get_settings

log = logging.getLogger(__name__)

# Filled instead of sending when no SMTP host is set. Tests read it.
outbox: list[EmailMessage] = []


def send_email(
    to: str, subject: str, text: str, html: str | None = None, headers: dict | None = None
) -> None:
    """Send one message. Raises on failure. Never logs the address or the body."""
    settings = get_settings()
    message = EmailMessage()
    message["From"] = f"{settings.app_name} <{settings.mail_from}>"
    message["To"] = to
    message["Subject"] = subject
    for name, value in (headers or {}).items():
        message[name] = value
    message.set_content(text)
    if html:
        message.add_alternative(html, subtype="html")

    if not settings.smtp_host:
        if settings.environment == "production":
            raise RuntimeError("SMTP_HOST is not set, so no email can be sent")
        outbox.append(message)
        log.info("Email kept in memory because SMTP_HOST is not set")
        return
    with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=20) as smtp:
        smtp.starttls(context=ssl.create_default_context())
        if settings.smtp_user:
            smtp.login(settings.smtp_user, settings.smtp_password.get_secret_value())
        smtp.send_message(message)
