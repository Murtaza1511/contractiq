"""Hard stop for API spend.

The gate uses the snapshot price times `cost_safety_multiplier`. The alias
page says the request is billed at the routed model, so the snapshot is not
treated as a permanent price. A missing snapshot, or a prompt in the
undocumented 272,000-token override band, refuses the call instead of
inventing a dollar figure.

After the call, the provider usage cost is what counts as spent. When the
provider omits cost on a request that may have run, the reserved estimate is
debited so the run does not continue as if the call were free. A request the
provider rejects before work (auth, payment, bad schema) debits zero.
"""

import threading
import uuid
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Protocol

from contractiq.cost import CostEstimate, estimate_cost
from contractiq.extraction.errors import BudgetExhausted, PriceUnavailable


@dataclass(frozen=True)
class Reservation:
    estimate: CostEstimate
    reserved_usd: Decimal
    token: str = field(default_factory=lambda: uuid.uuid4().hex)


@dataclass
class Reconciliation:
    estimated_usd: Decimal | None
    reserved_usd: Decimal
    provider_usd: Decimal | None
    debited_usd: Decimal
    note: str


class BudgetController:
    def __init__(
        self,
        *,
        pilot_cap_usd: Decimal,
        dev_cap_usd: Decimal,
        safety_multiplier: Decimal,
        output_token_reserve: int,
    ) -> None:
        if safety_multiplier < 1:
            raise ValueError("safety multiplier must be at least 1")
        if output_token_reserve < 0:
            raise ValueError("output reserve must be non-negative")
        self.pilot_cap_usd = pilot_cap_usd
        self.dev_cap_usd = dev_cap_usd
        self.cap_usd = min(pilot_cap_usd, dev_cap_usd)
        self.safety_multiplier = safety_multiplier
        self.output_token_reserve = output_token_reserve
        self.spent_usd = Decimal("0")
        self.exhausted = False
        self.entries: list[Reconciliation] = []
        self._lock = threading.Lock()
        self._in_flight = Decimal("0")
        self._open: dict[str, Decimal] = {}

    def reserve(self, model_id: str, input_tokens: int) -> Reservation:
        with self._lock:
            if self.exhausted:
                raise BudgetExhausted(str(self.spent_usd), "0", str(self.cap_usd))
            estimate = estimate_cost(model_id, input_tokens, self.output_token_reserve)
            if estimate.estimated_usd is None:
                raise PriceUnavailable(estimate.note or "no usable price for this request")
            reserved = estimate.estimated_usd * self.safety_multiplier
            if self.spent_usd + self._in_flight + reserved > self.cap_usd:
                # An overlapping reservation can clear. Only a request that does not
                # fit the committed spend permanently closes the budget.
                if self._in_flight == 0:
                    self.exhausted = True
                raise BudgetExhausted(str(self.spent_usd), str(reserved), str(self.cap_usd))
            token = uuid.uuid4().hex
            self._in_flight += reserved
            self._open[token] = reserved
            return Reservation(estimate=estimate, reserved_usd=reserved, token=token)

    def commit(
        self,
        reservation: Reservation,
        *,
        provider_usd: Decimal | None,
        input_tokens: int | None,
        output_tokens: int | None,
        rejected_before_work: bool,
        cost_malformed: bool = False,
        provider_cost_text: str | None = None,
    ) -> Reconciliation:
        del provider_cost_text
        with self._lock:
            return self._commit_locked(
                reservation,
                provider_usd=provider_usd,
                input_tokens=input_tokens,
                output_tokens=output_tokens,
                rejected_before_work=rejected_before_work,
                cost_malformed=cost_malformed,
            )

    def _commit_locked(
        self,
        reservation: Reservation,
        *,
        provider_usd: Decimal | None,
        input_tokens: int | None,
        output_tokens: int | None,
        rejected_before_work: bool,
        cost_malformed: bool = False,
    ) -> Reconciliation:
        held = self._open.pop(reservation.token, None)
        if held is None:
            raise RuntimeError("budget reservation was already committed or was never opened")
        self._in_flight -= held
        estimated = reservation.estimate.estimated_usd
        debited, note = settle_reservation(
            reservation,
            provider_usd=provider_usd,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            rejected_before_work=rejected_before_work,
            cost_malformed=cost_malformed,
        )
        self.spent_usd += debited
        if self.spent_usd > self.cap_usd:
            self.exhausted = True
        entry = Reconciliation(
            estimated_usd=estimated,
            reserved_usd=reservation.reserved_usd,
            provider_usd=provider_usd,
            debited_usd=debited,
            note=note,
        )
        self.entries.append(entry)
        return entry


def settle_reservation(
    reservation: Reservation,
    *,
    provider_usd: Decimal | None,
    input_tokens: int | None,
    output_tokens: int | None,
    rejected_before_work: bool,
    cost_malformed: bool = False,
) -> tuple[Decimal, str]:
    """Choose the debit. A negative or malformed provider cost does not reduce the hold."""
    if cost_malformed:
        return reservation.reserved_usd, "provider cost was malformed; debited the reserve"
    usable_provider = provider_usd if provider_usd is not None and provider_usd >= 0 else None
    if provider_usd is not None and provider_usd < 0:
        return reservation.reserved_usd, "provider cost was negative; debited the reserve"
    if usable_provider is not None:
        if usable_provider > reservation.reserved_usd:
            return usable_provider, "provider cost exceeded the reserve; debited the provider usage cost"
        return usable_provider, "debited the provider usage cost"
    if rejected_before_work:
        return Decimal("0"), "provider rejected the request before work; debited 0"
    # A missing provider bill stays missing. The reserve is the fail-closed debit.
    # Token counts are not turned into a substitute provider cost.
    del input_tokens, output_tokens
    return reservation.reserved_usd, "provider omitted cost; debited the reserve"


def diagnostic_provider_cost(raw: object) -> str | None:
    """Keep a short cost token for the ledger. Drop anything that could be document text."""
    text = str(raw).strip()
    if not text or len(text) > 64 or any(character in text for character in "\r\n"):
        return None
    return text


class BudgetPort(Protocol):
    """What the pipeline needs from a budget. Research runs and the API each supply one."""

    def reserve(self, model_id: str, input_tokens: int) -> Reservation: ...

    def commit(
        self,
        reservation: Reservation,
        *,
        provider_usd: Decimal | None,
        input_tokens: int | None,
        output_tokens: int | None,
        rejected_before_work: bool,
        cost_malformed: bool = False,
        provider_cost_text: str | None = None,
    ) -> Reconciliation: ...
