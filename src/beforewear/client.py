"""The Beforewear client: the protocol's tools (docs/PROTOCOL.md) as typed calls.

``Client(token=...)`` calls Beforewear's hosted MCP server with a personal token made in Studio (Connect) or an
assistant's OAuth token. ``Client()`` with no token answers from the stand-in server in this package, in memory and
offline, through the same calls: the examples and the tests use it.
"""

from __future__ import annotations

import base64
import itertools
import json
import mimetypes
import time
from pathlib import Path
from typing import Any

import httpx

from beforewear.errors import NotAuthorized, NotEnoughFunds, Refused
from beforewear.models import (
    Balance,
    Build,
    Design,
    Fabric,
    Garment,
    Generation,
    Mockup,
    Picture,
    Preset,
    Price,
    PrintFiles,
)

URL = "https://mcp.beforewear.com/"


class Wire:
    """One MCP server reached over HTTP: a tool call in, its structured answer and content out."""

    def __init__(self, url: str, token: str, *, transport: httpx.BaseTransport | None = None, timeout: float = 120.0):
        self.url = url
        self._ids = itertools.count(1)
        self._http = httpx.Client(
            timeout=timeout,
            transport=transport,
            headers={
                "Authorization": f"Bearer {token}",
                "Content-Type": "application/json",
                "Accept": "application/json, text/event-stream",
            },
        )

    def call(self, tool: str, arguments: dict[str, Any] | None = None) -> tuple[dict[str, Any], list[dict]]:
        body = {
            "jsonrpc": "2.0",
            "id": next(self._ids),
            "method": "tools/call",
            "params": {"name": tool, "arguments": {k: v for k, v in (arguments or {}).items() if v is not None}},
        }
        answer = self._http.post(self.url, content=json.dumps(body))
        if answer.status_code == 401:
            raise NotAuthorized(_message(answer) or "the token is unknown, revoked or not Beforewear's")
        answer.raise_for_status()
        reply = _reply(answer.text)
        if "error" in reply:
            raise Refused(reply["error"].get("message") or "the server refused the call")
        result = reply.get("result") or {}
        content = result.get("content") or []
        text = " ".join(block.get("text", "") for block in content if block.get("type") == "text").strip()
        if result.get("isError"):
            raise (NotEnoughFunds if "balance is" in text else Refused)(text or f"{tool} was refused")
        structured = result.get("structuredContent")
        if structured is None:
            try:
                structured = json.loads(text) if text else {}
            except ValueError:
                structured = {}
        return structured, content


def _reply(text: str) -> dict[str, Any]:
    """A JSON-RPC reply, sent as JSON or as a server-sent event."""
    data = [line[5:].strip() for line in text.splitlines() if line.startswith("data:")]
    return json.loads(data[-1] if data else text)


def _message(answer: httpx.Response) -> str:
    try:
        return answer.json().get("message", "")
    except ValueError:
        return ""


def _artwork(uri: str | Path) -> dict[str, str]:
    """Artwork as the server takes it: an https link, or a local file sent along as a data URL."""
    text = str(uri)
    if text.startswith(("https://", "data:")):
        return {"download_url": text, "file_id": text.rsplit("/", 1)[-1][:80] or "artwork"}
    path = Path(text).expanduser()
    if not path.is_file():
        raise FileNotFoundError(f"artwork not found: {text}")
    kind = mimetypes.guess_type(path.name)[0] or "image/png"
    data = base64.b64encode(path.read_bytes()).decode("ascii")
    return {"download_url": f"data:{kind};base64,{data}", "file_id": path.name, "file_name": path.name}


class _Garments:
    def __init__(self, client: Client) -> None:
        self._client = client

    def list(self) -> list[Garment]:
        """The library's garments, each with its sizes and the models it is shown on."""
        answer, _ = self._client.call("garment.list")
        return [Garment.model_validate(item) for item in answer.get("garments", [])]

    def get(self, garment_id: str) -> Garment:
        """One garment: each size's build, check, fit and states."""
        answer, _ = self._client.call("garment.get", {"garment_id": garment_id})
        return Garment.model_validate(answer)


