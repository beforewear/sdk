"""In-memory stand-in for Beforewear's hosted MCP server.

``Client.offline()`` talks to ``StandIn`` over ``httpx.MockTransport`` through the same JSON-RPC
wire as Beforewear's hosted server, so examples and tests run offline without a token or charges.

All measurements, fabric physics figures, and piece sizes below are synthetic examples, not
Studio's production textile or garment measurements.
"""

from __future__ import annotations

import base64
import itertools
import json
import re
import struct
import tempfile
import uuid
import zipfile
import zlib
from pathlib import Path
from typing import Any, ClassVar

import httpx

_SITE = "https://beforewear.com"

# Small valid JPEG (1x1 warm off-white) for offline mockup/look responses
_PICTURE = base64.b64decode(
    "/9j/4AAQSkZJRgABAQEASABIAAD/2wBDAP//////////////////////////////////////////////////////////////////////////////////////"
    "2wBDAf//////////////////////////////////////////////////////////////////////////////////////wAARCAABAAEDASIAAhEBAxEB/8QA"
    "FAABAAAAAAAAAAAAAAAAAAAACP/EABQQAQAAAAAAAAAAAAAAAAAAAAD/xAAUAQEAAAAAAAAAAAAAAAAAAAAA/8QAFBEBAAAAAAAAAAAAAAAAAAAAAP/aAAwD"
    "AQACEQMRAD8AKp//2Q=="
)


def _solid_png(width: int = 32, height: int = 32, rgba: tuple[int, int, int, int] = (31, 42, 68, 255)) -> bytes:
    """Build a valid, decodable RGBA PNG using stdlib only (no Pillow required)."""
    r, g, b, a = rgba
    row = bytes((0,)) + bytes((r, g, b, a)) * width
    raw = row * height

    def chunk(tag: bytes, payload: bytes) -> bytes:
        return struct.pack(">I", len(payload)) + tag + payload + struct.pack(">I", zlib.crc32(tag + payload) & 0xFFFFFFFF)

    ihdr = struct.pack(">IIBBBBB", width, height, 8, 6, 0, 0, 0)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b"")


_PLACEHOLDER_PNG = _solid_png()

_HOODIE_AREAS = [
    ("front", 60.0, 65.0),
    ("back", 60.0, 65.0),
    ("left sleeve", 50.0, 60.0),
    ("right sleeve", 50.0, 60.0),
    ("left hood", 30.0, 40.0),
    ("right hood", 30.0, 40.0),
    ("pocket", 40.0, 20.0),
    ("left cuff", 20.0, 10.0),
    ("right cuff", 20.0, 10.0),
    ("waistband", 120.0, 10.0),
]
_TEE_AREAS = [
    ("front", 35.0, 45.0),
    ("back", 35.0, 45.0),
    ("left sleeve", 12.0, 12.0),
    ("right sleeve", 12.0, 12.0),
]
_HOODIE_SIZES = ["XS", "S", "M", "L", "XL", "2XL"]
_TEE_SIZES = ["S", "M", "L", "XL", "2XL"]

_HOODIE = {
    "id": "vb-py-aop-hood",
    "key": "vb-py-aop-hood",
    "name": "AOP Hoodie",
    "sku": "VB-PY-AOP-HOOD",
    "technique": "aop",
    "kind": "hoodie",
    "anatomy": "male",
    "fabric": "polyester_fleece_250gsm",
    "fabric_name": "Polyester fleece, smooth face",
    "fabric_page": "poly_fleece_250",
    "own": False,
    "sizes": [{"size": s, "on_model": ["male"]} for s in _HOODIE_SIZES],
    "url": f"{_SITE}/studio/garments/vb-py-aop-hood",
}
_TEE = {
    "id": "vb-ts-cotton-tee",
    "key": "vb-ts-cotton-tee",
    "name": "Heavyweight Cotton Tee",
    "sku": "VB-TS-COTTON-TEE",
    "technique": "dtg",
    "kind": "tee",
    "anatomy": "unisex",
    "fabric": "cotton_jersey_145gsm",
    "fabric_name": "Combed ring-spun cotton jersey",
    "fabric_page": "cotton_jersey_combed_142",
    "own": False,
    "sizes": [{"size": s, "on_model": ["male", "female"]} for s in _TEE_SIZES],
    "url": f"{_SITE}/studio/garments/vb-ts-cotton-tee",
}
_GARMENTS = {_HOODIE["id"]: _HOODIE, _TEE["id"]: _TEE}
_GARMENT_AREAS = {_HOODIE["id"]: _HOODIE_AREAS, _TEE["id"]: _TEE_AREAS}
_GARMENT_SIZES = {_HOODIE["id"]: _HOODIE_SIZES, _TEE["id"]: _TEE_SIZES}

_HOODIE_OPTIONS = {
    "front": {"name": "Front", "choices": {"pullover": "Pullover", "quarter_zip": "Quarter zip"}},
    "pocket": {"name": "Pocket", "choices": {"kangaroo": "Kangaroo pocket", "none": "No pocket"}},
    "cuffs": {"name": "Cuffs", "choices": {"rib": "Rib", "straight": "Straight"}},
    "band": {"name": "Hem band", "choices": {"rib": "Rib", "straight": "Straight"}},
}
_HOODIE_HANDLES = [
    {
        "name": "sleeve_length",
        "label": "Sleeve length",
        "how": "from the shoulder seam to the end of the cuff",
        "pom": "SL",
        "cm": 65.0,
        "from": "chart",
        "step_cm": 0.5,
        "hard": {"min_cm": 50.0, "max_cm": 85.0, "why": "past it the pattern cannot be drawn"},
        "soft": {"min_cm": 60.0, "max_cm": 72.0, "why": "the size chart's range"},
        "range": {"min_cm": 50.0, "max_cm": 85.0},
        "moves": [],
        "soft_said": "the size chart's range",
        "said": "Sleeve length is 65.0 cm, from the shoulder seam to the end of the cuff; it may be 50.0 to 85.0 cm.",
    },
    {
        "name": "body_length",
        "label": "Body length",
        "how": "from high point shoulder to bottom hem",
        "pom": "BL",
        "cm": 70.0,
        "from": "chart",
        "step_cm": 0.5,
        "hard": {"min_cm": 55.0, "max_cm": 88.0, "why": "past it the pattern cannot be drawn"},
        "soft": {"min_cm": 65.0, "max_cm": 76.0, "why": "the size chart's range"},
        "range": {"min_cm": 55.0, "max_cm": 88.0},
        "moves": [{"name": "pocket_height", "label": "Pocket height", "cm_per_cm": 0.2}],
        "soft_said": "the size chart's range",
        "said": "Body length is 70.0 cm, from high point shoulder to bottom hem; it may be 55.0 to 88.0 cm.",
    },
    {
        "name": "chest_width",
        "label": "Chest width",
        "how": "flat across chest 2.5 cm below armhole",
        "pom": "CW",
        "cm": 56.0,
        "from": "chart",
        "step_cm": 0.5,
        "hard": {"min_cm": 46.0, "max_cm": 72.0, "why": "past it the pattern cannot be drawn"},
        "soft": {"min_cm": 52.0, "max_cm": 62.0, "why": "the size chart's range"},
        "range": {"min_cm": 46.0, "max_cm": 72.0},
        "moves": [],
        "soft_said": "the size chart's range",
        "said": "Chest width is 56.0 cm, flat across chest 2.5 cm below armhole; it may be 46.0 to 72.0 cm.",
    },
]

