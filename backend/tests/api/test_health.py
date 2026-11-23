from pathlib import Path

import pytest
from asgi_lifespan import LifespanManager
from httpx import ASGITransport, AsyncClient

from app.core.config import Settings
from app.main import create_app
from tests.api.conftest import BASE_URL

pytestmark = pytest.mark.integration


async def test_liveness(client: AsyncClient) -> None:
    response = await client.get("/api/v1/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


async def test_readiness_checks_database(client: AsyncClient) -> None:
    response = await client.get("/api/v1/health/ready")
    assert response.status_code == 200
    assert response.json() == {"status": "ok", "database": "ok"}


async def test_readiness_reports_unavailable_database(settings: Settings, tmp_path: Path) -> None:
    broken = settings.model_copy(
        update={"database_url": "postgresql+asyncpg://nobody:nope@127.0.0.1:1/none"}
    )
    app = create_app(broken)
    async with (
        LifespanManager(app) as manager,
        AsyncClient(transport=ASGITransport(app=manager.app), base_url=BASE_URL) as http,
    ):
        response = await http.get("/api/v1/health/ready")
    assert response.status_code == 503
    assert response.json()["error"]["code"] == "service_unavailable"
