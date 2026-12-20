"""FastAPI application. Importing this module does not call a model."""

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from contractiq.api.errors import ApiError, public_error_body
from contractiq.api.routes.documents import router as documents_router
from contractiq.api.routes.export import router as export_router
from contractiq.api.routes.extractions import router as extractions_router
from contractiq.api.routes.health import router as health_router
from contractiq.api.backend import open_serving_store
from contractiq.api.store import ServingStore
from contractiq.config import Settings, get_settings
from contractiq.ingestion.store import DocumentRepository
from contractiq.logging import get_logger
from contractiq.security.staging import require_cloud_runtime
from contractiq.showcase.gateway import mount_showcase_ui
from contractiq.storage.base import ObjectStore
from contractiq.storage.factory import open_object_store

_log = get_logger(component="api")


def create_app(
    settings: Settings | None = None,
    *,
    store: ServingStore | None = None,
    documents: DocumentRepository | None = None,
    objects: ObjectStore | None = None,
) -> FastAPI:
    configured = settings or get_settings()
    require_cloud_runtime(configured, process="api")
    if store is None or documents is None:
        root = configured.data_dir / "serving"
        store = store or open_serving_store(configured, role="app")
        documents = documents or DocumentRepository(root / "documents.sqlite", root / "blobs")
        if objects is None:
            objects = open_object_store(configured, blob_dir=root / "blobs")
    docs_url = "/docs" if configured.expose_api_docs else None
    openapi_url = "/openapi.json" if configured.expose_api_docs else None
    app = FastAPI(title="ContractIQ", version="0.1.0", docs_url=docs_url, redoc_url=None, openapi_url=openapi_url)
    app.state.settings = configured
    app.state.store = store
    app.state.documents = documents
    app.state.objects = objects
    app.include_router(health_router)
    app.include_router(documents_router)
    app.include_router(extractions_router)
    app.include_router(export_router)
    mount_showcase_ui(app)
    app.add_exception_handler(ApiError, _api_error)
    app.add_exception_handler(RequestValidationError, _validation_error)
    app.add_exception_handler(Exception, _unexpected)
    return app


def _api_error(_request: Request, exc: Exception) -> JSONResponse:
    error = exc if isinstance(exc, ApiError) else ApiError(500, "internal_error", "The request could not be completed.")
    return JSONResponse(
        public_error_body(error.status_code, error.code, error.message),
        status_code=error.status_code,
    )


def _validation_error(_request: Request, _exc: Exception) -> JSONResponse:
    return JSONResponse(
        public_error_body(422, "invalid_request", "The request body is not valid."),
        status_code=422,
    )


def _unexpected(_request: Request, exc: Exception) -> JSONResponse:
    _log.error("request_failed", stage="http", error_type=type(exc).__name__)
    return JSONResponse(
        public_error_body(500, "internal_error", "The request could not be completed."),
        status_code=500,
    )
