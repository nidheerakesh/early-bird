"""Reads forwarded job alerts from the shared mailbox."""


def poll_mailbox() -> int:
    """Turn new alert emails into private openings, then delete the emails.

    Returns how many emails were handled. Does nothing when no mailbox is set.
    """
    raise NotImplementedError
