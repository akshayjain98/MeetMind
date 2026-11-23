import uuid
from pathlib import Path
from typing import Any

import pytest
from fastapi import FastAPI
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from app.core.config import Settings
from app.models import Project, UserProfile
from tests.api.conftest import register
from tests.rag.fixtures import make_pdf

pytestmark = pytest.mark.integration

NOTES = b"""# Ledger
Double-entry bookkeeping for every money movement.

# Messaging
Kafka events with an outbox table; consumers are idempotent.
"""


def files_outside_chroma(data_dir: Path) -> list[Path]:
    chroma = data_dir / "chroma"
    return [
        p
        for p in data_dir.rglob("*")
        if p.is_file() and not p.is_relative_to(chroma) and p.name != ".secret_key"
    ]


async def drain(app: FastAPI) -> None:
    await app.state.ingestion_worker.drain()


async def new_project(client: AsyncClient, **fields: Any) -> str:
    response = await client.post("/api/v1/projects", json={"name": "Payments", **fields})
    assert response.status_code == 201, response.text
    project_id: str = response.json()["id"]
    return project_id


async def upload(
    client: AsyncClient, project_id: str, name: str, data: bytes, content_type: str = "text/plain"
) -> Any:
    return await client.post(
        f"/api/v1/projects/{project_id}/documents", files={"file": (name, data, content_type)}
    )


async def test_upload_process_list_get(
    client: AsyncClient, app: FastAPI, settings: Settings
) -> None:
    await register(client)
    project_id = await new_project(client)

    response = await upload(client, project_id, "notes.md", NOTES, "application/octet-stream")
    assert response.status_code == 201, response.text
    doc = response.json()
    assert doc["status"] == "uploaded"
    assert doc["original_filename"] == "notes.md"
    assert doc["content_type"] == "text/markdown"  # decided by us, not the client
    assert doc["size_bytes"] == len(NOTES)
    assert "stored_path" not in doc and "sha256" not in doc

    await drain(app)
    fetched = (await client.get(f"/api/v1/projects/{project_id}/documents/{doc['id']}")).json()
    assert fetched["status"] == "ready"
    assert fetched["chunk_count"] == 2

    listing = (await client.get(f"/api/v1/projects/{project_id}/documents")).json()
    assert [d["id"] for d in listing] == [doc["id"]]

    files = list((Path(settings.data_dir) / "uploads" / project_id).iterdir())
    assert len(files) == 1 and files[0].name.endswith(".md") and files[0].name != "notes.md"


async def test_pdf_upload(client: AsyncClient, app: FastAPI) -> None:
    await register(client)
    project_id = await new_project(client)
    response = await upload(client, project_id, "design.pdf", make_pdf(["Ledger", "Kafka"]))
    assert response.status_code == 201
    await drain(app)
    doc = (
        await client.get(f"/api/v1/projects/{project_id}/documents/{response.json()['id']}")
    ).json()
    assert doc["status"] == "ready"
    assert doc["content_type"] == "application/pdf"


@pytest.mark.parametrize(
    ("name", "data", "status", "code"),
    [
        ("evil.exe", b"MZ...", 415, "unsupported_media_type"),
        ("fake.pdf", b"not really a pdf", 415, "unsupported_media_type"),
        ("empty.txt", b"", 422, "empty_file"),
    ],
)
async def test_upload_rejections(
    client: AsyncClient, settings: Settings, name: str, data: bytes, status: int, code: str
) -> None:
    await register(client)
    project_id = await new_project(client)
    response = await upload(client, project_id, name, data)
    assert response.status_code == status
    assert response.json()["error"]["code"] == code
    # Nothing left behind on disk.
    uploads = Path(settings.data_dir) / "uploads"
    assert not (uploads / project_id).exists() or not any((uploads / project_id).iterdir())
    assert not any((uploads / ".staging").iterdir())


async def test_duplicate_upload_conflicts(client: AsyncClient) -> None:
    await register(client)
    project_id = await new_project(client)
    assert (await upload(client, project_id, "a.txt", b"same bytes")).status_code == 201
    response = await upload(client, project_id, "b.txt", b"same bytes")
    assert response.status_code == 409


async def test_too_large_upload(client: AsyncClient, settings: Settings, app: FastAPI) -> None:
    await register(client)
    project_id = await new_project(client)
    big = b"x" * (settings.max_upload_bytes + 1)
    response = await upload(client, project_id, "big.txt", big)
    assert response.status_code == 413


async def test_path_traversal_filename_is_neutralized(
    client: AsyncClient, settings: Settings
) -> None:
    await register(client)
    project_id = await new_project(client)
    response = await upload(client, project_id, "../../../../tmp/pwned.txt", b"hello")
    assert response.status_code == 201
    assert response.json()["original_filename"] == "pwned.txt"
    # The only file written (outside Chroma's own storage) is inside this project's upload dir,
    # under a generated name.
    written = files_outside_chroma(Path(settings.data_dir))
    assert [p.parent.name for p in written] == [project_id]
    assert written[0].parent.parent.name == "uploads"
    assert written[0].name != "pwned.txt"


