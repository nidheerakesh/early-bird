"""The saved details."""

import pytest

from app.models import Profile

FULL = {
    "contact": {
        "first_name": "Asha",
        "last_name": "Example",
        "phone": "+91 00000 00000",
        "email": "asha@mail.example",
        "city": "Kottayam",
        "state": "Kerala",
        "country": "India",
    },
    "batch_year": 2028,
    "branch": "CSE",
    "semester": 5,
    "cpi": 8.25,
    "interests": ["ml", "software"],
    "education": [
        {
            "institution": "Example College",
            "degree": "B.Tech",
            "field": "Computer Science",
            "start_year": 2024,
            "end_year": 2028,
            "score": "8.25",
        }
    ],
    "skills": ["Python", "SQL"],
    "projects": [{"title": "Notes", "description": "A notes app", "link": "https://a.example"}],
    "links": {"linkedin": "", "github": "https://b.example", "portfolio": "", "other": ""},
    "answers": [{"question": "Notice period?", "answer": "None"}],
}


def test_a_new_profile_is_empty(make_person):
    body = make_person("new").client.get("/api/profile").json()
    assert body["batch_year"] is None
    assert body["cpi"] is None
    assert body["skills"] == []
    assert body["contact"]["first_name"] == ""


def test_what_is_saved_comes_back(person, other):
    assert person.client.put("/api/profile", json=FULL).json() == FULL
    assert person.client.get("/api/profile").json() == FULL
    assert other.client.get("/api/profile").json()["contact"]["first_name"] == ""


def test_saving_replaces_everything(person):
    person.client.put("/api/profile", json=FULL)
    body = person.client.put("/api/profile", json={"branch": "", "interests": ["ml", "ml"]}).json()
    assert body["branch"] is None  # Not stated, rather than a branch with no name
    assert body["interests"] == ["ml"]
    assert body["skills"] == []
    assert body["batch_year"] is None


def test_a_missing_row_is_made(person):
    with person.session() as session:
        session.delete(session.get(Profile, person.id))
        session.commit()
    assert person.client.get("/api/profile").json()["skills"] == []
    assert person.client.put("/api/profile", json=FULL).json() == FULL


@pytest.mark.parametrize(
    ("change", "status"),
    [
        ({"cpi": 11}, 422),
        ({"semester": 0}, 422),
        ({"interests": ["cooking"]}, 422),
        ({"unknown": 1}, 422),
        ({"skills": ["a\x00b"]}, 400),
        ({"answers": [{"question": "Q", "answer": "a\x00"}]}, 400),
    ],
)
def test_values_that_cannot_be_right_are_refused(person, change, status):
    person.client.put("/api/profile", json=FULL)
    assert person.client.put("/api/profile", json=FULL | change).status_code == status
    assert person.client.get("/api/profile").json() == FULL
