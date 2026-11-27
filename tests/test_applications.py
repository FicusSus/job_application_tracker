import uuid
from datetime import UTC, datetime

import pytest
from httpx import AsyncClient

URL = "/api/v1/applications"


def today() -> str:
    return datetime.now(UTC).date().isoformat()


async def test_create_application_with_new_company(client: AsyncClient, auth_headers) -> None:
    payload = {
        "company_name": "Accenture",
        "position": "Junior DevOps Engineer",
        "job_description": "Kubernetes, Terraform, CI/CD",
        "application_date": "2026-11-20",
        "status": "applied",
        "salary_min": 1500,
        "salary_max": 2200,
        "salary_currency": "eur",
        "job_url": "https://careers.example.com/jobs/42",
        "location": "Riga, Latvia",
    }

    response = await client.post(URL, json=payload, headers=auth_headers)

    assert response.status_code == 201
    body = response.json()
    assert body["company"]["name"] == "Accenture"
    assert body["position"] == "Junior DevOps Engineer"
    assert body["salary_currency"] == "EUR"
    assert body["application_date"] == "2026-11-20"
    assert body["notes"] == []
    companies = (await client.get("/api/v1/companies", headers=auth_headers)).json()
    assert companies["total"] == 1


async def test_company_is_reused_by_normalized_name(
    client: AsyncClient, auth_headers, create_application
) -> None:
    first = await create_application(company_name="Accenture")
    second = await create_application(company_name="  accenture ")

    assert first["company"]["id"] == second["company"]["id"]
    companies = (await client.get("/api/v1/companies", headers=auth_headers)).json()
    assert companies["total"] == 1


async def test_create_application_with_existing_company_id(
    client: AsyncClient, auth_headers, create_application
) -> None:
    company = (
        await client.post("/api/v1/companies", json={"name": "Bolt"}, headers=auth_headers)
    ).json()

    application = await create_application(company_name=None, company_id=company["id"])

    assert application["company"] == {"id": company["id"], "name": "Bolt"}


async def test_defaults_application_date_unless_wishlist(create_application) -> None:
    applied = await create_application(status="applied")
    wishlist = await create_application(status="wishlist")

    assert applied["application_date"] == today()
    assert wishlist["application_date"] is None


@pytest.mark.parametrize(
    "payload",
    [
        {"position": "Dev"},
        {"company_name": "Acme", "company_id": str(uuid.uuid4()), "position": "Dev"},
        {"company_name": "Acme"},
        {"company_name": "Acme", "position": ""},
        {"company_name": "Acme", "position": "Dev", "status": "hired"},
        {"company_name": "Acme", "position": "Dev", "salary_min": 3000, "salary_max": 2000},
        {"company_name": "Acme", "position": "Dev", "salary_min": -1},
        {"company_name": "Acme", "position": "Dev", "salary_currency": "EURO"},
        {"company_name": "Acme", "position": "Dev", "salary_currency": "E1R"},
        {"company_name": "Acme", "position": "Dev", "job_url": "ftp://example.com"},
        {"company_name": "Acme", "position": "Dev", "application_date": "20-11-2026"},
        {"company_name": "Acme", "position": "Dev", "unknown_field": True},
    ],
)
async def test_create_application_validation(client: AsyncClient, auth_headers, payload) -> None:
    response = await client.post(URL, json=payload, headers=auth_headers)

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "validation_error"


async def test_create_application_with_foreign_company_returns_404(
    client: AsyncClient, auth_headers, other_auth_headers
) -> None:
    foreign = (
        await client.post("/api/v1/companies", json={"name": "Private"}, headers=other_auth_headers)
    ).json()

    response = await client.post(
        URL, json={"company_id": foreign["id"], "position": "Dev"}, headers=auth_headers
    )

    assert response.status_code == 404


async def test_get_application(client: AsyncClient, auth_headers, create_application) -> None:
    application = await create_application()

    response = await client.get(f"{URL}/{application['id']}", headers=auth_headers)

    assert response.status_code == 200
    assert response.json() == application


async def test_update_application(client: AsyncClient, auth_headers, create_application) -> None:
    application = await create_application(salary_min=1000, salary_max=2000)

    response = await client.patch(
        f"{URL}/{application['id']}",
        json={
            "position": "Senior Backend Developer",
            "company_name": "Globex",
            "salary_max": 4000,
            "location": None,
        },
        headers=auth_headers,
    )

    assert response.status_code == 200
    body = response.json()
    assert body["position"] == "Senior Backend Developer"
    assert body["company"]["name"] == "Globex"
    assert body["salary_min"] == 1000
    assert body["salary_max"] == 4000
    assert body["location"] is None


