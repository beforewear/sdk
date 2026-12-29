"""Dress a library garment: a design with a base colour, your logo and lettering, then mockups and print files.

Runs offline against the built-in StandIn server by default; with BEFOREWEAR_TOKEN (a personal token
made in Studio -> Connect) it runs on Beforewear's hosted server and the design opens in Studio.

    python examples/dress_a_garment.py
    BEFOREWEAR_TOKEN=vbl_pat_... python examples/dress_a_garment.py
"""

from __future__ import annotations

import os
from pathlib import Path

from beforewear import URL, Client

HERE = Path(__file__).resolve().parent


def main() -> None:
    token = os.environ.get("BEFOREWEAR_TOKEN")
    out_dir = HERE / "output"
    ctx = (
        Client(token, url=os.environ.get("BEFOREWEAR_URL", URL), out_dir=out_dir)
        if token
        else Client.offline(out_dir=out_dir)
    )

    with ctx as bw:
        hoodie = bw.garments.get("vb-py-aop-hood")
        print(f"{hoodie.name}: sizes {', '.join(s.size for s in hoodie.sizes)}")

        design = bw.designs.create(hoodie.id, "L", "Northwind club hoodie", base_colour="navy")
        print("areas:", ", ".join(a.area for a in design.areas))
        design = bw.designs.place(design.id, "front", artwork=HERE / "logo.png", width_cm=24, y=0.3)
        if design.note:
            print("placement note:", design.note)
        design = bw.designs.place(design.id, "left sleeve", text="EST. 2026", width_cm=18, rotate=True, colour="cream")
        lettering = design.layers[-1]
        design = bw.designs.place(design.id, layer=lettering.id, y=0.4)  # a little lower down the sleeve
        print("design:", design.say)
        print("opens in Studio:", design.url)

        shots = bw.mockups.render(design.id, views=["front", "back"])
        for picture in shots.pictures:
            print(f"mockup {picture.model} {picture.view}: {picture.path}")
        files = bw.designs.export(design.id)
        print(f"print files ({len(files.files)} pieces): {files.path}")


if __name__ == "__main__":
    main()
