from fastapi.testclient import TestClient
from pydantic import SecretStr

from receptionist.api.app import create_app
from receptionist.config import Settings


def test_health_returns_ok() -> None:
    settings = Settings(app_env="test", database_url=SecretStr("postgresql://unused"))

    response = TestClient(create_app(settings)).get("/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}
