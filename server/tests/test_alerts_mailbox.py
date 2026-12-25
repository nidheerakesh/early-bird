"""From a forwarded email in the mailbox to private openings, with a stand-in for Gmail's IMAP."""

import imaplib
import re
from email import message_from_bytes
from pathlib import Path

import pytest
from pydantic import SecretStr
from sqlalchemy import func, select

from app import mailer
from app.alerts import mailbox, service
from app.alerts.address import TOKEN_LENGTH
from app.alerts.service import poll_mailbox
from app.config import get_settings
from app.db import system_session
from app.models import AlertForwarding, Application, JobState, Opening, OpeningSource, Source
from app.openings.drafts import SaveResult

SAMPLES = Path(__file__).parent / "samples" / "alerts"
DOMAINS = {
    "LinkedIn": "linkedin.com",
    "Naukri": "naukri.com",
    "Internshala": "internshala.com",
    "Devpost": "devpost.com",
    "Unstop": "unstop.com",
}


class FakeGmail:
    """Folders are labels, as on Gmail: expunging outside Trash or Spam only archives."""

    capabilities = ("IMAP4REV1", "X-GM-EXT-1")

    def __init__(self, *emails: bytes, spam: tuple[bytes, ...] = ()) -> None:
        self.folders = {
            "INBOX": {},
            "[Gmail]/All Mail": {},
            "[Gmail]/Trash": {},
            "[Gmail]/Spam": {},
        }
        self.marked: set[str] = set()
        self.selected = ""
        self.next_uid = 0
        self.closed = False
        self.reads = 0
        for raw in emails:
            self.arrive(raw)
        for raw in spam:
            self._put("[Gmail]/Spam", raw)

    def _put(self, folder: str, raw: bytes) -> None:
        self.next_uid += 1
        self.folders[folder][str(self.next_uid)] = raw

    def arrive(self, raw: bytes) -> None:
        self._put("INBOX", raw)
        self._put("[Gmail]/All Mail", raw)

    def everything(self) -> list[bytes]:
        return [raw for folder in self.folders.values() for raw in folder.values()]

    def list(self):
        return "OK", [
            b'(\\HasNoChildren) "/" "INBOX"',
            b'(\\HasChildren \\Noselect) "/" "[Gmail]"',
            b'(\\All \\HasNoChildren) "/" "[Gmail]/All Mail"',
            b'(\\HasNoChildren \\Junk) "/" "[Gmail]/Spam"',
            b'(\\HasNoChildren \\Trash) "/" "[Gmail]/Trash"',
        ]

    def select(self, folder):
        self.selected, self.marked = folder.strip('"'), set()
        return "OK", [str(len(self.folders[self.selected])).encode()]

    def response(self, code):
        return code, [b"7"]

    def uid(self, command, *args):
        here = self.folders[self.selected]
        if command == "SEARCH":
            return "OK", [" ".join(here).encode()]
        uids = args[0].split(",")
        if command == "FETCH":
            raw = here[uids[0]]
            if "SIZE" in args[1]:
                return "OK", [b"1 (UID %s RFC822.SIZE %d)" % (uids[0].encode(), len(raw))]
            assert "PEEK" in args[1]
            self.reads += 1
            return "OK", [(b"1 (BODY[] {%d}" % len(raw), raw), b")"]
        if command == "COPY":
            assert args[1] == '"[Gmail]/Trash"'
            for uid in uids:
                raw = here[uid]
                self._put("[Gmail]/Trash", raw)
                for name in self.folders:
                    if name != "[Gmail]/Trash":
                        kept = {k: v for k, v in self.folders[name].items() if v != raw}
                        self.folders[name].clear()
                        self.folders[name].update(kept)
        elif command == "STORE":
            assert args[1:] == ("+FLAGS.SILENT", r"(\Deleted)")
            self.marked |= set(uids)
        return "OK", [None]

    def expunge(self):
        for uid in self.marked:
            self.folders[self.selected].pop(uid, None)
        return "OK", [None]

    def logout(self):
        self.closed = True
        return "BYE", []


