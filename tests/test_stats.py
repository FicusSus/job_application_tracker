from datetime import UTC, date, datetime

from httpx import AsyncClient

URL = "/api/v1/stats"


def month_start(offset: int) -> date:
    today = datetime.now(UTC).date()
    index = today.year * 12 + today.month - 1 + offset
    return date(index // 12, index % 12 + 1, 1)


async def move(client: AsyncClient, headers, application: dict, *statuses: str) -> None:
    for status in statuses:
        response = await client.patch(
            f"/api/v1/applications/{application['id']}", json={"status": status}, headers=headers
        )
        assert response.status_code == 200


async def test_empty_statistics(client: AsyncClient, auth_headers) -> None:
    summary = (await client.get(f"{URL}/summary", headers=auth_headers)).json()

    assert summary["total_applications"] == 0
    assert all(item["count"] == 0 for item in summary["by_status"])
    assert summary["conversion"] == {
        "submitted": 0,
        "reached_interview": 0,
        "received_offer": 0,
        "interview_conversion_rate": 0.0,
        "offer_rate": 0.0,
    }


async def test_status_breakdown(client: AsyncClient, auth_headers, create_application) -> None:
    for status in ("wishlist", "applied", "applied", "interview", "offer", "rejected"):
        await create_application(status=status)

    body = (await client.get(f"{URL}/status-breakdown", headers=auth_headers)).json()

    assert body["total"] == 6
    assert {item["status"]: item["count"] for item in body["by_status"]} == {
        "wishlist": 1,
        "applied": 2,
        "interview": 1,
        "offer": 1,
        "rejected": 1,
    }


async def test_conversion_uses_status_history(
    client: AsyncClient, auth_headers, create_application
) -> None:
    await create_application(status="wishlist")
    await create_application(status="applied")
    rejected_after_interview = await create_application(status="applied")
    await move(client, auth_headers, rejected_after_interview, "interview", "rejected")
    offer = await create_application(status="applied")
    await move(client, auth_headers, offer, "interview", "offer")
    await create_application(status="rejected")

    body = (await client.get(f"{URL}/conversion", headers=auth_headers)).json()

    assert body == {
        "submitted": 4,
        "reached_interview": 2,
        "received_offer": 1,
        "interview_conversion_rate": 0.5,
        "offer_rate": 0.25,
    }


async def test_summary_combines_breakdown_and_conversion(
    client: AsyncClient, auth_headers, create_application
) -> None:
    application = await create_application(status="applied")
    await move(client, auth_headers, application, "interview")
    await create_application(status="applied")
    await create_application(status="applied")

    summary = (await client.get(f"{URL}/summary", headers=auth_headers)).json()

    assert summary["total_applications"] == 3
    assert summary["conversion"]["interview_conversion_rate"] == round(1 / 3, 4)


async def test_monthly_counts_fill_empty_months(
    client: AsyncClient, auth_headers, create_application
) -> None:
    current = month_start(0)
    two_months_ago = month_start(-2)
    await create_application(application_date=current.isoformat())
    await create_application(application_date=current.isoformat())
    await create_application(application_date=two_months_ago.isoformat())
    await create_application(application_date=month_start(-12).isoformat())
    await create_application(status="wishlist")

    body = (await client.get(f"{URL}/monthly", params={"months": 3}, headers=auth_headers)).json()

    assert body["months"] == [
        {"month": two_months_ago.strftime("%Y-%m"), "count": 1},
        {"month": month_start(-1).strftime("%Y-%m"), "count": 0},
        {"month": current.strftime("%Y-%m"), "count": 2},
    ]


async def test_monthly_defaults_to_twelve_months(client: AsyncClient, auth_headers) -> None:
    body = (await client.get(f"{URL}/monthly", headers=auth_headers)).json()

    assert len(body["months"]) == 12
    assert body["months"][-1]["month"] == month_start(0).strftime("%Y-%m")


async def test_monthly_validates_range(client: AsyncClient, auth_headers) -> None:
    for months in (0, 61):
        response = await client.get(
            f"{URL}/monthly", params={"months": months}, headers=auth_headers
        )
        assert response.status_code == 422


async def test_statistics_are_isolated_between_users(
    client: AsyncClient, auth_headers, other_auth_headers, create_application
) -> None:
    await create_application(status="offer")

    summary = (await client.get(f"{URL}/summary", headers=other_auth_headers)).json()

    assert summary["total_applications"] == 0
    assert summary["conversion"]["received_offer"] == 0


async def test_statistics_require_authentication(client: AsyncClient) -> None:
    for path in ("summary", "status-breakdown", "conversion", "monthly"):
        assert (await client.get(f"{URL}/{path}")).status_code == 401
