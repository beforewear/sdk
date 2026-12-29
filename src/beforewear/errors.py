"""Typed exceptions raised by the Beforewear Python SDK.

Every error raised by ``Client`` inherits from :class:`BeforewearError`.
"""

from __future__ import annotations


class BeforewearError(Exception):
    """Base class for all errors raised by the Beforewear SDK."""


class NotAuthorized(BeforewearError):
    """Missing, unknown, revoked, or insufficient token (``HTTP 401`` or open-door sign-in refusal)."""


class Refused(BeforewearError):
    """The server refused the tool call; ``str(err)`` explains why."""

    def __init__(self, message: str, *, code: str | None = None) -> None:
        super().__init__(message)
        self.code = code


class NotEnoughFunds(Refused):
    """The organization balance does not cover the call; add funds in Studio -> Account."""

    def __init__(self, message: str, *, code: str | None = "budget_exceeded") -> None:
        super().__init__(message, code=code)


class RateLimited(Refused):
    """The server rate-limited the request or its workers are busy; retry after ``retry_after`` seconds."""

    def __init__(self, message: str, *, retry_after: int | None = None, code: str | None = "rate_limited") -> None:
        super().__init__(message, code=code)
        self.retry_after = retry_after


class TransportError(BeforewearError):
    """Network, TLS, timeout, or unexpected HTTP status error communicating with Beforewear."""


class ProtocolError(BeforewearError):
    """The server returned malformed JSON, SSE framing, or an unexpected response shape."""
