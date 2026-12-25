"""The emails about accounts."""

import logging

from fastapi import HTTPException

from app import mailer
from app.config import get_settings

log = logging.getLogger(__name__)

NOT_SENT = "The email could not be sent. Try again in a few minutes."


def send(to: str, subject: str, *paragraphs: str) -> None:
    """Send one email, or answer 503. Never call it with a database transaction open."""
    try:
        mailer.send_email(to, subject, "\n\n".join(paragraphs) + "\n")
    except Exception as error:
        # The type only: messages from the mail server can hold the address.
        log.error("Account email failed: %s", type(error).__name__)
        raise HTTPException(503, NOT_SENT) from None


def send_quietly(to: str, subject: str, *paragraphs: str) -> None:
    """For after the answer has gone out, when a failure can no longer be reported."""
    try:
        send(to, subject, *paragraphs)
    except HTTPException:
        pass


def _app() -> str:
    return get_settings().app_name


def _code_lines(code: str) -> tuple[str, str]:
    return code, f"The code works for {get_settings().code_minutes} minutes and can be used once."


def confirm_address(code: str) -> tuple[str, ...]:
    return (
        f"Confirm your email for {_app()}",
        f"Enter this code in {_app()} to confirm your email address:",
        *_code_lines(code),
        "Enter it only if you have just signed up yourself. If you did not, ignore this email.",
    )


def already_have_account() -> tuple[str, ...]:
    return (
        f"You already have a {_app()} account",
        f"Someone tried to sign up for {_app()} with this email address. It already has an "
        "account, so nothing was changed.",
        "If it was you, sign in instead. If you don't remember the password, choose "
        "“Forgot password” in the app. If it was not you, ignore this email.",
    )


def already_confirmed() -> tuple[str, ...]:
    return (
        f"Your {_app()} email is already confirmed",
        f"Someone asked for a new code to confirm this email address in {_app()}. It is already "
        "confirmed, so you can sign in.",
        "If it was not you, ignore this email.",
    )


def sign_up_first() -> tuple[str, ...]:
    return (
        f"No {_app()} account for this address yet",
        f"Someone asked {_app()} for a code for this email address, but no sign-up was finished "
        "with it. Sign up in the app to make an account.",
        "If it was not you, ignore this email.",
    )


def reset_password(code: str) -> tuple[str, ...]:
    return (
        f"Reset your {_app()} password",
        f"Enter this code in {_app()} to choose a new password:",
        *_code_lines(code),
        "If you did not ask for this, ignore this email. Your password stays as it is.",
    )


def confirm_personal(code: str) -> tuple[str, ...]:
    return (
        f"Confirm your personal email for {_app()}",
        f"Enter this code in {_app()} to add this address to your account:",
        *_code_lines(code),
        "If you did not ask for this, ignore this email.",
    )


def personal_taken() -> tuple[str, ...]:
    return (
        f"This address is already linked to a {_app()} account",
        f"Someone tried to add this email address to a {_app()} account, but it is already "
        "linked to one. Nothing was changed.",
        "If it was you, sign in with this address, or remove it from the other account first.",
    )


def personal_added() -> tuple[str, ...]:
    return (
        f"A personal email was added to your {_app()} account",
        f"A personal email address was added to your {_app()} account. It can be used to sign "
        "in and to reset the password.",
        "If it was not you, change your password and remove the address in Settings.",
    )
