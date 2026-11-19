"""Screen routes and content negotiation (stage-2.md "Screens", D-49)."""

from __future__ import annotations

from pathlib import Path

import pytest
from starlette.testclient import TestClient

from app.main import build_app
from tests.test_dossiers_api import ScriptedResearcher

HTML = {"Accept": "text/html,application/xhtml+xml,*/*;q=0.8"}
APP_JS = (Path(__file__).parent.parent / "app" / "static" / "app.js").read_text(encoding="utf-8")


@pytest.fixture
def client():
    with TestClient(build_app(ScriptedResearcher())) as c:
        yield c


@pytest.mark.parametrize("path", ["/", "/signup", "/login", "/contested", "/dossiers/acme.test/evidence",
                                  "/dossiers/WWW.Acme.TEST./evidence"])
def test_browser_routes_answer_the_app(client, path):
    response = client.get(path, headers=HTML)
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/html")
    assert '<script src="/assets/app.js">' in response.text


def test_dossier_route_is_shared_by_accept_header(client):
    assert client.get("/dossiers/acme.test", headers=HTML).headers["content-type"].startswith("text/html")
    api = client.get("/dossiers/acme.test")
    assert api.status_code == 401 and api.json()["error"]["code"] == "unauthenticated"
    assert client.get("/dossiers/acme.test", headers={"Accept": "application/json"}).status_code == 401


def test_assets(client):
    assert client.get("/assets/app.js").headers["content-type"].startswith("text/javascript")
    assert client.get("/assets/app.css").headers["content-type"].startswith("text/css")
    missing = client.get("/assets/secret.py")
    assert missing.status_code == 404 and missing.json()["error"]["code"] == "not_found"


def test_api_routes_unchanged(client):
    assert client.post("/", json={}).status_code == 405
    assert client.get("/dossiers/acme.test/refresh").status_code == 405


@pytest.mark.parametrize("testid", [
    "signup-submit", "login-submit", "auth-error", "current-user", "logout-button", "research-domain", "research-submit",
    "research-error", "research-uncertain", "dossier-search", "dossier-list", "dossier-item-", "empty-dossiers",
    "dossier-domain", "dossier-state", "dossier-spent", "dossier-researched-at", "field-", "field-value-",
    "field-contested-", "field-citations-", "citation-", "dossier-evidence-link", "dossier-refresh", "refresh-error",
    "refresh-uncertain", "dossier-reload", "dossier-not-found", "evidence-", "candidate-", "evidence-empty-",
    "contested-list", "contested-item-", "empty-contested",
])
def test_every_test_id_is_rendered(testid):
    assert f'"{testid}' in APP_JS or f"`{testid}" in APP_JS


def test_auth_inputs_take_their_screen_prefix():
    # auth-email -> signup-email / login-email, and so on for password and display name
    assert 'testid: id.replace("auth-", mode + "-")' in APP_JS
    assert all(f'"auth-{name}"' in APP_JS for name in ("email", "password", "display-name"))
