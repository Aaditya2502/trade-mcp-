"""Tests for TradeMCP tools and data provider.

These exercise the tool functions end-to-end against the simulated provider,
covering: happy paths, both output formats, input validation, pagination, and
error handling for unknown symbols / run IDs.
"""

import json

import pytest
from pydantic import ValidationError

from trade_mcp.data_provider import SimulatedMarketDataProvider
from trade_mcp.formatting import ResponseFormat
from trade_mcp.models import (
    GetBacktestInput,
    GetIndicatorsInput,
    ListBacktestsInput,
    PortfolioInput,
)
from trade_mcp.server import (
    trade_get_backtest,
    trade_get_indicators,
    trade_get_portfolio,
    trade_get_portfolio_risk,
    trade_list_backtests,
)


# --- Input validation -------------------------------------------------------
def test_symbol_is_normalized_to_uppercase():
    params = GetIndicatorsInput(symbol="  reliance ")
    assert params.symbol == "RELIANCE"


def test_empty_symbol_rejected():
    with pytest.raises(ValidationError):
        GetIndicatorsInput(symbol="   ")


def test_extra_fields_forbidden():
    with pytest.raises(ValidationError):
        GetIndicatorsInput(symbol="TCS", bogus="x")


def test_limit_out_of_range_rejected():
    with pytest.raises(ValidationError):
        ListBacktestsInput(limit=999)


# --- trade_get_indicators ---------------------------------------------------
@pytest.mark.asyncio
async def test_get_indicators_markdown():
    out = await trade_get_indicators(GetIndicatorsInput(symbol="RELIANCE"))
    assert "Indicators — RELIANCE" in out
    assert "RSI (14)" in out


@pytest.mark.asyncio
async def test_get_indicators_json_is_valid():
    out = await trade_get_indicators(
        GetIndicatorsInput(symbol="TCS", response_format=ResponseFormat.JSON)
    )
    data = json.loads(out)
    assert data["symbol"] == "TCS"
    assert "rsi_14" in data["indicators"]


@pytest.mark.asyncio
async def test_get_indicators_unknown_symbol_returns_error():
    out = await trade_get_indicators(GetIndicatorsInput(symbol="NOTREAL"))
    assert out.startswith("Error:")
    assert "NOTREAL" in out


@pytest.mark.asyncio
async def test_indicators_are_deterministic():
    a = await trade_get_indicators(
        GetIndicatorsInput(symbol="INFY", response_format=ResponseFormat.JSON)
    )
    b = await trade_get_indicators(
        GetIndicatorsInput(symbol="INFY", response_format=ResponseFormat.JSON)
    )
    assert json.loads(a)["last_price"] == json.loads(b)["last_price"]


# --- trade_get_portfolio ----------------------------------------------------
@pytest.mark.asyncio
async def test_get_portfolio_has_positions():
    out = await trade_get_portfolio(
        PortfolioInput(response_format=ResponseFormat.JSON)
    )
    data = json.loads(out)
    assert data["position_count"] == len(data["positions"])
    assert data["total_equity"] == pytest.approx(
        data["market_value"] + data["cash_balance"]
    )


# --- trade_get_portfolio_risk ----------------------------------------------
@pytest.mark.asyncio
async def test_get_risk_concentration_is_percentage():
    out = await trade_get_portfolio_risk(
        PortfolioInput(response_format=ResponseFormat.JSON)
    )
    data = json.loads(out)
    assert 0 <= data["max_position_concentration_pct"] <= 100


# --- trade_list_backtests / trade_get_backtest ------------------------------
@pytest.mark.asyncio
async def test_list_backtests_pagination():
    page1 = json.loads(await trade_list_backtests(
        ListBacktestsInput(limit=5, offset=0, response_format=ResponseFormat.JSON)
    ))
    assert page1["count"] == 5
    assert page1["has_more"] is True
    assert page1["next_offset"] == 5

    page2 = json.loads(await trade_list_backtests(
        ListBacktestsInput(limit=5, offset=5, response_format=ResponseFormat.JSON)
    ))
    # Pages must not overlap.
    ids1 = {i["run_id"] for i in page1["items"]}
    ids2 = {i["run_id"] for i in page2["items"]}
    assert ids1.isdisjoint(ids2)


@pytest.mark.asyncio
async def test_get_backtest_roundtrip_from_list():
    listing = json.loads(await trade_list_backtests(
        ListBacktestsInput(limit=1, response_format=ResponseFormat.JSON)
    ))
    run_id = listing["items"][0]["run_id"]
    detail = await trade_get_backtest(
        GetBacktestInput(run_id=run_id, response_format=ResponseFormat.JSON)
    )
    data = json.loads(detail)
    assert data["run_id"] == run_id
    assert "sharpe_ratio" in data["metrics"]


@pytest.mark.asyncio
async def test_get_backtest_unknown_id_returns_error():
    out = await trade_get_backtest(GetBacktestInput(run_id="bt_does_not_exist"))
    assert out.startswith("Error:")
    assert "trade_list_backtests" in out


@pytest.mark.asyncio
async def test_multiword_strategy_name_preserved():
    """Regression: strategy names with underscores (e.g. 'ema_crossover')
    must survive intact and not be truncated by ID parsing."""
    listing = json.loads(await trade_list_backtests(
        ListBacktestsInput(limit=50, response_format=ResponseFormat.JSON)
    ))
    strategies = {item["strategy"] for item in listing["items"]}
    assert "ema_crossover" in strategies
    assert "bollinger_breakout" in strategies
    # Symbols should be clean tickers, not strategy-name fragments.
    symbols = {item["symbol"] for item in listing["items"]}
    assert symbols <= {"RELIANCE", "TCS", "INFY"}


# --- provider directly ------------------------------------------------------
@pytest.mark.asyncio
async def test_provider_unknown_symbol_raises():
    provider = SimulatedMarketDataProvider()
    with pytest.raises(KeyError):
        await provider.get_indicators("FAKE")
