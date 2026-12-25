"""Resumes: what is accepted, how it is kept, and who can read it."""

import io
import stat
import struct
import zipfile

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import select

from app import security
from app.accounts import resumes
from app.config import get_settings
from app.db import system_session
from app.main import app
from app.models import Application, AuthSession, Resume

PDF = b"%PDF-1.7\nA made-up resume for Asha Example\n%%EOF"
DOC = resumes._OLE_START + b"\x00" * 600 + "WordDocument".encode("utf-16-le") + b"\x00" * 100
DOCX_TYPE = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"


def make_zip(names=("[Content_Types].xml", "word/document.xml"), content="<w/>") -> bytes:
    target = io.BytesIO()
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as archive:
        for name in names:
            archive.writestr(name, content)
    return target.getvalue()


DOCX = make_zip()


def upload(person, name="cv.pdf", data=PDF, label="Main", content_type="text/html"):
    return person.client.post(
        "/api/resumes", files={"file": (name, data, content_type)}, data={"label": label}
    )


def listed(person) -> list[dict]:
    return person.client.get("/api/resumes").json()


def stored_files() -> list:
    folder = get_settings().resume_dir
    return list(folder.iterdir()) if folder.exists() else []


@pytest.fixture(autouse=True)
def own_folder(tmp_path, monkeypatch):
    monkeypatch.setattr(get_settings(), "resume_dir", tmp_path / "kept" / "resumes")


@pytest.mark.parametrize(
    ("name", "data", "content_type"),
    [
        ("cv.pdf", PDF, "application/pdf"),
        ("CV.PDF", PDF, "application/pdf"),
        ("cv.doc", DOC, "application/msword"),
        ("cv.docx", DOCX, DOCX_TYPE),
    ],
)
def test_accepted_types_come_back_unchanged(person, name, data, content_type):
    answer = upload(person, name, data)
    assert answer.status_code == 201
    body = answer.json()
    assert (body["filename"], body["content_type"]) == (
        name.lower().replace("cv", name[:2]),
        content_type,
    )
    assert body["size"] == len(data)
    file = person.client.get(f"/api/resumes/{body['id']}/file")
    assert file.content == data
    assert file.headers["content-type"] == content_type
    assert file.headers["x-content-type-options"] == "nosniff"
    assert file.headers["content-disposition"].startswith("attachment;")


@pytest.mark.parametrize(
    ("name", "data"),
    [
        ("cv.pdf", b"<html>not a pdf</html>"),
        ("cv.pdf", DOCX),
        ("cv.docx", PDF),
        ("cv.docx", make_zip(["word/document.xml"])),
        ("cv.docx", make_zip(["xl/workbook.xml", "[Content_Types].xml"])),
        ("cv.docx", b"PK\x03\x04 broken"),
        ("cv.docx", DOCX[:-10]),
        ("cv.doc", resumes._OLE_START + b"\x00" * 600),  # Another old Office file
        ("cv.exe", b"MZ" + PDF),
        ("cv.pdf.html", PDF),
        ("cv", PDF),
        ("cv.pdf", b""),
    ],
)
def test_other_files_are_refused(person, name, data):
    assert upload(person, name, data).status_code == 400
    assert listed(person) == []
    assert stored_files() == []


def test_zip_that_unpacks_to_something_huge_is_refused(person):
    data = make_zip(("[Content_Types].xml", "word/document.xml"), "0" * (60 * 1024 * 1024))
    assert len(data) < 200_000
    assert upload(person, "cv.docx", data).status_code == 400


def test_zip_with_a_huge_list_of_files_is_not_opened(person, monkeypatch):
    names = ["[Content_Types].xml", "word/document.xml", *(f"{n:06d}" for n in range(6000))]
    data = make_zip(names, "")

    def fail(*args):
        raise AssertionError("opened")

    monkeypatch.setattr(resumes.zipfile, "ZipFile", fail)
    assert upload(person, "cv.docx", data).status_code == 400
    # A zip64 record can state a different size from the one checked.
    end = DOCX.rfind(b"PK\x05\x06")
    zip64 = DOCX[:end] + b"PK\x06\x07" + struct.pack("<LQL", 0, 0, 1) + DOCX[end:]
    assert upload(person, "cv.docx", zip64).status_code == 400


def test_size_limit(person, monkeypatch):
    monkeypatch.setattr(get_settings(), "resume_max_bytes", 2048)
    assert upload(person, data=PDF.ljust(2048)).status_code == 201
    answer = upload(person, data=PDF.ljust(2049))
    assert answer.status_code == 413
    assert "2 KB" in answer.json()["detail"]


def test_a_far_too_large_upload_is_cut_off_before_it_is_read(person, monkeypatch):
    monkeypatch.setattr(resumes, "add", lambda *a: pytest.fail("reached the route"))
    monkeypatch.setattr(get_settings(), "resume_max_bytes", 2048)
    answer = upload(person, data=PDF.ljust(2 * 1024 * 1024))
    assert answer.status_code == 413
    assert "smaller file" in answer.json()["detail"]


def test_files_are_encrypted_under_a_name_that_says_nothing(person):
    upload(person, "asha-example.pdf")
    [file] = stored_files()
    assert b"Asha" not in file.read_bytes()
    assert "asha" not in file.name
    assert stat.S_IMODE(file.stat().st_mode) == 0o600
    assert stat.S_IMODE(file.parent.stat().st_mode) == 0o700


