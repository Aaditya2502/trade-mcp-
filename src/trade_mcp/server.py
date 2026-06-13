#!/usr/bin/env python3
"""TradeMCP — an MCP server exposing trading analytics to LLM agents.

Phase 1 (this file) implements the read-only surface: technical indicators,
portfolio snapshot, portfolio risk, and backtest browsing. All tools are
annotated ``readOnlyHint=True`` and never touch live capital.

Write operations (e.g. placing trades) are intentionally *not* here — in
Phase 2 they live behind a human-in-the-loop approval gate. Keeping read and
write strictly separated is the central security decision of this project: an
agent can freely explore analytics, but anything that moves money requires
explicit human confirmation.

Architecture:
    server.py        — protocol/tool layer (this file): validate, call, format
    data_provider.py — data layer (swap simulated → live without touching tools)
    models.py        — Pydantic input schemas
    formatting.py    — shared markdown/JSON formatting
    errors.py        — centralized, actionable error messages

Run locally (stdio transport):
    python -m trade_mcp.server

The transport is configurable via the TRADE_MCP_TRANSPORT env var ('stdio' or
'streamable_http'); stdio is the default for local tool use.
"""

from __future__ import annotations

import os

from mcp.server.fastmcp import FastMCP

from .data_provider import MarketDataProvider, SimulatedMarketDataProvider
from .errors import format_error
from .formatting import (
    ResponseFormat,
    format_backtest_detail_md,
    format_backtest_list_md,
    format_indicators_md,
    format_portfolio_md,
    format_risk_md,
    to_json,
)
from .models import (
    GetBacktestInput,
    GetIndicatorsInput,
    ListBacktestsInput,
    PortfolioInput,
    PortfolioRiskInput,
)

# --- Server + data provider wiring -----------------------------------------
# The provider is the single injection point. Replace this one line with a
# live implementation (e.g. KiteMarketDataProvider) and every tool below works
# unchanged against real data.
mcp = FastMCP("trade_mcp")
_provider: MarketDataProvider = SimulatedMarketDataProvider()


# --- Tools ------------------------------------------------------------------
@mcp.tool(
    name="trade_get_indicators",
    annotations={
        "title": "Get Technical Indicators",
        "readOnlyHint": True,
        "destructiveHint": False,
        "idempotentHint": True,
        "openWorldHint": False,
    },
)
async def trade_get_indicators(params: GetIndicatorsInput) -> str:
    """Get the latest technical indicators for a single NSE symbol.

    Returns a snapshot of common momentum/trend indicators (RSI, EMAs, MACD,
    ATR) plus a derived bullish/bearish signal. Read-only; computes nothing on
    live capital.

    Args:
        params (GetIndicatorsInput): Validated input containing:
            - symbol (str): NSE ticker, case-insensitive (e.g. "RELIANCE")
            - response_format (ResponseFormat): "markdown" (default) or "json"

    Returns:
        str: Markdown summary, or JSON with this schema:
        {
            "symbol": str,            # normalized uppercase ticker
            "as_of": str,             # ISO 8601 UTC timestamp
            "last_price": float,
            "indicators": {
                "rsi_14": float, "ema_20": float, "ema_50": float,
                "macd": float, "macd_signal": float, "macd_histogram": float,
                "atr_14": float
            },
            "signal": str             # "bullish" | "bearish"
        }
        On failure: "Error: <actionable message>"

    Examples:
        - "What's the RSI on Infosys?" -> symbol="INFY"
        - "Is Reliance bullish right now?" -> symbol="RELIANCE"
        - Don't use to place a trade — this tool is read-only analytics.
    """
    try:
        data = await _provider.get_indicators(params.symbol)
        if params.response_format == ResponseFormat.JSON:
            return to_json(data)
        return format_indicators_md(data)
    except Exception as exc:  # noqa: BLE001 — converted to agent-facing text
        return format_error(exc)


@mcp.tool(
    name="trade_get_portfolio",
    annotations={
        "title": "Get Portfolio Snapshot",
        "readOnlyHint": True,
        "destructiveHint": False,
        "idempotentHint": True,
        "openWorldHint": False,
    },
)
async def trade_get_portfolio(params: PortfolioInput) -> str:
    """Get the current portfolio: holdings, cash, equity, and unrealized P&L.

    Read-only snapshot of all open positions with per-position and aggregate
    profit/loss.

    Args:
        params (PortfolioInput): Validated input containing:
            - response_format (ResponseFormat): "markdown" (default) or "json"

    Returns:
        str: Markdown summary, or JSON with this schema:
        {
            "as_of": str,             # ISO 8601 UTC timestamp
            "cash_balance": float,
            "invested": float,
            "market_value": float,
            "total_equity": float,
            "unrealized_pnl": float,
            "position_count": int,
            "positions": [
                {
                    "symbol": str, "quantity": int, "avg_cost": float,
                    "last_price": float, "invested": float,
                    "market_value": float, "unrealized_pnl": float,
                    "unrealized_pnl_pct": float
                }
            ]
        }
        On failure: "Error: <actionable message>"

    Examples:
        - "How is my portfolio doing?" -> default markdown
        - "Give me my positions as JSON" -> response_format="json"
    """
    try:
        data = await _provider.get_portfolio()
        if params.response_format == ResponseFormat.JSON:
            return to_json(data)
        return format_portfolio_md(data)
    except Exception as exc:  # noqa: BLE001
        return format_error(exc)