class _Fabrics:
    def __init__(self, client: Client) -> None:
        self._client = client

    def list(self) -> list[Fabric]:
        """The library's fabrics, each with its swatch and how many of your garments are made in it."""
        answer, _ = self._client.call("fabric.list")
        return [Fabric.model_validate(item) for item in answer.get("fabrics", [])]

    def yours(self) -> list[Fabric]:
        """Your own fabrics (``make``), each with the library fabric it is made from."""
        answer, _ = self._client.call("fabric.list")
        return [Fabric.model_validate(item) for item in answer.get("yours", [])]

    def get(self, fabric_id: str) -> Fabric:
        """One fabric's page: what it is made of and how, the profile it is sewn in and the garments made in it. A
        garment's ``fabric_page`` opens its own."""
        answer, _ = self._client.call("fabric.get", {"fabric_id": fabric_id})
        return Fabric.model_validate(answer)

    def make(
        self,
        based_on: str,
        name: str,
        *,
        colour: str | None = None,
        texture: float | None = None,
        roughness: float | None = None,
        sheen: float | None = None,
    ) -> Fabric:
        """A fabric of your own from a buildable library fabric: sewn and draped as it is, in your name, ``colour``
        ("#rrggbb") and look (``texture`` 0.5 to 2 times its size, ``roughness`` 0.05 to 1, ``sheen`` 0 to 1). A
        build in it is made in its colour unless another is asked."""
        asked = {"based_on": based_on, "name": name, "colour": colour, "texture": texture, "roughness": roughness,
                 "sheen": sheen}  # fmt: skip
        answer, _ = self._client.call("fabric.make", {key: value for key, value in asked.items() if value is not None})
        return Fabric.model_validate(answer)


class _Presets:
    def __init__(self, client: Client) -> None:
        self._client = client

    def list(self, kind: str | None = None) -> list[Preset]:
        """Patterns and motifs go on as they are; murals and abstracts are words for ``designs.generate``."""
        answer, _ = self._client.call("preset.list", {"kind": kind})
        return [Preset.model_validate(item) for item in answer.get("presets", [])]


