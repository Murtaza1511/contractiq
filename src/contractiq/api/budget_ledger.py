"""SQLite budget used by API workers. Several processes share one database file."""

from decimal import Decimal

from contractiq.cost import estimate_cost
from contractiq.extraction.budget import Reconciliation, Reservation
from contractiq.extraction.errors import PriceUnavailable
from contractiq.api.store import ServingStore


class LedgerBudget:
    """Pipeline budget port backed by `budget_reservations`."""

    def __init__(
        self,
        store: ServingStore,
        job_id: str,
        *,
        cap_usd: Decimal,
        safety_multiplier: Decimal,
        output_token_reserve: int,
    ) -> None:
        if safety_multiplier < 1:
            raise ValueError("safety multiplier must be at least 1")
        self.store = store
        self.job_id = job_id
        self.cap_usd = cap_usd
        self.safety_multiplier = safety_multiplier
        self.output_token_reserve = output_token_reserve

    def reserve(self, model_id: str, input_tokens: int) -> Reservation:
        estimate = estimate_cost(model_id, input_tokens, self.output_token_reserve)
        if estimate.estimated_usd is None:
            raise PriceUnavailable(estimate.note or "no usable price for this request")
        reserved = estimate.estimated_usd * self.safety_multiplier
        token = self.store.try_reserve(
            job_id=self.job_id,
            estimated_usd=estimate.estimated_usd,
            reserved_usd=reserved,
            cap_usd=self.cap_usd,
        )
        return Reservation(estimate=estimate, reserved_usd=reserved, token=token)

    def commit(
        self,
        reservation: Reservation,
        *,
        provider_usd: Decimal | None,
        input_tokens: int | None,
        output_tokens: int | None,
        rejected_before_work: bool,
    ) -> Reconciliation:
        estimated, debited, note = self.store.commit_reservation(
            reservation.token,
            provider_usd=provider_usd,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            rejected_before_work=rejected_before_work,
        )
        return Reconciliation(
            estimated_usd=estimated,
            reserved_usd=reservation.reserved_usd,
            provider_usd=provider_usd,
            debited_usd=debited,
            note=note,
        )
