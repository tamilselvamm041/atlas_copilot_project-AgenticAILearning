"""Day 4 sample documents API with in-memory storage and TestClient checks."""

import itertools
from datetime import UTC, datetime
from http import HTTPStatus
from typing import Annotated, Literal

from fastapi import APIRouter, FastAPI, HTTPException, Query, status
from fastapi.testclient import TestClient
from pydantic import BaseModel, Field


class DocumentIn(BaseModel):
    title: str = Field(min_length=3, max_length=120)
    text: str
    source: Literal[
        "markdown",
        "csv",
        "api",
        "word",
        "pdf",
        "excel",
        "powerpoint",
        "text",
    ]


class DocumentOut(DocumentIn):
    id: str
    created_at: datetime


router = APIRouter()
STORE: dict[str, DocumentOut] = {}
_ids = itertools.count(1)


@router.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok"}


@router.get("/documents", operation_id="listDocuments")
async def list_documents(
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
) -> list[DocumentOut]:
    return list(STORE.values())[:limit]


@router.get(
    "/documents/{doc_id}",
    operation_id="getDocument",
    summary="Get one document",
    responses={404: {"description": "No such document"}},
)
async def get_document(doc_id: str) -> DocumentOut:
    if doc_id not in STORE:
        raise HTTPException(
            status.HTTP_404_NOT_FOUND,
            detail=f"document {doc_id!r} not found",
        )
    return STORE[doc_id]


@router.post(
    "/documents",
    status_code=status.HTTP_201_CREATED,
    operation_id="createDocument",
)
async def create_document(body: DocumentIn) -> DocumentOut:
    if any(document.title.lower() == body.title.lower() for document in STORE.values()):
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            detail="a document with this title exists",
        )

    document = DocumentOut(
        id=f"doc-{next(_ids)}",
        created_at=datetime.now(UTC),
        **body.model_dump(),
    )
    STORE[document.id] = document
    return document


@router.delete(
    "/documents",
    status_code=status.HTTP_204_NO_CONTENT,
    operation_id="clearDocuments",
    summary="Delete all documents",
)
async def clear_documents() -> None:
    STORE.clear()


app = FastAPI(title="Docs API", version="0.1.0")
app.include_router(router)


def run_testclient_checks() -> None:
    global _ids
    STORE.clear()
    _ids = itertools.count(1)

    with TestClient(app) as client:
        created = client.post(
            "/documents",
            json={
                "title": "VPN setup",
                "text": "Install the client...",
                "source": "markdown",
            },
        )
        if created.status_code != status.HTTP_201_CREATED:
            raise AssertionError(f"Expected 201 for create, got {created.status_code}")
        print("POST /documents -> 201")

        listing = client.get("/documents", params={"limit": 5})
        if listing.status_code != status.HTTP_200_OK or len(listing.json()) != 1:
            raise AssertionError("Expected GET /documents to return one document with 200")
        print("GET /documents?limit=5 -> 200")

        document_id = created.json()["id"]
        if client.get(f"/documents/{document_id}").status_code != status.HTTP_200_OK:
            raise AssertionError("Expected GET by existing id to return 200")

        missing = client.get("/documents/doc-999")
        if missing.status_code != status.HTTP_404_NOT_FOUND:
            raise AssertionError(f"Expected 404 for missing document, got {missing.status_code}")
        print("GET /documents/doc-999 -> 404")

        invalid_limit = client.get("/documents", params={"limit": 0})
        if invalid_limit.status_code != HTTPStatus.UNPROCESSABLE_CONTENT:
            raise AssertionError(
                f"Expected 422 for invalid limit, got {invalid_limit.status_code}"
            )
        print("GET /documents?limit=0 -> 422")

        duplicate = client.post(
            "/documents",
            json={"title": "vpn setup", "text": "", "source": "api"},
        )
        if duplicate.status_code != status.HTTP_409_CONFLICT:
            raise AssertionError(
                f"Expected 409 for duplicate title, got {duplicate.status_code}"
            )
        print("POST duplicate title -> 409")

    print("All TestClient checks passed.")


if __name__ == "__main__":
    run_testclient_checks()
