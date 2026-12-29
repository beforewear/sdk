"""Demonstrate typed SDK error handling, Open Garment Door auth boundaries, and offline mocking.

Runs completely offline using ``Client.offline()``, ``Client.open(transport=...)``, and
``httpx.MockTransport`` so you can write deterministic unit tests for ``NotAuthorized``,
``Refused``, ``NotEnoughFunds``, and ``RateLimited`` without network access or spending funds.

    python examples/error_handling.py
"""

from __future__ import annotations

import httpx

from beforewear import Client, NotAuthorized, NotEnoughFunds, RateLimited, Refused
from beforewear.standin import StandIn


def main() -> None:
    # 1. Health check and low-level raw tool call against StandIn
    with Client.offline() as bw:
        print("ping() ok:", bw.ping())
        structured, _ = bw.call("garment.list")
        print("raw garment.list count:", structured.get("total"))

        # 2. Invalid garment / print area -> Refused (with structured code)
        try:
            bw.garments.get("nonexistent-garment-id")
        except Refused as err:
            print(f"Caught Refused       : [{err.code}] {err}")

    # 3. Unauthenticated Open Garment Door: find() succeeds, account tools raise NotAuthorized
    with Client.open(transport=httpx.MockTransport(StandIn())) as open_bw:
        found = open_bw.garments.find("hoodie")
        print(f"Open door find() ok  : {len(found.garments)} match(es)")
        try:
            open_bw.designs.list()
        except NotAuthorized as err:
            print(f"Caught NotAuthorized : {err}")

    # 4. Invalid token -> NotAuthorized
    try:
        with Client("vbl_pat_invalid", transport=httpx.MockTransport(StandIn())) as bad:
            bad.garments.list()
    except NotAuthorized as err:
        print(f"Caught bad token     : {err}")

    # 5. Zero balance -> NotEnoughFunds (subclass of Refused)
    empty_balance = StandIn()
    empty_balance.balance_cents = 0
    with Client.offline(standin=empty_balance) as broke:
        design = broke.designs.create("vb-py-aop-hood", "M", "Budget test")
        try:
            broke.designs.generate(design.id, "botanical illustration")
        except NotEnoughFunds as err:
            print(f"Caught NotEnoughFunds: [{err.code}] {err}")

    # 6. HTTP 429 -> RateLimited with retry_after
    def throttled(_: httpx.Request) -> httpx.Response:
        return httpx.Response(429, headers={"Retry-After": "45"}, json={"message": "Daily visitor quota reached."})

    with Client.open(transport=httpx.MockTransport(throttled)) as limited:
        try:
            limited.garments.find("hoodie")
        except RateLimited as err:
            print(f"Caught RateLimited   : retry_after={err.retry_after}s ({err})")


if __name__ == "__main__":
    main()
