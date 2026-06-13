"""Shared response formatting for TradeMCP tools.

Every tool supports two output formats:
  - markdown: compact, human-readable, optimized for the agent's context window
  - json: complete structured data for programmatic consumption

Centralizing this keeps tools DRY and guarantees consistent formatting. The
markdown formatters deliberately omit verbose metadata and humanize timestamps,
because the agent pays a context-token cost for everything a tool returns.
"""

from __future__ import annotations

import json
from datetime import datetime
from enum import Enum
from typing import Any, Dict, List


class ResponseFormat(str, Enum):
    """Output format selector shared by all tool inputs."""

    MARKDOWN = "markdown"
    JSON = "json"


def to_json(payload: Any) -> str:
    """Serialize a payload as indented JSON."""
    return json.dumps(payload, indent=2, default=str)


def humanize_ts(iso_ts: str) -> str:
    """Render an ISO timestamp as 'YYYY-MM-DD HH:MM UTC' for readability."""
    try:
        dt = datetime.fromisoformat(iso_ts)
        return dt.strftime("%Y-%m-%d %H:%M UTC")
    except (ValueError, TypeError):
        return iso_ts


def format_indicators_md(data: Dict[str, Any]) -> str:
    """Format indicator data as markdown."""
    ind = data["indicators"]
    lines = [
        f"# Indicators — {data['symbol']}",
        f"_As of {humanize_ts(data['as_of'])}_",
        "",
        f"- **Last price**: ₹{data['last_price']}",
        f"- **Signal**: {data['signal'].upper()}",
        f"- **RSI (14)**: {ind['rsi_14']}",
        f"- **EMA 20 / 50**: {ind['ema_20']} / {ind['ema_50']}",
        f"- **MACD / signal / hist**: {ind['macd']} / {ind['macd_signal']} / {ind['macd_histogram']}",
        f"- **ATR (14)**: {ind['atr_14']}",
    ]
    return "\n".join(lines)


def format_portfolio_md(data: Dict[str, Any]) -> str:
    """Format portfolio data as markdown."""
    lines = [
        "# Portfolio",
        f"_As of {humanize_ts(data['as_of'])}_",
        "",
        f"- **Total equity**: ₹{data['total_equity']:,}",
        f"- **Cash**: ₹{data['cash_balance']:,}",
        f"- **Invested**: ₹{data['invested']:,}",
        f"- **Market value**: ₹{data['market_value']:,}",
        f"- **Unrealized P&L**: ₹{data['unrealized_pnl']:,}",
        f"- **Positions**: {data['position_count']}",
        "",
        "## Holdings",
    ]
    for p in data["positions"]:
        lines.append(
            f"- **{p['symbol']}** ×{p['quantity']} @ ₹{p['avg_cost']} "
            f"→ ₹{p['last_price']} "
            f"({p['unrealized_pnl_pct']:+}%, ₹{p['unrealized_pnl']:,})"
        )
    return "\n".join(lines)


def format_risk_md(data: Dict[str, Any]) -> str:
    """Format portfolio risk metrics as markdown."""
    breakers = data["open_circuit_breakers"]
    breaker_line = ", ".join(breakers) if breakers else "none"
    return "\n".join([
        "# Portfolio Risk",
        f"_As of {humanize_ts(data['as_of'])}_",
        "",
        f"- **Total equity**: ₹{data['total_equity']:,}",
        f"- **Max position concentration**: {data['max_position_concentration_pct']}%",
        f"- **Portfolio beta**: {data['portfolio_beta']}",
        f"- **1-day VaR (95%)**: ₹{data['value_at_risk_95_1d']:,}",
        f"- **Sharpe (30d)**: {data['sharpe_ratio_30d']}",
        f"- **Max drawdown**: {data['max_drawdown_pct']}%",
        f"- **Risk budget used**: {data['risk_budget_used_pct']}%",
        f"- **Open circuit breakers**: {breaker_line}",
    ])


def format_backtest_list_md(data: Dict[str, Any]) -> str:
    """Format a paginated backtest list as markdown."""
    lines = [
        "# Backtest Runs",
        f"Showing {data['count']} of {data['total']} (offset {data['offset']})",
        "",
    ]
    for item in data["items"]:
        lines.append(
            f"- `{item['run_id']}` — {item['strategy']} on {item['symbol']} "
            f"| return {item['total_return_pct']:+}% | Sharpe {item['sharpe_ratio']} "
            f"| {humanize_ts(item['ran_at'])}"
        )
    if data["has_more"]:
        lines.append("")
        lines.append(f"_More results available — next offset: {data['next_offset']}_")
    return "\n".join(lines)


def format_backtest_detail_md(data: Dict[str, Any]) -> str:
    """Format a single backtest result as markdown."""
    m = data["metrics"]
    return "\n".join([
        f"# Backtest — {data['run_id']}",
        f"{data['strategy']} on {data['symbol']} "
        f"({data['period']['start']} → {data['period']['end']})",
        "",
        f"- **Total return**: {m['total_return_pct']:+}%",
        f"- **Annualized**: {m['annualized_return_pct']:+}%",
        f"- **Sharpe / Sortino**: {m['sharpe_ratio']} / {m['sortino_ratio']}",
        f"- **Max drawdown**: {m['max_drawdown_pct']}%",
        f"- **Win rate**: {m['win_rate_pct']}% over {m['total_trades']} trades",
        f"- **Profit factor**: {m['profit_factor']}",
        f"- **Capital**: ₹{data['starting_capital']:,} → ₹{data['ending_capital']:,}",
    ])