def sample(name: str, token: str) -> bytes:
    return (SAMPLES / f"{name}.eml").read_bytes().replace(b"TOKEN", token.encode())


@pytest.fixture
def senders(database):
    with system_session() as session:
        for name, domain in DOMAINS.items():
            session.add(
                Source(
                    name=name,
                    kind="alert_email",
                    url=f"https://{domain}",
                    enabled=True,
                    config={"sender_domains": [domain]},
                )
            )
        session.commit()


@pytest.fixture
def poll(monkeypatch, senders):
    """Run one poll against a fake mailbox. The openings part is replaced by a small version."""
    monkeypatch.setattr(get_settings(), "alert_mailbox_password", SecretStr("made-up"))

    def save(session, source, drafts, *, seen_at, complete, owner_user_id):
        assert session.info["user_id"] == str(owner_user_id)
        assert complete is False
        result = SaveResult()
        for draft in drafts:
            assert draft.is_official is False
            known = session.scalar(
                select(OpeningSource).where(
                    OpeningSource.source_id == source.id,
                    OpeningSource.external_id == draft.external_id,
                )
            )
            if known:
                result.unchanged += 1
                continue
            opening = Opening(
                owner_user_id=owner_user_id,
                dedupe_key=draft.external_id,
                type=draft.type,
                status=draft.status,
                organisation=draft.organisation,
                role=draft.role,
                location=draft.location,
                official_url=draft.official_url,
            )
            opening.sources.append(
                OpeningSource(
                    source_id=source.id, external_id=draft.external_id, url=draft.source_url
                )
            )
            session.add(opening)
            result.added += 1
        session.flush()
        return result

    monkeypatch.setattr(service, "save_openings", save)

    def run(box: FakeGmail) -> int:
        monkeypatch.setattr(mailbox, "connect", lambda: box)
        return poll_mailbox()

    return run


def token_of(person) -> str:
    address = person.client.get("/api/alerts/forwarding").json()["address"]
    return re.fullmatch(r"tracker\.alerts\+(\w+)@mail\.example", address)[1]


def openings(person) -> list[Opening]:
    with person.session() as session:
        return session.scalars(
            select(Opening).where(Opening.owner_user_id == person.id).order_by(Opening.role)
        ).all()


def forwarding(person) -> dict:
    return person.client.get("/api/alerts/forwarding").json()


def test_alert_adds_each_opening_once_for_its_user_only(person, other, poll):
    token_of(other)
    raw = sample("linkedin", token_of(person))
    box = FakeGmail(raw, raw.replace(b"sample-linkedin", b"sample-second"))
    assert poll(box) == 2
    assert poll(FakeGmail(raw)) == 1
    assert [(o.role, o.organisation, o.official_url) for o in openings(person)] == [
        (
            "Machine Learning Intern",
            "Example Robotics",
            "https://www.linkedin.com/jobs/view/4000000001/",
        ),
        (
            "Software Engineer Intern",
            "Sample Systems",
            "https://www.linkedin.com/jobs/view/4000000002/",
        ),
    ]
    assert openings(other) == []
    with system_session() as session:
        assert session.scalar(select(func.count()).select_from(Opening)) == 0
        linkedin = session.scalar(select(Source).where(Source.name == "LinkedIn"))
        assert linkedin.last_success_at and linkedin.last_error is None
    assert forwarding(person)["last_received_at"] and not forwarding(other)["last_received_at"]


@pytest.mark.parametrize(("name", "count"), [("naukri", 2), ("internshala", 2), ("unstop", 3)])
def test_other_sites_go_through_too(person, poll, name, count):
    assert poll(FakeGmail(sample(name, token_of(person)))) == 1
    assert len(openings(person)) == count


