"""The email draft with the resume attached."""

from email import message_from_bytes, policy
from uuid import uuid4

import pytest
from cryptography.fernet import Fernet
from sqlalchemy import update
from test_tracking import add

from app.config import get_settings
from app.models import Application, Profile, Resume

CONTACT = {
    "first_name": "Asha",
    "last_name": "Menon",
    "phone": "+91 00000 00000",
    "email": "asha@mail.example",
    "city": "Kochi",
}


def store_resume(person, content=b"%PDF-1.7 made up", **fields):
    settings = get_settings()
    name = uuid4().hex
    encrypted = Fernet(settings.resume_key.get_secret_value()).encrypt(content)
    (settings.resume_dir / name).write_bytes(encrypted)
    values = {
        "label": "Main",
        "filename": "Asha Menon.pdf",
        "content_type": "application/pdf",
        "size": len(content),
        "sha256": "0",
        "storage_name": name,
    } | fields
    with person.session() as session:
        resume = Resume(user_id=person.id, **values)
        session.add(resume)
        session.commit()
        return resume


def set_contact(person, contact):
    with person.session() as session:
        session.execute(update(Profile).values(contact=contact))
        session.commit()


def draft(person, application, to="hr@acme.example", expect=200):
    response = person.client.get(
        f"/api/applications/{application['id']}/email-draft", params={"to": to}
    )
    assert response.status_code == expect, response.text
    if expect != 200:
        return response.json()["detail"]
    assert response.headers["content-type"] == "message/rfc822"
    assert response.headers["cache-control"] == "no-store"
    return message_from_bytes(response.content, policy=policy.default)


def test_draft_holds_only_saved_details_and_the_resume(person):
    set_contact(person, CONTACT)
    resume = store_resume(person)
    message = draft(person, add(person, resume_id=str(resume.id)))
    assert message["X-Unsent"] == "1"
    assert message["To"] == "hr@acme.example"
    assert message["From"] == "Asha Menon <asha@mail.example>"
    assert message["Subject"] == "Application: Software intern"
    body = message.get_body().get_content()
    assert body.splitlines() == ["", "", "Asha Menon", "asha@mail.example", "+91 00000 00000"]
    [attached] = message.iter_attachments()
    assert attached.get_content() == b"%PDF-1.7 made up"
    assert attached.get_filename() == "Asha Menon.pdf"
    assert attached.get_content_type() == "application/pdf"


@pytest.mark.parametrize("contact", [{}, {"email": "not an address"}])
def test_draft_without_a_resume_or_details(person, contact):
    set_contact(person, contact)
    message = draft(person, add(person))
    assert message["From"] == "asha@college.example"
    assert message.get_body().get_content().split() == ["asha@college.example"]
    assert list(message.iter_attachments()) == []


def test_nothing_saved_can_add_a_header(person):
    set_contact(person, {"first_name": "A\r\nBcc: x@bad.example", "phone": "1\r\nCc: y"})
    resume = store_resume(
        person, filename="a/b\r\nBcc: x.pdf", content_type="application/pdf\r\nBcc: x@bad.example"
    )
    made = add(person, resume_id=str(resume.id))
    with person.session() as session:
        session.execute(update(Application).values(role="Intern\r\nBcc: x@bad.example"))
        session.commit()
    message = draft(person, made)
    assert message["Subject"] == "Application: Intern Bcc: x@bad.example"
    for part in message.walk():
        assert part["Bcc"] is None and part["Cc"] is None
    [attached] = message.iter_attachments()
    assert attached.get_filename() == "a b Bcc: x.pdf"
    assert attached.get_content_type() == "application/octet-stream"


def test_other_scripts_survive(person):
    set_contact(person, {"first_name": "ആശ", "last_name": "मेनन"})
    resume = store_resume(person, filename="रिज़्यूमे.pdf")
    made = add(person, role="शोध इंटर्न " + "लंबा " * 30, resume_id=str(resume.id))
    message = draft(person, made)
    assert message["Subject"] == f"Application: {made['role']}"
    assert message["From"].addresses[0].display_name == "ആശ मेनन"
    assert "ആശ मेनन" in message.get_body().get_content()
    [attached] = message.iter_attachments()
    assert attached.get_filename() == "रिज़्यूमे.pdf"


@pytest.mark.parametrize(
    "to", ["", "nobody", "a@b.example\r\nBcc: x@bad.example", "a@b.example, c@d.example"]
)
def test_bad_recipients_are_refused(person, to):
    draft(person, add(person), to=to, expect=422)


def test_recipient_in_another_script(person):
    detail = draft(person, add(person), to="ആശ@mail.example", expect=422)
    assert detail == "This email address cannot be used in a draft. Check it."


@pytest.mark.parametrize("damage", ["missing", "changed"])
def test_a_resume_file_that_cannot_be_read(person, damage):
    resume = store_resume(person)
    path = get_settings().resume_dir / resume.storage_name
    if damage == "missing":
        path.unlink()
    else:
        path.write_bytes(b"not encrypted")
    detail = draft(person, add(person, resume_id=str(resume.id)), expect=409)
    assert "Upload it again" in detail


def test_a_resume_name_cannot_leave_the_folder(person, tmp_path):
    settings = get_settings()
    outside = settings.resume_dir.parent / f"outside_{uuid4().hex}"
    outside.write_bytes(Fernet(settings.resume_key.get_secret_value()).encrypt(b"secret"))
    try:
        resume = store_resume(person)
        with person.session() as session:
            session.execute(update(Resume).values(storage_name=f"../{outside.name}"))
            session.commit()
        draft(person, add(person, resume_id=str(resume.id)), expect=409)
    finally:
        outside.unlink()
