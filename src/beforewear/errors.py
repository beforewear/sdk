"""What the server refused, as errors a script can tell apart."""

from __future__ import annotations


class BeforewearError(Exception):
    """What the server refused or could not do, in a sentence for the person who asked."""


class NotAuthorized(BeforewearError):
    """No token, or one the server does not take: unknown, revoked, or not a Beforewear organization's."""


class Refused(BeforewearError):
    """The server refused the call: its sentence says why (an unknown garment, a size not built, an area...)."""


class NotEnoughFunds(Refused):
    """The balance does not cover the call; funds are added in Studio, on the account page."""
