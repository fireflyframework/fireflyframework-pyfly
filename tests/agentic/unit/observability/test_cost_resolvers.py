import dataclasses
from decimal import Decimal
from unittest.mock import MagicMock, patch

import pytest

from pyfly.agentic.observability.cost_resolvers import (
    DEFAULT_RESOLVERS,
    CostContext,
    UnknownModelCostError,
    genai_prices_cost,
    provider_reported_cost,
    resolve_cost,
)


def test_cost_context_defaults() -> None:
    ctx = CostContext(model="openai:gpt-4o", input_tokens=100, output_tokens=50)
    assert ctx.cache_creation_tokens == 0
    assert ctx.cache_read_tokens == 0
    assert ctx.reasoning_tokens == 0
    assert ctx.provider_payload is None


def test_cost_context_is_frozen() -> None:
    ctx = CostContext(model="x", input_tokens=1, output_tokens=1)
    with pytest.raises(dataclasses.FrozenInstanceError):
        ctx.model = "y"  # type: ignore[misc]


def test_provider_reported_cost_openrouter() -> None:
    ctx = CostContext(
        model="openrouter:any/model",
        input_tokens=1,
        output_tokens=1,
        provider_payload={"usage": {"cost": 0.0123}},
    )
    assert provider_reported_cost(ctx) == 0.0123


def test_provider_reported_cost_absent_returns_none() -> None:
    ctx = CostContext(model="x", input_tokens=1, output_tokens=1, provider_payload={})
    assert provider_reported_cost(ctx) is None


def test_provider_reported_cost_no_payload_returns_none() -> None:
    ctx = CostContext(model="x", input_tokens=1, output_tokens=1, provider_payload=None)
    assert provider_reported_cost(ctx) is None


def test_provider_reported_cost_malformed_returns_none() -> None:
    ctx = CostContext(
        model="x",
        input_tokens=1,
        output_tokens=1,
        provider_payload={"usage": {"cost": "not-a-number"}},
    )
    assert provider_reported_cost(ctx) is None


def _price_calc(total: float) -> MagicMock:
    """Build a stand-in PriceCalculation with the given total_price."""
    m = MagicMock()
    m.total_price = Decimal(str(total))
    return m


def test_genai_prices_basic_input_output() -> None:
    captured: dict = {}

    def fake_calc(usage, model_ref, *, provider_id=None, **_):
        captured["usage"] = usage
        captured["model_ref"] = model_ref
        captured["provider_id"] = provider_id
        return _price_calc(0.0075)

    with patch("pyfly.agentic.observability.cost_resolvers.calc_price", side_effect=fake_calc):
        cost = genai_prices_cost(
            CostContext(
                model="openai:gpt-4o",
                input_tokens=1000,
                output_tokens=500,
            )
        )
    assert cost == pytest.approx(0.0075)
    assert captured["model_ref"] == "gpt-4o"
    assert captured["provider_id"] == "openai"
    # No cache, no reasoning: Usage.input_tokens should equal ctx.input_tokens.
    assert captured["usage"].input_tokens == 1000
    assert captured["usage"].output_tokens == 500


def test_genai_prices_folds_cache_tokens_into_usage_input() -> None:
    """Usage.input_tokens must be TOTAL prompt (uncached + cache_creation + cache_read).

    genai-prices subtracts cache portions internally; passing only the
    uncached portion makes it raise ValueError.
    """
    captured: dict = {}

    def fake_calc(usage, model_ref, *, provider_id=None, **_):
        captured["usage"] = usage
        return _price_calc(0.0)

    ctx = CostContext(
        model="anthropic:claude-3-5-sonnet-latest",
        input_tokens=100,
        output_tokens=50,
        cache_creation_tokens=1000,
        cache_read_tokens=5000,
    )
    with patch("pyfly.agentic.observability.cost_resolvers.calc_price", side_effect=fake_calc):
        genai_prices_cost(ctx)
    u = captured["usage"]
    assert u.input_tokens == 100 + 1000 + 5000
    assert u.cache_write_tokens == 1000
    assert u.cache_read_tokens == 5000


