import os

os.environ["DATABASE_URL"] = os.environ.get(
    "TEST_DATABASE_URL",
    "postgresql+asyncpg://postgres:postgres@localhost:5432/job_tracker_test",
)
os.environ["ENVIRONMENT"] = "test"
os.environ.setdefault("JWT_SECRET_KEY", "test-secret-key-that-is-long-enough-for-hs256")

from collections.abc import AsyncIterator, Callable, Coroutine
from pathlib import Path
from typing import Any

import pytest
from alembic import command
from alembic.config import Config
from httpx import ASGITransport, AsyncClient
from sqlalchemy import text

from app.db.session import engine
from app.main import app

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_PASSWORD = "Password123"

AuthHeaders = dict[str, str]
UserFactory = Callable[..., Coroutine[Any, Any, AuthHeaders]]


@pytest.fixture(scope="session", autouse=True)
def migrated_database() -> None:
    """Builds the schema through Alembic so migrations are exercised on every run."""
    config = Config(str(PROJECT_ROOT / "alembic.ini"))
    config.set_main_option("sqlalchemy.url", os.environ["DATABASE_URL"])
    config.attributes["configure_logger"] = False
    command.downgrade(config, "base")
    command.upgrade(config, "head")


@pytest.fixture(autouse=True)
async def clean_database() -> AsyncIterator[None]:
    yield
    async with engine.begin() as connection:
        await connection.execute(
            text(
                "TRUNCATE application_status_history, application_notes, job_applications, "
                "companies, user_sessions, users CASCADE"
            )
        )


@pytest.fixture
async def client() -> AsyncIterator[AsyncClient]:
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as async_client:
        yield async_client


async def register_user(
    client: AsyncClient, email: str, password: str = DEFAULT_PASSWORD
) -> dict[str, Any]:
    response = await client.post(
        "/api/v1/auth/register", json={"email": email, "password": password}
    )
    assert response.status_code == 201, response.text
    return response.json()


async def login_user(
    client: AsyncClient, email: str, password: str = DEFAULT_PASSWORD
) -> dict[str, Any]:
    response = await client.post("/api/v1/auth/login", json={"email": email, "password": password})
    assert response.status_code == 200, response.text
    return response.json()


def bearer(token: str) -> AuthHeaders:
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture
def create_user(client: AsyncClient) -> UserFactory:
    async def factory(email: str = "user@example.com") -> AuthHeaders:
        await register_user(client, email)
        tokens = await login_user(client, email)
        return bearer(tokens["access_token"])

    return factory


@pytest.fixture
async def auth_headers(create_user: UserFactory) -> AuthHeaders:
    return await create_user("owner@example.com")


@pytest.fixture
async def other_auth_headers(create_user: UserFactory) -> AuthHeaders:
    return await create_user("intruder@example.com")


@pytest.fixture
def create_application(client: AsyncClient, auth_headers: AuthHeaders):
    async def factory(headers: AuthHeaders | None = None, **overrides: Any) -> dict[str, Any]:
        payload: dict[str, Any] = {"company_name": "Acme", "position": "Backend Developer"}
        payload.update(overrides)
        response = await client.post(
            "/api/v1/applications", json=payload, headers=headers or auth_headers
        )
        assert response.status_code == 201, response.text
        return response.json()

    return factory
