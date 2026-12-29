"""Ask the design generator for a design in words, then see it on the garment's own models.

The generator costs a generated design's price, from the balance (offline, the stand-in charges its own pretend
balance). Its words can come from a mural or abstract preset.

    python examples/generate.py
    BEFOREWEAR_TOKEN=vbl_pat_... python examples/generate.py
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
        words = next(p.words for p in bw.presets.list(kind="mural"))
        balance = bw.balance.get()
        print(f"balance ${balance.balance_cents / 100:.2f}; drawing: {words}")

        design = bw.designs.create("vb-py-aop-hood", "L", "Generated hoodie")
        run = bw.designs.generate(design.id, words)
        design = bw.designs.wait(run)  # a run takes minutes on the hosted server
        drawing = next(layer for layer in design.layers if layer.kind == "generated")
        print(f"drawn on: {', '.join(drawing.areas)}")

        for picture in bw.mockups.render(design.id, views=["front", "back", "side"]).pictures:
            print(f"mockup {picture.model} {picture.view}: {picture.path}")


if __name__ == "__main__":
    main()