def test_nothing_of_an_email_is_kept(person, poll):
    token = token_of(person)
    box = FakeGmail(sample("linkedin", token), b"junk", spam=(sample("devpost", token),))
    assert poll(box) == 3
    assert box.everything() == [] and box.closed
    assert len(openings(person)) == 4  # The one in spam was a real alert


def test_leftovers_in_trash_are_removed(person, poll):
    box = FakeGmail()
    box._put("[Gmail]/Trash", b"left by a dropped connection")
    assert poll(box) == 0
    assert box.everything() == []


@pytest.mark.parametrize("token", ["a" * TOKEN_LENGTH, "", "short"])
def test_unknown_address_is_deleted_and_ignored(person, poll, token):
    token_of(person)
    box = FakeGmail(sample("linkedin", token))
    assert poll(box) == 1
    assert openings(person) == [] and box.everything() == []


def test_old_address_stops_working_after_a_reset(person, poll):
    old = token_of(person)
    person.client.post("/api/alerts/forwarding/reset")
    poll(FakeGmail(sample("linkedin", old)))
    assert openings(person) == []
    poll(FakeGmail(sample("linkedin", token_of(person))))
    assert len(openings(person)) == 2


PASSED = b"dkim=pass header.i=@linkedin.com header.s=s1 header.b=abc123;"


@pytest.mark.parametrize(
    "change",
    [
        lambda raw: raw.replace(PASSED, b"dkim=none;"),
        lambda raw: raw.replace(PASSED, b"dkim=fail header.i=@linkedin.com;"),
        lambda raw: raw.replace(PASSED, b"dkim=pass header.i=@evil.example;"),
        lambda raw: raw.replace(PASSED, b"dkim=pass header.i=@notlinkedin.com;"),
        lambda raw: raw.replace(b"From: LinkedIn Job Alerts <jobalerts-noreply@linkedin.com>",
                                b'From: "jobalerts-noreply@linkedin.com" <x@evil.example>'),
        lambda raw: b"Authentication-Results: mx.google.com; dkim=none\n" + raw,
        lambda raw: raw.replace(b"mx.google.com;", b"mx.evil.example;"),
    ],
)  # fmt: skip
def test_spoofed_sender_is_rejected(person, poll, change):
    raw = change(sample("linkedin", token_of(person)))
    assert poll(FakeGmail(raw)) == 1
    assert openings(person) == []
    assert forwarding(person)["last_received_at"] is None


def test_disabled_sender_is_ignored(person, poll):
    with system_session() as session:
        session.scalar(select(Source).where(Source.name == "LinkedIn")).enabled = False
        session.commit()
    poll(FakeGmail(sample("linkedin", token_of(person))))
    assert openings(person) == []


def test_confirmation_is_shown_until_the_first_alert(person, other, poll):
    token = token_of(person)
    token_of(other)
    poll(FakeGmail(sample("gmail_confirmation", token)))
    shown = forwarding(person)
    assert shown["confirmation_code"] == "123456789"
    assert shown["confirmation_url"] == (
        "https://mail-settings.google.com/mail/vf-%5Bsample%5D-made-up"
    )
    assert forwarding(other)["confirmation_code"] is None
    poll(FakeGmail(sample("linkedin", token)))
    shown = forwarding(person)
    assert shown["confirmation_code"] is None and shown["confirmation_url"] is None


@pytest.mark.parametrize(
    "link",
    [
        b"https://mail-settings.google.com.evil.example/mail/vf-1",
        b"https://google.com@evil.example/mail/vf-1",
        b"https://evilgoogle.com/mail/vf-1",
        b"http://mail-settings.google.com/mail/vf-1",
        b"https://www.google.com/url?q=https://evil.example/mail/vf-1",
        b"https://evil.example\\@mail.google.com/mail/vf-1",
        b"javascript:alert(1)",
    ],
)
def test_confirmation_with_a_malicious_link_shows_only_the_code(person, poll, link):
    raw = sample("gmail_confirmation", token_of(person))
    raw = raw.replace(b"https://mail-settings.google.com/mail/vf-%5Bsample%5D-made-up", link)
    poll(FakeGmail(raw))
    assert forwarding(person)["confirmation_code"] == "123456789"
    assert forwarding(person)["confirmation_url"] is None