_FABRIC_CARDS = [
    {
        "id": "poly_fleece_250",
        "name": "Polyester fleece, smooth face",
        "words": "100 % polyester fleece, 250 g/m2, smooth face for sublimation, brushed back",
        "kind": "fleece",
        "kind_name": "Fleece",
        "fibres": [["polyester", 100]],
        "gsm": 250,
        "heather": False,
        "buildable": True,
        "structure": "fleece",
        "yarn": None,
        "finish": ["brushed_back"],
        "sewn": {"in": "polyester_fleece_250gsm", "in_name": "Polyester fleece, 250 g/m²"},
        "drape": {
            "gsm": 250,
            "bending_length_cm": 3.0,
            "stretch_n_per_m": 200,
            "shear_n_per_m": 50,
            "general": ["shear_n_per_m"],
        },
        "look": {
            "relief": "micro_knit_face",
            "relief_mm": {"tile_mm": 5.0, "feature_mm": 1.0, "height_mm": 0.1},
            "tile_mm": 5.0,
            "heather_tile_mm": None,
            "roughness": 0.7,
            "sheen": 0.1,
        },
    },
    {
        "id": "cotton_jersey_combed_142",
        "name": "Combed ring-spun cotton jersey",
        "words": "100 % cotton single jersey, 142 g/m2, combed ring-spun, pre shrunk",
        "kind": "jersey",
        "kind_name": "Jersey",
        "fibres": [["cotton", 100]],
        "gsm": 142,
        "heather": False,
        "buildable": True,
        "structure": "single_jersey",
        "yarn": "combed_ring_spun",
        "finish": ["pre_shrunk"],
        "sewn": {"in": "cotton_jersey_145gsm", "in_name": "Cotton jersey, 145 g/m²"},
        "drape": {
            "gsm": 145,
            "bending_length_cm": 2.5,
            "thickness_mm": 1.0,
            "stretch_n_per_m": 200,
            "shear_n_per_m": 50,
            "general": ["shear_n_per_m"],
        },
        "look": {
            "relief": "jersey",
            "relief_mm": {"wale_mm": 1.0, "course_mm": 1.0, "height_mm": 0.1},
            "tile_mm": 5.0,
            "heather_tile_mm": None,
            "roughness": 0.7,
            "sheen": 0.1,
        },
    },
    {
        "id": "rib_1x1",
        "name": "1x1 rib",
        "words": "1x1 rib knit, the garment's own fibre",
        "kind": "rib",
        "kind_name": "Rib",
        "fibres": [],
        "gsm": None,
        "heather": False,
        "buildable": False,
        "structure": "rib_1x1",
        "yarn": None,
        "finish": [],
        "sewn": {"in": None, "in_name": ""},
        "drape": None,
        "look": {"relief": "rib", "relief_mm": {}, "tile_mm": 5.0, "heather_tile_mm": None, "roughness": 0.7, "sheen": 0.1},
    },
]
_PAGE_FIELDS = ("structure", "yarn", "finish", "sewn", "drape", "look")
_SEWN = {f["sewn"]["in"]: f["id"] for f in _FABRIC_CARDS if f["sewn"]["in"]}
_PRESETS = [
    {
        "id": "11111111-1111-4111-8111-111111111111",
        "kind": "pattern",
        "name": "Lemons",
        "words": "Lemons with their leaves",
        "repeat_cm": 18.0,
        "background": "#1f2a44",
    },
    {
        "id": "22222222-2222-4222-8222-222222222222",
        "kind": "motif",
        "name": "Vintage badge",
        "words": "A round vintage badge",
        "width_cm": 22.0,
        "background": "#e9e4d6",
    },
    {
        "id": "33333333-3333-4333-8333-333333333333",
        "kind": "mural",
        "name": "Lemon grove",
        "words": "Lemon groves at golden hour, painterly",
    },
]
_COLOURS = {"navy": "#1f2a44", "cream": "#e9e4d6", "sage": "#8fa58a", "black": "#151515", "white": "#f3f0e6"}
_AOP_COLOUR = "An all-over print's colour is printed: give its print a background."
_OPEN_TOOLS = frozenset({"garment.find", "garment.look", "garment.reference"})
_IDEMPOTENT_TOOLS = frozenset({"build.request", "build.answer", "build.send", "build.again", "build.promote"})
_OPEN_LICENCE = (
    "With or without an account, you may use the pictures our assistant tools return as references, including in "
    "image generators, and in your own pictures, including commercial ones; you may not put our 3D files into an "
    "image generator or use them to train a model."
)


class _Refusal(Exception):
    def __init__(self, message: str, *, code: str = "invalid_argument", retry_after: int | None = None) -> None:
        super().__init__(message)
        self.code = code
        self.retry_after = retry_after


