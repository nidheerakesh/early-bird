"""The CSV template and import."""

import csv
import io

import pytest
from test_tracking import add, edit, everything, history

HEADER = "organisation,role,kind,link,status,applied_on,deadline,notes\n"


def load(person, text, expect=200):
    content = text.encode() if isinstance(text, str) else text
    response = person.client.post(
        "/api/applications/import", files={"file": ("mine.csv", content, "text/csv")}
    )
    assert response.status_code == expect, response.text
    return response.json()


def counts(result):
    return result["added"], result["already_there"], len(result["problems"])


def test_template(person):
    response = person.client.get("/api/applications/import-template")
    assert response.headers["content-type"] == "text/csv; charset=utf-8"
    assert "attachment" in response.headers["content-disposition"]
    rows = list(csv.reader(io.StringIO(response.content.decode("utf-8-sig"))))
    assert rows[0] == HEADER.strip().split(",")
    assert len(rows) == 3
    assert all(row[0].startswith("(Example)") for row in rows[1:])
    # Importing it untouched adds nothing, and a row added under the examples is imported.
    assert counts(load(person, response.content)) == (0, 0, 0)
    assert counts(load(person, response.content + b"Acme,Intern,,,,,,\r\n")) == (1, 0, 0)


def test_import_and_import_again(person):
    text = HEADER + (
        "Acme,Intern,job,https://acme.example/1,Applied,2027-01-05,31/01/2027,Hello\n"
        "Beta,ML intern,,,No response,5/1/2027,,\n"
        "Club,Hack,event,,Not selected,,05-01-2027,\n"
    )
    assert load(person, text) == {"added": 3, "already_there": 0, "problems": []}
    assert load(person, text) == {"added": 0, "already_there": 3, "problems": []}
    acme, beta, club = sorted(everything(person), key=lambda a: a["organisation"])
    assert (acme["applied_on"], acme["deadline"]) == ("2027-01-05", "2027-01-31")
    assert (acme["link"], acme["notes"]) == ("https://acme.example/1", "Hello")
    assert (beta["status"], beta["applied_on"]) == ("no_response", "2027-01-05")
    assert (club["kind"], club["status"], club["deadline"]) == (
        "event",
        "not_selected",
        "2027-01-05",
    )
    detail = person.client.get(f"/api/applications/{acme['id']}").json()
    assert history(detail) == [(None, "applied", "csv")]


def test_importing_again_after_edits_adds_nothing(person):
    text = HEADER + "Acme,Intern,,https://acme.example/1,Applied,,,\n"
    load(person, text)
    [made] = everything(person)
    assert made["applied_on"] is None  # Not known, so not today
    edit(person, made, role="Another name", status="offer")
    assert counts(load(person, text)) == (0, 1, 0)
    # The same row with other spacing, case and link spelling is the same row.
    again = HEADER + " ACME ,intern,job,http://www.acme.example/1/,applied,,,\n"
    assert counts(load(person, again)) == (0, 1, 0)
    assert everything(person)[0]["status"] == "offer"


def test_rows_already_tracked_by_hand_are_skipped(person):
    add(person, organisation="Acme", role="Intern", link="https://acme.example/1")
    text = HEADER + (
        "acme,INTERN,,https://acme.example/1?utm_source=x,Interview,,,\n"
        "Acme,Intern,,https://acme.example/2,,,,\n"
    )
    assert counts(load(person, text)) == (1, 1, 0)


def test_rows_repeated_in_one_file(person):
    text = HEADER + "Acme,Intern,,,,,,\nAcme,Intern,,,,,,\nAcme,Intern,,,Applied,2026-01-01,,\n"
    # An exact copy counts once. The same role in another year is another application.
    assert counts(load(person, text)) == (2, 1, 0)
    assert counts(load(person, text)) == (0, 3, 0)


def test_two_people_can_import_the_same_file(person, other):
    text = HEADER + "Acme,Intern,,,,,,\n"
    assert counts(load(person, text)) == counts(load(other, text)) == (1, 0, 0)


