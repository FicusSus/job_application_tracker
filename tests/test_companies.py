import uuid

import pytest
from httpx import AsyncClient

URL = "/api/v1/companies"


async def create_company(client: AsyncClient, headers, **payload) -> dict:
    response = await client.post(URL, json={"name": "Acme", **payload}, headers=headers)
    assert response.status_code == 201, response.text
    return response.json()


async def test_create_company(client: AsyncClient, auth_headers) -> None:
    response = await client.post(
        URL,
        json={
            "name": "  Accenture  ",
            "website": "https://accenture.com",
            "industry": "Consulting",
            "location": "Riga",
        },
        headers=auth_headers,
    )

    assert response.status_code == 201
    body = response.json()
    assert body["name"] == "Accenture"
    assert body["website"] == "https://accenture.com/"
    assert body["industry"] == "Consulting"


@pytest.mark.parametrize("duplicate", ["acme", "ACME", "  Acme  "])
async def test_duplicate_company_name_is_rejected(
    client: AsyncClient, auth_headers, duplicate: str
) -> None:
    await create_company(client, auth_headers, name="Acme")

    response = await client.post(URL, json={"name": duplicate}, headers=auth_headers)

    assert response.status_code == 409


async def test_same_company_name_allowed_for_different_users(
    client: AsyncClient, auth_headers, other_auth_headers
) -> None:
    await create_company(client, auth_headers, name="Acme")

    response = await client.post(URL, json={"name": "Acme"}, headers=other_auth_headers)

    assert response.status_code == 201


@pytest.mark.parametrize(
    "payload",
    [{"name": ""}, {"name": "   "}, {"name": "x" * 256}, {"name": "Acme", "website": "not a url"}],
)
async def test_create_company_validation(client: AsyncClient, auth_headers, payload) -> None:
    response = await client.post(URL, json=payload, headers=auth_headers)

    assert response.status_code == 422


async def test_get_update_delete_company(client: AsyncClient, auth_headers) -> None:
    company = await create_company(client, auth_headers, name="Acme")
    company_url = f"{URL}/{company['id']}"

    fetched = await client.get(company_url, headers=auth_headers)
    assert fetched.status_code == 200
    assert fetched.json()["name"] == "Acme"

    updated = await client.patch(
        company_url, json={"name": "Acme Corp", "industry": None}, headers=auth_headers
    )
    assert updated.status_code == 200
    assert updated.json()["name"] == "Acme Corp"
    assert updated.json()["industry"] is None

    deleted = await client.delete(company_url, headers=auth_headers)
    assert deleted.status_code == 204
    assert (await client.get(company_url, headers=auth_headers)).status_code == 404


async def test_rename_to_existing_company_conflicts(client: AsyncClient, auth_headers) -> None:
    await create_company(client, auth_headers, name="Acme")
    other = await create_company(client, auth_headers, name="Globex")

    response = await client.patch(
        f"{URL}/{other['id']}", json={"name": "acme"}, headers=auth_headers
    )

    assert response.status_code == 409


async def test_company_name_cannot_be_null(client: AsyncClient, auth_headers) -> None:
    company = await create_company(client, auth_headers)

    response = await client.patch(
        f"{URL}/{company['id']}", json={"name": None}, headers=auth_headers
    )

    assert response.status_code == 422


async def test_company_with_applications_cannot_be_deleted(
    client: AsyncClient, auth_headers, create_application
) -> None:
    application = await create_application(company_name="Acme")

    response = await client.delete(f"{URL}/{application['company']['id']}", headers=auth_headers)

    assert response.status_code == 409


async def test_list_companies_with_search_and_pagination(client: AsyncClient, auth_headers) -> None:
    for name in ("Accenture", "Acme", "Bolt", "Wise"):
        await create_company(client, auth_headers, name=name)

    first_page = (await client.get(URL, params={"size": 3}, headers=auth_headers)).json()
    assert first_page["total"] == 4
    assert first_page["pages"] == 2
    assert [item["name"] for item in first_page["items"]] == ["Accenture", "Acme", "Bolt"]

    second_page = (
        await client.get(URL, params={"size": 3, "page": 2}, headers=auth_headers)
    ).json()
    assert [item["name"] for item in second_page["items"]] == ["Wise"]

    search = (await client.get(URL, params={"q": "ac"}, headers=auth_headers)).json()
    assert {item["name"] for item in search["items"]} == {"Accenture", "Acme"}


async def test_search_treats_wildcards_literally(client: AsyncClient, auth_headers) -> None:
    await create_company(client, auth_headers, name="Acme")

    response = await client.get(URL, params={"q": "%"}, headers=auth_headers)

    assert response.json()["total"] == 0


async def test_companies_are_isolated_between_users(
    client: AsyncClient, auth_headers, other_auth_headers
) -> None:
    company = await create_company(client, auth_headers)
    company_url = f"{URL}/{company['id']}"

    assert (await client.get(URL, headers=other_auth_headers)).json()["total"] == 0
    assert (await client.get(company_url, headers=other_auth_headers)).status_code == 404
    patch = await client.patch(company_url, json={"name": "Stolen"}, headers=other_auth_headers)
    assert patch.status_code == 404
    assert (await client.delete(company_url, headers=other_auth_headers)).status_code == 404
    assert (await client.get(company_url, headers=auth_headers)).json()["name"] == "Acme"


async def test_unknown_company_returns_404(client: AsyncClient, auth_headers) -> None:
    response = await client.get(f"{URL}/{uuid.uuid4()}", headers=auth_headers)

    assert response.status_code == 404
    assert response.json()["error"]["code"] == "not_found"