@mcp.tool(
    name="trade_get_portfolio_risk",
    annotations={
        "title": "Get Portfolio Risk Metrics",
        "readOnlyHint": True,
        "destructiveHint": False,
        "idempotentHint": True,
        "openWorldHint": False,
    },
)
async def trade_get_portfolio_risk(params: PortfolioRiskInput) -> str:
    """Get aggregate risk metrics for the current portfolio.

    Surfaces concentration, beta, Value-at-Risk, Sharpe, drawdown, risk-budget
    usage, and any open circuit breakers. Read-only.

    Args:
        params (PortfolioRiskInput): Validated input containing:
            - response_format (ResponseFormat): "markdown" (default) or "json"

    Returns:
        str: Markdown summary, or JSON with this schema:
        {
            "as_of": str,                          # ISO 8601 UTC timestamp
            "total_equity": float,
            "max_position_concentration_pct": float,
            "portfolio_beta": float,
            "value_at_risk_95_1d": float,
            "sharpe_ratio_30d": float,
            "max_drawdown_pct": float,
            "open_circuit_breakers": [str],
            "risk_budget_used_pct": float
        }
        On failure: "Error: <actionable message>"

    Examples:
        - "How concentrated is my portfolio?" -> read concentration_pct
        - "What's my 1-day VaR?" -> read value_at_risk_95_1d
    """
    try:
        data = await _provider.get_portfolio_risk()
        if params.response_format == ResponseFormat.JSON:
            return to_json(data)
        return format_risk_md(data)
    except Exception as exc:  # noqa: BLE001
        return format_error(exc)


@mcp.tool(
    name="trade_list_backtests",
    annotations={
        "title": "List Backtest Runs",
        "readOnlyHint": True,
        "destructiveHint": False,
        "idempotentHint": True,
        "openWorldHint": False,
    },
)
async def trade_list_backtests(params: ListBacktestsInput) -> str:
    """List available backtest runs, most useful for discovering run IDs.

    Returns a paginated list of run summaries. Pair this with
    trade_get_backtest to drill into a specific run's full metrics.

    Args:
        params (ListBacktestsInput): Validated input containing:
            - limit (Optional[int]): Max runs to return, 1-50 (default 10)
            - offset (Optional[int]): Runs to skip for pagination (default 0)
            - response_format (ResponseFormat): "markdown" (default) or "json"

    Returns:
        str: Markdown summary, or JSON with this schema:
        {
            "total": int,             # total runs available
            "count": int,             # runs in this page
            "offset": int,            # current offset
            "items": [
                {
                    "run_id": str, "strategy": str, "symbol": str,
                    "ran_at": str, "total_return_pct": float,
                    "sharpe_ratio": float
                }
            ],
            "has_more": bool,
            "next_offset": int | null # offset for the next page, if any
        }
        On failure: "Error: <actionable message>"

    Examples:
        - "What backtests have I run?" -> default page
        - "Show me the next 10 backtests" -> offset=10
    """
    try:
        data = await _provider.list_backtests(limit=params.limit, offset=params.offset)
        if params.response_format == ResponseFormat.JSON:
            return to_json(data)
        return format_backtest_list_md(data)
    except Exception as exc:  # noqa: BLE001
        return format_error(exc)


@mcp.tool(
    name="trade_get_backtest",
    annotations={
        "title": "Get Backtest Result",
        "readOnlyHint": True,
        "destructiveHint": False,
        "idempotentHint": True,
        "openWorldHint": False,
    },
)
async def trade_get_backtest(params: GetBacktestInput) -> str:
    """Get full metrics for a single backtest run by its ID.

    Use trade_list_backtests first to find a valid run_id, then call this for
    the detailed performance breakdown (returns, Sharpe/Sortino, drawdown, win
    rate, profit factor, capital curve endpoints).

    Args:
        params (GetBacktestInput): Validated input containing:
            - run_id (str): Run identifier from trade_list_backtests
            - response_format (ResponseFormat): "markdown" (default) or "json"

    Returns:
        str: Markdown summary, or JSON with this schema:
        {
            "run_id": str, "strategy": str, "symbol": str, "ran_at": str,
            "period": {"start": str, "end": str},
            "metrics": {
                "total_return_pct": float, "annualized_return_pct": float,
                "sharpe_ratio": float, "sortino_ratio": float,
                "max_drawdown_pct": float, "win_rate_pct": float,
                "total_trades": int, "profit_factor": float
            },
            "starting_capital": float,
            "ending_capital": float
        }
        On failure (including unknown run_id): "Error: <actionable message>"

    Examples:
        - "How did bt_ema_crossover_reliance_0427 perform?" -> that run_id
        - Don't guess run IDs — list them first with trade_list_backtests.
    """
    try:
        data = await _provider.get_backtest(params.run_id)
        if data is None:
            return (
                f"Error: No backtest found with run_id '{params.run_id}'. "
                "Call trade_list_backtests to see valid run IDs."
            )
        if params.response_format == ResponseFormat.JSON:
            return to_json(data)
        return format_backtest_detail_md(data)
    except Exception as exc:  # noqa: BLE001
        return format_error(exc)


def main() -> None:
    """Entry point. Transport is selected via TRADE_MCP_TRANSPORT env var."""
    transport = os.getenv("TRADE_MCP_TRANSPORT", "stdio")
    if transport == "streamable_http":
        port = int(os.getenv("TRADE_MCP_PORT", "8000"))
        mcp.settings.port = port
        mcp.run(transport="streamable_http")
    else:
        mcp.run()


if __name__ == "__main__":
    main()
