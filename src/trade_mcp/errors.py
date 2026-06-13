"""Centralized error handling for TradeMCP tools.

Keeping error formatting in one place means every tool returns errors in the
same shape, and the messages stay *actionable* — they tell the agent what to do
next, not just that something failed. This is a deliberate MCP design practice:
the LLM reads these strings and decides its next move, so vague errors like
"something went wrong" actively harm tool-use reliability.
"""

from __future__ import annotations


class ToolError(Exception):
    """Base class for errors that should be surfaced to the agent as text."""


class UnknownSymbolError(ToolError):
    """Raised when a requested instrument is not in the tradable universe."""


def format_error(exc: Exception) -> str:
    """Convert an exception into a clear, actionable agent-facing message.

    Args:
        exc (Exception): The exception raised during tool execution.

    Returns:
        str: A single-line message beginning with "Error:" that, where possible,
        suggests a concrete next step for the agent.
    """
    if isinstance(exc, UnknownSymbolError):
        return (
            f"Error: Unknown symbol '{exc}'. "
            "Use a valid NSE symbol (e.g. 'RELIANCE', 'TCS', 'INFY')."
        )
    if isinstance(exc, KeyError):
        # Raised by the provider when a symbol is missing.
        return (
            f"Error: Unknown symbol {exc}. "
            "Check the ticker and retry with a symbol in the tradable universe."
        )
    if isinstance(exc, ValueError):
        return f"Error: Invalid input — {exc}"
    return f"Error: Unexpected {type(exc).__name__} while processing the request."