class _Designs:
    def __init__(self, client: Client) -> None:
        self._client = client

    def _design(self, tool: str, arguments: dict[str, Any]) -> Design:
        answer, _ = self._client.call(tool, arguments)
        return Design.model_validate(answer)

    def list(self, limit: int = 20) -> list[Design]:
        """Your designs, the last saved first (without their layers: ``get`` gives those)."""
        answer, _ = self._client.call("design.list", {"limit": limit})
        return [Design.model_validate(item) for item in answer.get("designs", [])]

    def get(self, design_id: str) -> Design:
        return self._design("design.get", {"design_id": design_id})

    def create(
        self,
        garment_id: str,
        size: str,
        name: str,
        *,
        base_colour: str | None = None,
        preset: str | None = None,
        rib: str | None = None,
    ) -> Design:
        """A new design; ``preset`` is a pattern's id, printed over the whole garment.

        ``rib``: the rib's own colour (its collar, cuffs and hem band), on a garment dyed to order: "#b8b9b4" or a
        colour's name; "same" puts it back in the garment's colour. No other part takes a colour of its own. A blank's
        colours are its maker's, and an all-over print's colour is its print's background: neither takes a rib colour.
        """
        return self._design(
            "design.create",
            {
                "garment_id": garment_id, "size": size, "name": name, "base_colour": base_colour, "preset_id": preset,
                **({"rib": rib} if rib else {}),
            },
        )  # fmt: skip

    def update(
        self,
        design_id: str,
        *,
        name: str | None = None,
        base_colour: str | None = None,
        preset: str | None = None,
        rib: str | None = None,
    ) -> Design:
        """Its name, base colour, its rib's colour (``rib``, as ``create`` takes it) or print."""
        return self._design(
            "design.update",
            {
                "design_id": design_id, "name": name, "base_colour": base_colour, "preset_id": preset,
                **({"rib": rib} if rib else {}),
            },
        )  # fmt: skip

    def place(
        self,
        design_id: str,
        area: str | None = None,
        *,
        artwork: str | Path | None = None,
        text: str | None = None,
        preset: str | None = None,
        width_cm: float | None = None,
        x: float | None = None,
        y: float | None = None,
        rotate: bool | None = None,
        colour: str | None = None,
        name: str | None = None,
        layer: str | None = None,
    ) -> Design:
        """Put one layer on an area (artwork: a local file or an https link; lettering; a motif preset).

        With ``layer`` (a layer's id), move, resize, turn or recolour that layer, or change lettering's words.
        """
        return self._design(
            "design.place",
            {
                "design_id": design_id, "area": area, "artwork": _artwork(artwork) if artwork else None,
                "text": text, "preset_id": preset, "width_cm": width_cm, "x": x, "y": y, "rotate": rotate,
                "colour": colour, "name": name, "layer_id": layer,
            },
        )  # fmt: skip

    def remove(self, design_id: str, layer: str) -> Design:
        """Take a layer off."""
        return self._design("design.remove", {"design_id": design_id, "layer_id": layer})

    def delete(self, design_id: str) -> None:
        """Forget the design."""
        self._client.call("design.delete", {"design_id": design_id})

    def generate(self, design_id: str, prompt: str) -> Generation:
        """Start the design generator; it costs a generated design's price, from the balance."""
        answer, _ = self._client.call("design.generate", {"design_id": design_id, "prompt": prompt})
        return Generation.model_validate(answer)

    def generation(self, handle: str, *, wait_sec: int = 0) -> Generation:
        """How a run is going; waits up to ``wait_sec`` (at most 50) for it to finish."""
        answer, _ = self._client.call("design.get_generation", {"handle": handle, "wait_sec": wait_sec})
        return Generation.model_validate(answer)

    def wait(self, run: Generation | str, *, timeout: float = 1200.0) -> Design:
        """Wait for a run to finish; the design with the drawing on it. ``Refused`` if it failed."""
        handle = run.handle if isinstance(run, Generation) else run
        deadline = time.monotonic() + timeout
        while True:
            state = self.generation(handle, wait_sec=50)
            if state.done:
                if state.status != "complete" or state.design is None:
                    raise Refused(state.error or "the design generator could not complete this design")
                return state.design
            if time.monotonic() > deadline:
                raise TimeoutError(f"the design generator is still drawing ({handle})")

    def export(self, design_id: str, *, to: str | Path | None = None) -> PrintFiles:
        """The print files: a PNG per piece at 150 dpi in a ZIP, saved to ``to`` (a folder; the client's ``out_dir``)."""
        answer, _ = self._client.call("design.export", {"design_id": design_id, "format": "print_files"})
        folder = Path(to) if to else self._client.out_dir
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / answer["file_name"]
        self._client.download(answer["url"], path)
        return PrintFiles(path=str(path), files=answer.get("files", []), readme=answer.get("readme", ""))


def _build_file(uri: str | Path, role: str) -> dict[str, str]:
    """A build's file: an https link as it is, or a local file sent along as a data: URL (30 MB at most)."""
    text = str(uri)
    if text.startswith(("https://", "data:")):
        return {"role": role, "download_url": text, "file_name": text.rsplit("/", 1)[-1].split("?")[0] or role}
    path = Path(uri)
    kind = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
    data = base64.b64encode(path.read_bytes()).decode("ascii")
    return {"role": role, "download_url": f"data:{kind};base64,{data}", "file_name": path.name}


def _many(files: str | Path | list[str | Path] | None) -> list[str | Path]:
    if files is None:
        return []
    return list(files) if isinstance(files, list | tuple) else [files]


