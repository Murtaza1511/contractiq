"""Request dependencies. The API key is not written to logs."""

from typing import Annotated

from fastapi import Header, Request

from contractiq.api.errors import ApiError
from contractiq.api.store import ServingStore, Tenant
from contractiq.config import Settings
from contractiq.ingestion.store import DocumentRepository


def get_settings(request: Request) -> Settings:
    return request.app.state.settings


def get_store(request: Request) -> ServingStore:
    return request.app.state.store


def get_documents(request: Request) -> DocumentRepository:
    return request.app.state.documents


def get_objects(request: Request):
    return getattr(request.app.state, "objects", None)


def require_tenant(
    request: Request,
    x_api_key: Annotated[str | None, Header()] = None,
) -> Tenant:
    if not x_api_key:
        raise ApiError(401, "unauthorized", "API key is missing or invalid.")
    return request.app.state.store.authenticate(x_api_key)
