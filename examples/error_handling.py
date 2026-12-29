"""Demonstrate typed SDK error handling, health checks, raw tool calls, and offline mocking.

Runs completely offline using ``beforewear.standin.StandIn`` + ``httpx.MockTransport`` so
you can see how to write deterministic unit tests for ``NotAuthorized``, ``Refused``, and
``NotEnoughFunds`` without network access or spending funds.

    python examples/error_handling.py
"""

from __future__ import annotations

import httpx

from beforewear import Client, NotAuthorized, NotEnoughFunds, Refused
from beforewear.standin import StandIn


def main() -> None:
    # 1. Health check and low-level raw tool call
    bw = Client()
    print("ping() ok:", bw.ping())
    structured, _ = bw.call("garment.list")
    print("raw garment.list count:", structured.get("total"))

    # 2. Invalid token -> NotAuthorized
    try:
        bad = Client("vbl_pat_invalid", transport=httpx.MockTransport(StandIn()))
        bad.garments.list()
    except NotAuthorized as err:
        print(f"Caught NotAuthorized : {err}")

    # 3. Invalid garment / print area -> Refused
    try:
        bw.garments.get("nonexistent-garment-id")
    except Refused as err:
        print(f"Caught Refused       : {err}")

    # 4. Zero balance -> NotEnoughFunds (subclass of Refused)
    empty_balance = StandIn()
    empty_balance.balance_cents = 0
    broke = Client(StandIn.TOKEN, transport=httpx.MockTransport(empty_balance))
    design = broke.designs.create("vb-py-aop-hood", "M", "Budget test")
    try:
        broke.designs.generate(design.id, "botanical illustration")
    except NotEnoughFunds as err:
        print(f"Caught NotEnoughFunds: {err}")


if __name__ == "__main__":
    main()