class _Builds:
    def __init__(self, client: Client) -> None:
        self._client = client

    def price(self, sizes: list[str]) -> Price:
        """What a build of these sizes comes to, about, and how long it takes, before it is asked for (free)."""
        answer, _ = self._client.call("build.price", {"sizes": list(sizes)})
        return Price.model_validate(answer)

    def request(
        self,
        words: str,
        *,
        pattern: str | Path | list[str | Path] | None = None,
        model: str | Path | None = None,
        chart: str | Path | list[str | Path] | None = None,
        photos: str | Path | list[str | Path] | None = None,
        name: str | None = None,
        sizes: list[str] | None = None,
        cap: float | None = None,
        technique: str | None = None,
        fabric: str | None = None,
        colour: str | dict | None = None,
        rib: str | dict | None = None,
        computer: str | None = None,
    ) -> Build:
        """Ask for a build of the garment you describe, in your words (Studio's New garment); its cap is held.

        From your sewing pattern (``pattern``: DXF or PDF, one or several files) or a 3D model (``model``: GLB or
        OBJ), with the size chart and photos if you have them. Each file is a local path or an https link. What you
        do not say is read as Studio reads it: the name from the words, the sizes from the pattern files' names
        (tee_XS.dxf), how it is printed and the fabric from the words, and ``cap``, in dollars, from the price.

        A garment printed on the finished cloth is made in ``colour`` (#rrggbb, or ``{"name": "Forest", "hex":
        "#2f4a33"}``) and its rib (collar, cuffs and hem band) in its own (``rib``, as ``colour``); no other part takes
        a colour of its own. Each size is handed over in it. An all-over print's colour is its print's background: it
        takes neither.
        """
        files = [_build_file(f, "pattern") for f in _many(pattern)]
        files += [_build_file(f, "model") for f in _many(model)]
        files += [_build_file(f, "chart") for f in _many(chart)]
        files += [_build_file(f, "photos") for f in _many(photos)]
        said = {
            "name": name, "sizes": list(sizes) if sizes else None, "cap_dollars": cap, "technique": technique,
            "fabric": fabric, "computer": computer, "colour": colour, "rib": rib,
        }  # fmt: skip
        answer, _ = self._client.call(
            "build.request",
            {
                "words": words, "files": files, "start": "model" if model else "pattern",
                **{key: value for key, value in said.items() if value is not None},
            },
        )  # fmt: skip
        return Build.model_validate(answer)

    def get(self, build_id: str) -> Build:
        answer, _ = self._client.call("build.get", {"build_id": build_id})
        return Build.model_validate(answer)

    def list(self, limit: int = 20) -> list[Build]:
        answer, _ = self._client.call("build.list", {"limit": limit})
        return [Build.model_validate(item) for item in answer.get("builds", [])]

    def fabrics(self) -> list[str]:
        """The ids of the fabrics a build may be in (``fabrics.list`` gives each one whole)."""
        answer, _ = self._client.call("build.list", {"limit": 1})
        return list(answer.get("fabrics", []))

    def answer(self, build_id: str, answers: list[str] | str) -> Build:
        """Send the person's answer to what a build asks (``Build.questions``), one for each, in order: it starts again.

        The answer is the person's: put each question to them as it is written. Nothing is charged while it waits.
        """
        given = [answers] if isinstance(answers, str) else list(answers)
        answer, _ = self._client.call("build.answer", {"build_id": build_id, "answers": given})
        return Build.model_validate(answer)

    def send(
        self,
        build_id: str,
        *,
        pattern: str | Path | list[str | Path] | None = None,
        chart: str | Path | list[str | Path] | None = None,
        sizes: list[str] | None = None,
        cap: float | None = None,
    ) -> Build:
        """Send the file an ended build refused a size for (``Build.to_send``; each size's stage names it): a build of
        those sizes starts with it, of the same garment, its own cap held. Returns the new build.

        Each file is a local path or an https link. ``sizes`` are all of ``to_send``'s unless named; ``cap``, in
        dollars, its cap unless set.
        """
        files = [_build_file(f, "pattern") for f in _many(pattern)]
        files += [_build_file(f, "chart") for f in _many(chart)]
        said = {"sizes": list(sizes) if sizes else None, "cap_dollars": cap}
        answer, _ = self._client.call(
            "build.send",
            {"build_id": build_id, "files": files, **{key: value for key, value in said.items() if value is not None}},
        )
        return Build.model_validate(answer)

    def cancel(self, build_id: str) -> Build:
        """Call off a build: waiting for its computer, its cap is released whole; running, it stops at its next report.

        Waiting for an answer, it ends then, charged what it used.
        """
        answer, _ = self._client.call("build.cancel", {"build_id": build_id})
        return Build.model_validate(answer)


