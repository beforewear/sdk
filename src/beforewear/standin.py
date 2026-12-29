"""A stand-in for Beforewear's hosted server: the protocol's tools, answered in memory.

``Client()`` with no token talks to it through the same calls as to the real server, so examples and tests run
offline. It holds one garment (the all-over-print hoodie, XS to 2XL), a few presets, and the designs made against it.
Its answers have the real server's shapes; its measurements and fabric numbers are examples, and its pictures and
print files small placeholders.
"""

from __future__ import annotations

import base64
import itertools
import json
import re
import tempfile
import uuid
import zipfile
from pathlib import Path
from typing import Any

import httpx

# a 1 x 1 white JPEG: what a stand-in mockup picture is
_PICTURE = base64.b64decode(
    "/9j/4AAQSkZJRgABAQEASABIAAD/2wBDAP//////////////////////////////////////////////////////////////////////////////////////"
    "2wBDAf//////////////////////////////////////////////////////////////////////////////////////wAARCAABAAEDASIAAhEBAxEB/8QA"
    "FAABAAAAAAAAAAAAAAAAAAAACP/EABQQAQAAAAAAAAAAAAAAAAAAAAD/xAAUAQEAAAAAAAAAAAAAAAAAAAAA/8QAFBEBAAAAAAAAAAAAAAAAAAAAAP/aAAwD"
    "AQACEQMRAD8AKp//2Q=="
)
_AREAS = [
    ("front", 60.0, 65.0), ("back", 60.0, 65.0), ("left sleeve", 50.0, 60.0), ("right sleeve", 50.0, 60.0),
    ("left hood", 30.0, 40.0), ("right hood", 30.0, 40.0), ("pocket", 40.0, 20.0), ("left cuff", 20.0, 10.0),
    ("right cuff", 20.0, 10.0), ("waistband", 120.0, 10.0),
]  # fmt: skip
_SIZES = ["XS", "S", "M", "L", "XL", "2XL"]
_HOODIE = {
    "id": "vb-py-aop-hood", "key": "vb-py-aop-hood", "name": "AOP Hoodie", "sku": "VB-PY-AOP-HOOD",
    "technique": "aop", "kind": "hoodie", "anatomy": "male", "fabric": "polyester_fleece_250gsm",
    "fabric_name": "Polyester fleece, smooth face", "fabric_page": "poly_fleece_250",
    "sizes": [{"size": s, "on_model": ["male"]} for s in _SIZES],
    "url": "https://beforewear.com/studio/garments/vb-py-aop-hood",
}  # fmt: skip
_SITE = "https://beforewear.com"
_FABRIC_CARDS = [
    {"id": "poly_fleece_250", "name": "Polyester fleece, smooth face",
     "words": "100 % polyester fleece, 250 g/m2, smooth face for sublimation, brushed back", "kind": "fleece",
     "kind_name": "Fleece", "fibres": [["polyester", 100]], "gsm": 250, "heather": False,
     "buildable": True, "structure": "fleece", "yarn": None, "finish": ["brushed_back"],
     "sewn": {"in": "polyester_fleece_250gsm", "in_name": "Polyester fleece, 250 g/m²"},
     "drape": {"gsm": 250, "bending_length_cm": 3.0, "stretch_n_per_m": 200, "shear_n_per_m": 50,
               "general": ["shear_n_per_m"]},
     "look": {"relief": "micro_knit_face", "relief_mm": {"tile_mm": 5.0, "feature_mm": 1.0, "height_mm": 0.1},
              "tile_mm": 5.0, "heather_tile_mm": None, "roughness": 0.7, "sheen": 0.1}},
    {"id": "cotton_jersey_combed_142", "name": "Combed ring-spun cotton jersey",
     "words": "100 % cotton single jersey, 142 g/m2, combed ring-spun, pre shrunk", "kind": "jersey",
     "kind_name": "Jersey", "fibres": [["cotton", 100]], "gsm": 142, "heather": False,
     "buildable": True, "structure": "single_jersey", "yarn": "combed_ring_spun", "finish": ["pre_shrunk"],
     "sewn": {"in": "cotton_jersey_145gsm", "in_name": "Cotton jersey, 145 g/m²"},
     "drape": {"gsm": 145, "bending_length_cm": 2.5, "thickness_mm": 1.0, "stretch_n_per_m": 200,
               "shear_n_per_m": 50, "general": ["shear_n_per_m"]},
     "look": {"relief": "jersey", "relief_mm": {"wale_mm": 1.0, "course_mm": 1.0, "height_mm": 0.1},
              "tile_mm": 5.0, "heather_tile_mm": None, "roughness": 0.7, "sheen": 0.1}},
    {"id": "rib_1x1", "name": "1x1 rib", "words": "1x1 rib knit, the garment's own fibre", "kind": "rib",
     "kind_name": "Rib", "fibres": [], "gsm": None, "heather": False, "buildable": False,
     "structure": "rib_1x1", "yarn": None, "finish": [], "sewn": {"in": None, "in_name": ""}, "drape": None,
     "look": {"relief": "rib", "relief_mm": {}, "tile_mm": 5.0, "heather_tile_mm": None, "roughness": 0.7,
              "sheen": 0.1}},
]  # fmt: skip
_PAGE_FIELDS = ("structure", "yarn", "finish", "sewn", "drape", "look")
_SEWN = {f["sewn"]["in"]: f["id"] for f in _FABRIC_CARDS if f["sewn"]["in"]}  # a profile, as builds asked before
_PRESETS = [
    {"id": "11111111-1111-4111-8111-111111111111", "kind": "pattern", "name": "Lemons",
     "words": "Lemons with their leaves", "repeat_cm": 18.0, "background": "#1f2a44"},
    {"id": "22222222-2222-4222-8222-222222222222", "kind": "motif", "name": "Vintage badge",
     "words": "A round vintage badge", "width_cm": 22.0, "background": "#e9e4d6"},
    {"id": "33333333-3333-4333-8333-333333333333", "kind": "mural", "name": "Lemon grove",
     "words": "Lemon groves at golden hour, painterly"},
]  # fmt: skip
_COLOURS = {"navy": "#1f2a44", "cream": "#e9e4d6", "sage": "#8fa58a", "black": "#151515", "white": "#f3f0e6"}
_AOP_COLOUR = "An all-over print's colour is printed: give its print a background."