def test_genai_prices_folds_reasoning_into_output() -> None:
    captured: dict = {}

    def fake_calc(usage, model_ref, *, provider_id=None, **_):
        captured["usage"] = usage
        return _price_calc(0.0)

    ctx = CostContext(model="openai:o3", input_tokens=100, output_tokens=50, reasoning_tokens=200)
    with patch("pyfly.agentic.observability.cost_resolvers.calc_price", side_effect=fake_calc):
        genai_prices_cost(ctx)
    assert captured["usage"].output_tokens == 50 + 200


def test_genai_prices_unknown_model_warns_every_call(caplog: pytest.LogCaptureFixture) -> None:
    """Per issue #174 every unresolved call must surface; no module-level dedup."""
    with (
        patch("pyfly.agentic.observability.cost_resolvers.calc_price", side_effect=LookupError("not found")),
        caplog.at_level("WARNING"),
    ):
        assert genai_prices_cost(CostContext(model="unknown:foo", input_tokens=1, output_tokens=1)) is None
        assert genai_prices_cost(CostContext(model="unknown:foo", input_tokens=1, output_tokens=1)) is None
    warnings = [r for r in caplog.records if "unknown" in r.message.lower() or "no entry" in r.message.lower()]
    assert len(warnings) == 2


def test_genai_prices_swallows_other_exceptions() -> None:
    with patch("pyfly.agentic.observability.cost_resolvers.calc_price", side_effect=RuntimeError("boom")):
        assert genai_prices_cost(CostContext(model="x", input_tokens=1, output_tokens=1)) is None


def test_genai_prices_no_provider_prefix_passes_none_provider() -> None:
    captured: dict = {}

    def fake_calc(usage, model_ref, *, provider_id=None, **_):
        captured["model_ref"] = model_ref
        captured["provider_id"] = provider_id
        return _price_calc(0.0)

    with patch("pyfly.agentic.observability.cost_resolvers.calc_price", side_effect=fake_calc):
        genai_prices_cost(CostContext(model="gpt-4o", input_tokens=1, output_tokens=1))
    assert captured["model_ref"] == "gpt-4o"
    assert captured["provider_id"] is None


def test_resolve_cost_uses_first_non_none() -> None:
    def always_one(_ctx: CostContext) -> float | None:
        return 1.23

    def never_called(_ctx: CostContext) -> float | None:
        raise AssertionError("should not be called")

    ctx = CostContext(model="x", input_tokens=1, output_tokens=1)
    assert resolve_cost(ctx, [always_one, never_called]) == 1.23


def test_resolve_cost_falls_through_to_next() -> None:
    def abstain(_ctx: CostContext) -> float | None:
        return None

    def answer(_ctx: CostContext) -> float | None:
        return 7.0

    ctx = CostContext(model="x", input_tokens=1, output_tokens=1)
    assert resolve_cost(ctx, [abstain, answer]) == 7.0


def test_resolve_cost_all_none_returns_none() -> None:
    def abstain(_ctx: CostContext) -> float | None:
        return None

    ctx = CostContext(model="x", input_tokens=1, output_tokens=1)
    assert resolve_cost(ctx, [abstain, abstain]) is None


def test_resolve_cost_strict_raises_on_full_miss() -> None:
    def abstain(_ctx: CostContext) -> float | None:
        return None

    ctx = CostContext(model="unknown:foo", input_tokens=1, output_tokens=1)
    with pytest.raises(UnknownModelCostError) as excinfo:
        resolve_cost(ctx, [abstain], strict=True)
    assert excinfo.value.model == "unknown:foo"


def test_resolve_cost_strict_does_not_raise_when_resolved() -> None:
    def answer(_ctx: CostContext) -> float | None:
        return 4.2

    ctx = CostContext(model="x", input_tokens=1, output_tokens=1)
    assert resolve_cost(ctx, [answer], strict=True) == 4.2