async def test_update_rejects_salary_range_against_stored_value(
    client: AsyncClient, auth_headers, create_application
) -> None:
    application = await create_application(salary_min=3000)

    response = await client.patch(
        f"{URL}/{application['id']}", json={"salary_max": 1000}, headers=auth_headers
    )

    assert response.status_code == 422


@pytest.mark.parametrize("field", ["position", "status", "company_id", "company_name"])
async def test_update_rejects_null_for_required_fields(
    client: AsyncClient, auth_headers, create_application, field: str
) -> None:
    application = await create_application()

    response = await client.patch(
        f"{URL}/{application['id']}", json={field: None}, headers=auth_headers
    )

    assert response.status_code == 422


async def test_status_change_is_recorded_in_history(
    client: AsyncClient, auth_headers, create_application
) -> None:
    application = await create_application(status="wishlist")
    application_url = f"{URL}/{application['id']}"

    for status in ("applied", "interview", "interview", "rejected"):
        response = await client.patch(
            application_url, json={"status": status}, headers=auth_headers
        )
        assert response.status_code == 200

    history = (await client.get(f"{application_url}/history", headers=auth_headers)).json()
    transitions = [(item["from_status"], item["to_status"]) for item in history]
    assert transitions == [
        (None, "wishlist"),
        ("wishlist", "applied"),
        ("applied", "interview"),
        ("interview", "rejected"),
    ]
    current = (await client.get(application_url, headers=auth_headers)).json()
    assert current["application_date"] == today()


async def test_delete_application(client: AsyncClient, auth_headers, create_application) -> None:
    application = await create_application()
    application_url = f"{URL}/{application['id']}"
    await client.post(f"{application_url}/notes", json={"content": "Hi"}, headers=auth_headers)

    response = await client.delete(application_url, headers=auth_headers)

    assert response.status_code == 204
    assert (await client.get(application_url, headers=auth_headers)).status_code == 404


async def test_applications_are_isolated_between_users(
    client: AsyncClient, auth_headers, other_auth_headers, create_application
) -> None:
    application = await create_application()
    application_url = f"{URL}/{application['id']}"

    assert (await client.get(URL, headers=other_auth_headers)).json()["total"] == 0
    assert (await client.get(application_url, headers=other_auth_headers)).status_code == 404
    patch = await client.patch(
        application_url, json={"position": "Hacked"}, headers=other_auth_headers
    )
    assert patch.status_code == 404
    assert (await client.delete(application_url, headers=other_auth_headers)).status_code == 404
    history = await client.get(f"{application_url}/history", headers=other_auth_headers)
    assert history.status_code == 404

    unchanged = (await client.get(application_url, headers=auth_headers)).json()
    assert unchanged["position"] == application["position"]


async def test_cannot_move_application_to_foreign_company(
    client: AsyncClient, auth_headers, other_auth_headers, create_application
) -> None:
    application = await create_application()
    foreign = (
        await client.post("/api/v1/companies", json={"name": "Other"}, headers=other_auth_headers)
    ).json()

    response = await client.patch(
        f"{URL}/{application['id']}", json={"company_id": foreign["id"]}, headers=auth_headers
    )

    assert response.status_code == 404


async def test_invalid_uuid_in_path_returns_422(client: AsyncClient, auth_headers) -> None:
    response = await client.get(f"{URL}/not-a-uuid", headers=auth_headers)

    assert response.status_code == 422


async def test_requires_authentication(client: AsyncClient) -> None:
    assert (await client.get(URL)).status_code == 401
    assert (await client.post(URL, json={})).status_code == 401


