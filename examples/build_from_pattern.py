"""Price and request a custom garment build from sewing pattern files, then cancel before start.

Offline (default, no token): creates temporary placeholder DXF files and runs the full
``price -> request -> get -> list -> cancel`` lifecycle against the StandIn mock server.

Live (with BEFOREWEAR_TOKEN): prints the build price estimate only unless ``--confirm``,
``--words``, and real ``--pattern`` DXF/PDF files are supplied, so running this script never
holds balance funds accidentally.

    python examples/build_from_pattern.py
    BEFOREWEAR_TOKEN=vbl_pat_... python examples/build_from_pattern.py
    BEFOREWEAR_TOKEN=vbl_pat_... python examples/build_from_pattern.py --confirm \
        --words "A women's boxy tee, printed all over. Drop shoulder, cropped." \
        --sizes S M --pattern tee_S.dxf tee_M.dxf
"""

from __future__ import annotations

import argparse
import os
import tempfile
from pathlib import Path

from beforewear import URL, Client


def main() -> None:
    parser = argparse.ArgumentParser(description="Price and request a custom Beforewear garment build.")
    parser.add_argument("--sizes", nargs="+", default=["S", "M", "L"], help="Sizes to build (default: S M L)")
    parser.add_argument("--words", default=None, help="Garment description (required with --confirm on live server)")
    parser.add_argument("--cap", type=float, default=None, help="Optional explicit USD spending cap")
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
    ctx = Client(token, url=os.environ.get("BEFOREWEAR_URL", URL)) if live else Client.offline()

    with ctx as bw:
        # 1. Always price first (free) and inspect available buildable fabrics
        estimate = bw.builds.price(args.sizes)
        print(f"Price estimate : {estimate.said}")
        print(f"Default cap    : ${estimate.cap_dollars}")
        print(f"Org balance    : ${estimate.balance_cents / 100:.2f}")
        print(f"Buildable IDs  : {', '.join(bw.builds.fabrics())}")

        if live and not args.confirm:
            print("\nDry run on live server — pass --confirm, --words, and --pattern <files...> to submit a real build.")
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

            if live and not args.words:
                raise SystemExit("Live builds require --words describing your garment.")
            words = args.words or "A women's boxy tee, printed all over. Drop shoulder, cropped."
            target_sizes = args.sizes if live else args.sizes[:2]
            cap_usd = args.cap if args.cap is not None else float(bw.builds.price(target_sizes).cap_dollars)

            # 2. Request the build with explicit sizes and spending cap
            build = bw.builds.request(
                words,
                sizes=target_sizes,
                cap=cap_usd,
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

            if current.to_send:
                print(f"Refused sizes waiting for missing files: {current.to_send.sizes}")

            # 4. In offline demo mode, cancel before a worker starts to verify full cap release
            if not live:
                cancelled = bw.builds.cancel(build.id)
                balance = bw.balance.get()
                print(
                    f"\nCancelled build: state={cancelled.state} | "
                    f"balance restored to ${balance.balance_cents / 100:.2f}"
                )


if __name__ == "__main__":
    main()
