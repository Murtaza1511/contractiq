"""Liveness and readiness. Neither endpoint calls a model."""

from fastapi import APIRouter, Request

from contractiq.api.errors import ApiError
from contractiq.api.schemas.models import HealthResponse

router = APIRouter()


@router.get("/health", response_model=HealthResponse)
def health() -> HealthResponse:
    return HealthResponse(status="ok")


@router.get("/ready", response_model=HealthResponse)
def ready(request: Request) -> HealthResponse:
    store = request.app.state.store
    documents = request.app.state.documents
    try:
        store.ping()
    except Exception as exc:
        raise ApiError(503, "not_ready", "The serving database is not available.") from exc
    objects = getattr(request.app.state, "objects", None)
    if objects is not None:
        try:
            objects.ping()
        except Exception as exc:
            raise ApiError(503, "not_ready", "Document storage is not available.") from exc
        return HealthResponse(status="ready")
    blob_dir = documents.blob_dir
    if blob_dir.is_symlink() or not blob_dir.is_dir():
        raise ApiError(503, "not_ready", "Document storage is not available.")
    return HealthResponse(status="ready")