@pytest.mark.parametrize(
    ("sent", "kept"),
    [
        ("../../etc/cv.pdf", "cv.pdf"),
        ("C:\\Users\\asha\\My CV.pdf", "My CV.pdf"),
        ('a"; filename="b.pdf', "a; filename=b.pdf"),
        ("cv\r\nX-Header: 1.pdf", "cvX-Header 1.pdf"),
        ("cv\u202efdp.pdf", "cvfdp.pdf"),
        (".pdf", "resume.pdf"),
        ("...pdf", "resume.pdf"),
        ("x" * 300 + ".pdf", "x" * 100 + ".pdf"),
        ("आशा.pdf", "आशा.pdf"),
    ],
)
def test_file_names_are_made_safe(sent, kept):
    assert resumes.safe_filename(sent) == kept
    header = resumes.disposition(kept)
    assert header.isascii()
    assert header.count('"') == 2
    assert "\r" not in header and "\n" not in header


def test_file_name_with_other_letters_downloads(person):
    resume = upload(person, "आशा.pdf").json()
    header = person.client.get(f"/api/resumes/{resume['id']}/file").headers["content-disposition"]
    assert "filename*=UTF-8''%E0%A4%86" in header


def test_exactly_one_default(person):
    first, second, third = (upload(person, label=name).json() for name in ("A", "B", "C"))
    assert [first["is_default"], second["is_default"], third["is_default"]] == [True, False, False]

    path = f"/api/resumes/{second['id']}"
    assert person.client.patch(path, json={"is_default": True}).json()["is_default"] is True
    assert [r["label"] for r in listed(person) if r["is_default"]] == ["B"]
    assert person.client.patch(path, json={"is_default": False}).status_code == 400
    assert [r["label"] for r in listed(person) if r["is_default"]] == ["B"]

    assert person.client.delete(path).status_code == 204
    assert [r["label"] for r in listed(person) if r["is_default"]] == ["C"]
    person.client.delete(f"/api/resumes/{first['id']}")
    person.client.delete(f"/api/resumes/{third['id']}")
    assert listed(person) == []
    assert upload(person).json()["is_default"] is True


def test_label_is_changed_and_falls_back_to_the_file_name(person):
    resume = upload(person, "data roles.pdf", label="  ").json()
    assert resume["label"] == "data roles"
    path = f"/api/resumes/{resume['id']}"
    assert person.client.patch(path, json={"label": " ML roles "}).json()["label"] == "ML roles"
    assert person.client.patch(path, json={"label": "a\x00b"}).status_code == 400
    assert person.client.patch(path, json={"label": " "}).status_code == 422


def test_ten_resumes_at_most(person, other):
    for _ in range(10):
        assert upload(person).status_code == 201
    answer = upload(person)
    assert answer.status_code == 409
    assert "Delete one" in answer.json()["detail"]
    assert len(stored_files()) == 10
    assert upload(other).status_code == 201


def test_deleting_removes_the_file_and_keeps_the_application(person):
    resume = upload(person).json()
    with person.session() as session:
        session.add(
            Application(
                user_id=person.id, organisation="Example", role="Intern", resume_id=resume["id"]
            )
        )
        session.commit()
    assert person.client.delete(f"/api/resumes/{resume['id']}").status_code == 204
    assert stored_files() == []
    with person.session() as session:
        assert session.scalar(select(Application)).resume_id is None
    assert person.client.delete(f"/api/resumes/{resume['id']}").status_code == 404


def test_nobody_else_can_reach_a_resume(person, other, admin):
    path = f"/api/resumes/{upload(person).json()['id']}"
    for stranger in (other, admin):
        assert listed(stranger) == []
        assert stranger.client.get(f"{path}/file").status_code == 404
        assert stranger.client.patch(path, json={"label": "x"}).status_code == 404
        assert stranger.client.delete(path).status_code == 404
    assert person.client.get(f"{path}/file").content == PDF


def test_the_extension_reads_resumes_but_cannot_change_them(person):
    resume = upload(person).json()
    token = security.new_token()
    with system_session() as session:
        row = session.scalar(select(AuthSession).where(AuthSession.user_id == person.id))
        session.add(
            AuthSession(
                user_id=person.id,
                token_hash=security.digest(token),
                client="extension",
                expires_at=row.expires_at,
            )
        )
        session.commit()
    extension = TestClient(app, headers={"Authorization": f"Bearer {token}"})
    assert extension.get("/api/resumes").json() == [resume]
    assert extension.get(f"/api/resumes/{resume['id']}/file").content == PDF
    assert extension.delete(f"/api/resumes/{resume['id']}").status_code == 403


def test_a_lost_or_damaged_file_is_explained(person):
    resume = upload(person).json()
    [file] = stored_files()
    file.write_bytes(b"damaged")
    answer = person.client.get(f"/api/resumes/{resume['id']}/file")
    assert answer.status_code == 404
    assert "Upload it again" in answer.json()["detail"]
    file.unlink()
    assert person.client.get(f"/api/resumes/{resume['id']}/file").status_code == 404
    assert person.client.delete(f"/api/resumes/{resume['id']}").status_code == 204


def test_server_without_a_key_says_so(person, monkeypatch):
    monkeypatch.setattr(get_settings(), "resume_key", SecretStr(""))
    answer = upload(person)
    assert answer.status_code == 503
    assert "Tell your admin" in answer.json()["detail"]
    assert stored_files() == []


def test_no_file_is_left_when_the_row_cannot_be_saved(person, monkeypatch):
    def fail(*args):
        raise RuntimeError

    monkeypatch.setattr(resumes, "lock_user", fail)
    with pytest.raises(RuntimeError):
        upload(person)
    assert stored_files() == []
    with person.session() as session:
        assert session.scalars(select(Resume)).all() == []
