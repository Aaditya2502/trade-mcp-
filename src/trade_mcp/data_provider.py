"""Data provider layer for TradeMCP.

This module is the *seam* between the MCP server and the underlying trading
system. Right now it returns deterministic, simulated data so the server is
fully runnable and demoable without live brokerage credentials.

To wire in a real backend (e.g. the AutoTrade Bot's Zerodha Kite + pandas-ta
stack), implement the same method signatures in a new class that subclasses
``MarketDataProvider`` and inject it in ``server.py``. The MCP layer never needs
to change — it depends on this interface, not on any concrete data source.

Design note (interview talking point):
    The provider is an abstract base class precisely so the protocol/tool layer
    stays decoupled from data sourcing. Tools validate input and format output;
    the provider owns "where the numbers come from". This is the dependency-
    inversion boundary that lets the same server run against simulated data in
    CI and live data in production.
"""

from __future__ import annotations

import hashlib
import math
from abc import ABC, abstractmethod
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional


def _stable_seed(*parts: str) -> int:
    """Derive a stable integer seed from string parts.

    Using a hash keeps simulated data deterministic per-symbol so that demos
    and tests are reproducible (the same symbol always yields the same numbers).
    """
    joined = "|".join(parts)
    digest = hashlib.sha256(joined.encode("utf-8")).hexdigest()
    return int(digest[:8], 16)


class MarketDataProvider(ABC):
    """Abstract interface every data backend must implement.

    Concrete implementations: ``SimulatedMarketDataProvider`` (default) or a
    future ``KiteMarketDataProvider`` wrapping the live AutoTrade Bot.
    """

    @abstractmethod
    async def get_indicators(self, symbol: str) -> Dict[str, Any]:
        """Return latest technical indicators for a symbol."""

    @abstractmethod
    async def get_portfolio(self) -> Dict[str, Any]:
        """Return current holdings/positions and cash balance."""

    @abstractmethod
    async def get_portfolio_risk(self) -> Dict[str, Any]:
        """Return aggregate portfolio risk metrics."""

    @abstractmethod
    async def list_backtests(self, limit: int, offset: int) -> Dict[str, Any]:
        """Return a paginated list of backtest run summaries."""

    @abstractmethod
    async def get_backtest(self, run_id: str) -> Optional[Dict[str, Any]]:
        """Return full results for one backtest run, or None if not found."""


