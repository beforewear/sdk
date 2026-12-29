"""Generate an entire multi-colourway capsule drop from one declarative JSON/YAML manifest.

Demonstrates production-grade batch ops:
- Reads a single drop manifest (JSON out of the box; YAML if PyYAML is installed).
- Places shared logo artwork, optional motif presets, and colour-matched sleeve lettering.
- Surfaces every server placement note (e.g. size clamping warnings) so nothing slips silently.
- Saves per-SKU mockups (`to=`) and collision-free print-ready ZIPs without mutating `bw.out_dir`.
- Retries gracefully on `RateLimited` across create, place, render, and export calls.

    python examples/03_drop_from_yaml.py --offline
    BEFOREWEAR_TOKEN=vbl_pat_... python examples/03_drop_from_yaml.py --manifest examples/drop_manifest.json
"""

from __future__ import annotations

import argparse
import json
import os
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any, TypeVar

from beforewear import URL, Client, RateLimited

HERE = Path(__file__).resolve().parent
T = TypeVar("T")


def _call_with_backoff(fn: Callable[[], T], *, attempts: int = 4) -> T:
    for attempt in range(1, attempts + 1):
        try:
            return fn()
        except RateLimited as err:
            if attempt == attempts:
                raise
            wait = err.retry_after or (15 * attempt)
            print(f"  [rate-limited] waiting {wait}s before retry {attempt + 1}/{attempts}...")
            time.sleep(wait)
    raise AssertionError("unreachable")


def _load_manifest(path: Path) -> dict[str, Any]:
    text = path.read_text()
    if path.suffix.lower() in {".yaml", ".yml"}:
        try:
            import yaml  # type: ignore[import-untyped]
        except ImportError as exc:
            raise SystemExit("Install PyYAML (`pip install pyyaml`) to read .yaml manifests, or use .json.") from exc
        return yaml.safe_load(text)
    return json.loads(text)


def main() -> None:
    parser = argparse.ArgumentParser(description="Build a multi-SKU capsule drop from a manifest.")
    parser.add_argument("--manifest", type=Path, default=HERE / "drop_manifest.json")
    parser.add_argument("--out", type=Path, default=HERE / "output" / "drop")
    parser.add_argument("--offline", action="store_true", help="Run against the offline StandIn server")
    args = parser.parse_args()

    manifest = _load_manifest(args.manifest)
    url = os.environ.get("BEFOREWEAR_URL", URL)
    ctx = Client.offline(out_dir=args.out) if args.offline else Client(url=url, out_dir=args.out)

    with ctx as bw:
        garment = _call_with_backoff(lambda: bw.garments.get(manifest["garment"]))
        motifs = {p.name.lower(): p.id for p in _call_with_backoff(lambda: bw.presets.list(kind="motif"))}
        summary: list[dict[str, Any]] = []

        for sku in manifest["skus"]:
            slug = sku["slug"]
            sku_dir = args.out / slug
            design = _call_with_backoff(
                lambda s=sku: bw.designs.create(
                    garment.id,
                    s.get("size", manifest.get("default_size", "L")),
                    s["name"],
                    base_colour=s["base_colour"],
                    rib=s.get("rib"),
                )
            )

            notes: list[str] = []
            for layer in sku["layers"]:
                kwargs: dict[str, Any] = {
                    "width_cm": layer.get("width_cm"),
                    "x": layer.get("x"),
                    "y": layer.get("y"),
                    "rotate": layer.get("rotate"),
                    "colour": layer.get("colour"),
                }
                if "artwork" in layer:
                    kwargs["artwork"] = (args.manifest.parent / layer["artwork"]).resolve()
                elif "text" in layer:
                    kwargs["text"] = layer["text"]
                elif "motif" in layer:
                    motif_id = motifs.get(layer["motif"].lower())
                    if not motif_id:
                        raise SystemExit(f"Motif preset not found: {layer['motif']!r}")
                    kwargs["preset"] = motif_id

                design = _call_with_backoff(
                    lambda d_id=design.id, area=layer["area"], kw=kwargs: bw.designs.place(d_id, area, **kw)
                )
                if design.note:
                    notes.append(f"{layer['area']}: {design.note}")

            shots = _call_with_backoff(
                lambda d_id=design.id, out=sku_dir: bw.mockups.render(
                    d_id, views=manifest.get("views", ["front", "back"]), to=out
                )
            )
            print_zip = _call_with_backoff(lambda d_id=design.id, out=sku_dir: bw.designs.export(d_id, to=out))

            record = {
                "slug": slug,
                "design_id": design.id,
                "studio_url": design.url,
                "mockups": [p.path for p in shots.pictures],
                "print_zip": print_zip.path,
                "notes": notes,
            }
            summary.append(record)
            warn = f" | NOTES: {'; '.join(notes)}" if notes else ""
            print(f"{slug:16s} | mockups={len(shots.pictures)} | zip={Path(print_zip.path).name}{warn}")

        report_path = args.out / "drop_report.json"
        report_path.parent.mkdir(parents=True, exist_ok=True)
        report_path.write_text(json.dumps(summary, indent=2))
        print(f"\nWrote drop report for {len(summary)} SKUs -> {report_path}")


if __name__ == "__main__":
    main()