class _Refusal(Exception):
    pass


class StandIn:
    """Answers the protocol's tool calls (an ``httpx.MockTransport`` handler)."""

    TOKEN = "vbl_pat_standin"

    def __init__(self) -> None:
        self.designs: dict[str, dict] = {}
        self.runs: dict[str, str] = {}  # a generator run's handle: its design
        self.balance_cents = 2500
        self.builds: dict[str, dict] = {}
        self.fabrics: dict[str, dict] = {}
        self._seq = itertools.count(1)
        self._files = Path(tempfile.mkdtemp(prefix="beforewear-standin-"))

    def __call__(self, request: httpx.Request) -> httpx.Response:
        if request.headers.get("authorization") != f"Bearer {self.TOKEN}":
            return httpx.Response(401, json={"error": "unauthorized", "message": "unknown or revoked token"})
        message = json.loads(request.content)
        tool, arguments = message["params"]["name"], message["params"].get("arguments") or {}
        handler = getattr(self, "_" + tool.replace(".", "_"), None)
        try:
            if handler is None:
                raise _Refusal(f"Unknown tool: {tool}")
            answer, content = handler(**arguments)
        except _Refusal as refusal:
            return _event({"content": [{"type": "text", "text": str(refusal)}], "isError": True})
        except TypeError as error:
            return _event({"content": [{"type": "text", "text": f"{tool}: {error}"}], "isError": True})
        return _event(
            {"content": [{"type": "text", "text": json.dumps(answer)}, *content], "structuredContent": answer}
        )

    # ------------------------------------------------------------------ reading

    def _ping(self) -> tuple[dict, list]:
        return {"echo": "pong"}, []

    def _garment_list(self) -> tuple[dict, list]:
        return {"garments": [_HOODIE], "total": 1}, []

    def _garment_get(self, garment_id: str) -> tuple[dict, list]:
        if garment_id != _HOODIE["id"]:
            raise _Refusal("garment not found — use an id from garment.list")
        return _HOODIE, []

    def _fabric_list(self) -> tuple[dict, list]:
        cards = [{**_fabric_links(f), "garments": int(f["id"] == _HOODIE["fabric_page"])} for f in _FABRIC_CARDS]
        return {"fabrics": [{k: v for k, v in f.items() if k not in _PAGE_FIELDS} for f in cards],
                "total": len(cards), "yours": list(self.fabrics.values())}, []  # fmt: skip

    def _fabric_get(self, fabric_id: str) -> tuple[dict, list]:
        if fabric_id in self.fabrics:
            return self.fabrics[fabric_id], []
        found = next((f for f in _FABRIC_CARDS if f["id"] == fabric_id), None)
        if found is None:
            raise _Refusal("fabric not found — use an id from fabric.list")
        made = [_HOODIE["id"]] if fabric_id == _HOODIE["fabric_page"] else []
        return {**_fabric_links(found), "profile": False, "garments": made}, []

    def _fabric_make(self, based_on: str, name: str, colour: str | None = None, texture: float | None = None,
                     roughness: float | None = None, sheen: float | None = None) -> tuple[dict, list]:  # fmt: skip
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
        made = {**_fabric_links(base), "id": key, "name": name.strip(), "swatch": None, "own": True,
                "based_on": {"id": base["id"], "name": base["name"]}, "url": f"{_SITE}/studio/fabrics/{key}",
                "colour": {"name": colour.lower(), "hex": colour.lower()} if colour else None,
                "own_look": look, "profile": False, "garments": []}  # fmt: skip
        self.fabrics[key] = made
        self._FABRICS = (key, *self._FABRICS)
        return made, []

    def _preset_list(self, kind: str | None = None) -> tuple[dict, list]:
        return {"presets": [p for p in _PRESETS if kind in (None, p["kind"])]}, []

    def _design_list(self, limit: int = 20) -> tuple[dict, list]:
        rows = sorted(self.designs.values(), key=lambda d: d["revision"], reverse=True)[:limit]
        return {"designs": [{k: v for k, v in d.items() if k not in {"layers", "areas"}} for d in rows],
                "total": len(self.designs)}, []  # fmt: skip

    def _design_get(self, design_id: str) -> tuple[dict, list]:
        return self._design(design_id), []

    def _balance_get(self) -> tuple[dict, list]:
        return {"balance_cents": self.balance_cents, "currency": "usd", "top_ups_open": True,
                "recent": [], "url": "https://beforewear.com/studio/account"}, []  # fmt: skip

    # ------------------------------------------------------------------ builds

    _FABRICS = tuple(f["id"] for f in _FABRIC_CARDS if f["buildable"])
    _BUILD_SIZES = ["2XS", "XS", "S", "M", "L", "XL", "2XL", "3XL", "4XL", "5XL"]
    _PER_SIZE = (617, 892)  # an example price and time for a size, in cents and seconds

    def _sizes(self, sizes: list[str]) -> list[str]:
        asked = {str(s).strip().upper() for s in sizes or []}
        unknown = sorted(asked - set(self._BUILD_SIZES))
        if unknown:
            raise _Refusal(f"A size is one of {', '.join(self._BUILD_SIZES)}; {', '.join(unknown)} is not.")
        if not asked:
            raise _Refusal("Pick at least one size.")
        return [s for s in self._BUILD_SIZES if s in asked]

    def _size_in(self, name: str) -> str | None:
        """The size a pattern file's name gives: its last word that is a size (tee_6oz_XS.pdf is XS)."""
        for word in reversed(re.split(r"[^A-Za-z0-9]+", re.sub(r"\.[^.]+$", "", name))):
            word = {"XXS": "2XS", "XXL": "2XL", "XXXL": "3XL"}.get(word, word)
            if word in self._BUILD_SIZES:
                return word
        return None

    def _build_price(self, sizes: list[str]) -> tuple[dict, list]:
        sizes = self._sizes(sizes)
        cents, seconds = self._PER_SIZE[0] * len(sizes), self._PER_SIZE[1] * len(sizes)
        minutes = max(5, int(seconds / 300 + 0.5) * 5)
        about = f"{minutes} min" if minutes < 60 else f"{minutes // 60} h {minutes % 60:02d} min"
        return {
            "sizes": sizes, "about_cents": cents, "about_seconds": seconds,
            "said": f"About ${cents / 100:,.2f} for {len(sizes)} {'size' if len(sizes) == 1 else 'sizes'}, about {about}",
            "cap_dollars": max(1, -(-cents * 3 // 2000)) * 10, "balance_cents": self.balance_cents,
        }, []  # fmt: skip

    def _build_request(self, words: str, name: str | None = None, sizes: list[str] | None = None,
                       technique: str | None = None, fabric: str | None = None, cap_dollars: float | None = None,
                       computer: str | None = None, start: str = "pattern", pattern: dict | None = None,
                       model: dict | None = None, files: list[dict] | None = None,
                       colour: dict | str | None = None, rib: dict | str | None = None) -> tuple[dict, list]:  # fmt: skip
        words = (words or "").strip()
        if not words:
            raise _Refusal("Say what the person wants built, in their words.")
        sent = [*(files or []), *({**f, "role": r} for r, f in (("pattern", pattern), ("model", model)) if f)]
        needed = "model" if start == "model" else "pattern"
        if not any(f.get("role") == needed for f in sent):
            raise _Refusal(
                "Add the 3D model (GLB or OBJ)."
                if start == "model"
                else "Add your sewing pattern, one cut per size (DXF or PDF)."
            )
        # what the call does not say, read as Studio reads it: sizes from the patterns' names, the name from the words
        named = [f.get("file_name") or "" for f in sent if f.get("role") == "pattern"]
        sizes = sizes or [s for s in (self._size_in(n) for n in named) if s]
        if not sizes:
            raise _Refusal("Say which sizes to build: no pattern file's name gives one.")
        sizes = self._sizes(sizes)
        first = re.split(r"[.,;:\n]", words)[0].strip()
        first = re.sub(r"^(an?|the)\s+", "", first, flags=re.IGNORECASE)[:60].strip()
        name = name or first[:1].upper() + first[1:]
        fabric = fabric or type(self)._FABRICS[0]  # the library's first, as the service does
        if fabric not in self._FABRICS and fabric not in _SEWN:
            raise _Refusal(f"Pick one of the fabrics listed. They are: {', '.join(self._FABRICS)}.")
        technique = technique or ("dtg" if re.search(r"direct.to.garment|\bdtg\b", words, re.IGNORECASE) else "aop")
        own = self.fabrics.get(fabric)
        if own and own["colour"] and colour is None and technique == "dtg":
            colour = own["colour"]["hex"]  # made in your fabric's colour unless another is asked
        made_in = _colours(technique, colour, rib)
        cap = round(cap_dollars * 100) if cap_dollars is not None else self._build_price(sizes)[0]["cap_dollars"] * 100
        if cap < 100:
            raise _Refusal("Set a cap of at least $1.00: the build stops there by itself.")
        if cap > self.balance_cents:
            raise _Refusal(f"This sets aside ${cap / 100:.2f} and the balance is ${self.balance_cents / 100:.2f}.")
        self.balance_cents -= cap
        build_id, key = str(uuid.uuid4()), "-".join(re.sub(r"[^a-z0-9 ]", "", name.lower()).split()) or "garment"
        build = {
            "id": build_id, "garment": key, "name": name, "technique": technique, "start": start, "sizes": sizes,
            "fabric": fabric, "fabric_name": own["name"] if own else _fabric_name(fabric),
            "fabric_page": _SEWN.get(fabric, fabric),
            "colour": made_in.get("colour"), "rib": made_in.get("rib"), "note": words, "computer": computer or "a10g", "cap_cents": cap,
            "state": "requested",
            "said": "", "seconds": 0, "charged_cents": 0, "held_cents": cap, "files": {}, "stages": [], "feed": [],
            "questions": [], "status": {"kind": "building", "words": "Waiting for its computer"},
            "url": f"https://beforewear.com/studio/garments/{key}",
        }  # fmt: skip
        for f in sent:
            build["files"].setdefault(f["role"], []).append({"name": f.get("file_name") or f["role"], "bytes": 1})
        self.builds[build_id] = build
        return build, []

    def _build(self, build_id: str) -> dict:
        if build_id not in self.builds:
            raise _Refusal("build not found — use an id from build.list")
        return self.builds[build_id]

    def _build_get(self, build_id: str) -> tuple[dict, list]:
        return self._build(build_id), []

    def _build_list(self, limit: int = 20) -> tuple[dict, list]:
        builds = list(reversed(self.builds.values()))
        return {"builds": builds[:limit], "total": len(builds), "fabrics": list(self._FABRICS)}, []

    def _build_answer(self, build_id: str, answers: list[str]) -> tuple[dict, list]:
        build = self._build(build_id)
        if build["state"] != "asking":  # no computer here: a build asks only on Beforewear's
            raise _Refusal("This build is not waiting for an answer.")
        return build, []

    def _build_send(self, build_id: str, files: list[dict] | None = None, pattern: dict | None = None,
                    sizes: list[str] | None = None, cap_dollars: float | None = None) -> tuple[dict, list]:  # fmt: skip
        build = self._build(build_id)
        if build["state"] in ("requested", "running", "asking"):
            raise _Refusal("Files for a size are sent once its build has ended.")
        # no computer here: a size is refused for a file only on Beforewear's
        raise _Refusal("No size of this build waits for a file.")

    def _build_cancel(self, build_id: str) -> tuple[dict, list]:
        build = self._build(build_id)
        if build["state"] != "requested":
            raise _Refusal("This build has already ended.")
        self.balance_cents += build["held_cents"]
        build.update(state="cancelled", said="Cancelled before it started: nothing was charged.", held_cents=0,
                     status={"kind": "ended", "words": "Cancelled"})  # fmt: skip
        return build, []

    # ------------------------------------------------------------------ designs

    def _design(self, design_id: str) -> dict:
        if design_id not in self.designs:
            raise _Refusal("design not found — use an id from design.list or design.create")
        return self.designs[design_id]

    def _save(self, design: dict, note: str | None = None) -> tuple[dict, list]:
        design["revision"] += 1
        design["say"] = _say(design)
        answer = {**design, **({"note": note} if note else {})}
        return answer, []

    def _design_create(self, garment_id: str, size: str, name: str, base_colour: str | None = None,
                       preset_id: str | None = None, rib: str | None = None) -> tuple[dict, list]:  # fmt: skip
        self._garment_get(garment_id)
        if size.upper() not in _SIZES:
            raise _Refusal("AOP Hoodie is built in " + ", ".join(_SIZES) + ".")
        if not 0 < len(name) <= 80:
            raise _Refusal("A design's name is 1 to 80 characters.")
        design_id = str(uuid.uuid4())
        design = {
            "id": design_id, "name": name, "garment": garment_id, "garment_name": _HOODIE["name"],
            "technique": "aop", "size": size.upper(), "say": "", "revision": 0,
            "url": f"https://beforewear.com/studio/garments/{garment_id}/{size.upper()}?d={design_id}",
            "base_colour": None, "base_colour_name": None, "pieces": {}, "layers": [],
            "areas": [{"area": a, "width_cm": w, "height_cm": h} for a, w, h in _AREAS],
        }  # fmt: skip
        if rib:  # the stand-in's one garment is an all-over print
            raise _Refusal(_AOP_COLOUR)
        self.designs[design_id] = design
        if base_colour:
            self._set_base(design, base_colour)
        if preset_id:
            self._set_print(design, preset_id)
        return self._save(design)

    def _set_base(self, design: dict, colour: str) -> None:
        hex_ = _COLOURS.get(colour.lower(), colour.lower())
        if not (len(hex_) == 7 and hex_.startswith("#")):
            raise _Refusal(f"{colour!r} is not a colour: give #rrggbb or a name such as navy, sage or cream.")
        name = next((n for n, h in _COLOURS.items() if h == hex_), hex_)
        design.update(base_colour=hex_, base_colour_name=name)

    def _set_print(self, design: dict, preset_id: str) -> None:
        preset = _preset(preset_id, "pattern")
        design["layers"] = [layer for layer in design["layers"] if layer["kind"] != "print"]
        design["layers"].insert(0, {"id": f"l{next(self._seq)}", "kind": "print", "name": preset["name"],
                                    "hidden": False, "preset_id": preset_id, "repeat_cm": preset["repeat_cm"]})  # fmt: skip
        if not design["base_colour"]:
            self._set_base(design, preset["background"])

    def _design_update(self, design_id: str, name: str | None = None, base_colour: str | None = None,
                       preset_id: str | None = None, rib: str | None = None) -> tuple[dict, list]:  # fmt: skip
        design = self._design(design_id)
        if rib:
            raise _Refusal(_AOP_COLOUR)
        if name:
            design["name"] = name
        if base_colour:
            self._set_base(design, base_colour)
        if preset_id:
            self._set_print(design, preset_id)
        return self._save(design)

    def _design_place(self, design_id: str, area: str | None = None, artwork: dict | None = None,
                      text: str | None = None, preset_id: str | None = None, width_cm: float | None = None,
                      x: float | None = None, y: float | None = None, rotate: bool | None = None,
                      colour: str | None = None, name: str | None = None,
                      layer_id: str | None = None) -> tuple[dict, list]:  # fmt: skip
        design = self._design(design_id)
        names = [a for a, _, _ in _AREAS]
        if area is not None and area.lower().replace("_", " ") not in names:
            raise _Refusal("An area is one of: " + ", ".join(names) + ".")
        if layer_id:
            if artwork or preset_id:
                raise _Refusal("A layer's picture is not changed: remove it and place another.")
            layer = next((l for l in design["layers"] if l["id"] == layer_id), None)  # noqa: E741
            if layer is None:
                raise _Refusal(f"This design has no layer {layer_id!r}: its layers are in design.get.")
        else:
            given = [v for v in (artwork, text, preset_id) if v]
            if len(given) != 1 or not area:
                raise _Refusal("A new layer needs an area and exactly one of artwork, text and preset_id.")
            kind = "lettering" if text else "motif" if preset_id else "artwork"
            if preset_id:
                _preset(preset_id, "motif")
            layer = {"id": f"l{next(self._seq)}", "kind": kind, "hidden": False, "width_cm": 20.0, "x": 0.5,
                     "y": 0.3, "rotate": False, "colour": None,
                     "name": name or text or ("Logo" if artwork else "Vintage badge")}  # fmt: skip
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
            layer["width_cm"] = min(float(width_cm), 70.0)
            note = "made 70 cm wide, the widest a layer is" if width_cm > 70 else None
        if colour:
            layer["colour"] = _COLOURS.get(colour.lower(), colour.lower())
        return self._save(design, note)

    def _design_remove(self, design_id: str, layer_id: str) -> tuple[dict, list]:
        design = self._design(design_id)
        if not any(l["id"] == layer_id for l in design["layers"]):  # noqa: E741
            raise _Refusal(f"This design has no layer {layer_id!r}: its layers are in design.get.")
        design["layers"] = [l for l in design["layers"] if l["id"] != layer_id]  # noqa: E741
        return self._save(design)

    def _design_delete(self, design_id: str) -> tuple[dict, list]:
        self._design(design_id)
        del self.designs[design_id]
        return {"deleted": design_id}, []

    def _design_generate(self, design_id: str, prompt: str) -> tuple[dict, list]:
        design = self._design(design_id)
        if self.balance_cents < 35:
            raise _Refusal("A generated design is $0.35 and the balance is $0.00: funds are added in Studio.")
        self.balance_cents -= 35
        design["layers"] = [l for l in design["layers"] if l["kind"] != "generated"]  # noqa: E741
        design["layers"].append({"id": f"l{next(self._seq)}", "kind": "generated", "hidden": False,
                                 "name": f"Generated: {prompt}", "areas": [a for a, _, _ in _AREAS]})  # fmt: skip
        handle = str(uuid.uuid4())
        self._save(design)
        self.runs[handle] = design_id
        return {"handle": handle, "status": "pending", "message": "Drawing."}, []

    def _design_get_generation(self, handle: str, wait_sec: int = 0) -> tuple[dict, list]:
        if handle not in self.runs:
            raise _Refusal("design generation not found — use a handle design.generate returned")
        return {"handle": handle, "status": "complete", "done": True, "progress": 1.0, "stage": "Drawn",
                "design": self._design(self.runs[handle])}, []  # fmt: skip

    def _design_export(self, design_id: str, format: str = "print_files") -> tuple[dict, list]:
        design = self._design(design_id)
        if not (design["base_colour"] or design["layers"]):
            raise _Refusal("Nothing is printed on this design yet: give it a base colour, a print or artwork.")
        readme = f"Print files: {design['garment_name']}, size {design['size']}\nNot checked by a printer.\n"
        path = self._files / f"{design_id}.zip"
        with zipfile.ZipFile(path, "w") as archive:
            archive.writestr("README.txt", readme)
            archive.writestr("front.png", b"\x89PNG stand-in")
        return {"url": path.as_uri(), "expires_in": 3600,
                "file_name": f"{design['garment']}-{design['size'].lower()}-print-files.zip",
                "files": [{"file": "front.png", "piece": "front", "width_cm": 60.0, "height_cm": 65.0,
                           "width_px": 3543, "height_px": 3839}], "readme": readme}, []  # fmt: skip

    def _mockup_render(self, design_id: str, kind: str = "on_model", models: list[str] | None = None,
                       views: list[str] | None = None) -> tuple[dict, list]:  # fmt: skip
        self._design(design_id)
        if kind != "on_model":
            raise _Refusal("A mockup made here is on_model: Beforewear's own models.")
        if models and models != ["male"]:
            raise _Refusal("At size this garment is on the male model.")
        views = views or ["front", "back"]
        pictures = [{"model": "male", "view": view} for view in views]
        images = [{"type": "image", "data": base64.b64encode(_PICTURE).decode(), "mimeType": "image/jpeg"}
                  for _ in pictures]  # fmt: skip
        return {"design_id": design_id, "kind": "on_model", "pictures": pictures}, images


def _fabric_links(fabric: dict) -> dict:
    swatch = {px: f"{_SITE}/studio/files/fabrics/{fabric['id']}-{px}.webp" for px in ("384", "768")}
    return {**fabric, "swatch": swatch, "url": f"{_SITE}/studio/fabrics/{fabric['id']}"}


def _fabric_name(key: str) -> str:
    found = next((f for f in _FABRIC_CARDS if key in (f["id"], f["sewn"]["in"])), None)
    return found["name"] if found else key


def _preset(preset_id: str, kind: str) -> dict:
    preset = next((p for p in _PRESETS if p["id"] == preset_id and p["kind"] == kind), None)
    if preset is None:
        raise _Refusal(f"{kind} preset not found — use the id of a {kind} from preset.list")
    return preset


def _colours(technique: str, garment: dict | str | None, rib: dict | str | None) -> dict:
    """A build's colour and its rib's own, as the server keeps them (``{}`` where neither is asked), with its refusals."""
    if not garment and not rib:
        return {}
    if technique == "aop":
        raise _Refusal(
            "An all-over-print garment's colour is printed: give its print a background, not its cloth a colour."
        )
    if not garment:
        raise _Refusal("Give the garment a colour before its rib a colour of its own.")

    def colour(value: object, said: str) -> dict:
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


def _say(design: dict) -> str:
    parts = []
    pattern = next((l for l in design["layers"] if l["kind"] == "print"), None)  # noqa: E741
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


def _event(result: dict[str, Any]) -> httpx.Response:
    body = "event: message\r\ndata: " + json.dumps({"jsonrpc": "2.0", "id": 1, "result": result}) + "\r\n\r\n"
    return httpx.Response(200, text=body, headers={"content-type": "text/event-stream"})
