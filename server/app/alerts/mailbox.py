"""The shared mailbox over IMAP: list, read and delete for good.

It must be used for forwarded alerts only, because everything in it is deleted.

Deleting on Gmail takes two steps. Its folders are labels, so marking a message as deleted in the
inbox only archives it to All Mail. Copying it to Trash takes it out of every other folder, and
deleting it there removes it for good. The Trash folder is emptied on every visit, so messages
left there by a dropped connection go too.
"""

import imaplib
import logging
import re
import ssl
from collections.abc import Iterator
from itertools import batched

from app.config import get_settings

log = logging.getLogger(__name__)

LARGEST_EMAIL = 2 * 1024 * 1024
_TIMEOUT_SECONDS = 30


class MailboxError(Exception):
    """The mail server refused something. Holds the command's name, never what it answered."""


def connect() -> imaplib.IMAP4:
    settings = get_settings()
    connection = imaplib.IMAP4_SSL(
        settings.alert_imap_host,
        ssl_context=ssl.create_default_context(),
        timeout=_TIMEOUT_SECONDS,
    )
    try:
        connection.login(settings.alert_mailbox, settings.alert_mailbox_password.get_secret_value())
    except Exception:
        connection.shutdown()
        raise
    return connection


class Mailbox:
    def __init__(self, connection: imaplib.IMAP4) -> None:
        self._connection = connection
        self._trash: str | None = None
        self.folders = ["INBOX"]
        for flags, name in self._list_folders():
            if "\\trash" in flags:
                self._trash = name
            elif "\\junk" in flags:
                # Forwarded mail can be taken for spam. The sender checks still apply to it.
                self.folders.append(name)
        if self._trash is None and "X-GM-EXT-1" in connection.capabilities:
            log.warning(
                "Gmail does not show its Trash folder, so deleted alerts stay in All Mail. "
                "Turn on 'Show in IMAP' for Trash in the mailbox's label settings."
            )

    def _list_folders(self) -> Iterator[tuple[list[str], str]]:
        for row in self._run("LIST", self._connection.list()):
            line = row if isinstance(row, bytes) else b""
            found = re.fullmatch(rb'\((.*?)\) (?:"[^"]*"|NIL) (.+)', line)
            if found:
                name = found[2].decode("ascii", "replace")
                quoted = name if name.startswith('"') else f'"{name}"'
                yield found[1].decode("ascii", "replace").lower().split(), quoted

    def _run(self, command: str, answer: tuple[str, list]) -> list:
        status, data = answer
        if status != "OK":
            raise MailboxError(command)
        return data

    def open(self, folder: str) -> str:
        """Select a folder. Returns the number that says whether its message ids still hold."""
        self._run("SELECT", self._connection.select(folder))
        _, validity = self._connection.response("UIDVALIDITY")
        return (validity[0] or b"0").decode() if validity else "0"

    def message_ids(self) -> list[str]:
        data = self._run("SEARCH", self._connection.uid("SEARCH", "ALL"))
        return (data[0] or b"").decode().split()

    def read(self, uid: str) -> bytes | None:
        """The whole email, or nothing when it is too large to be an alert."""
        sizes = self._run("FETCH", self._connection.uid("FETCH", uid, "(RFC822.SIZE)"))
        size = re.search(
            rb"RFC822\.SIZE (\d+)", b" ".join(row for row in sizes if isinstance(row, bytes))
        )
        if size is None:
            raise MailboxError("FETCH")
        if int(size[1]) > LARGEST_EMAIL:
            return None
        rows = self._run("FETCH", self._connection.uid("FETCH", uid, "(BODY.PEEK[])"))
        body = next((row[1] for row in rows if isinstance(row, tuple)), None)
        if body is None:
            raise MailboxError("FETCH")
        return body

    def delete(self, uids: list[str]) -> None:
        """Remove messages from the open folder."""
        if not uids:
            return
        joined = ",".join(uids)
        if self._trash:
            # Without a copy in Trash, Gmail would only archive them. They stay for the next try.
            self._run("COPY", self._connection.uid("COPY", joined, self._trash))
        # On Gmail the copy already took them out of this folder, which is not a failure.
        self._connection.uid("STORE", joined, "+FLAGS.SILENT", r"(\Deleted)")
        self._run("EXPUNGE", self._connection.expunge())

    def empty_trash(self) -> None:
        if not self._trash:
            return
        self.open(self._trash)
        for uids in batched(self.message_ids(), 200, strict=False):
            joined = ",".join(uids)
            self._run(
                "STORE", self._connection.uid("STORE", joined, "+FLAGS.SILENT", r"(\Deleted)")
            )
        self._run("EXPUNGE", self._connection.expunge())

    def close(self) -> None:
        try:
            self._connection.logout()
        except (OSError, imaplib.IMAP4.error):
            log.info("The mailbox connection was already closed")