class _Mockups:
    def __init__(self, client: Client) -> None:
        self._client = client

    def render(
        self,
        design_id: str,
        *,
        models: list[str] | None = None,
        views: list[str] | None = None,
        kind: str = "on_model",
    ) -> Mockup:
        """The garment's own models wearing the design; the pictures saved to the client's ``out_dir``."""
        answer, content = self._client.call(
            "mockup.render", {"design_id": design_id, "kind": kind, "models": models, "views": views}
        )
        images = [block for block in content if block.get("type") == "image"]
        folder = self._client.out_dir
        folder.mkdir(parents=True, exist_ok=True)
        pictures = []
        for picture, block in zip(answer.get("pictures", []), images, strict=False):
            path = folder / f"{design_id}-{picture['model']}-{picture['view']}.jpg"
            path.write_bytes(base64.b64decode(block["data"]))
            pictures.append(Picture(model=picture["model"], view=picture["view"], path=str(path)))
        return Mockup(design_id=design_id, kind=answer.get("kind", kind), pictures=pictures)


class _Balance:
    def __init__(self, client: Client) -> None:
        self._client = client

    def get(self) -> Balance:
        answer, _ = self._client.call("balance.get")
        return Balance.model_validate(answer)


class Client:
    """Beforewear's protocol as typed calls.

    ``token``: a personal token made in Studio (Connect), or an assistant's OAuth token; without one, the client
    answers from the stand-in server in this package, offline. ``out_dir``: where mockups and print files are saved.
    """

    def __init__(
        self,
        token: str | None = None,
        *,
        url: str = URL,
        out_dir: str | Path = "beforewear-output",
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        if token is None and transport is None:
            from beforewear.standin import StandIn

            transport, token = httpx.MockTransport(StandIn()), StandIn.TOKEN
        if not token:
            raise NotAuthorized("a token is needed: make one in Studio, on Connect")
        self.wire = Wire(url, token, transport=transport)
        self.out_dir = Path(out_dir)
        self.garments = _Garments(self)
        self.fabrics = _Fabrics(self)
        self.presets = _Presets(self)
        self.designs = _Designs(self)
        self.mockups = _Mockups(self)
        self.balance = _Balance(self)
        self.builds = _Builds(self)

    def call(self, tool: str, arguments: dict[str, Any] | None = None) -> tuple[dict[str, Any], list[dict]]:
        """Any tool by its name: its structured answer and its content blocks."""
        return self.wire.call(tool, arguments)

    def ping(self) -> bool:
        self.call("ping")
        return True

    def download(self, link: str, path: Path) -> None:
        """A file the server hands out by link (a test server's own disk is said so)."""
        if link.startswith("file://"):
            kept = Path(link[len("file://") :])
            if not kept.is_file():
                raise Refused(f"the file is on the test server's own disk, at {kept}")
            path.write_bytes(kept.read_bytes())
            return
        with httpx.stream("GET", link, timeout=300) as download:
            download.raise_for_status()
            with path.open("wb") as out:
                for chunk in download.iter_bytes():
                    out.write(chunk)
