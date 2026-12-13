"""Token and cost estimates from the OpenRouter models index.

The index snapshot was taken on 2026-12-11. Prices are USD per token.

OpenRouter's model pages also say these aliases are billed at the concrete
model that serves the request. `estimate_cost` is a budget estimate for the
published base rate. A real call must store the provider's usage cost when
the response includes one. This module does not make network calls.

When the prompt reaches the published 272,000-token override band, the
estimate is withheld. The index does not document whether the override
replaces the whole-request price or only the excess, so a dollar figure
there would be invented.
"""

from decimal import Decimal

from pydantic import BaseModel, Field

OVERRIDE_PROMPT_TOKENS = 272_000

_Price = tuple[Decimal, Decimal]

# (prompt USD per token, completion USD per token) at the base tier.
PRICE_PER_TOKEN: dict[str, _Price] = {
    "~openai/gpt-luna-latest": (Decimal("0.0000001"), Decimal("0.0000005")),
    "~openai/gpt-terra-latest": (Decimal("0.000001"), Decimal("0.000005")),
}

PRICING_SOURCE = "openrouter.ai/api/v1/models snapshot 2026-12-11"


class CostEstimate(BaseModel):
    model_id: str
    input_tokens: int = Field(ge=0)
    output_tokens: int = Field(ge=0)
    estimated_usd: Decimal | None
    pricing_source: str
    note: str | None = None


class BudgetCheck(BaseModel):
    spent_usd: Decimal
    cap_usd: Decimal
    within_cap: bool


def estimate_cost(model_id: str, input_tokens: int, output_tokens: int) -> CostEstimate:
    if input_tokens < 0 or output_tokens < 0:
        raise ValueError("token counts must be non-negative")
    rates = PRICE_PER_TOKEN.get(model_id)
    if rates is None:
        return CostEstimate(
            model_id=model_id,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            estimated_usd=None,
            pricing_source=PRICING_SOURCE,
            note="no price snapshot for this model id",
        )
    if input_tokens >= OVERRIDE_PROMPT_TOKENS:
        return CostEstimate(
            model_id=model_id,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            estimated_usd=None,
            pricing_source=PRICING_SOURCE,
            note=(
                "prompt is in the published override band; "
                "use the provider usage cost instead of an estimated figure"
            ),
        )
    prompt_rate, completion_rate = rates
    usd = prompt_rate * input_tokens + completion_rate * output_tokens
    return CostEstimate(
        model_id=model_id,
        input_tokens=input_tokens,
        output_tokens=output_tokens,
        estimated_usd=usd,
        pricing_source=PRICING_SOURCE,
        note="base-tier estimate; the provider usage cost is authoritative",
    )


def check_budget(spent_usd: Decimal, cap_usd: Decimal) -> BudgetCheck:
    return BudgetCheck(spent_usd=spent_usd, cap_usd=cap_usd, within_cap=spent_usd <= cap_usd)