@pytest.mark.parametrize(
    ("old", "new"),
    [
        (b"forwarding-noreply@google.com", b"someone@google.com"),
        (b"forwarding-noreply@google.com", b"forwarding-noreply@evil.example"),
        (b"dkim=pass", b"dkim=fail"),
        (b"header.i=@google.com", b"header.i=@gmail.com"),
    ],
)
def test_forged_confirmation_is_ignored(person, poll, old, new):
    poll(FakeGmail(sample("gmail_confirmation", token_of(person)).replace(old, new)))
    assert forwarding(person)["confirmation_code"] is None


def test_failed_save_is_tried_again_then_given_up(person, poll, monkeypatch, caplog):
    monkeypatch.setattr(get_settings(), "admin_alert_email", "admin@college.example")
    token = token_of(person)
    good = service.save_openings

    def broken(session, source, drafts, **rest):
        if source.name == "LinkedIn":
            raise ValueError("Machine Learning Intern asha@college.example")
        return good(session, source, drafts, **rest)

    monkeypatch.setattr(service, "save_openings", broken)
    box = FakeGmail(sample("linkedin", token), sample("naukri", token))
    assert poll(box) == 1  # The bad one does not hold up the next
    assert len(openings(person)) == 2
    assert len(box.folders["INBOX"]) == 1
    assert [poll(box) for _ in range(service.MOST_TRIES - 1)] == [0, 0, 1]
    assert box.everything() == []
    assert "asha" not in caplog.text and "Machine" not in caplog.text and token not in caplog.text
    [message] = mailer.outbox
    assert message["To"] == "admin@college.example" and "asha" not in message.as_string()
    with system_session() as session:
        assert session.get(JobState, service.FAILED_TRIES).value["INBOX"] == {}


def test_email_left_after_a_failure_is_saved_next_time(person, poll, monkeypatch):
    box = FakeGmail(sample("linkedin", token_of(person)))
    with monkeypatch.context() as patch:
        patch.setattr(service, "save_openings", lambda *a, **k: 1 / 0)
        assert poll(box) == 0
    assert forwarding(person)["last_received_at"] is None
    assert poll(box) == 1
    assert len(openings(person)) == 2


def test_dropped_connection_loses_nothing(person, poll):
    box = FakeGmail(sample("linkedin", token_of(person)))
    real, box.uid = box.uid, lambda command, *args: (_ for _ in ()).throw(imaplib.IMAP4.abort("x"))
    with pytest.raises(imaplib.IMAP4.abort):
        poll(box)
    assert box.closed
    box.uid = real
    assert poll(box) == 1
    assert len(openings(person)) == 2


def test_refused_copy_to_trash_keeps_the_email_for_later(person, poll):
    box = FakeGmail(sample("linkedin", token_of(person)))
    real = box.uid
    box.uid = lambda command, *a: ("NO", [b"x"]) if command == "COPY" else real(command, *a)
    with pytest.raises(mailbox.MailboxError):
        poll(box)
    assert len(box.folders["INBOX"]) == 1


def test_broken_and_huge_messages_do_not_stop_the_rest(person, poll):
    token = token_of(person)
    to = f"To: tracker.alerts+{token}@mail.example\n".encode()
    box = FakeGmail(
        b"",
        b"\xff\xfe\x00 not an email",
        to + b"From: \xff\xfe <\n\n",
        to + b"Content-Type: multipart/mixed\n\nno boundary",
        to + b"x" * (mailbox.LARGEST_EMAIL + 1),
        sample("linkedin", token).replace(b"charset=UTF-8", b"charset=made-up"),
    )
    assert poll(box) == 6
    assert box.reads == 5  # The huge one was never fetched
    assert len(openings(person)) == 2