def test_resolve_cost_strict_reads_config_when_unset(monkeypatch: pytest.MonkeyPatch) -> None:
    def abstain(_ctx: CostContext) -> float | None:
        return None

    fake_cfg = MagicMock()
    fake_cfg.cost_strict = True
    monkeypatch.setattr(
        "pyfly.agentic.observability.cost_resolvers.get_config",
        lambda: fake_cfg,
    )
    ctx = CostContext(model="unknown:foo", input_tokens=1, output_tokens=1)
    with pytest.raises(UnknownModelCostError):
        resolve_cost(ctx, [abstain])


def test_resolve_cost_default_chain_used_when_none() -> None:
    # Default chain = [provider_reported_cost, genai_prices_cost].
    # With a payload carrying cost, provider_reported_cost wins; genai-prices
    # is not consulted (no patch needed).
    ctx = CostContext(
        model="openrouter:x",
        input_tokens=1,
        output_tokens=1,
        provider_payload={"usage": {"cost": 0.42}},
    )
    assert resolve_cost(ctx) == 0.42


def test_default_resolvers_is_tuple() -> None:
    assert isinstance(DEFAULT_RESOLVERS, tuple)
    # provider-reported, the framework's own rows, then genai-prices.
    assert len(DEFAULT_RESOLVERS) == 3


# ---------------------------------------------------------------------------
# Price rows a host adds for a model the catalogue does not know
# ---------------------------------------------------------------------------


@pytest.fixture
def unpublished_model(monkeypatch: pytest.MonkeyPatch) -> str:
    from pyfly.agentic.observability import cost_resolvers

    monkeypatch.setitem(cost_resolvers.FRAMEWORK_PRICE_TABLE, "claude-next-9", cost_resolvers.PriceRow(2.0, 10.0))
    return "claude-next-9"


@pytest.mark.parametrize(
    "form", ["anthropic:{}", "{}", "bedrock:us.anthropic.{}-v1:0", "anthropic:{}-20270401", "google-vertex:{}@20270401"]
)
def test_a_price_row_covers_every_reference_to_its_model(unpublished_model: str, form: str) -> None:
    from pyfly.agentic.observability.cost_resolvers import resolve_cost

    ctx = CostContext(
        model=form.format(unpublished_model),
        input_tokens=1_000_000,
        output_tokens=1_000_000,
        cache_creation_tokens=1_000_000,
        cache_read_tokens=1_000_000,
    )
    # $2 input + $2 * 1.25 cache write + $2 * 0.10 cache read + $10 output
    assert resolve_cost(ctx, strict=True) == pytest.approx(2.0 + 2.5 + 0.2 + 10.0)


def test_a_price_row_does_not_price_the_next_version_of_its_model(unpublished_model: str) -> None:
    from pyfly.agentic.observability.cost_resolvers import framework_price_table_cost

    ctx = CostContext(model=f"anthropic:{unpublished_model}-5", input_tokens=1, output_tokens=1)
    assert framework_price_table_cost(ctx) is None


@pytest.mark.parametrize(
    ("model", "usd"),
    [
        ("anthropic:claude-opus-5-5", 4 + 20),
        ("anthropic:claude-opus-5-6", 4 + 20),
        ("anthropic:claude-sonnet-5-6", 2 + 10),
        ("anthropic:claude-fable-5-2", 8 + 40),
        ("anthropic:claude-fable-5", 10 + 50),
        ("bedrock:global.anthropic.claude-opus-5-5", 4 + 20),
        ("bedrock:eu.anthropic.claude-opus-5-5", 4.4 + 22),
        ("bedrock:eu.anthropic.claude-sonnet-5", 2.2 + 11),
    ],
)
def test_each_claude_model_costs_its_own_published_price(model: str, usd: float) -> None:
    from pyfly.agentic.observability.cost_resolvers import resolve_cost

    ctx = CostContext(model=model, input_tokens=1_000_000, output_tokens=1_000_000)
    assert resolve_cost(ctx, strict=True) == pytest.approx(usd)


def test_a_claude_model_without_a_price_is_unknown_and_not_the_price_of_an_older_one() -> None:
    from pyfly.agentic.observability.cost_resolvers import UnknownModelCostError, resolve_cost

    with pytest.raises(UnknownModelCostError):
        resolve_cost(CostContext(model="anthropic:claude-opus-5-99", input_tokens=1, output_tokens=1), strict=True)