@pytest.mark.parametrize("encoding", ["utf-8", "utf-8-sig"])
def test_semicolons_byte_order_mark_and_friendly_headings(person, encoding):
    text = (
        "Company Name;Job Title;Date applied;Last date;Colour;URL\r\n"
        "Café, Ltd;Intern;03/04/2027;;blue;https://cafe.example/1\r\n"
    )
    assert counts(load(person, text.encode(encoding))) == (1, 0, 0)
    [made] = everything(person)
    assert made["organisation"] == "Café, Ltd"
    assert (made["applied_on"], made["status"]) == ("2027-04-03", "applied")


def test_kind_follows_a_stage_only_events_have(person):
    load(person, "organisation,role,status\nClub,Hack,Registered\nClub,Quiz,Saved\n")
    assert {a["role"]: a["kind"] for a in everything(person)} == {"Hack": "event", "Quiz": "job"}


def test_problems_name_the_row_and_good_rows_are_added(person):
    text = HEADER + (
        "Good,Intern,,,,,,\n"  # 2
        ",Intern,,,,,,\n"  # 3
        "\n"  # 4
        "Acme,,,,,,,\n"  # 5
        "Acme,A,,,Thinking,,,\n"  # 6
        "Acme,B,job,,Registered,,,\n"  # 7
        "Acme,C,,,Applied,13/25/2027,,\n"  # 8
        "Acme,D,,,,,31/02/2027,\n"  # 9
        "Acme,E,,javascript:alert(1),,,,\n"  # 10
        "Acme,F,party,,,,,\n"  # 11
        f"{'x' * 201},G,,,,,,\n"  # 12
        'Acme,"H" x,,,,,,\n'  # 13
        "Also good,Intern\n"  # 14
    )
    result = load(person, text)
    assert result["added"] == 2
    problems = {p["row"]: p["message"] for p in result["problems"]}
    assert list(problems) == [3, 5, 6, 7, 8, 9, 10, 11, 12, 13]
    assert problems[3] == "The organisation is missing."
    assert "No response" in problems[6]
    assert "is not a stage of" in problems[7]
    assert '"13/25/2027"' in problems[8]
    assert "quotation mark" in problems[13]
    assert counts(load(person, text)) == (0, 2, 10)


def test_an_unclosed_quotation_mark_is_reported(person):
    result = load(person, HEADER + 'Acme,Intern,,,,,,\nBeta,Intern,,,,,,"oops\nGamma,Intern\n')
    assert result["added"] == 1
    assert [p["row"] for p in result["problems"]] == [3]


def test_a_note_may_span_lines_and_look_like_a_formula(person):
    text = HEADER + '=Acme,+Intern,,,,,,"-one\n@two, three"\nBeta,,,,,,,\n'
    result = load(person, text)
    assert [p["row"] for p in result["problems"]] == [3]
    [made] = everything(person)
    assert (made["organisation"], made["role"]) == ("=Acme", "+Intern")
    assert made["notes"] == "-one\n@two, three"


@pytest.mark.parametrize(
    ("content", "status", "words"),
    [
        (b"", 422, "empty"),
        (b"\xef\xbb\xbf \n", 422, "empty"),
        ("organisation,role\nCafé,x".encode("latin-1"), 422, "CSV UTF-8"),
        (b"PK\x03\x04\xff\xfe\x00\x9c", 422, "CSV UTF-8"),
        (b"name,place\na,b\n", 422, "template"),
        (b"Acme,Intern\n", 422, "template"),
        (b"company,organisation,role\na,b,c\n", 422, "Two columns"),
        (b"organisation,role\n" + b"a,b\n" * 2001, 422, "2,000"),
        (b"organisation,role\n" + b"a" * (1024 * 1024), 413, "1 MB"),
    ],
)
def test_files_that_cannot_be_imported(person, content, status, words):
    detail = load(person, content, expect=status)["detail"]
    assert words in detail
    assert everything(person) == []


def test_two_thousand_rows_are_fine(person):
    text = "organisation,role\n" + "".join(f"Acme,Intern {n}\n" for n in range(2000))
    assert counts(load(person, text)) == (2000, 0, 0)
    assert counts(load(person, text)) == (0, 2000, 0)