def test_many_emails_are_handled_in_batches(person, poll):
    box = FakeGmail(*(b"To: nobody@mail.example\n\n%d" % n for n in range(service.BATCH * 2 + 3)))
    assert poll(box) == service.BATCH * 2 + 3
    assert box.everything() == []


def test_a_server_without_a_trash_folder(person, poll):
    box = FakeGmail(sample("linkedin", token_of(person)))
    box.capabilities = ("IMAP4REV1",)
    box.list = lambda: ("OK", [b'(\\HasNoChildren) "." INBOX', None])
    assert poll(box) == 1
    assert box.folders["INBOX"] == {} and len(openings(person)) == 2


def test_known_sender_with_nothing_readable_is_noted_for_admins(person, poll):
    raw = sample("linkedin", token_of(person)).replace(b"/jobs/view/", b"/jobs/new-form/")
    poll(FakeGmail(raw))
    with system_session() as session:
        source = session.scalar(select(Source).where(Source.name == "LinkedIn"))
        assert source.last_error and source.last_success_at is None
        assert "asha" not in source.last_error


def test_refused_sign_in_tells_the_admin(poll, monkeypatch, person):
    monkeypatch.setattr(get_settings(), "admin_alert_email", "admin@college.example")

    def refuse():
        raise imaplib.IMAP4.error("bad password")

    monkeypatch.setattr(mailbox, "connect", refuse)
    with pytest.raises(imaplib.IMAP4.error):
        poll_mailbox()
    assert len(mailer.outbox) == 1


def test_off_without_a_mailbox_or_password(monkeypatch, database):
    monkeypatch.setattr(mailbox, "connect", lambda: pytest.fail("should not connect"))
    assert poll_mailbox() == 0
    monkeypatch.setattr(get_settings(), "alert_mailbox_password", SecretStr("made-up"))
    monkeypatch.setattr(get_settings(), "alert_mailbox", "")
    assert poll_mailbox() == 0


# --- The address ------------------------------------------------------------


def test_each_user_has_their_own_lasting_address(person, other, senders):
    first = forwarding(person)
    assert first["available"] and first["address"] == forwarding(person)["address"]
    assert first["address"] != forwarding(other)["address"]
    assert len(first["address"].split("@")[0]) <= 64
    assert {"name": "LinkedIn", "domains": ["linkedin.com"]} in first["senders"]


def test_reset_replaces_the_address_and_clears_the_rest(person, other):
    before, others = forwarding(person)["address"], forwarding(other)["address"]
    with person.session() as session:
        row = session.get(AlertForwarding, person.id)
        row.confirmation_code, row.confirmation_url = "123456", "https://mail.google.com/mail/vf-1"
        session.commit()
    after = person.client.post("/api/alerts/forwarding/reset").json()
    assert after["address"] != before
    assert after["confirmation_code"] is None and after["confirmation_url"] is None
    assert forwarding(other)["address"] == others


@pytest.mark.parametrize("value", ["", "no-at-sign", f"{'a' * 60}@mail.example"])
def test_not_available_without_a_usable_mailbox(person, monkeypatch, value):
    monkeypatch.setattr(get_settings(), "alert_mailbox", value)
    body = forwarding(person)
    assert body["available"] is False and body["address"] is None
    assert person.client.post("/api/alerts/forwarding/reset").status_code == 409


def test_saved_openings_do_not_touch_applications(person, poll):
    poll(FakeGmail(sample("linkedin", token_of(person))))
    with person.session() as session:
        assert session.scalars(select(Application)).all() == []


def test_samples_are_made_up():
    for path in SAMPLES.glob("*.eml"):
        message = message_from_bytes(path.read_bytes())
        assert "asha@college.example" in message["X-Forwarded-For"]
