from datetime import timedelta

import jwt
import pytest
from httpx import AsyncClient

from app.core.config import get_settings
from app.core.security import utcnow
from tests.conftest import DEFAULT_PASSWORD, bearer, login_user, register_user

REGISTER_URL = "/api/v1/auth/register"
LOGIN_URL = "/api/v1/auth/login"
REFRESH_URL = "/api/v1/auth/refresh"
LOGOUT_URL = "/api/v1/auth/logout"
ME_URL = "/api/v1/users/me"


async def test_register_returns_created_user(client: AsyncClient) -> None:
    response = await client.post(
        REGISTER_URL,
        json={"email": "Kira@Example.com", "password": DEFAULT_PASSWORD, "full_name": "Kira"},
    )

    assert response.status_code == 201
    body = response.json()
    assert body["email"] == "kira@example.com"
    assert body["full_name"] == "Kira"
    assert body["is_active"] is True
    assert "password" not in body
    assert "hashed_password" not in body


async def test_register_rejects_duplicate_email_case_insensitively(client: AsyncClient) -> None:
    await register_user(client, "kira@example.com")

    response = await client.post(
        REGISTER_URL, json={"email": "KIRA@example.com", "password": DEFAULT_PASSWORD}
    )

    assert response.status_code == 409
    assert response.json()["error"]["code"] == "conflict"


@pytest.mark.parametrize(
    ("payload", "field"),
    [
        ({"email": "not-an-email", "password": DEFAULT_PASSWORD}, "body.email"),
        ({"email": "a@example.com", "password": "short1"}, "body.password"),
        ({"email": "a@example.com", "password": "onlyletters"}, "body.password"),
        ({"email": "a@example.com", "password": "12345678"}, "body.password"),
        ({"email": "a@example.com"}, "body.password"),
        ({"email": "a@example.com", "password": DEFAULT_PASSWORD, "role": "admin"}, "body.role"),
    ],
)
async def test_register_validation_errors(
    client: AsyncClient, payload: dict[str, str], field: str
) -> None:
    response = await client.post(REGISTER_URL, json=payload)

    assert response.status_code == 422
    error = response.json()["error"]
    assert error["code"] == "validation_error"
    assert field in [detail["field"] for detail in error["details"]]


async def test_login_returns_token_pair(client: AsyncClient) -> None:
    await register_user(client, "kira@example.com")

    tokens = await login_user(client, "KIRA@example.com")

    assert tokens["token_type"] == "bearer"
    assert tokens["expires_in"] == get_settings().access_token_expire_minutes * 60
    assert tokens["access_token"] != tokens["refresh_token"]


@pytest.mark.parametrize(
    ("email", "password"),
    [("kira@example.com", "WrongPassword1"), ("nobody@example.com", DEFAULT_PASSWORD)],
)
async def test_login_rejects_invalid_credentials(
    client: AsyncClient, email: str, password: str
) -> None:
    await register_user(client, "kira@example.com")

    response = await client.post(LOGIN_URL, json={"email": email, "password": password})

    assert response.status_code == 401
    assert response.headers["www-authenticate"] == "Bearer"
    assert response.json()["error"]["message"] == "Incorrect email or password"


async def test_protected_endpoint_requires_token(client: AsyncClient) -> None:
    response = await client.get(ME_URL)

    assert response.status_code == 401
    assert response.json()["error"]["code"] == "unauthorized"


@pytest.mark.parametrize("token", ["garbage", "a.b.c"])
async def test_protected_endpoint_rejects_malformed_token(client: AsyncClient, token: str) -> None:
    response = await client.get(ME_URL, headers=bearer(token))

    assert response.status_code == 401


async def test_protected_endpoint_rejects_expired_token(client: AsyncClient) -> None:
    await register_user(client, "kira@example.com")
    tokens = await login_user(client, "kira@example.com")
    settings = get_settings()
    claims = jwt.decode(
        tokens["access_token"],
        settings.jwt_secret_key.get_secret_value(),
        algorithms=[settings.jwt_algorithm],
    )
    claims["exp"] = utcnow() - timedelta(minutes=1)
    expired = jwt.encode(
        claims, settings.jwt_secret_key.get_secret_value(), algorithm=settings.jwt_algorithm
    )

    response = await client.get(ME_URL, headers=bearer(expired))

    assert response.status_code == 401
    assert response.json()["error"]["message"] == "Token has expired"


