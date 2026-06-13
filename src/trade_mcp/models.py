"""Pydantic input models for TradeMCP tools.

All tool inputs are validated through these models. This is a core MCP
reliability practice: the LLM may send malformed or hallucinated arguments, so
the schema is the first line of defense. Pydantic rejects bad input *before* any
business logic runs, and the Field descriptions double as the schema the model
sees when deciding how to call the tool.
"""

from __future__ import annotations

from typing import Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator

from .formatting import ResponseFormat


class _BaseInput(BaseModel):
    """Shared config: strip whitespace, validate on assignment, forbid extras."""

    model_config = ConfigDict(
        str_strip_whitespace=True,
        validate_assignment=True,
        extra="forbid",
    )

    response_format: ResponseFormat = Field(
        default=ResponseFormat.MARKDOWN,
        description="Output format: 'markdown' for human-readable or 'json' for machine-readable",
    )


class GetIndicatorsInput(_BaseInput):
    """Input for fetching technical indicators for one symbol."""

    symbol: str = Field(
        ...,
        description="NSE ticker symbol, case-insensitive (e.g. 'RELIANCE', 'TCS', 'INFY')",
        min_length=1,
        max_length=30,
    )

    @field_validator("symbol")
    @classmethod
    def normalize_symbol(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("symbol cannot be empty")
        return v.strip().upper()


class PortfolioInput(_BaseInput):
    """Input for portfolio snapshot (no parameters beyond output format)."""


class PortfolioRiskInput(_BaseInput):
    """Input for portfolio risk metrics (no parameters beyond output format)."""


class ListBacktestsInput(_BaseInput):
    """Input for listing backtest runs with pagination."""

    limit: Optional[int] = Field(
        default=10,
        description="Maximum number of runs to return (1-50)",
        ge=1,
        le=50,
    )
    offset: Optional[int] = Field(
        default=0,
        description="Number of runs to skip, for pagination",
        ge=0,
    )


class GetBacktestInput(_BaseInput):
    """Input for fetching one backtest run by ID."""

    run_id: str = Field(
        ...,
        description="Backtest run identifier as returned by trade_list_backtests "
                    "(e.g. 'bt_ema_crossover_reliance_0427')",
        min_length=1,
        max_length=120,
    )
