from datetime import datetime

import pytest

from app import clock, worker
from app.main import app


def test_health(client):
    body = client.get("/api/health").json()
    assert body["allowed_email_domain"] == "college.example"


def test_every_route_but_the_open_ones_needs_a_token(client):
    open_paths = {"/api/health", "/api/privacy"}
    for path, methods in app.openapi()["paths"].items():
        if path in open_paths or path.startswith("/api/auth/"):
            continue
        for method in methods:
            url = path.replace("{", "").replace("}", "")
            assert client.request(method, url).status_code == 401, (method, path)


def test_admin_routes_refuse_students(person):
    for path, methods in app.openapi()["paths"].items():
        if path.startswith("/api/admin/"):
            for method in methods:
                url = path
                for part in ("opening_id", "source_id", "suggestion_id", "user_id"):
                    url = url.replace(f"{{{part}}}", str(person.id))
                assert person.client.request(method, url).status_code in (403, 422), (method, path)


@pytest.mark.parametrize(("hour", "minute", "due"), [(6, 59, False), (7, 0, True), (23, 0, True)])
def test_daily_run_is_due_from_seven(database, hour, minute, due):
    current = datetime(2027, 1, 5, hour, minute, tzinfo=clock.IST)
    assert (worker.daily_due(current) is not None) is due


def test_daily_run_happens_once_a_day(database):
    current = datetime(2027, 1, 5, 9, 0, tzinfo=clock.IST)
    worker.set_state(worker.DAILY, {"date": "2027-01-05", "starts": 1, "finished": True})
    assert worker.daily_due(current) is None
    worker.set_state(worker.DAILY, {"date": "2027-01-04"})
    assert worker.daily_due(current) is not None