async def test_token_signed_with_other_key_is_rejected(client: AsyncClient) -> None:
    await register_user(client, "kira@example.com")
    tokens = await login_user(client, "kira@example.com")
    claims = jwt.decode(tokens["access_token"], options={"verify_signature": False})
    forged = jwt.encode(claims, "another-secret-key-that-is-long-enough!!", algorithm="HS256")

    response = await client.get(ME_URL, headers=bearer(forged))

    assert response.status_code == 401


async def test_refresh_token_cannot_be_used_as_access_token(client: AsyncClient) -> None:
    await register_user(client, "kira@example.com")
    tokens = await login_user(client, "kira@example.com")

    response = await client.get(ME_URL, headers=bearer(tokens["refresh_token"]))

    assert response.status_code == 401
    assert response.json()["error"]["message"] == "Invalid token type"


async def test_me_returns_current_user(client: AsyncClient) -> None:
    await register_user(client, "kira@example.com")
    tokens = await login_user(client, "kira@example.com")

    response = await client.get(ME_URL, headers=bearer(tokens["access_token"]))

    assert response.status_code == 200
    assert response.json()["email"] == "kira@example.com"


async def test_update_me_changes_full_name(client: AsyncClient, auth_headers) -> None:
    response = await client.patch(ME_URL, json={"full_name": "Kira S."}, headers=auth_headers)

    assert response.status_code == 200
    assert response.json()["full_name"] == "Kira S."


async def test_refresh_rotates_tokens(client: AsyncClient) -> None:
    await register_user(client, "kira@example.com")
    tokens = await login_user(client, "kira@example.com")

    response = await client.post(REFRESH_URL, json={"refresh_token": tokens["refresh_token"]})

    assert response.status_code == 200
    new_tokens = response.json()
    assert new_tokens["refresh_token"] != tokens["refresh_token"]
    me = await client.get(ME_URL, headers=bearer(new_tokens["access_token"]))
    assert me.status_code == 200


async def test_refresh_token_reuse_revokes_session(client: AsyncClient) -> None:
    await register_user(client, "kira@example.com")
    tokens = await login_user(client, "kira@example.com")
    rotated = (
        await client.post(REFRESH_URL, json={"refresh_token": tokens["refresh_token"]})
    ).json()

    reuse = await client.post(REFRESH_URL, json={"refresh_token": tokens["refresh_token"]})

    assert reuse.status_code == 401
    assert reuse.json()["error"]["message"] == "Refresh token has already been used"
    after_reuse = await client.post(REFRESH_URL, json={"refresh_token": rotated["refresh_token"]})
    assert after_reuse.status_code == 401
    me = await client.get(ME_URL, headers=bearer(rotated["access_token"]))
    assert me.status_code == 401


async def test_access_token_cannot_be_used_for_refresh(client: AsyncClient) -> None:
    await register_user(client, "kira@example.com")
    tokens = await login_user(client, "kira@example.com")

    response = await client.post(REFRESH_URL, json={"refresh_token": tokens["access_token"]})

    assert response.status_code == 401


async def test_logout_revokes_access_and_refresh_tokens(client: AsyncClient) -> None:
    await register_user(client, "kira@example.com")
    tokens = await login_user(client, "kira@example.com")
    headers = bearer(tokens["access_token"])

    response = await client.post(LOGOUT_URL, headers=headers)

    assert response.status_code == 204
    assert (await client.get(ME_URL, headers=headers)).status_code == 401
    refresh = await client.post(REFRESH_URL, json={"refresh_token": tokens["refresh_token"]})
    assert refresh.status_code == 401


async def test_logout_keeps_other_sessions_active(client: AsyncClient) -> None:
    await register_user(client, "kira@example.com")
    laptop = await login_user(client, "kira@example.com")
    phone = await login_user(client, "kira@example.com")

    await client.post(LOGOUT_URL, headers=bearer(laptop["access_token"]))

    assert (await client.get(ME_URL, headers=bearer(phone["access_token"]))).status_code == 200


async def test_logout_all_revokes_every_session(client: AsyncClient) -> None:
    await register_user(client, "kira@example.com")
    laptop = await login_user(client, "kira@example.com")
    phone = await login_user(client, "kira@example.com")

    response = await client.post("/api/v1/auth/logout-all", headers=bearer(laptop["access_token"]))

    assert response.status_code == 204
    assert (await client.get(ME_URL, headers=bearer(laptop["access_token"]))).status_code == 401
    assert (await client.get(ME_URL, headers=bearer(phone["access_token"]))).status_code == 401