class SimulatedMarketDataProvider(MarketDataProvider):
    """Deterministic, in-memory data source for local dev, CI, and demos.

    Numbers are synthesized from a stable hash of their inputs so they look
    realistic and stay constant across runs without any external dependency.
    """

    # A small fixed universe so list/detail tools have stable content.
    _SYMBOL_UNIVERSE = [
        "RELIANCE", "TCS", "INFY", "HDFCBANK", "ICICIBANK",
        "SBIN", "BHARTIARTL", "ITC", "WIPRO", "TATAMOTORS",
    ]

    _STRATEGIES = ["ema_crossover", "rsi_meanrev", "macd_trend", "bollinger_breakout"]

    def _known_symbols(self) -> set[str]:
        return set(self._SYMBOL_UNIVERSE)

    async def get_indicators(self, symbol: str) -> Dict[str, Any]:
        symbol = symbol.upper()
        if symbol not in self._known_symbols():
            # Mirrors how a real provider signals an unknown instrument.
            raise KeyError(symbol)

        seed = _stable_seed("indicators", symbol)
        base_price = 200 + (seed % 3000)
        rsi = 30 + (seed % 40)  # keep within a believable 30-70 band
        macd = round(math.sin(seed) * 5, 3)
        signal = round(math.cos(seed) * 5, 3)

        return {
            "symbol": symbol,
            "as_of": datetime.now(timezone.utc).isoformat(),
            "last_price": round(base_price + (seed % 100) / 10, 2),
            "indicators": {
                "rsi_14": rsi,
                "ema_20": round(base_price * 0.98, 2),
                "ema_50": round(base_price * 0.95, 2),
                "macd": macd,
                "macd_signal": signal,
                "macd_histogram": round(macd - signal, 3),
                "atr_14": round((seed % 50) / 10 + 1, 2),
            },
            "signal": "bullish" if macd > signal else "bearish",
        }

    async def get_portfolio(self) -> Dict[str, Any]:
        positions: List[Dict[str, Any]] = []
        invested = 0.0
        current = 0.0

        # Use the first 5 symbols as held positions.
        for symbol in self._SYMBOL_UNIVERSE[:5]:
            seed = _stable_seed("position", symbol)
            qty = 10 + (seed % 90)
            avg_cost = round(200 + (seed % 3000) + (seed % 100) / 10, 2)
            ltp = round(avg_cost * (0.9 + (seed % 25) / 100), 2)
            position_invested = round(avg_cost * qty, 2)
            position_value = round(ltp * qty, 2)
            invested += position_invested
            current += position_value
            positions.append({
                "symbol": symbol,
                "quantity": qty,
                "avg_cost": avg_cost,
                "last_price": ltp,
                "invested": position_invested,
                "market_value": position_value,
                "unrealized_pnl": round(position_value - position_invested, 2),
                "unrealized_pnl_pct": round((position_value / position_invested - 1) * 100, 2),
            })

        cash = 50000.0
        return {
            "as_of": datetime.now(timezone.utc).isoformat(),
            "cash_balance": cash,
            "invested": round(invested, 2),
            "market_value": round(current, 2),
            "total_equity": round(current + cash, 2),
            "unrealized_pnl": round(current - invested, 2),
            "position_count": len(positions),
            "positions": positions,
        }

    async def get_portfolio_risk(self) -> Dict[str, Any]:
        portfolio = await self.get_portfolio()
        equity = portfolio["total_equity"]
        positions = portfolio["positions"]

        # Largest position as a share of equity = simple concentration measure.
        largest = max((p["market_value"] for p in positions), default=0.0)
        concentration = round((largest / equity) * 100, 2) if equity else 0.0

        seed = _stable_seed("risk", "portfolio")
        return {
            "as_of": datetime.now(timezone.utc).isoformat(),
            "total_equity": equity,
            "max_position_concentration_pct": concentration,
            "portfolio_beta": round(0.8 + (seed % 60) / 100, 2),
            "value_at_risk_95_1d": round(equity * (0.01 + (seed % 20) / 1000), 2),
            "sharpe_ratio_30d": round(0.5 + (seed % 200) / 100, 2),
            "max_drawdown_pct": round((seed % 25) + 5.0, 2),
            "open_circuit_breakers": [],
            "risk_budget_used_pct": round((seed % 70) + 10.0, 2),
        }

    def _all_backtest_runs(self) -> List[Dict[str, str]]:
        """Return structured run descriptors (id, strategy, symbol).

        Strategy/symbol are tracked as explicit fields rather than parsed back
        out of the run_id, since strategy names themselves contain underscores
        (e.g. "ema_crossover") which makes string-splitting the ID unreliable.
        """
        runs: List[Dict[str, str]] = []
        for strat in self._STRATEGIES:
            for symbol in self._SYMBOL_UNIVERSE[:3]:
                run_seed = _stable_seed("backtest", strat, symbol)
                run_id = f"bt_{strat}_{symbol}_{run_seed % 10000:04d}".lower()
                runs.append({"run_id": run_id, "strategy": strat, "symbol": symbol})
        return runs

    def _find_run(self, run_id: str) -> Optional[Dict[str, str]]:
        run_id = run_id.lower()
        return next((r for r in self._all_backtest_runs() if r["run_id"] == run_id), None)

    async def list_backtests(self, limit: int, offset: int) -> Dict[str, Any]:
        all_runs = self._all_backtest_runs()
        total = len(all_runs)
        page = all_runs[offset:offset + limit]

        summaries: List[Dict[str, Any]] = []
        for run in page:
            seed = _stable_seed(run["run_id"])
            ran_at = datetime.now(timezone.utc) - timedelta(days=seed % 90)
            summaries.append({
                "run_id": run["run_id"],
                "strategy": run["strategy"],
                "symbol": run["symbol"],
                "ran_at": ran_at.isoformat(),
                "total_return_pct": round((seed % 800) / 10 - 20, 2),
                "sharpe_ratio": round((seed % 300) / 100, 2),
            })

        returned = len(summaries)
        has_more = total > offset + returned
        return {
            "total": total,
            "count": returned,
            "offset": offset,
            "items": summaries,
            "has_more": has_more,
            "next_offset": offset + returned if has_more else None,
        }

    async def get_backtest(self, run_id: str) -> Optional[Dict[str, Any]]:
        run = self._find_run(run_id)
        if run is None:
            return None

        seed = _stable_seed(run["run_id"])
        trades = 20 + (seed % 180)
        win_rate = round(40 + (seed % 40) + (seed % 10) / 10, 2)
        total_return = round((seed % 800) / 10 - 20, 2)
        ran_at = datetime.now(timezone.utc) - timedelta(days=seed % 90)

        return {
            "run_id": run["run_id"],
            "strategy": run["strategy"],
            "symbol": run["symbol"],
            "ran_at": ran_at.isoformat(),
            "period": {
                "start": (ran_at - timedelta(days=365)).date().isoformat(),
                "end": ran_at.date().isoformat(),
            },
            "metrics": {
                "total_return_pct": total_return,
                "annualized_return_pct": round(total_return * 0.85, 2),
                "sharpe_ratio": round((seed % 300) / 100, 2),
                "sortino_ratio": round((seed % 350) / 100, 2),
                "max_drawdown_pct": round((seed % 30) + 5.0, 2),
                "win_rate_pct": win_rate,
                "total_trades": trades,
                "profit_factor": round(1.0 + (seed % 150) / 100, 2),
            },
            "starting_capital": 100000.0,
            "ending_capital": round(100000.0 * (1 + total_return / 100), 2),
        }
