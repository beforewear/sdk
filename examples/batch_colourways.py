"""Generate a multi-colourway capsule collection with mockups and print-ready ZIP exports.

Demonstrates iterating over colourways, placing artwork, motif presets, and lettering,
editing layers in place, and writing outputs into per-colourway folders using ``to=``.

    python examples/batch_colourways.py
    BEFOREWEAR_TOKEN=vbl_pat_... python examples/batch_colourways.py
"""

from __future__ import annotations

import os
from pathlib import Path

from beforewear import URL, Client

HERE = Path(__file__).resolve().parent
OUT = HERE / "output" / "colourways"

CAPSULE = [
    {"slug": "navy-gold", "base": "navy", "text": "NORTHWIND // 01", "ink": "cream"},
    {"slug": "sage-ink", "base": "sage", "text": "NORTHWIND // 02", "ink": "black"},
    {"slug": "cream-navy", "base": "cream", "text": "NORTHWIND // 03", "ink": "navy"},
]


def main() -> None:
    token = os.environ.get("BEFOREWEAR_TOKEN")
    ctx = (
        Client(token, url=os.environ.get("BEFOREWEAR_URL", URL), out_dir=OUT)
        if token
        else Client.offline(out_dir=OUT)
    )

    with ctx as bw:
        hoodie = bw.garments.get("vb-py-aop-hood")
        motif = next((p for p in bw.presets.list(kind="motif")), None)

        created_ids: list[str] = []
        for item in CAPSULE:
            design = bw.designs.create(hoodie.id, "L", f"Capsule {item['slug']}", base_colour=item["base"])
            design = bw.designs.place(design.id, "front", artwork=HERE / "logo.png", width_cm=22, y=0.28)
            if motif is not None:
                design = bw.designs.place(design.id, "back", preset=motif.id, width_cm=24, y=0.35)
            design = bw.designs.place(
                design.id,
                "left sleeve",
                text=item["text"],
                width_cm=18,
                rotate=True,
                colour=item["ink"],
            )

            # Demonstrate updating a design name and adjusting a layer in place
            design = bw.designs.update(design.id, name=f"Capsule — {item['slug'].upper()}")
            sleeve_layer = design.layers[-1]
            design = bw.designs.place(design.id, layer=sleeve_layer.id, y=0.42)
            if design.note:
                print(f"  note ({item['slug']}): {design.note}")

            folder = OUT / item["slug"]
            shots = bw.mockups.render(design.id, views=["front", "back"], to=folder)
            print_zip = bw.designs.export(design.id, to=folder)
            created_ids.append(design.id)

            print(
                f"{item['slug']:12s} | layers={len(design.layers)} | mockups={len(shots.pictures)} | "
                f"zip={Path(print_zip.path).name} | {design.url}"
            )

        print(f"\nTotal saved designs in session: {len(bw.designs.list(limit=10))} (created {len(created_ids)})")


if __name__ == "__main__":
    main()
