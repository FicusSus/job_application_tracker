import uuid

import pytest
from httpx import AsyncClient


def notes_url(application_id: str) -> str:
    return f"/api/v1/applications/{application_id}/notes"


async def test_add_and_list_notes(client: AsyncClient, auth_headers, create_application) -> None:
    application = await create_application()
    url = notes_url(application["id"])

    first = await client.post(url, json={"content": "Sent CV"}, headers=auth_headers)
    second = await client.post(url, json={"content": "Recruiter called"}, headers=auth_headers)

    assert first.status_code == 201
    assert second.status_code == 201
    notes = (await client.get(url, headers=auth_headers)).json()
    assert {note["content"] for note in notes} == {"Sent CV", "Recruiter called"}
    detail = (
        await client.get(f"/api/v1/applications/{application['id']}", headers=auth_headers)
    ).json()
    assert len(detail["notes"]) == 2


async def test_update_and_delete_note(
    client: AsyncClient, auth_headers, create_application
) -> None:
    application = await create_application()
    url = notes_url(application["id"])
    note = (await client.post(url, json={"content": "Draft"}, headers=auth_headers)).json()

    updated = await client.patch(
        f"{url}/{note['id']}", json={"content": "Final"}, headers=auth_headers
    )
    assert updated.status_code == 200
    assert updated.json()["content"] == "Final"

    deleted = await client.delete(f"{url}/{note['id']}", headers=auth_headers)
    assert deleted.status_code == 204
    assert (await client.get(url, headers=auth_headers)).json() == []


@pytest.mark.parametrize(
    "payload", [{}, {"content": ""}, {"content": "   "}, {"content": "x" * 5001}]
)
async def test_note_validation(
    client: AsyncClient, auth_headers, create_application, payload
) -> None:
    application = await create_application()

    response = await client.post(notes_url(application["id"]), json=payload, headers=auth_headers)

    assert response.status_code == 422


async def test_note_for_unknown_application(client: AsyncClient, auth_headers) -> None:
    response = await client.post(
        notes_url(str(uuid.uuid4())), json={"content": "Hi"}, headers=auth_headers
    )

    assert response.status_code == 404


async def test_note_must_belong_to_application_in_path(
    client: AsyncClient, auth_headers, create_application
) -> None:
    first = await create_application()
    second = await create_application(company_name="Other")
    note = (
        await client.post(notes_url(first["id"]), json={"content": "Hi"}, headers=auth_headers)
    ).json()

    response = await client.patch(
        f"{notes_url(second['id'])}/{note['id']}", json={"content": "Moved"}, headers=auth_headers
    )

    assert response.status_code == 404


async def test_notes_are_isolated_between_users(
    client: AsyncClient, auth_headers, other_auth_headers, create_application
) -> None:
    application = await create_application()
    url = notes_url(application["id"])
    note = (await client.post(url, json={"content": "Secret"}, headers=auth_headers)).json()

    assert (await client.get(url, headers=other_auth_headers)).status_code == 404
    add = await client.post(url, json={"content": "Spam"}, headers=other_auth_headers)
    assert add.status_code == 404
    edit = await client.patch(
        f"{url}/{note['id']}", json={"content": "Hacked"}, headers=other_auth_headers
    )
    assert edit.status_code == 404
    delete = await client.delete(f"{url}/{note['id']}", headers=other_auth_headers)
    assert delete.status_code == 404

    notes = (await client.get(url, headers=auth_headers)).json()
    assert [n["content"] for n in notes] == ["Secret"]