async def test_failed_document_can_be_reprocessed(client: AsyncClient, app: FastAPI) -> None:
    await register(client)
    project_id = await new_project(client)
    doc = (await upload(client, project_id, "bin.txt", b"bin\x00ary")).json()
    await drain(app)
    failed = (await client.get(f"/api/v1/projects/{project_id}/documents/{doc['id']}")).json()
    assert failed["status"] == "failed"
    assert failed["error_message"] == "File looks binary, not text."

    response = await client.post(f"/api/v1/projects/{project_id}/documents/{doc['id']}/reprocess")
    assert response.status_code == 202
    assert response.json()["status"] == "uploaded"
    await drain(app)


async def test_delete_document_removes_file_chunks_and_search_hits(
    client: AsyncClient, app: FastAPI, settings: Settings
) -> None:
    await register(client)
    project_id = await new_project(client)
    doc = (await upload(client, project_id, "notes.md", NOTES)).json()
    await drain(app)
    assert (await search(client, project_id, "kafka outbox"))[0]["document_id"] == doc["id"]

    assert (
        await client.delete(f"/api/v1/projects/{project_id}/documents/{doc['id']}")
    ).status_code == 204
    assert (
        await client.get(f"/api/v1/projects/{project_id}/documents/{doc['id']}")
    ).status_code == 404
    assert not any((Path(settings.data_dir) / "uploads" / project_id).iterdir())
    hits = await search(client, project_id, "kafka outbox")
    assert all(h["document_id"] != doc["id"] for h in hits)


async def search(
    client: AsyncClient, project_id: str, query: str, k: int = 5
) -> list[dict[str, Any]]:
    response = await client.post(
        f"/api/v1/projects/{project_id}/search", json={"query": query, "k": k}
    )
    assert response.status_code == 200, response.text
    hits: list[dict[str, Any]] = response.json()
    return hits


async def test_search_covers_documents_and_project_fields(
    client: AsyncClient, app: FastAPI
) -> None:
    await register(client)
    project_id = await new_project(
        client,
        architecture="Modular monolith deployed on Kubernetes.",
        challenges=[{"challenge": "Double charges", "solution": "Idempotency keys"}],
    )
    await upload(client, project_id, "notes.md", NOTES)
    await drain(app)

    doc_hit = (await search(client, project_id, "kafka outbox idempotent consumers"))[0]
    assert doc_hit["source_type"] == "document" and doc_hit["source_ref"] == "Messaging"
    assert doc_hit["document_name"] == "notes.md"

    field_hit = (await search(client, project_id, "modular monolith kubernetes"))[0]
    assert field_hit["source_type"] == "project_field"
    assert field_hit["source_ref"] == "architecture"

    # Editing the project re-indexes its fields.
    project = (await client.get(f"/api/v1/projects/{project_id}")).json()
    project = {k: v for k, v in project.items() if k not in {"id", "created_at", "updated_at"}}
    project["architecture"] = "Serverless functions on AWS Lambda."
    assert (await client.put(f"/api/v1/projects/{project_id}", json=project)).status_code == 200
    await drain(app)
    hit = (await search(client, project_id, "serverless lambda"))[0]
    assert "Lambda" in hit["content"]


async def test_search_validation(client: AsyncClient) -> None:
    await register(client)
    project_id = await new_project(client)
    for body in ({"query": ""}, {"query": "x", "k": 0}, {"query": "x", "k": 21}):
        response = await client.post(f"/api/v1/projects/{project_id}/search", json=body)
        assert response.status_code == 422


async def test_deleting_project_removes_uploads(
    client: AsyncClient, app: FastAPI, settings: Settings
) -> None:
    await register(client)
    project_id = await new_project(client)
    await upload(client, project_id, "notes.md", NOTES)
    await drain(app)
    assert (Path(settings.data_dir) / "uploads" / project_id).exists()
    assert (await client.delete(f"/api/v1/projects/{project_id}")).status_code == 204
    assert not (Path(settings.data_dir) / "uploads" / project_id).exists()


async def test_other_owners_documents_are_unreachable(
    client: AsyncClient, engine: AsyncEngine
) -> None:
    await register(client)
    async with AsyncSession(engine, expire_on_commit=False) as session:
        foreign = Project(
            profile=UserProfile(username="mallory", password_hash="x", full_name="M"), name="S"
        )
        session.add(foreign)
        await session.commit()
    base = f"/api/v1/projects/{foreign.id}"
    assert (await client.get(f"{base}/documents")).status_code == 404
    assert (await upload(client, str(foreign.id), "a.txt", b"hi")).status_code == 404
    assert (await client.get(f"{base}/documents/{uuid.uuid4()}")).status_code == 404
    assert (await client.post(f"{base}/search", json={"query": "x"})).status_code == 404


async def test_document_of_another_project_is_not_found(client: AsyncClient, app: FastAPI) -> None:
    await register(client)
    p1 = await new_project(client)
    p2 = (await client.post("/api/v1/projects", json={"name": "Other"})).json()["id"]
    doc = (await upload(client, p1, "a.txt", b"hello")).json()
    assert (await client.get(f"/api/v1/projects/{p2}/documents/{doc['id']}")).status_code == 404
    assert (await client.delete(f"/api/v1/projects/{p2}/documents/{doc['id']}")).status_code == 404
    await drain(app)
