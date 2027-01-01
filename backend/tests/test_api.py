"""Core API and SPA-serving smoke tests for LabCanvas."""

from fastapi.testclient import TestClient

from app.main import app
from app.api.v1.endpoints import projects as projects_endpoint
from app.services import settings_service

client = TestClient(app)


def test_health_endpoints():
    for path in ("/health", "/api/v1/health"):
        response = client.get(path)
        assert response.status_code == 200
        assert response.json()["status"] == "ok"


def test_spa_deep_links_return_index_html():
    for path in ("/", "/editor", "/editor/example-id", "/gallery", "/settings"):
        response = client.get(path)
        assert response.status_code == 200, path
        assert 'id="root"' in response.text, path
    # Unknown API routes must stay JSON 404s rather than fall back to the SPA.
    api_404 = client.get("/api/v1/this-route-does-not-exist")
    assert api_404.status_code == 404
    assert api_404.headers["content-type"].startswith("application/json")
    # Missing static assets must not be served as HTML.
    asset_404 = client.get("/assets/missing-file.js")
    assert asset_404.status_code == 404


def test_favicon_is_served():
    response = client.get("/favicon.svg")
    assert response.status_code == 200
    assert "<svg" in response.text


def test_project_crud_and_validation(tmp_path, monkeypatch):
    monkeypatch.setattr(projects_endpoint, "PROJECTS_DIR", tmp_path)

    created = client.post("/api/v1/projects", json={"name": "Test figure", "description": "A pipeline"})
    assert created.status_code == 200
    project_id = created.json()["project"]["id"]

    listed = client.get("/api/v1/projects").json()
    assert listed["total"] == 1
    assert listed["projects"][0]["name"] == "Test figure"

    updated = client.put(
        f"/api/v1/projects/{project_id}",
        json={
            "name": "Updated figure",
            "diagram_data": {"mode": "draft", "xml": "<mxfile />", "prompt": "A pipeline"},
            "thumbnail": None,
        },
    )
    assert updated.status_code == 200
    assert updated.json()["project"]["diagram_data"]["xml"] == "<mxfile />"

    fetched = client.get(f"/api/v1/projects/{project_id}").json()["project"]
    assert fetched["name"] == "Updated figure"
    assert fetched["diagram_data"]["mode"] == "draft"

    # Non-UUID ids must be rejected before touching the filesystem.
    assert client.get("/api/v1/projects/not-a-valid-id").status_code == 400

    deleted = client.delete(f"/api/v1/projects/{project_id}")
    assert deleted.status_code == 200
    assert client.get(f"/api/v1/projects/{project_id}").status_code == 404


def test_settings_are_masked_and_never_returned_raw(tmp_path, monkeypatch):
    monkeypatch.setattr(settings_service, "DATA_DIR", tmp_path)
    monkeypatch.setattr(settings_service, "SETTINGS_FILE", tmp_path / "settings.json")

    initial = client.get("/api/v1/settings").json()
    assert initial["api_key_configured"] is False
    assert initial["settings"]["llm_api_key"] == ""

    saved = client.post("/api/v1/settings", json={"llm_api_key": "sk-secret-value-1234"})
    assert saved.status_code == 200
    body = saved.json()
    assert body["api_key_configured"] is True
    assert body["settings"]["llm_api_key"] == "********1234"
    assert "sk-secret-value-1234" not in saved.text

    # Posting the masked placeholder back must not erase the stored key.
    client.post("/api/v1/settings", json={"llm_api_key": "********1234"})
    assert settings_service.load_settings()["llm_api_key"] == "sk-secret-value-1234"

    # The test endpoint reports a helpful error instead of hitting the network.
    cleared = client.post("/api/v1/settings", json={"llm_api_key": ""})
    assert cleared.json()["api_key_configured"] is False
    no_key = client.post("/api/v1/settings/test", json={})
    assert no_key.status_code == 200
    assert no_key.json()["success"] is False
