"""Price and request a custom garment build from sewing pattern files, then cancel before start.

Offline (default, no token): creates temporary placeholder DXF files and runs the full
``price -> request -> get -> list -> cancel`` lifecycle against the StandIn mock server.

Live (with BEFOREWEAR_TOKEN): prints the build price estimate only unless ``--confirm``
and real ``--pattern`` DXF/PDF files are supplied, so running this script never holds
balance funds accidentally.

    python examples/build_from_pattern.py
    BEFOREWEAR_TOKEN=vbl_pat_... python examples/build_from_pattern.py
    BEFOREWEAR_TOKEN=vbl_pat_... python examples/build_from_pattern.py --confirm --pattern tee_S.dxf tee_M.dxf
"""

from __future__ import annotations

import argparse
import os
import tempfile
from pathlib import Path

from beforewear import URL, Client


def main() -> None:
    parser = argparse.ArgumentParser(description="Price and request a custom Beforewear garment build.")
    parser.add_argument("--sizes", nargs="+", default=["S", "M", "L"], help="Sizes to price (default: S M L)")
    parser.add_argument("--pattern", nargs="+", type=Path, default=None, help="Local DXF/PDF pattern files")
    parser.add_argument("--chart", type=Path, default=None, help="Optional size chart PDF/image")
    parser.add_argument(
        "--confirm",
        action="store_true",
        help="Required to submit a live build request when BEFOREWEAR_TOKEN is set",
    )
    args = parser.parse_args()

    token = os.environ.get("BEFOREWEAR_TOKEN")
    live = bool(token)
    bw = Client(token, url=os.environ.get("BEFOREWEAR_URL", URL)) if live else Client()

    # 1. Always price first (free) and inspect available buildable fabrics
    estimate = bw.builds.price(args.sizes)
    print(f"Price estimate : {estimate.said}")
    print(f"Default cap    : ${estimate.cap_dollars}")
    print(f"Org balance    : ${estimate.balance_cents / 100:.2f}")
    print(f"Buildable IDs  : {', '.join(bw.builds.fabrics())}")

    if live and not args.confirm:
        print("\nDry run on live server — pass --confirm and --pattern <files...> to submit a real build.")
        return

    with tempfile.TemporaryDirectory(prefix="beforewear-example-") as tmp:
        if args.pattern:
            pattern_files = list(args.pattern)
        else:
            if live:
                raise SystemExit("Live builds require real --pattern DXF or PDF files.")
            # Minimal placeholder DXF files for offline StandIn demonstration
            pattern_files = []
            for size in args.sizes[:2]:
                path = Path(tmp) / f"boxy_tee_{size}.dxf"
                path.write_bytes(b"0\nSECTION\n0\nEOF\n")
                pattern_files.append(path)

        # 2. Request the build (sizes & name inferred from filenames and description)
        build = bw.builds.request(
            "A women's boxy tee, printed all over. Drop shoulder, cropped.",
            pattern=pattern_files,
            chart=args.chart,
        )
        print(f"\nRequested build: {build.id}")
        print(f"  garment      : {build.name} ({build.garment})")
        print(f"  sizes        : {', '.join(build.sizes)}")
        print(f"  fabric       : {build.fabric_name} ({build.fabric})")
        print(f"  state        : {build.state} | cap held: ${build.held_cents / 100:.2f}")

        # 3. Inspect live build status (and show how to handle asking / refused states)
        current = bw.builds.get(build.id)
        if current.state == "asking" and current.questions:
            print("Build is waiting for answers:")
            for q in current.questions:
                print(f"  Q: {q.question} (choices: {q.answers})")
            # In an interactive app, prompt the user and call:
            # bw.builds.answer(build.id, user_answers)

        if current.to_send:
            print(f"Refused sizes waiting for missing files: {current.to_send.sizes}")
            # Start a follow-up build once the missing file is supplied:
            # bw.builds.send(build.id, pattern="missing_piece.dxf")

        # 4. In offline demo mode, cancel before a worker starts to verify full cap release
        if not live:
            cancelled = bw.builds.cancel(build.id)
            balance = bw.balance.get()
            print(f"\nCancelled build: state={cancelled.state} | balance restored to ${balance.balance_cents / 100:.2f}")


if __name__ == "__main__":
    main()
