from decimal import Decimal

from contractiq.config import COMPARISON_MODEL_ID, PRIMARY_MODEL_ID, Settings
from contractiq.cost import check_budget, estimate_cost
from contractiq.logging import configure_logging, get_logger


def test_settings_do_not_require_an_api_key(monkeypatch) -> None:
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    settings = Settings(_env_file=None)
    assert settings.openrouter_api_key == ""
    assert settings.primary_model == PRIMARY_MODEL_ID == "~openai/gpt-luna-latest"
    assert settings.comparison_model == COMPARISON_MODEL_ID == "~openai/gpt-terra-latest"
    assert settings.pilot_budget_usd == Decimal("5")
    assert settings.dev_eval_budget_usd == Decimal("15")


def test_cost_estimate_uses_the_published_base_rate() -> None:
    estimate = estimate_cost("~openai/gpt-luna-latest", 1_000, 1_000)
    assert estimate.estimated_usd == Decimal("0.0006")
    terra = estimate_cost("~openai/gpt-terra-latest", 1_000, 0)
    assert terra.estimated_usd == Decimal("0.001")


def test_override_band_does_not_invent_a_price() -> None:
    estimate = estimate_cost("~openai/gpt-luna-latest", 272_000, 10)
    assert estimate.estimated_usd is None
    assert estimate.note is not None


def test_unknown_model_has_no_fabricated_price() -> None:
    estimate = estimate_cost("not-a-real-model", 10, 10)
    assert estimate.estimated_usd is None


def test_budget_caps() -> None:
    assert check_budget(Decimal("5"), Decimal("5")).within_cap
    assert not check_budget(Decimal("5.01"), Decimal("5")).within_cap
    assert check_budget(Decimal("15"), Decimal("15")).within_cap


def test_logging_emits_json(capsys) -> None:
    configure_logging("INFO")
    get_logger(document_id="doc-1").info("ingested", pages=2)
    captured = capsys.readouterr().out
    assert "ingested" in captured
    assert "doc-1" in captured
