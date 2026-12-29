"""Inspect library fabrics and create a custom-coloured fabric of your own.

Runs offline against the built-in StandIn mock server by default; with BEFOREWEAR_TOKEN
(a Personal Access Token from Studio -> Connect) it runs against Beforewear's hosted
server (creating a custom fabric is free and requires the ``build:write`` scope).

    python examples/custom_fabric.py
    BEFOREWEAR_TOKEN=vbl_pat_... python examples/custom_fabric.py
"""

from __future__ import annotations

import os

from beforewear import URL, Client, Refused


def main() -> None:
    token = os.environ.get("BEFOREWEAR_TOKEN")
    ctx = Client(token, url=os.environ.get("BEFOREWEAR_URL", URL)) if token else Client.offline()

    with ctx as bw:
        print("Library fabrics:")
        buildable = []
        for fabric in bw.fabrics.list():
            tag = "buildable" if fabric.buildable else fabric.kind or "trim"
            gsm = f"{fabric.gsm:g} gsm" if fabric.gsm is not None else "n/a"
            print(f"  - {fabric.id:28s} | {fabric.name} ({gsm}, {tag})")
            if fabric.buildable:
                buildable.append(fabric)

        # Open the full fabric page (drape physics, visual relief, and sewing profile)
        base = buildable[0]
        page = bw.fabrics.get(base.id)
        print(f"\nDetailed page for {page.name} ({page.id}):")
        if page.sewn:
            print(f"  sewing profile : {page.sewn.name} ({page.sewn.profile})")
        if page.drape:
            print(
                f"  drape physics  : {page.drape.gsm:g} gsm, bending length {page.drape.bending_length_cm} cm, "
                f"stretch {page.drape.stretch_n_per_m} N/m"
            )
        if page.look:
            print(f"  surface look   : relief={page.look.relief}, roughness={page.look.roughness}, sheen={page.look.sheen}")

        # Create a custom-dyed fabric inheriting the library fabric's drape physics
        custom_name = "Deep Forest Fleece"
        try:
            custom = bw.fabrics.make(
                base.id,
                custom_name,
                colour="#1e3a2f",
                roughness=0.65,
                sheen=0.12,
            )
            print(
                f"\nCreated custom fabric: {custom.id} "
                f"({custom.name}, {custom.colour.hex if custom.colour else 'undyed'})"
            )
        except Refused as err:
            # Re-running against a live organization where this name already exists
            print(f"\nSkipped creation ({err})")

        yours = bw.fabrics.yours()
        print(f"\nYour custom fabrics ({len(yours)}):")
        for item in yours:
            hex_code = item.colour.hex if item.colour else "undyed"
            parent = item.based_on.id if item.based_on else "?"
            print(f"  - {item.id} | {item.name} ({hex_code}, based on {parent})")


if __name__ == "__main__":
    main()