class TestListing:
    @pytest.fixture
    async def seeded(self, create_application) -> dict[str, dict]:
        return {
            "bolt": await create_application(
                company_name="Bolt",
                position="Python Developer",
                status="applied",
                application_date="2026-09-10",
            ),
            "wise": await create_application(
                company_name="Wise",
                position="DevOps Engineer",
                status="interview",
                application_date="2026-10-05",
            ),
            "accenture": await create_application(
                company_name="Accenture",
                position="Junior DevOps",
                status="rejected",
                application_date="2026-11-01",
            ),
            "tet": await create_application(
                company_name="Tet", position="QA Automation", status="wishlist"
            ),
        }

    async def fetch(self, client: AsyncClient, headers, **params) -> dict:
        response = await client.get(URL, params=params, headers=headers)
        assert response.status_code == 200, response.text
        return response.json()

    async def test_default_sort_is_application_date_desc_with_nulls_last(
        self, client: AsyncClient, auth_headers, seeded
    ) -> None:
        body = await self.fetch(client, auth_headers)

        assert body["total"] == 4
        assert [item["company"]["name"] for item in body["items"]] == [
            "Accenture",
            "Wise",
            "Bolt",
            "Tet",
        ]

    async def test_sort_ascending(self, client: AsyncClient, auth_headers, seeded) -> None:
        body = await self.fetch(client, auth_headers, order="asc")

        assert [item["company"]["name"] for item in body["items"]] == [
            "Bolt",
            "Wise",
            "Accenture",
            "Tet",
        ]

    async def test_sort_by_company(self, client: AsyncClient, auth_headers, seeded) -> None:
        body = await self.fetch(client, auth_headers, sort_by="company", order="asc")

        assert [item["company"]["name"] for item in body["items"]] == [
            "Accenture",
            "Bolt",
            "Tet",
            "Wise",
        ]

    async def test_filter_by_single_status(self, client: AsyncClient, auth_headers, seeded) -> None:
        body = await self.fetch(client, auth_headers, status="interview")

        assert [item["id"] for item in body["items"]] == [seeded["wise"]["id"]]

    async def test_filter_by_multiple_statuses(
        self, client: AsyncClient, auth_headers, seeded
    ) -> None:
        response = await client.get(
            URL, params=[("status", "applied"), ("status", "rejected")], headers=auth_headers
        )

        ids = {item["id"] for item in response.json()["items"]}
        assert ids == {seeded["bolt"]["id"], seeded["accenture"]["id"]}

    @pytest.mark.parametrize(
        ("query", "expected"),
        [("devops", {"wise", "accenture"}), ("BOLT", {"bolt"}), ("qa auto", {"tet"})],
    )
    async def test_search_by_company_or_position(
        self, client: AsyncClient, auth_headers, seeded, query: str, expected: set[str]
    ) -> None:
        body = await self.fetch(client, auth_headers, q=query)

        assert {item["id"] for item in body["items"]} == {seeded[key]["id"] for key in expected}

    async def test_filter_by_date_range(self, client: AsyncClient, auth_headers, seeded) -> None:
        body = await self.fetch(client, auth_headers, date_from="2026-10-01", date_to="2026-10-31")

        assert [item["id"] for item in body["items"]] == [seeded["wise"]["id"]]

    async def test_filter_by_company(self, client: AsyncClient, auth_headers, seeded) -> None:
        company_id = seeded["bolt"]["company"]["id"]

        body = await self.fetch(client, auth_headers, company_id=company_id)

        assert [item["id"] for item in body["items"]] == [seeded["bolt"]["id"]]

    async def test_combined_filters(self, client: AsyncClient, auth_headers, seeded) -> None:
        body = await self.fetch(client, auth_headers, q="devops", status="rejected")

        assert [item["id"] for item in body["items"]] == [seeded["accenture"]["id"]]

    async def test_pagination(self, client: AsyncClient, auth_headers, seeded) -> None:
        first = await self.fetch(client, auth_headers, size=3, page=1)
        second = await self.fetch(client, auth_headers, size=3, page=2)
        beyond = await self.fetch(client, auth_headers, size=3, page=5)

        assert (first["total"], first["pages"], first["page"], first["size"]) == (4, 2, 1, 3)
        assert len(first["items"]) == 3
        assert len(second["items"]) == 1
        first_ids = {item["id"] for item in first["items"]}
        assert second["items"][0]["id"] not in first_ids
        assert beyond["items"] == []
        assert beyond["total"] == 4

    @pytest.mark.parametrize(
        "params",
        [
            {"page": 0},
            {"size": 0},
            {"size": 101},
            {"status": "hired"},
            {"sort_by": "salary"},
            {"order": "sideways"},
            {"date_from": "2026-12-01", "date_to": "2026-01-01"},
            {"company_id": "nope"},
        ],
    )
    async def test_invalid_list_params(
        self, client: AsyncClient, auth_headers, params: dict
    ) -> None:
        response = await client.get(URL, params=params, headers=auth_headers)

        assert response.status_code == 422
        assert response.json()["error"]["code"] == "validation_error"


async def test_empty_list(client: AsyncClient, auth_headers) -> None:
    body = (await client.get(URL, headers=auth_headers)).json()

    assert body == {"items": [], "total": 0, "page": 1, "size": 20, "pages": 0}
