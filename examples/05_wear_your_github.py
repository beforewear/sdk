"""Generate a commit-grid graphic hoodie on a real sewn garment — pure Python, zero extra dependencies.

Renders a crisp transparent 52x7 contribution-grid PNG using Python's stdlib only (from a JSON file of
364 daily intensity levels via ``--activity-json``, or a deterministic seeded pattern for ``--user``),
places it across the hoodie back with your handle on the chest and release tag on the sleeve, renders
on-model mockups, and exports a 150 dpi piece print ZIP.

Requires ``BEFOREWEAR_TOKEN`` unless ``--offline`` is passed explicitly (so CI runs never silently
upload offline mock images if a secret is missing).

    python examples/05_wear_your_github.py --offline --user octocat
    BEFOREWEAR_TOKEN=vbl_pat_... python examples/05_wear_your_github.py --user octocat --tag v1.0
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import struct
import zlib
from pathlib import Path

from beforewear import URL, Client

HERE = Path(__file__).resolve().parent

# GitHub dark-mode contribution greens (R, G, B, A)
PALETTE = [
    (22, 27, 34, 230),
    (14, 68, 41, 255),
    (0, 109, 50, 255),
    (38, 166, 65, 255),
    (57, 211, 83, 255),
]


def _png_chunk(tag: bytes, payload: bytes) -> bytes:
    crc = zlib.crc32(tag + payload) & 0xFFFFFFFF
    return struct.pack(">I", len(payload)) + tag + payload + struct.pack(">I", crc)


def render_heatmap_png(
    username: str,
    *,
    levels: list[int] | None = None,
    weeks: int = 52,
    days: int = 7,
    cell: int = 18,
    gap: int = 4,
) -> bytes:
    """Render a transparent 52x7 commit-grid PNG using stdlib only (no Pillow required)."""
    pad = 16
    width = pad * 2 + weeks * cell + (weeks - 1) * gap
    height = pad * 2 + days * cell + (days - 1) * gap
    pixels = bytearray(width * height * 4)

    seed = hashlib.sha256(username.encode("utf-8")).digest()
    for w in range(weeks):
        for d in range(days):
            idx_cell = w * days + d
            if levels is not None and idx_cell < len(levels):
                level = max(0, min(4, int(levels[idx_cell])))
            else:
                h = hashlib.blake2b(seed + bytes([w, d]), digest_size=2).digest()
                val = h[0]
                level = 0 if val < 90 else 1 if val < 155 else 2 if val < 205 else 3 if val < 238 else 4
            r, g, b, a = PALETTE[level]
            x0 = pad + w * (cell + gap)
            y0 = pad + d * (cell + gap)
            for y in range(y0, y0 + cell):
                row_off = y * width * 4
                for x in range(x0, x0 + cell):
                    idx = row_off + x * 4
                    pixels[idx : idx + 4] = bytes((r, g, b, a))

    raw = bytearray()
    stride = width * 4
    for y in range(height):
        raw.append(0)  # PNG filter type None
        raw.extend(pixels[y * stride : (y + 1) * stride])

    ihdr = struct.pack(">IIBBBBB", width, height, 8, 6, 0, 0, 0)
    return (
        b"\x89PNG\r\n\x1a\n"
        + _png_chunk(b"IHDR", ihdr)
        + _png_chunk(b"IDAT", zlib.compress(bytes(raw), level=6))
        + _png_chunk(b"IEND", b"")
    )


def main() -> None:
    parser = argparse.ArgumentParser(description="Turn a 52x7 commit grid into a real hoodie mockup and print ZIP.")
    parser.add_argument("--user", default="octocat", help="Handle printed on the chest (and seed when no JSON is given)")
    parser.add_argument("--tag", default="2026 COMMITS", help="Sleeve text / release tag")
    parser.add_argument("--size", default="L")
    parser.add_argument(
        "--activity-json",
        type=Path,
        default=None,
        help="Optional JSON file containing a list of up to 364 intensity levels (0..4)",
    )
    parser.add_argument("--out", type=Path, default=HERE / "output" / "github_hoodie")
    parser.add_argument("--offline", action="store_true", help="Run against the offline StandIn mock server")
    args = parser.parse_args()

    levels = json.loads(args.activity_json.read_text()) if args.activity_json else None
    args.out.mkdir(parents=True, exist_ok=True)
    heatmap_bytes = render_heatmap_png(args.user, levels=levels)
    heatmap_path = args.out / f"{args.user}-heatmap.png"
    heatmap_path.write_bytes(heatmap_bytes)

    url = os.environ.get("BEFOREWEAR_URL", URL)
    ctx = Client.offline(out_dir=args.out) if args.offline else Client(url=url, out_dir=args.out)

    with ctx as bw:
        design = bw.designs.create("vb-py-aop-hood", args.size, f"@{args.user} — Commit Hoodie", base_colour="#151515")
        design = bw.designs.place(design.id, "front", text=f"@{args.user.upper()}", width_cm=20, y=0.28, colour="cream")
        design = bw.designs.place(design.id, "back", artwork=heatmap_bytes, width_cm=38, x=0.5, y=0.34)
        design = bw.designs.place(
            design.id, "left sleeve", text=args.tag, width_cm=18, y=0.42, rotate=True, colour="#39d353"
        )

        shots = bw.mockups.render(design.id, views=["front", "back"], to=args.out)
        print_zip = bw.designs.export(design.id, to=args.out)

        print(f"Heatmap PNG : {heatmap_path} ({len(heatmap_bytes):,} bytes)")
        print(f"Studio URL  : {design.url}")
        for pic in shots.pictures:
            print(f"Mockup {pic.view:5s}: {pic.path}")
        print(f"Print ZIP   : {print_zip.path}")


if __name__ == "__main__":
    main()
