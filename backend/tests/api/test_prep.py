"""Interview prep API: suggested and manual questions, answered and embedded in the background."""

from typing import Any

import pytest
from fastapi import FastAPI
from httpx import AsyncClient

from tests.api.conftest import register

pytestmark = pytest.mark.integration

PROJECT = {
    "name": "Ledger",
    "overview": "Card payments for merchants. Built in 2022.",
    "features": [{"name": "Refunds", "description": "Partial and full refunds"}],
    "challenges": [{"challenge": "Duplicate webhooks", "solution": "Idempotency keys"}],
}


async def setup(client: AsyncClient) -> str:
    await register(client)
    response = await client.post("/api/v1/projects", json=PROJECT)
    assert response.status_code == 201, response.text
    project_id: str = response.json()["id"]
    return project_id


async def drain(app: FastAPI) -> None:
    await app.state.ingestion_worker.drain()
    await app.state.prep_worker.drain()


async def prep(client: AsyncClient, project_id: str) -> Any:
    response = await client.get(f"/api/v1/projects/{project_id}/prep")
    assert response.status_code == 200, response.text
    return response.json()


async def test_suggest_lists_and_answers_likely_questions(
    client: AsyncClient, app: FastAPI
) -> None:
    project_id = await setup(client)
    assert await prep(client, project_id) == {
        "suggesting": False,
        "suggest_error": None,
        "items": [],
    }

    response = await client.post(f"/api/v1/projects/{project_id}/prep/suggest", json={"count": 4})
    assert response.status_code == 202, response.text
    await drain(app)

    state = await prep(client, project_id)
    assert state["suggesting"] is False
    questions = [i["question"] for i in state["items"]]
    assert questions == [
        "Can you give me an overview of Ledger?",
        "What was your role on Ledger?",
        "What was the hardest challenge on Ledger?",
        "How did you build Refunds?",
    ]
    assert {i["status"] for i in state["items"]} == {"ready"}
    assert all(i["answer_text"] and i["origin"] == "suggested" for i in state["items"])

    # Suggesting again adds only new questions.
    await client.post(f"/api/v1/projects/{project_id}/prep/suggest", json={"count": 10})
    await drain(app)
    questions = [i["question"] for i in (await prep(client, project_id))["items"]]
    assert questions[4:] == ["How did you handle Duplicate webhooks?"]


async def test_manual_question_edit_regenerate_delete(client: AsyncClient, app: FastAPI) -> None:
    project_id = await setup(client)
    base = f"/api/v1/projects/{project_id}/prep/answers"

    response = await client.post(base, json={"question": "  Why Postgres for the ledger? "})
    assert response.status_code == 201, response.text
    item = response.json()
    assert (item["question"], item["status"], item["origin"]) == (
        "Why Postgres for the ledger?",
        "pending",
        "manual",
    )
    await drain(app)
    [item] = (await prep(client, project_id))["items"]
    assert item["status"] == "ready" and item["answer_text"]

    duplicate = await client.post(base, json={"question": "why postgres for the ledger"})
    assert duplicate.status_code == 409

    # Your own words are kept (and never overwritten by a generated answer).
    mine = "We needed strict consistency.\n- double-entry in SQL"
    response = await client.put(
        f"{base}/{item['id']}", json={"question": item["question"], "answer_text": mine}
    )
    assert response.status_code == 200, response.text
    assert response.json()["edited"] is True and response.json()["status"] == "ready"

    # Rewording the question re-embeds it, keeping the answer.
    response = await client.put(
        f"{base}/{item['id']}",
        json={"question": "Why did you pick Postgres?", "answer_text": mine},
    )
    assert response.json()["status"] == "pending"
    await drain(app)
    [item] = (await prep(client, project_id))["items"]
    assert (item["question"], item["answer_text"], item["status"]) == (
        "Why did you pick Postgres?",
        mine,
        "ready",
    )

    response = await client.post(f"{base}/{item['id']}/regenerate")
    assert response.status_code == 202
    await drain(app)
    [item] = (await prep(client, project_id))["items"]
    assert item["edited"] is False and item["answer_text"] != mine and item["status"] == "ready"

    assert (await client.delete(f"{base}/{item['id']}")).status_code == 204
    assert (await prep(client, project_id))["items"] == []
    assert (await client.delete(f"{base}/{item['id']}")).status_code == 404


async def test_validation_and_unknown_project(client: AsyncClient) -> None:
    project_id = await setup(client)
    bad = await client.post(f"/api/v1/projects/{project_id}/prep/answers", json={"question": "?"})
    assert bad.status_code == 422
    bad = await client.post(f"/api/v1/projects/{project_id}/prep/suggest", json={"count": 99})
    assert bad.status_code == 422
    missing = await client.get("/api/v1/projects/00000000-0000-4000-8000-000000000000/prep")
    assert missing.status_code == 404


async def test_requires_login(client: AsyncClient) -> None:
    response = await client.get("/api/v1/projects/00000000-0000-4000-8000-000000000000/prep")
    assert response.status_code == 401
