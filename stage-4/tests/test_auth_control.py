"""Reset, clock and authentication through the HTTP interface."""

from __future__ import annotations

import pytest
from starlette.testclient import TestClient

from app.main import build_app

FIXTURE = {
    "now": "2026-03-01T09:00:00+00:00",
    "users": [
        {"id": "u_ada", "email": "ada@example.com", "password": "correct horse", "display_name": "Ada"},
        {"id": "u_bob", "email": "bob@example.com", "password": "correct horse", "display_name": "Bob"},
    ],
}


@pytest.fixture
def client():
    with TestClient(build_app()) as c:
        assert c.post("/_test/reset", json=FIXTURE).status_code == 204
        yield c


def error_code(response):
    return response.json()["error"]["code"]


def test_health(client):
    response = client.get("/health")
    assert response.status_code == 200 and response.json() == {"status": "ok"}
    assert response.headers["content-type"] == "application/json; charset=utf-8"


def test_unknown_route_is_enveloped(client):
    assert error_code(client.get("/nowhere")) == "not_found"


def test_seeded_user_logs_in_with_fixture_id(client):
    response = client.post("/auth/login", json={"email": "ADA@example.com", "password": "correct horse"})
    assert response.status_code == 200
    assert response.json()["user_id"] == "u_ada" and response.json()["display_name"] == "Ada"
    assert response.json()["token"]


def test_login_failures(client):
    assert error_code(client.post("/auth/login", json={"email": "ada@example.com", "password": "wrong pass"})) \
        == "unauthenticated"
    assert client.post("/auth/login", json={"email": "zed@example.com", "password": "correct horse"}) \
        .status_code == 401
    assert client.post("/auth/login", json={"email": 1, "password": "x"}).status_code == 400
    assert client.post("/auth/login", json={"email": "ada@example.com"}).status_code == 422


def test_signup_and_login(client):
    response = client.post("/auth/signup", json={"email": "cy@example.com", "password": "12345678",
                                                 "display_name": "Cy"})
    assert response.status_code == 201
    user_id = response.json()["user_id"]
    login = client.post("/auth/login", json={"email": "cy@example.com", "password": "12345678"})
    assert login.json()["user_id"] == user_id


@pytest.mark.parametrize(
    ("body", "status", "code"),
    [
        ({"email": "ada@example.com", "password": "12345678", "display_name": "A"}, 409, "email_taken"),
        ({"email": "new@example.com", "password": "1234567", "display_name": "A"}, 422, "validation_failed"),
        ({"email": "newexample.com", "password": "12345678", "display_name": "A"}, 422, "validation_failed"),
        ({"email": "new@example.com", "password": "12345678", "display_name": " "}, 422, "validation_failed"),
        ({"email": "new@example.com", "password": "12345678", "display_name": "x" * 101}, 422, "validation_failed"),
        ({"email": "new@example.com", "password": "12345678"}, 422, "validation_failed"),
        ({"email": "new@example.com", "password": 12345678, "display_name": "A"}, 400, "malformed_request"),
    ],
)
def test_signup_validation(client, body, status, code):
    response = client.post("/auth/signup", json=body)
    assert response.status_code == status and error_code(response) == code


def test_malformed_body(client):
    response = client.post("/auth/signup", content=b"{not json", headers={"content-type": "application/json"})
    assert response.status_code == 400 and error_code(response) == "malformed_request"
    assert client.post("/auth/signup", json=[1]).status_code == 400


def test_reset_replaces_users(client):
    assert client.post("/auth/signup", json={"email": "cy@example.com", "password": "12345678",
                                             "display_name": "Cy"}).status_code == 201
    assert client.post("/_test/reset", json=FIXTURE).status_code == 204
    assert client.post("/auth/login", json={"email": "cy@example.com", "password": "12345678"}).status_code == 401


def test_reset_with_duplicate_emails_changes_nothing(client):
    bad = {"now": "2027-01-01T00:00:00+00:00", "users": [
        {"id": "a", "email": "x@example.com", "password": "pw123456", "display_name": "X"},
        {"id": "b", "email": "X@example.com", "password": "pw123456", "display_name": "Y"}]}
    response = client.post("/_test/reset", json=bad)
    assert response.status_code == 422 and error_code(response) == "validation_failed"
    assert client.post("/auth/login", json={"email": "ada@example.com", "password": "correct horse"}) \
        .status_code == 200
    # the clock did not move either: an earlier time than the bad fixture's is still accepted
    assert client.post("/_test/clock", json={"now": "2026-06-01T00:00:00+00:00"}).status_code == 204


def test_reset_needs_now(client):
    assert client.post("/_test/reset", json={"users": []}).status_code == 422
    assert client.post("/_test/reset", json={"now": 5}).status_code == 400
    assert client.post("/_test/reset", json={"now": "2026-03-01T09:00:00"}).status_code == 422


def test_clock_rules(client):
    assert client.post("/_test/clock", json={"now": "2026-03-01T09:30:00+00:00"}).status_code == 204
    assert client.post("/_test/clock", json={"now": "2026-03-01T09:30:00Z"}).status_code == 204
    earlier = client.post("/_test/clock", json={"now": "2026-03-01T10:00:00+02:00"})
    assert earlier.status_code == 422 and error_code(earlier) == "validation_failed"
    assert client.post("/_test/clock", json={}).status_code == 422
