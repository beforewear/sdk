"""Zero-account CLI for Beforewear's Open Garment Door (``uvx beforewear look "heavyweight black hoodie"``)."""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from pathlib import Path

from beforewear import URL, BeforewearError, Client, __version__
from beforewear.client import _infer_colour

_GARMENT_KEY_RE = re.compile(r"^[a-z0-9]+-[a-z0-9-]+$", re.IGNORECASE)


def _make_client(*, offline: bool, url: str, out: Path) -> Client:
    if offline:
        return Client.offline(out_dir=out)
    token = os.environ.get("BEFOREWEAR_TOKEN")
    return Client(token, url=url, out_dir=out) if token else Client.open(url=url, out_dir=out)


def _resolve_target(bw: Client, target: str, *, colour: str | None) -> tuple[str, str | None]:
    """Resolve a garment key or plain-English query to ``(garment_id, resolved_colour)``."""
    stripped = target.strip()
    if _GARMENT_KEY_RE.fullmatch(stripped):
        return stripped, colour
    found = bw.garments.find(stripped, colour=colour)
    if not found.garments:
        raise BeforewearError(f"No garments matched {target!r}.")
    pick = found.garments[0]
    resolved_colour = colour or _infer_colour(stripped, pick.colours, pick.print_kind)
    return pick.garment_id, resolved_colour


def _add_shared_flags(parser: argparse.ArgumentParser, *, suppress_defaults: bool = False) -> None:
    default_offline = argparse.SUPPRESS if suppress_defaults else False
    default_url = argparse.SUPPRESS if suppress_defaults else os.environ.get("BEFOREWEAR_URL", URL)
    default_out = argparse.SUPPRESS if suppress_defaults else Path("beforewear-output")
    default_json = argparse.SUPPRESS if suppress_defaults else False

    parser.add_argument(
        "--offline",
        action="store_true",
        default=default_offline,
        help="Run against the built-in offline StandIn mock server",
    )
    parser.add_argument("--url", default=default_url, help="Beforewear MCP server URL")
    parser.add_argument("--out", type=Path, default=default_out, help="Output folder for saved JPEGs")
    parser.add_argument("--json", dest="as_json", action="store_true", default=default_json, help="Print JSON output")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="beforewear",
        description="Find real sewn-pattern garments, render on-model looks, and fetch AI image references (no account needed).",
    )
    parser.add_argument("--version", action="version", version=f"beforewear {__version__}")
    _add_shared_flags(parser)

    sub = parser.add_subparsers(dest="command", required=True)

    p_find = sub.add_parser("find", help="Search real garments in plain words")
    _add_shared_flags(p_find, suppress_defaults=True)
    p_find.add_argument("words", nargs="*", help='Search words, e.g. "heavyweight black hoodie"')
    p_find.add_argument("--kind", default=None)
    p_find.add_argument("--person", default=None)
    p_find.add_argument("--colour", default=None)
    p_find.add_argument("--weight", default=None)

    p_look = sub.add_parser("look", help="Show a garment worn by Beforewear's model and save JPEGs locally")
    _add_shared_flags(p_look, suppress_defaults=True)
    p_look.add_argument("garment", help='Garment ID or plain-English query, e.g. "heavyweight black hoodie"')
    p_look.add_argument("--colour", default=None)
    p_look.add_argument("--size", default=None)
    p_look.add_argument("--design", default=None)
    p_look.add_argument("--person", default=None)
    p_look.add_argument("--view", dest="views", action="append", default=None, help="Repeatable view: front, back, side, torso")
    p_look.add_argument("--views", dest="views_list", nargs="+", default=None, help="Space-separated views")

    p_ref = sub.add_parser("reference", help="Fetch front/back photos + must_stay constraints for an image generator")
    _add_shared_flags(p_ref, suppress_defaults=True)
    p_ref.add_argument("garment", help='Garment ID or plain-English query, e.g. "heavyweight black hoodie"')
    p_ref.add_argument("--colour", default=None)
    p_ref.add_argument("--size", default=None)
    p_ref.add_argument("--design", default=None)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        with _make_client(offline=args.offline, url=args.url, out=args.out) as bw:
            if args.command == "find":
                query = " ".join(args.words).strip()
                res = bw.garments.find(
                    query,
                    kind=args.kind,
                    person=args.person,
                    colour=args.colour,
                    weight=args.weight,
                )
                if args.as_json:
                    print(json.dumps(res.model_dump(by_alias=True), indent=2))
                else:
                    for note in res.notes:
                        print(f"Note: {note}")
                    for i, g in enumerate(res.garments, 1):
                        print(f"{i}. {g.name} ({g.garment_id}) — {g.weight or 'weight n/a'} | sizes: {', '.join(g.sizes)}")
                        if g.page:
                            print(f"   {g.page}")
                return 0

            if args.command == "look":
                gid, resolved_colour = _resolve_target(bw, args.garment, colour=args.colour)
                views = args.views or args.views_list or ["front", "back"]
                look = bw.garments.look(
                    gid,
                    views=views,
                    colour=resolved_colour,
                    size=args.size,
                    design=args.design,
                    person=args.person,
                    to=args.out,
                )
                if args.as_json:
                    print(json.dumps(look.model_dump(), indent=2))
                else:
                    print(f"{look.name} ({look.garment_id}), size {look.size}")
                    for pic in look.pictures:
                        print(f"  {pic.view:6s} -> {pic.path or pic.url}")
                    if look.page:
                        print(f"Page: {look.page}")
                return 0

            if args.command == "reference":
                gid, resolved_colour = _resolve_target(bw, args.garment, colour=args.colour)
                ref = bw.garments.reference(
                    gid,
                    colour=resolved_colour,
                    size=args.size,
                    design=args.design,
                    to=args.out,
                )
                if args.as_json:
                    print(json.dumps(ref.model_dump(), indent=2))
                else:
                    for pic in ref.pictures:
                        print(f"  {pic.view:6s} -> {pic.path or pic.url}")
                    print()
                    print(ref.prompt_block())
                return 0
    except (BeforewearError, OSError) as err:
        print(f"beforewear: {err}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
