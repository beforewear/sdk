"""Self-critiquing vision design agent: dress a garment, inspect the real photo, adjust, re-shoot.

Loop:
1. Intentionally place a chest graphic too low (``y=0.46``) on a real garment.
2. Render the front on-model photo via Beforewear.
3. Pass the rendered JPEG to a multimodal critic (Anthropic Claude if ``ANTHROPIC_API_KEY`` is set,
   or a deterministic offline critic for local testing) asking whether placement, scale, and balance
   look right on the wearer's chest.
4. Apply the critic's adjustment in place (``bw.designs.place(design.id, layer=..., y=..., width_cm=...)``)
   and re-render — saving every iteration into ``output/vision_agent/`` so you get a before/after series.

    python examples/04_vision_design_agent.py --offline
    BEFOREWEAR_TOKEN=vbl_pat_... ANTHROPIC_API_KEY=sk-ant-... python examples/04_vision_design_agent.py
"""

from __future__ import annotations

import argparse
import base64
import json
import os
from pathlib import Path
from typing import Any

import httpx

from beforewear import URL, Client

HERE = Path(__file__).resolve().parent


def critique_with_claude(image_path: Path, current: dict[str, Any], api_key: str) -> dict[str, Any]:
    """Ask Claude Vision to critique logo placement on the rendered on-model garment photo."""
    b64 = base64.b64encode(image_path.read_bytes()).decode("ascii")
    prompt = (
        "You are an apparel art director inspecting a front chest graphic on an on-model garment photo.\n"
        f"Current placement: y={current['y']:.2f} (0=top collar, 1=hem), width_cm={current['width_cm']:.1f}.\n"
        'Respond ONLY with JSON: {"approved": bool, "y": float, "width_cm": float, "reason": str}.\n'
        "Ideal chest print sits cleanly across the upper chest (around y=0.26..0.32, width 20..26 cm)."
    )
    model = os.environ.get("ANTHROPIC_MODEL", "claude-sonnet-5-6")
    resp = httpx.post(
        "https://api.anthropic.com/v1/messages",
        headers={
            "x-api-key": api_key,
            "anthropic-version": "2023-06-01",
            "content-type": "application/json",
        },
        json={
            "model": model,
            "max_tokens": 256,
            "messages": [
                {
                    "role": "user",
                    "content": [
                        {"type": "image", "source": {"type": "base64", "media_type": "image/jpeg", "data": b64}},
                        {"type": "text", "text": prompt},
                    ],
                }
            ],
        },
        timeout=60.0,
    )
    resp.raise_for_status()
    text = resp.json()["content"][0]["text"].strip()
    start, end = text.find("{"), text.rfind("}") + 1
    return json.loads(text[start:end])


def critique_offline(current: dict[str, Any]) -> dict[str, Any]:
    """Deterministic critic for offline StandIn runs."""
    y, width_cm = float(current["y"]), float(current["width_cm"])
    if y > 0.34:
        return {
            "approved": False,
            "y": 0.30,
            "width_cm": min(width_cm, 24.0),
            "reason": f"Logo sits too low on the torso (y={y:.2f}); lifting to upper chest (y=0.30).",
        }
    return {"approved": True, "y": y, "width_cm": width_cm, "reason": "Chest placement and width look balanced."}


def main() -> None:
    parser = argparse.ArgumentParser(description="Vision-in-the-loop garment placement critique agent.")
    parser.add_argument("--garment", default="vb-py-aop-hood")
    parser.add_argument("--size", default="L")
    parser.add_argument("--artwork", type=Path, default=HERE / "logo.png")
    parser.add_argument("--out", type=Path, default=HERE / "output" / "vision_agent")
    parser.add_argument("--max-rounds", type=int, default=3)
    parser.add_argument("--offline", action="store_true", help="Run against the offline StandIn mock server")
    args = parser.parse_args()

    api_key = os.environ.get("ANTHROPIC_API_KEY") if not args.offline else None
    url = os.environ.get("BEFOREWEAR_URL", URL)
    ctx = Client.offline(out_dir=args.out) if args.offline else Client(url=url, out_dir=args.out)

    with ctx as bw:
        design = bw.designs.create(args.garment, args.size, "Vision Agent — Chest Fit", base_colour="navy")
        # Deliberately start low so the agent visually catches and fixes it
        design = bw.designs.place(design.id, "front", artwork=args.artwork, width_cm=28, x=0.5, y=0.46)
        layer = design.layers[-1]

        for round_idx in range(1, args.max_rounds + 1):
            round_dir = args.out / f"round_{round_idx}"
            shots = bw.mockups.render(design.id, views=["front"], to=round_dir)
            if not shots.pictures:
                raise SystemExit("No front mockup image returned by server.")
            front_path = Path(shots.pictures[0].path)
            state = {"y": layer.y, "width_cm": layer.width_cm}

            verdict = critique_with_claude(front_path, state, api_key) if api_key else critique_offline(state)
            print(f"Round {round_idx} | y={layer.y:.2f} w={layer.width_cm:g}cm | {verdict['reason']} -> {front_path}")

            if verdict.get("approved"):
                print(f"\nApproved on round {round_idx}! Open in Studio: {design.url}")
                break

            design = bw.designs.place(
                design.id,
                layer=layer.id,
                y=float(verdict["y"]),
                width_cm=float(verdict["width_cm"]),
            )
            layer = next(item for item in design.layers if item.id == layer.id)


if __name__ == "__main__":
    main()
