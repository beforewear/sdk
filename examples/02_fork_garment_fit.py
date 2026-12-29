"""A "pull request" for clothes: fork a drafted library garment with parametric fit & style changes.

Demonstrates Beforewear's parametric build workflow:
1. List modifiable garments (`builds.starts()`) and inspect editable measurement handles (`builds.handles()`),
   looking up ``sleeve_length`` explicitly by handle name.
2. Estimate cost (`builds.price()`) and guard spend with ``Client(max_spend=...)``.
3. Request a fast coarse-mesh preview build (`start="library"`, `quality="draft"`) with a deterministic
   ``idempotency_key`` derived from the request inputs so retries never double-hold balance funds.
4. Show how to promote a finished draft build (`builds.promote()`) to full production resolution
   (and cancel cleanly in offline demo mode).

    python examples/02_fork_garment_fit.py --offline
    BEFOREWEAR_TOKEN=vbl_pat_... python examples/02_fork_garment_fit.py             # inspect + dry-run price
    BEFOREWEAR_TOKEN=vbl_pat_... python examples/02_fork_garment_fit.py --confirm   # submit real draft build
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os

from beforewear import URL, Client


def main() -> None:
    parser = argparse.ArgumentParser(description="Fork a library garment with parametric fit and style changes.")
    parser.add_argument("--sizes", nargs="+", default=None, help="Sizes to build (defaults to M, L from base garment)")
    parser.add_argument("--sleeve-delta-cm", type=float, default=-2.0, help="Sleeve length adjustment in cm")
    parser.add_argument("--max-spend", type=float, default=30.0, help="Client-side per-call USD spend ceiling")
    parser.add_argument("--confirm", action="store_true", help="Required to queue a live build with BEFOREWEAR_TOKEN")
    parser.add_argument("--offline", action="store_true", help="Run against the offline StandIn mock server")
    args = parser.parse_args()

    url = os.environ.get("BEFOREWEAR_URL", URL)
    ctx = Client.offline(max_spend=args.max_spend) if args.offline else Client(url=url, max_spend=args.max_spend)

    with ctx as bw:
        starts = bw.builds.starts()
        if not starts:
            raise SystemExit("No modifiable library garments available.")

        # Prefer a drafted garment with style options (e.g. pullover -> quarter_zip) and measurement handles
        base = next((s for s in starts if s.options and s.handles), starts[0])
        if not base.sizes:
            raise SystemExit(f"{base.key} has no buildable sizes.")
        target_sizes = [s.upper() for s in args.sizes] if args.sizes else ([s for s in ("M", "L") if s in base.sizes] or base.sizes[:1])
        invalid = [s for s in target_sizes if s not in base.sizes]
        if invalid:
            raise SystemExit(f"Sizes {invalid} are not available on {base.key} (available: {', '.join(base.sizes)}).")

        print(f"Starting from: {base.name} ({base.key}) | sizes: {', '.join(base.sizes)}")
        if base.options:
            print(f"Editable options: {', '.join(base.options)}")

        handles = bw.builds.handles(base.key, target_sizes[0])
        sleeve = next((h for h in handles.handles if h.name == "sleeve_length"), None)
        if sleeve is None:
            available = ", ".join(h.name for h in handles.handles) or "none"
            raise SystemExit(f"{base.key} does not expose a 'sleeve_length' handle (available: {available}).")

        print(f"\nEditable measurement handles at size {handles.size}:")
        for h in handles.handles:
            lo = h.range.get("min_cm", h.hard.min_cm if h.hard else h.cm)
            hi = h.range.get("max_cm", h.hard.max_cm if h.hard else h.cm)
            print(f"  - {h.name:18s} = {h.cm:5.1f} cm  (hard range: {lo:.1f}..{hi:.1f} cm) — {h.label}")

        estimate = bw.builds.price(target_sizes)
        print(f"\nEstimate: {estimate.said} | default cap: ${estimate.cap_dollars}")

        changes: dict[str, object] = {
            "measures": {
                sleeve.name: {
                    "by_cm": args.sleeve_delta_cm,
                    "why": "Cleaner wrist break for athletic silhouette",
                }
            }
        }
        if "front" in base.options:
            changes["options"] = {"front": "quarter_zip", "pocket": "none"}
            changes["zip_length_cm"] = 22

        if not args.offline and not args.confirm:
            print("\nDry run complete. Pass --confirm to queue this draft build on Beforewear.")
            return

        # Deterministic idempotency key derived from request inputs so retrying the exact command never double-holds funds
        fingerprint = hashlib.sha256(
            json.dumps({"base": base.key, "sizes": target_sizes, "changes": changes}, sort_keys=True).encode()
        ).hexdigest()[:16]
        build = bw.builds.request(
            f"Quarter-zip athletic fork of {base.name}, sleeves {args.sleeve_delta_cm:+g} cm",
            start="library",
            start_from=base.key,
            sizes=target_sizes,
            changes=changes,
            quality="draft",
            cap=min(float(estimate.cap_dollars), args.max_spend),
            idempotency_key=f"fork-{base.key}-{fingerprint}",
        )
        print(f"\nQueued draft build: {build.id} -> {build.garment} (state={build.state}, quality={build.quality})")
        if build.changes:
            print(f"Recorded changes  : {'; '.join(build.changes)}")
        print(f"Track in Studio   : {build.url}")

        if args.offline:
            cancelled = bw.builds.cancel(build.id)
            print(f"Offline demo cancelled cleanly: state={cancelled.state}, held=${cancelled.held_cents / 100:.2f}")
            print("Once a live draft finishes review, promote it to production resolution with:")
            print(f"  bw.builds.promote({build.id!r}, sizes={target_sizes!r})")


if __name__ == "__main__":
    main()
