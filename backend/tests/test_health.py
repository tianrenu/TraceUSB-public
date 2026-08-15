from fastapi.testclient import TestClient

from app.main import app, create_app


def test_health_returns_ok():
    client = TestClient(app)
    response = client.get("/api/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok", "service": "TraceUSB"}


def test_root_serves_frontend_dist_when_available(tmp_path):
    frontend_dist = tmp_path / "dist"
    frontend_dist.mkdir()
    (frontend_dist / "index.html").write_text(
        "<!doctype html><html><body>TraceUSB frontend</body></html>",
        encoding="utf-8",
    )

    client = TestClient(create_app(frontend_dist=frontend_dist))
    response = client.get("/")

    assert response.status_code == 200
    assert "text/html" in response.headers["content-type"]
    assert "TraceUSB frontend" in response.text
