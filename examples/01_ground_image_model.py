"""Ground any image or video generator in a real Beforewear garment — no API key required.

Uses Beforewear's free, unauthenticated Open Garment Door (``Client.open()``) to:
1. Search real garments built from real sewing patterns in plain words.
2. Preserve any requested colour from the query for dyed garments, fetch front + back on-model
   reference JPEGs (preview renders up to 800 px wide), fabric/weight facts, and ``must_stay`` rules.
3. Emit a ready-to-paste prompt block + JSON manifest for FLUX, Gemini, OpenAI Image, or video models.

    python examples/01_ground_image_model.py "heavyweight black hoodie"
    python examples/01_ground_image_model.py "black cotton tee" --size L
    python examples/01_ground_image_model.py --offline "heavyweight black hoodie"
"""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path

from beforewear import URL, Client
from beforewear.client import _infer_colour

HERE = Path(__file__).resolve().parent


def main() -> None:
    parser = argparse.ArgumentParser(description="Fetch real garment references for image/video generators (no token).")
    parser.add_argument("query", nargs="?", default="heavyweight black hoodie", help="Plain-English garment search")
    parser.add_argument("--colour", default=None, help="Optional garment colour (e.g. black, cream)")
    parser.add_argument("--size", default="M", help="Target garment size (default: M)")
    parser.add_argument("--scene", default="Editorial street portrait at golden hour in Tokyo, 50mm lens", help="Scene")
    parser.add_argument("--out", type=Path, default=HERE / "output" / "reference", help="Output folder for JPEGs")
    parser.add_argument("--offline", action="store_true", help="Run against the built-in offline StandIn server")
    args = parser.parse_args()

    url = os.environ.get("BEFOREWEAR_URL", URL)
    with Client.offline(out_dir=args.out) if args.offline else Client.open(url=url, out_dir=args.out) as bw:
        found = bw.garments.find(args.query, colour=args.colour)
        if not found.garments:
            raise SystemExit(f"No garments matched {args.query!r}.")

        print(f"Matches for {args.query!r} (closest={found.closest}):")
        for idx, item in enumerate(found.garments, 1):
            print(f"  {idx}. {item.name} ({item.garment_id}) — {item.weight} | sizes: {', '.join(item.sizes)}")

        pick = found.garments[0]
        colour = args.colour or _infer_colour(args.query, pick.colours, pick.print_kind)
        ref = bw.garments.reference(pick.garment_id, colour=colour, size=args.size, to=args.out)

        print(f"\nReference set for {ref.name} (size {ref.size}):")
        for pic in ref.pictures:
            print(f"  {pic.view:6s} -> {pic.path or pic.url}")

        attached = [Path(p.path).name for p in ref.pictures if p.path]
        attach_line = f" (attach {', '.join(attached)})" if attached else ""
        prompt = f"Scene: {args.scene}\n\nGarment reference{attach_line}:\n{ref.prompt_block()}\n"
        args.out.mkdir(parents=True, exist_ok=True)
        manifest = args.out / f"{pick.garment_id}-{ref.size.lower()}-reference.json"
        manifest.write_text(
            json.dumps(
                {
                    "garment_id": ref.garment_id,
                    "name": ref.name,
                    "size": ref.size,
                    "colour": ref.colour.model_dump() if ref.colour else None,
                    "pictures": [p.model_dump() for p in ref.pictures],
                    "facts": ref.facts,
                    "must_stay": ref.must_stay,
                    "may_change": ref.may_change,
                    "prompt": prompt,
                    "licence": ref.use,
                },
                indent=2,
            )
        )
        print(f"\nSaved reference manifest -> {manifest}")
        print("\n--- Ready-to-use prompt block ---")
        print(prompt)


if __name__ == "__main__":
    main()
