"""Create an extraction job. The model is not called here."""

from contractiq.api.errors import ApiError
from contractiq.api.store import JobRecord, ServingStore, serving_cap
from contractiq.config import OUTPUT_TOKEN_RESERVE, PRIMARY_MODEL_ID, ServingBudgetError, Settings
from contractiq.cost import estimate_cost


def request_extraction(
    *,
    tenant_id: str,
    document_id: str,
    model: str | None,
    settings: Settings,
    store: ServingStore,
) -> JobRecord:
    owned = store.document_for(tenant_id, document_id)
    if owned is None:
        raise ApiError(404, "not_found", "Document was not found.")
    requested = model or settings.primary_model
    allowed = {settings.primary_model, settings.comparison_model}
    if requested not in allowed:
        raise ApiError(400, "model_not_allowed", "The model is not one of the configured research aliases.")
    _require_budget_room(store, settings, requested, tenant_id)
    return store.create_job(
        tenant_id=tenant_id,
        document_id=document_id,
        requested_model=requested,
        max_active_jobs=settings.tenant_max_active_jobs,
        max_daily_jobs=settings.tenant_max_daily_jobs,
    )


def _require_budget_room(store: ServingStore, settings: Settings, model_id: str, tenant_id: str) -> None:
    estimate = estimate_cost(model_id, 1, OUTPUT_TOKEN_RESERVE)
    if estimate.estimated_usd is None:
        raise ApiError(400, "price_unavailable", "This request has no usable price snapshot.")
    minimum = estimate.estimated_usd * settings.cost_safety_multiplier
    try:
        cap = serving_cap(settings.pilot_budget_usd, settings.dev_eval_budget_usd, settings.serving_budget_usd)
    except ServingBudgetError as exc:
        raise ApiError(503, "budget_not_configured", "The serving budget is not configured.") from exc
    if store.holds() + minimum > cap:
        raise ApiError(409, "budget_exhausted", "The configured budget cannot cover another extraction.")
    organization_holds = getattr(store, "organization_holds", None)
    organization_cap = getattr(store, "organization_cap", None)
    if callable(organization_holds) and callable(organization_cap):
        if organization_holds(tenant_id) + minimum > organization_cap(tenant_id):
            raise ApiError(409, "budget_exhausted", "The configured budget cannot cover another extraction.")


# The submission default is the primary research alias. It is not a production winner.
DEFAULT_MODEL = PRIMARY_MODEL_ID