class StandIn:
    """Answers Beforewear's protocol calls in memory (an ``httpx.MockTransport`` handler)."""

    TOKEN: ClassVar[str] = "vbl_pat_standin"
    _DEFAULT_FABRICS: ClassVar[tuple[str, ...]] = tuple(f["id"] for f in _FABRIC_CARDS if f["buildable"])
    _BUILD_SIZES: ClassVar[tuple[str, ...]] = ("2XS", "XS", "S", "M", "L", "XL", "2XL", "3XL", "4XL", "5XL")
    _PER_SIZE: ClassVar[tuple[int, int]] = (617, 892)  # synthetic example cents and seconds per size

    def __init__(self) -> None:
        self.designs: dict[str, dict[str, Any]] = {}
        self.runs: dict[str, str] = {}
        self.balance_cents = 2500
        self.builds: dict[str, dict[str, Any]] = {}
        self.fabrics: dict[str, dict[str, Any]] = {}
        self._fabrics_order: list[str] = list(self._DEFAULT_FABRICS)
        self._idempotency: dict[tuple[str, str], tuple[str, dict[str, Any], list[dict[str, Any]]]] = {}
        self._seq = itertools.count(1)
        self._files = Path(tempfile.mkdtemp(prefix="beforewear-standin-"))

    def __call__(self, request: httpx.Request) -> httpx.Response:
        auth = request.headers.get("authorization")
        message = json.loads(request.content)
        req_id = message.get("id", 1)
        tool = message["params"]["name"]
        arguments = dict(message["params"].get("arguments") or {})

        if auth is None:
            if tool not in _OPEN_TOOLS:
                return httpx.Response(
                    401,
                    json={
                        "jsonrpc": "2.0",
                        "id": req_id,
                        "error": {"code": -32001, "message": "Sign in to Beforewear Studio to use this tool."},
                    },
                )
        elif auth != f"Bearer {self.TOKEN}":
            return httpx.Response(401, json={"error": "unauthorized", "message": "unknown or revoked token"})

        idem_key = arguments.pop("idempotency_key", None) if tool in _IDEMPOTENT_TOOLS else None
        fingerprint = json.dumps(arguments, sort_keys=True, default=str) if idem_key is not None else ""
        if idem_key is not None and (tool, str(idem_key)) in self._idempotency:
            saved_fp, answer, content = self._idempotency[(tool, str(idem_key))]
            if saved_fp != fingerprint:
                return _event(
                    {
                        "content": [
                            {
                                "type": "text",
                                "text": "invalid_argument: idempotency_key was already used with different arguments.",
                            }
                        ],
                        "isError": True,
                    },
                    req_id=req_id,
                )
            return _event(
                {"content": [{"type": "text", "text": json.dumps(answer)}, *content], "structuredContent": answer},
                req_id=req_id,
            )

        handler = getattr(self, "_" + tool.replace(".", "_"), None)
        try:
            if handler is None:
                raise _Refusal(f"Unknown tool: {tool}", code="not_found")
            answer, content = handler(**arguments)
        except _Refusal as refusal:
            headers = {"retry-after": str(refusal.retry_after)} if refusal.retry_after is not None else {}
            payload: dict[str, Any] = {
                "content": [{"type": "text", "text": f"{refusal.code}: {refusal}"}],
                "isError": True,
            }
            return _event(payload, req_id=req_id, extra_headers=headers)
        except TypeError as error:
            return _event(
                {"content": [{"type": "text", "text": f"invalid_argument: {tool}: {error}"}], "isError": True},
                req_id=req_id,
            )

        if idem_key is not None:
            self._idempotency[(tool, str(idem_key))] = (fingerprint, answer, content)
        return _event(
            {"content": [{"type": "text", "text": json.dumps(answer)}, *content], "structuredContent": answer},
            req_id=req_id,
        )

    # ------------------------------------------------------------------ open door

    def _garment_find(
        self,
        words: str = "",
        kind: str | None = None,
        person: str | None = None,
        colour: str | None = None,
        weight: str | None = None,
    ) -> tuple[dict[str, Any], list[dict[str, Any]]]:
        query = (words or "").lower()
        candidates = [_HOODIE, _TEE]
        matches = []
        for g in candidates:
            if kind and g["kind"] not in kind.lower():
                continue
            if person and person.lower() == "woman" and g["anatomy"] == "male":
                continue
            why = []
            if g["kind"] in query or (kind and g["kind"] in kind.lower()):
                why.append(g["kind"])
            if ("heavy" in query or weight == "heavy") and g["id"] == _HOODIE["id"]:
                why.append("heavyweight fleece")
            if colour and g["technique"] == "dtg":
                why.append(f"available in {colour}")
            if not query or why or g["name"].lower() in query:
                matches.append((g, why or ["library match"]))
        closest = False
        if not matches:
            closest = True
            matches = [(_HOODIE, ["closest"])]
        out_garments = []
        images = []
        for g, why in matches[:4]:
            is_aop = g["technique"] == "aop"
            out_garments.append(
                {
                    "garment_id": g["id"],
                    "name": g["name"],
                    "kind": g["kind"],
                    "cut_for": ["men"] if g["anatomy"] == "male" else ["men", "women"],
                    "shown_on": "man",
                    "sizes": _GARMENT_SIZES[g["id"]],
                    "colours": [] if is_aop else ["Black", "White", "Navy", "Cream", "Sage"],
                    "print": "all-over print: its colours are its design's"
                    if is_aop
                    else "printed on after it is sewn",
                    "fabric": [f"{g['fabric_name']}, {'250' if is_aop else '142'} g/m²"],
                    "weight": "250 g/m², heavy for its kind" if is_aop else "142 g/m², light for its kind",
                    "page": f"{_SITE}/garments/{g['id']}",
                    "why": why,
                    "picture": {
                        "url": f"{_SITE}/library/{g['id']}/M/person/front.jpg",
                        "shows": "on the man",
                    },
                }
            )
            images.append({"type": "image", "data": base64.b64encode(_PICTURE).decode("ascii"), "mimeType": "image/jpeg"})
        return {"garments": out_garments, "closest": closest, "notes": []}, images

    def _garment_look(
        self,
        garment_id: str,
        views: list[str] | None = None,
        colour: str | None = None,
        size: str | None = None,
        design: str | None = None,
        person: str | None = None,
    ) -> tuple[dict[str, Any], list[dict[str, Any]]]:
        g = _GARMENTS.get(garment_id)
        if g is None:
            raise _Refusal("The library has no garment by that id: garment.find gives the ids.", code="not_found")
        if g["technique"] == "aop" and colour:
            raise _Refusal(f"{g['name']} is an all-over print: its colours are its design's.")
        chosen_size = (size or "M").upper()
        if chosen_size not in _GARMENT_SIZES[g["id"]]:
            raise _Refusal(f"{g['name']} comes in {', '.join(_GARMENT_SIZES[g['id']])}.")
        chosen_views = list(views) if views else ["front"]
        for v in chosen_views:
            if v not in ("front", "back", "side", "torso"):
                raise _Refusal("A view is one of front, back, side, torso.")
        colour_obj = None
        if g["technique"] == "dtg":
            cname = (colour or "black").lower()
            chex = _COLOURS.get(cname, cname if re.fullmatch(r"#[0-9a-f]{6}", cname) else "#151515")
            colour_obj = {"name": cname.title(), "hex": chex}
        pictures = [
            {"view": v, "url": f"{_SITE}/library/{g['id']}/{chosen_size}/person/{v}.jpg"} for v in chosen_views
        ]
        images = [
            {"type": "image", "data": base64.b64encode(_PICTURE).decode("ascii"), "mimeType": "image/jpeg"}
            for _ in pictures
        ]
        return {
            "garment_id": g["id"],
            "name": g["name"],
            "size": chosen_size,
            "colour": colour_obj,
            "design": {"key": design, "name": design} if design else None,
            "shown_on": person or "man",
            "pictures": pictures,
            "notes": [],
            "page": f"{_SITE}/garments/{g['id']}",
            "use": _OPEN_LICENCE,
        }, images

    def _garment_reference(
        self,
        garment_id: str,
        colour: str | None = None,
        size: str | None = None,
        design: str | None = None,
    ) -> tuple[dict[str, Any], list[dict[str, Any]]]:
        look, images = self._garment_look(garment_id, views=["front", "back"], colour=colour, size=size, design=design)
        g = _GARMENTS[garment_id]
        is_aop = g["technique"] == "aop"
        return {
            **look,
            "facts": [
                f"{g['name']}, a {g['kind']}",
                f"Fabric: {g['fabric_name']}",
                f"Weight: {'250 g/m², heavy for its kind' if is_aop else '142 g/m², light for its kind'}",
                f"Size {look['size']}: chest 56.0 cm flat, body 70.0 cm long from the shoulder",
            ],
            "must_stay": [
                "The cut and length, as in the two pictures",
                "No added logo, text, pocket, seam or drawstring",
            ],
            "may_change": ["the person", "the pose", "the place", "the light", "what else is worn"],
        }, images

    # ------------------------------------------------------------------ reading

    def _ping(self) -> tuple[dict[str, Any], list[dict[str, Any]]]:
        return {"echo": "pong"}, []

    def _garment_list(self) -> tuple[dict[str, Any], list[dict[str, Any]]]:
        items = list(_GARMENTS.values())
        return {"garments": items, "total": len(items)}, []

    def _garment_get(self, garment_id: str) -> tuple[dict[str, Any], list[dict[str, Any]]]:
        found = _GARMENTS.get(garment_id)
        if found is None:
            raise _Refusal("garment not found — use an id from garment.list", code="not_found")
        return found, []

    def _fabric_list(self) -> tuple[dict[str, Any], list[dict[str, Any]]]:
        counts = {
            f["id"]: sum(1 for g in _GARMENTS.values() if g["fabric_page"] == f["id"]) for f in _FABRIC_CARDS
        }
        cards = [{**_fabric_links(f), "garments": counts[f["id"]]} for f in _FABRIC_CARDS]
        return {
            "fabrics": [{k: v for k, v in f.items() if k not in _PAGE_FIELDS} for f in cards],
            "total": len(cards),
            "yours": list(self.fabrics.values()),
        }, []

    def _fabric_get(self, fabric_id: str) -> tuple[dict[str, Any], list[dict[str, Any]]]:
        if fabric_id in self.fabrics:
            return self.fabrics[fabric_id], []
        found = next((f for f in _FABRIC_CARDS if f["id"] == fabric_id), None)
        if found is None:
            raise _Refusal("fabric not found — use an id from fabric.list", code="not_found")
        made = [g["id"] for g in _GARMENTS.values() if g["fabric_page"] == fabric_id]
        return {**_fabric_links(found), "profile": False, "garments": made}, []

    def _fabric_make(
        self,
        based_on: str,
        name: str,
        colour: str | None = None,
        texture: float | None = None,
        roughness: float | None = None,
        sheen: float | None = None,
    ) -> tuple[dict[str, Any], list[dict[str, Any]]]:
        base = next((f for f in _FABRIC_CARDS if f["id"] == based_on and f["buildable"]), None)
        if base is None:
            raise _Refusal("Make it from one of the library's fabrics a garment can be built in.")
        if not name.strip() or len(name) > 60:
            raise _Refusal("Name it, in 60 characters at most.")
        if any(f["name"].lower() == name.strip().lower() for f in self.fabrics.values()):
            raise _Refusal(f"You have a fabric named {name.strip()}: give this one another name.")
        if colour is not None and not re.fullmatch(r"#[0-9a-f]{6}", colour.lower()):
            raise _Refusal("Give its colour as a hex colour, #rrggbb.")
        look = {k: v for k, v in (("texture", texture), ("roughness", roughness), ("sheen", sheen)) if v is not None}
        key = f"own-{next(self._seq):010x}"
        made = {
            **_fabric_links(base),
            "id": key,
            "name": name.strip(),
            "swatch": None,
            "own": True,
            "based_on": {"id": base["id"], "name": base["name"]},
            "url": f"{_SITE}/studio/fabrics/{key}",
            "colour": {"name": colour.lower(), "hex": colour.lower()} if colour else None,
            "own_look": look,
            "profile": False,
            "garments": [],
        }
        self.fabrics[key] = made
        self._fabrics_order.insert(0, key)
        return made, []

    def _preset_list(self, kind: str | None = None) -> tuple[dict[str, Any], list[dict[str, Any]]]:
        return {"presets": [p for p in _PRESETS if kind in (None, p["kind"])]}, []

    def _design_list(self, limit: int = 20) -> tuple[dict[str, Any], list[dict[str, Any]]]:
        rows = sorted(self.designs.values(), key=lambda d: d["revision"], reverse=True)[:limit]
        return {
            "designs": [{k: v for k, v in d.items() if k not in {"layers", "areas"}} for d in rows],
            "total": len(self.designs),
        }, []

    def _design_get(self, design_id: str) -> tuple[dict[str, Any], list[dict[str, Any]]]:
        return self._design(design_id), []

    def _balance_get(self) -> tuple[dict[str, Any], list[dict[str, Any]]]:
        return {
            "balance_cents": self.balance_cents,
            "currency": "usd",
            "top_ups_open": True,
            "recent": [],
            "url": f"{_SITE}/studio/account",
        }, []

    # ------------------------------------------------------------------ builds

    def _sizes(self, sizes: list[str]) -> list[str]:
        asked = {str(s).strip().upper() for s in sizes or []}
        unknown = sorted(asked - set(self._BUILD_SIZES))
        if unknown:
            raise _Refusal(f"A size is one of {', '.join(self._BUILD_SIZES)}; {', '.join(unknown)} is not.")
        if not asked:
            raise _Refusal("Pick at least one size.")
        return [s for s in self._BUILD_SIZES if s in asked]

    def _size_in(self, name: str) -> str | None:
        for word in reversed(re.split(r"[^A-Za-z0-9]+", re.sub(r"\.[^.]+$", "", name))):
            word = {"XXS": "2XS", "XXL": "2XL", "XXXL": "3XL"}.get(word, word)
            if word in self._BUILD_SIZES:
                return word
        return None

    def _starts_list(self) -> list[dict[str, Any]]:
        return [
            {
                "key": _HOODIE["id"],
                "name": _HOODIE["name"],
                "kind": "drafted_hoodie",
                "technique": _HOODIE["technique"],
                "fabric": _HOODIE["fabric_page"],
                "fabric_name": _HOODIE["fabric_name"],
                "sizes": _HOODIE_SIZES,
                "options": _HOODIE_OPTIONS,
                "zip_cm": [10, 35],
                "picture": {"size": "M", "sha256": "0" * 64},
                "own": False,
                "handles": True,
            }
        ]

    def _build_price(self, sizes: list[str]) -> tuple[dict[str, Any], list[dict[str, Any]]]:
        ordered = self._sizes(sizes)
        cents, seconds = self._PER_SIZE[0] * len(ordered), self._PER_SIZE[1] * len(ordered)
        minutes = max(5, int(seconds / 300 + 0.5) * 5)
        about = f"{minutes} min" if minutes < 60 else f"{minutes // 60} h {minutes % 60:02d} min"
        return {
            "sizes": ordered,
            "about_cents": cents,
            "about_seconds": seconds,
            "said": f"About ${cents / 100:,.2f} for {len(ordered)} {'size' if len(ordered) == 1 else 'sizes'}, about {about}",
            "cap_dollars": max(1, -(-cents * 3 // 2000)) * 10,
            "balance_cents": self.balance_cents,
        }, []

    def _build_handles(self, garment: str, size: str) -> tuple[dict[str, Any], list[dict[str, Any]]]:
        if garment != _HOODIE["id"]:
            raise _Refusal("garment not found — use a key from build.list's starts", code="not_found")
        asked = (size or "").strip().upper()
        if asked not in _HOODIE_SIZES:
            raise _Refusal(f"The {_HOODIE['name']} is made in {', '.join(_HOODIE_SIZES)}: {asked or 'no size'} is not one of them.")
        return {
            "garment": _HOODIE["id"],
            "name": _HOODIE["name"],
            "own": False,
            "size": asked,
            "handles": _HOODIE_HANDLES,
            "sizes": _HOODIE_SIZES,
            "about_cents_per_build": 150,
            "about_seconds_per_build": 180,
            "about_cents_per_size": self._PER_SIZE[0],
            "about_seconds_per_size": self._PER_SIZE[1],
            "url": f"{_SITE}/studio/garments/{_HOODIE['id']}/{asked}/build",
        }, []

    def _build_request(
        self,
        words: str,
        name: str | None = None,
        sizes: list[str] | None = None,
        technique: str | None = None,
        fabric: str | None = None,
        cap_dollars: float | None = None,
        computer: str | None = None,
        start: str = "pattern",
        start_from: str | None = None,
        changes: dict[str, Any] | None = None,
        quality: str = "final",
        pattern: dict[str, Any] | None = None,
        model: dict[str, Any] | None = None,
        files: list[dict[str, Any]] | None = None,
        colour: dict[str, Any] | str | None = None,
        rib: dict[str, Any] | str | None = None,
    ) -> tuple[dict[str, Any], list[dict[str, Any]]]:
        words = (words or "").strip()
        if not words:
            raise _Refusal("Say what the person wants built, in their words.")
        if quality not in ("final", "draft"):
            raise _Refusal("quality must be 'final' or 'draft'.")
        sent = [*(files or []), *({**f, "role": r} for r, f in (("pattern", pattern), ("model", model)) if f)]

        start_info = None
        if start == "library":
            start_info = next((s for s in self._starts_list() if s["key"] == start_from), None)
            if start_info is None:
                raise _Refusal("start_from must be a key from build.list's starts.")
            if not sizes:
                raise _Refusal("Say which sizes to build.")
            ordered_sizes = self._sizes(sizes)
        else:
            needed = "model" if start == "model" else "pattern"
            if not any(f.get("role") == needed for f in sent):
                raise _Refusal(
                    "Add the 3D model (GLB or OBJ)."
                    if start == "model"
                    else "Add your sewing pattern, one cut per size (DXF or PDF)."
                )
            named = [f.get("file_name") or "" for f in sent if f.get("role") == "pattern"]
            inferred = sizes or [s for s in (self._size_in(n) for n in named) if s]
            if not inferred:
                raise _Refusal("Say which sizes to build: no pattern file's name gives one.")
            ordered_sizes = self._sizes(inferred)

        first = re.split(r"[.,;:\n]", words)[0].strip()
        first = re.sub(r"^(an?|the)\s+", "", first, flags=re.IGNORECASE)[:60].strip()
        resolved_name = name or first[:1].upper() + first[1:]
        resolved_fabric = fabric or (start_info["fabric"] if start_info else self._DEFAULT_FABRICS[0])
        if resolved_fabric not in self._fabrics_order and resolved_fabric not in _SEWN:
            raise _Refusal(f"Pick one of the fabrics listed. They are: {', '.join(self._fabrics_order)}.")
        resolved_technique = (
            technique
            or (start_info["technique"] if start_info else None)
            or ("dtg" if re.search(r"direct.to.garment|\bdtg\b", words, re.IGNORECASE) else "aop")
        )
        own = self.fabrics.get(resolved_fabric)
        if own and own["colour"] and colour is None and resolved_technique == "dtg":
            colour = own["colour"]["hex"]
        made_in = _colours(resolved_technique, colour, rib)
        cap = (
            round(cap_dollars * 100)
            if cap_dollars is not None
            else self._build_price(ordered_sizes)[0]["cap_dollars"] * 100
        )
        if cap < 100:
            raise _Refusal("Set a cap of at least $1.00: the build stops there by itself.")
        if cap > self.balance_cents:
            raise _Refusal(
                f"This sets aside ${cap / 100:.2f} and the balance is ${self.balance_cents / 100:.2f}.",
                code="invalid_argument",
            )
        self.balance_cents -= cap
        build_id = str(uuid.uuid4())
        key = "-".join(re.sub(r"[^a-z0-9 ]", "", resolved_name.lower()).split()) or "garment"
        build: dict[str, Any] = {
            "id": build_id,
            "garment": key,
            "name": resolved_name,
            "technique": resolved_technique,
            "start": start,
            "start_from": {"key": start_info["key"], "name": start_info["name"]} if start_info else None,
            "changes": _format_changes(changes) if start_info else [],
            "quality": quality if quality != "final" else None,
            "sizes": ordered_sizes,
            "fabric": resolved_fabric,
            "fabric_name": own["name"] if own else _fabric_name(resolved_fabric),
            "fabric_page": _SEWN.get(resolved_fabric, resolved_fabric),
            "colour": made_in.get("colour"),
            "rib": made_in.get("rib"),
            "note": words,
            "computer": computer or "a10g",
            "cap_cents": cap,
            "state": "requested",
            "said": "",
            "seconds": 0,
            "charged_cents": 0,
            "held_cents": cap,
            "files": {},
            "stages": [],
            "feed": [],
            "questions": [],
            "status": {"kind": "building", "words": "Waiting for its computer"},
            "url": f"{_SITE}/studio/garments/{key}",
        }
        for f in sent:
            build["files"].setdefault(f["role"], []).append({"name": f.get("file_name") or f["role"], "bytes": 1})
        self.builds[build_id] = build
        return build, []

    def _build(self, build_id: str) -> dict[str, Any]:
        if build_id not in self.builds:
            raise _Refusal("build not found — use an id from build.list", code="not_found")
        return self.builds[build_id]

    def _build_get(self, build_id: str) -> tuple[dict[str, Any], list[dict[str, Any]]]:
        return self._build(build_id), []

    def _build_list(self, limit: int = 20) -> tuple[dict[str, Any], list[dict[str, Any]]]:
        builds = list(reversed(self.builds.values()))
        return {
            "builds": builds[:limit],
            "total": len(builds),
            "fabrics": list(self._fabrics_order),
            "starts": self._starts_list(),
        }, []

    def _build_answer(self, build_id: str, answers: list[str]) -> tuple[dict[str, Any], list[dict[str, Any]]]:
        build = self._build(build_id)
        if build["state"] != "asking":
            raise _Refusal("This build is not waiting for an answer.")
        build["state"] = "requested"
        build["questions"] = []
        return build, []

    def _build_send(
        self,
        build_id: str,
        files: list[dict[str, Any]] | None = None,
        pattern: dict[str, Any] | None = None,
        sizes: list[str] | None = None,
        cap_dollars: float | None = None,
    ) -> tuple[dict[str, Any], list[dict[str, Any]]]:
        prior = self._build(build_id)
        if prior["state"] in ("requested", "running", "asking"):
            raise _Refusal("Files for a size are sent once its build has ended.")
        to_send = prior.get("to_send")
        if not to_send:
            raise _Refusal("No size of this build waits for a file.")
        sent = [*(files or []), *([{**pattern, "role": "pattern"}] if pattern else [])]
        if not sent:
            raise _Refusal("Add the missing file requested for the refused size.")
        target_sizes = self._sizes(sizes) if sizes else list(to_send["sizes"])
        cap = round(cap_dollars * 100) if cap_dollars is not None else int(to_send["cap_cents"])
        if cap > self.balance_cents:
            raise _Refusal(
                f"This sets aside ${cap / 100:.2f} and the balance is ${self.balance_cents / 100:.2f}.",
                code="invalid_argument",
            )
        self.balance_cents -= cap
        new_id = str(uuid.uuid4())
        nxt = {
            **prior,
            "id": new_id,
            "sizes": target_sizes,
            "cap_cents": cap,
            "held_cents": cap,
            "charged_cents": 0,
            "state": "requested",
            "follows": build_id,
            "followed_by": None,
            "to_send": None,
        }
        prior["followed_by"] = new_id
        self.builds[new_id] = nxt
        return nxt, []

    def _build_again(self, build_id: str, cap_dollars: float | None = None) -> tuple[dict[str, Any], list[dict[str, Any]]]:
        prior = self._build(build_id)
        to_again = prior.get("to_build_again")
        if not to_again:
            raise _Refusal("No unfinished size of this build waits to be built again.")
        cap = round(cap_dollars * 100) if cap_dollars is not None else int(to_again["cap_cents"])
        if cap > self.balance_cents:
            raise _Refusal(
                f"This sets aside ${cap / 100:.2f} and the balance is ${self.balance_cents / 100:.2f}.",
                code="invalid_argument",
            )
        self.balance_cents -= cap
        new_id = str(uuid.uuid4())
        nxt = {
            **prior,
            "id": new_id,
            "sizes": list(to_again["sizes"]),
            "cap_cents": cap,
            "held_cents": cap,
            "charged_cents": 0,
            "state": "requested",
            "follows": build_id,
            "followed_by": None,
            "to_build_again": None,
        }
        prior["followed_by"] = new_id
        self.builds[new_id] = nxt
        return nxt, []

    def _build_promote(
        self,
        build_id: str,
        sizes: list[str] | None = None,
        cap_dollars: float | None = None,
        computer: str | None = None,
    ) -> tuple[dict[str, Any], list[dict[str, Any]]]:
        prior = self._build(build_id)
        if prior.get("quality") != "draft" or prior["state"] != "built":
            raise _Refusal("Only a finished draft build can be promoted to final quality.")
        target_sizes = self._sizes(sizes) if sizes else list(prior["sizes"])
        cap = (
            round(cap_dollars * 100)
            if cap_dollars is not None
            else self._build_price(target_sizes)[0]["cap_dollars"] * 100
        )
        if cap > self.balance_cents:
            raise _Refusal(
                f"This sets aside ${cap / 100:.2f} and the balance is ${self.balance_cents / 100:.2f}.",
                code="invalid_argument",
            )
        self.balance_cents -= cap
        new_id = str(uuid.uuid4())
        nxt = {
            **prior,
            "id": new_id,
            "sizes": target_sizes,
            "quality": None,
            "computer": computer or prior["computer"],
            "cap_cents": cap,
            "held_cents": cap,
            "charged_cents": 0,
            "state": "requested",
            "follows": build_id,
            "followed_by": None,
            "to_promote": None,
        }
        prior["followed_by"] = new_id
        self.builds[new_id] = nxt
        return nxt, []

    def _build_cancel(self, build_id: str) -> tuple[dict[str, Any], list[dict[str, Any]]]:
        build = self._build(build_id)
        if build["state"] != "requested":
            raise _Refusal("This build has already ended.")
        self.balance_cents += build["held_cents"]
        build.update(
            state="cancelled",
            said="Cancelled before it started: nothing was charged.",
            held_cents=0,
            status={"kind": "ended", "words": "Cancelled"},
        )
        return build, []

    # ------------------------------------------------------------------ designs

    def _design(self, design_id: str) -> dict[str, Any]:
        if design_id not in self.designs:
            raise _Refusal("design not found — use an id from design.list or design.create", code="not_found")
        return self.designs[design_id]

    def _save(self, design: dict[str, Any], note: str | None = None) -> tuple[dict[str, Any], list[dict[str, Any]]]:
        design["revision"] += 1
        design["say"] = _say(design)
        answer = {**design, **({"note": note} if note else {})}
        return answer, []

    def _design_create(
        self,
        garment_id: str,
        size: str,
        name: str,
        base_colour: str | None = None,
        preset_id: str | None = None,
        rib: str | None = None,
    ) -> tuple[dict[str, Any], list[dict[str, Any]]]:
        garment, _ = self._garment_get(garment_id)
        allowed_sizes = _GARMENT_SIZES[garment["id"]]
        if size.upper() not in allowed_sizes:
            raise _Refusal(f"{garment['name']} is built in {', '.join(allowed_sizes)}.")
        if not 0 < len(name) <= 80:
            raise _Refusal("A design's name is 1 to 80 characters.")
        design_id = str(uuid.uuid4())
        design: dict[str, Any] = {
            "id": design_id,
            "name": name,
            "garment": garment["id"],
            "garment_name": garment["name"],
            "technique": garment["technique"],
            "size": size.upper(),
            "say": "",
            "revision": 0,
            "url": f"{_SITE}/studio/garments/{garment['id']}/{size.upper()}?d={design_id}",
            "base_colour": None,
            "base_colour_name": None,
            "pieces": {},
            "layers": [],
            "areas": [{"area": a, "width_cm": w, "height_cm": h} for a, w, h in _GARMENT_AREAS[garment["id"]]],
        }
        if rib:
            self._set_rib(design, rib)
        self.designs[design_id] = design
        if base_colour:
            self._set_base(design, base_colour)
        if preset_id:
            self._set_print(design, preset_id)
        return self._save(design)

    def _set_base(self, design: dict[str, Any], colour: str) -> None:
        hex_ = _COLOURS.get(colour.lower(), colour.lower())
        if not re.fullmatch(r"#[0-9a-f]{6}", hex_):
            raise _Refusal(f"{colour!r} is not a colour: give #rrggbb or a name such as navy, sage or cream.")
        name = next((n for n, h in _COLOURS.items() if h == hex_), hex_)
        design.update(base_colour=hex_, base_colour_name=name)

    def _set_rib(self, design: dict[str, Any], rib: str) -> None:
        if design["technique"] == "aop":
            raise _Refusal(_AOP_COLOUR)
        if rib.lower() == "same":
            design["pieces"] = {}
            return
        hex_ = _COLOURS.get(rib.lower(), rib.lower())
        if not re.fullmatch(r"#[0-9a-f]{6}", hex_):
            raise _Refusal(f"{rib!r} is not a colour: give #rrggbb or a name such as navy, sage or cream.")
        name = next((n for n, h in _COLOURS.items() if h == hex_), hex_)
        design["pieces"] = {"collar": {"colour": hex_, "name": name}}

    def _set_print(self, design: dict[str, Any], preset_id: str) -> None:
        preset = _preset(preset_id, "pattern")
        design["layers"] = [layer for layer in design["layers"] if layer["kind"] != "print"]
        design["layers"].insert(
            0,
            {
                "id": f"l{next(self._seq)}",
                "kind": "print",
                "name": preset["name"],
                "hidden": False,
                "preset_id": preset_id,
                "repeat_cm": preset["repeat_cm"],
            },
        )
        if not design["base_colour"]:
            self._set_base(design, preset["background"])

    def _design_update(
        self,
        design_id: str,
        name: str | None = None,
        base_colour: str | None = None,
        preset_id: str | None = None,
        rib: str | None = None,
    ) -> tuple[dict[str, Any], list[dict[str, Any]]]:
        design = self._design(design_id)
        if rib:
            self._set_rib(design, rib)
        if name:
            design["name"] = name
        if base_colour:
            self._set_base(design, base_colour)
        if preset_id:
            self._set_print(design, preset_id)
        return self._save(design)

    def _design_place(
        self,
        design_id: str,
        area: str | None = None,
        artwork: dict[str, Any] | None = None,
        text: str | None = None,
        preset_id: str | None = None,
        width_cm: float | None = None,
        x: float | None = None,
        y: float | None = None,
        rotate: bool | None = None,
        colour: str | None = None,
        name: str | None = None,
        layer_id: str | None = None,
    ) -> tuple[dict[str, Any], list[dict[str, Any]]]:
        design = self._design(design_id)
        area_rows = _GARMENT_AREAS[design["garment"]]
        names = [a for a, _, _ in area_rows]
        if area is not None and area.lower().replace("_", " ") not in names:
            raise _Refusal("An area is one of: " + ", ".join(names) + ".")
        if layer_id:
            if artwork or preset_id:
                raise _Refusal("A layer's picture is not changed: remove it and place another.")
            layer = next((item for item in design["layers"] if item["id"] == layer_id), None)
            if layer is None:
                raise _Refusal(f"This design has no layer {layer_id!r}: its layers are in design.get.", code="not_found")
        else:
            given = [v for v in (artwork, text, preset_id) if v]
            if len(given) != 1 or not area:
                raise _Refusal("A new layer needs an area and exactly one of artwork, text and preset_id.")
            kind = "lettering" if text else "motif" if preset_id else "artwork"
            if preset_id:
                _preset(preset_id, "motif")
            layer = {
                "id": f"l{next(self._seq)}",
                "kind": kind,
                "hidden": False,
                "width_cm": 20.0,
                "x": 0.5,
                "y": 0.3,
                "rotate": False,
                "colour": None,
                "name": name or text or ("Logo" if artwork else "Vintage badge"),
            }
            if preset_id:
                layer["preset_id"] = preset_id
            if artwork:
                layer["artwork_id"] = str(uuid.uuid4())
            design["layers"].append(layer)
        note = None
        for key, value in (("area", area), ("x", x), ("y", y), ("rotate", rotate), ("text", text), ("name", name)):
            if value is not None:
                layer[key] = value.lower().replace("_", " ") if key == "area" else value
        if width_cm is not None:
            target_w = next(w for a, w, _ in area_rows if a == layer["area"])
            if design["technique"] == "dtg" and width_cm > target_w:
                layer["width_cm"] = target_w
                note = f"made {target_w:g} cm wide to fit the {layer['area']} area"
            else:
                layer["width_cm"] = min(float(width_cm), 70.0)
                if width_cm > 70:
                    note = "made 70 cm wide, the widest a layer is"
        if colour:
            layer["colour"] = _COLOURS.get(colour.lower(), colour.lower())
        return self._save(design, note)

    def _design_remove(self, design_id: str, layer_id: str) -> tuple[dict[str, Any], list[dict[str, Any]]]:
        design = self._design(design_id)
        if not any(item["id"] == layer_id for item in design["layers"]):
            raise _Refusal(f"This design has no layer {layer_id!r}: its layers are in design.get.", code="not_found")
        design["layers"] = [item for item in design["layers"] if item["id"] != layer_id]
        return self._save(design)

    def _design_delete(self, design_id: str) -> tuple[dict[str, Any], list[dict[str, Any]]]:
        self._design(design_id)
        del self.designs[design_id]
        return {"deleted": design_id}, []

    def _design_generate(self, design_id: str, prompt: str) -> tuple[dict[str, Any], list[dict[str, Any]]]:
        design = self._design(design_id)
        if self.balance_cents < 35:
            raise _Refusal(
                "A generated design is $0.35 and the balance is $0.00: funds are added in Studio.",
                code="invalid_argument",
            )
        self.balance_cents -= 35
        design["layers"] = [item for item in design["layers"] if item["kind"] != "generated"]
        # Insert after full-garment print, beneath uploaded artwork, motifs, and lettering.
        after = max((i + 1 for i, item in enumerate(design["layers"]) if item["kind"] == "print"), default=0)
        design["layers"].insert(
            after,
            {
                "id": f"l{next(self._seq)}",
                "kind": "generated",
                "hidden": False,
                "name": f"Generated: {prompt}",
                "areas": [a for a, _, _ in _GARMENT_AREAS[design["garment"]]],
            },
        )
        handle = str(uuid.uuid4())
        self._save(design)
        self.runs[handle] = design_id
        return {"handle": handle, "status": "pending", "message": "Drawing."}, []

    def _design_get_generation(self, handle: str, wait_sec: int = 0) -> tuple[dict[str, Any], list[dict[str, Any]]]:
        if handle not in self.runs:
            raise _Refusal("design generation not found — use a handle design.generate returned", code="not_found")
        return {
            "handle": handle,
            "status": "complete",
            "done": True,
            "progress": 1.0,
            "stage": "Drawn",
            "design": self._design(self.runs[handle]),
        }, []

    def _design_export(self, design_id: str, format: str = "print_files") -> tuple[dict[str, Any], list[dict[str, Any]]]:
        design = self._design(design_id)
        if not (design["base_colour"] or design["layers"]):
            raise _Refusal("Nothing is printed on this design yet: give it a base colour, a print or artwork.")
        readme = f"Print files: {design['garment_name']}, size {design['size']}\nNot checked by a printer.\n"
        path = self._files / f"{design_id}.zip"
        with zipfile.ZipFile(path, "w") as archive:
            archive.writestr("README.txt", readme)
            archive.writestr("front.png", _PLACEHOLDER_PNG)
        return {
            "url": path.as_uri(),
            "expires_in": 3600,
            "file_name": f"{design['garment']}-{design['size'].lower()}-print-files.zip",
            "files": [
                {
                    "file": "front.png",
                    "piece": "front",
                    "width_cm": 60.0,
                    "height_cm": 65.0,
                    "width_px": 3543,
                    "height_px": 3839,
                }
            ],
            "readme": readme,
        }, []

    def _mockup_render(
        self,
        design_id: str,
        kind: str = "on_model",
        models: list[str] | None = None,
        views: list[str] | None = None,
    ) -> tuple[dict[str, Any], list[dict[str, Any]]]:
        design = self._design(design_id)
        if kind != "on_model":
            raise _Refusal("A mockup made here is on_model: Beforewear's own models.")
        garment = _GARMENTS[design["garment"]]
        allowed_models = next(s["on_model"] for s in garment["sizes"] if s["size"] == design["size"])
        chosen_models = list(models) if models else list(allowed_models)
        if any(m not in allowed_models for m in chosen_models):
            raise _Refusal(f"At size {design['size']} this garment is on the {' and '.join(allowed_models)} model.")
        chosen_views = views or ["front", "back"]
        pictures = [{"model": m, "view": view} for m in chosen_models for view in chosen_views]
        images = [
            {"type": "image", "data": base64.b64encode(_PICTURE).decode("ascii"), "mimeType": "image/jpeg"}
            for _ in pictures
        ]
        return {"design_id": design_id, "kind": "on_model", "pictures": pictures}, images


def _fabric_links(fabric: dict[str, Any]) -> dict[str, Any]:
    swatch = {px: f"{_SITE}/studio/files/fabrics/{fabric['id']}-{px}.webp" for px in ("384", "768")}
    return {**fabric, "swatch": swatch, "url": f"{_SITE}/studio/fabrics/{fabric['id']}"}


def _fabric_name(key: str) -> str:
    found = next((f for f in _FABRIC_CARDS if key in (f["id"], f["sewn"]["in"])), None)
    return found["name"] if found else key


def _preset(preset_id: str, kind: str) -> dict[str, Any]:
    preset = next((p for p in _PRESETS if p["id"] == preset_id and p["kind"] == kind), None)
    if preset is None:
        raise _Refusal(f"{kind} preset not found — use the id of a {kind} from preset.list", code="not_found")
    return preset


def _colours(technique: str, garment: dict[str, Any] | str | None, rib: dict[str, Any] | str | None) -> dict[str, Any]:
    if not garment and not rib:
        return {}
    if technique == "aop":
        raise _Refusal(
            "An all-over-print garment's colour is printed: give its print a background, not its cloth a colour."
        )
    if not garment:
        raise _Refusal("Give the garment a colour before its rib a colour of its own.")

    def colour(value: object, said: str) -> dict[str, str]:
        name, hex_ = (value.get("name") or "", value.get("hex")) if isinstance(value, dict) else ("", value)
        hex_ = str(hex_ or "").strip().lower()
        if not re.fullmatch(r"#[0-9a-f]{6}", hex_):
            raise _Refusal(f"Give {said} as a hex colour, #rrggbb.")
        return {"name": name or hex_, "hex": hex_}

    out = {"colour": colour(garment, "the garment's colour")}
    if rib:
        own = colour(rib, "the rib's colour")
        if own["hex"] != out["colour"]["hex"]:
            out["rib"] = own
    return out


def _say(design: dict[str, Any]) -> str:
    parts = []
    pattern = next((item for item in design["layers"] if item["kind"] == "print"), None)
    if pattern:
        parts.append(f"{pattern['name'].lower()} print on {design['base_colour_name']}")
    elif design["base_colour_name"]:
        parts.append(f"{design['base_colour_name']} base")
    for layer in design["layers"]:
        if layer["kind"] == "lettering":
            parts.append(f'"{layer["text"]}" on the {layer["area"]}, {layer["width_cm"]:g} cm wide')
        elif layer["kind"] in {"artwork", "motif"}:
            parts.append(f"my {layer['name'].lower()} on the {layer['area']}, {layer['width_cm']:g} cm wide")
        elif layer["kind"] == "generated":
            parts.append(layer["name"].lower())
    return ". ".join(parts)


def _format_changes(changes: dict[str, Any] | None) -> list[str]:
    if not changes:
        return []
    said: list[str] = []
    for name, choice in (changes.get("options") or {}).items():
        if name in _HOODIE_OPTIONS and choice in _HOODIE_OPTIONS[name]["choices"]:
            label = f"{_HOODIE_OPTIONS[name]['name']}: {_HOODIE_OPTIONS[name]['choices'][choice]}"
            if name == "front" and "zip_length_cm" in changes:
                label += f", {changes['zip_length_cm']:g} cm"
            said.append(label)
    labels = {h["name"]: h["label"] for h in _HOODIE_HANDLES}
    for name, spec in (changes.get("measures") or {}).items():
        label = labels.get(name, name)
        if isinstance(spec, dict) and "by_cm" in spec:
            said.append(f"{label}: {float(spec['by_cm']):+.1f} cm")
        elif isinstance(spec, dict) and "cm" in spec:
            said.append(f"{label}: {float(spec['cm']):.1f} cm")
        else:
            said.append(f"{label}: {spec}")
    for size, cut in (changes.get("cut_as") or {}).items():
        said.append(f"Size {size} cut as {cut}")
    return said


def _event(
    result: dict[str, Any],
    *,
    req_id: Any = 1,
    extra_headers: dict[str, str] | None = None,
) -> httpx.Response:
    body = "event: message\r\ndata: " + json.dumps({"jsonrpc": "2.0", "id": req_id, "result": result}) + "\r\n\r\n"
    headers = {"content-type": "text/event-stream", **(extra_headers or {})}
    return httpx.Response(200, text=body, headers=headers)
