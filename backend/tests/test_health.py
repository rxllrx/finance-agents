from fastapi.testclient import TestClient

from app.main import app

# Sends test requests to app in this process, without starting Uvicorn first.
client = TestClient(app)


def test_health():
    """Checks that /health returns a success status code and the agreed JSON content."""
    response = client.get("/health")

    # Check separately that the request succeeded and that the returned data is correct.
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}
