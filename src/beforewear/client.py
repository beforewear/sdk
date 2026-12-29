"""The Beforewear Python client: typed calls over Beforewear's MCP/JSON-RPC protocol (docs/PROTOCOL.md).

Three explicit client modes:

- ``Client("vbl_pat_...")`` (or ``Client()`` with ``BEFOREWEAR_TOKEN`` set): authenticated calls
  to Beforewear's hosted server on behalf of your organization.
- ``Client.open()``: unauthenticated calls to Beforewear's hosted Open Garment Door
  (``garments.find``, ``garments.look``, ``garments.reference``) with no token required.
- ``Client.offline()``: local in-memory mock server (``beforewear.standin.StandIn``) for tests
  and offline development without network access or charges.
"""

from __future__ import annotations

import base64
import binascii
import io
import itertools
import json
import math
import mimetypes
import os
import re
import time
import urllib.parse
from collections.abc import Callable
from pathlib import Path
from typing import Any, Self

import httpx
from pydantic import ValidationError

from beforewear.errors import (
    NotAuthorized,
    NotEnoughFunds,
    ProtocolError,
    RateLimited,
    Refused,
    TransportError,
)
from beforewear.models import (
    Balance,
    Build,
    BuildStart,
    Design,
    Fabric,
    FindResult,
    Garment,
    GarmentHandles,
    GarmentLook,
    GarmentReference,
    Generation,
    LookPicture,
    Mockup,
    Picture,
    Preset,
    Price,
    PrintFiles,
)

URL = "https://mcp.beforewear.com/"
SDK_VERSION = "0.2.0"
_MAX_ARTWORK_BYTES = 20 * 1024 * 1024
_MAX_INLINE_BYTES = 30 * 1024 * 1024
_TERMINAL_BUILD_STATES = frozenset({"built", "refused", "failed", "stopped", "cancelled"})
_FASTMCP_WRAP_RE = re.compile(r"^Error calling tool '[^']+':\s*", re.DOTALL)
_ERROR_PREFIX_RE = re.compile(r"^([a-z_]+):\s*(.*)$", re.DOTALL)
_BEARER_RE = re.compile(r"Bearer\s+\S+", re.IGNORECASE)
_SAFE_SLUG_RE = re.compile(r"[^A-Za-z0-9._-]+")
_KNOWN_ERROR_CODES = frozenset(
    {
        "not_found",
        "invalid_argument",
        "missing_scope",
        "forbidden",
        "plan_required",
        "rate_limited",
        "budget_exceeded",
        "insufficient_credits",
        "upstream_failed",
    }
)
_LOCAL_HOSTS = frozenset({"localhost", "127.0.0.1", "::1"})


def _redact(text: str) -> str:
    return _BEARER_RE.sub("Bearer <redacted>", text)


def _validate_server_url(url: str) -> str:
    parsed = urllib.parse.urlparse(url)
    scheme = parsed.scheme.lower()
    host = (parsed.hostname or "").lower()
    if scheme == "https" and host:
        return url
    if scheme == "http" and host in _LOCAL_HOSTS:
        return url
    raise Refused(
        f"Server URL must use https:// (plain http:// is allowed only for localhost, got {scheme or 'no scheme'}://{host or '?'})."
    )


def _sanitize_token(raw: str) -> str:
    cleaned = raw.strip()
    if not cleaned:
        raise NotAuthorized(
            "a token is required: pass Client('vbl_pat_...') or set BEFOREWEAR_TOKEN "
            "(use Client.open() for free no-account garment lookup, or Client.offline() for the local mock server)"
        )
    if any(ord(ch) < 0x21 or ord(ch) == 0x7F for ch in cleaned):
        raise NotAuthorized("invalid token format: token must not contain whitespace or control characters")
    return cleaned


class Wire:
    """One MCP server reached over HTTP: a tool call in, its structured answer and content out."""

    def __init__(
        self,
        url: str,
        token: str | None,
        *,
        transport: httpx.BaseTransport | None = None,
        timeout: float = 120.0,
    ) -> None:
        self.url = _validate_server_url(url)
        self._transport = transport
        self._timeout = timeout
        self._ids = itertools.count(1)
        headers = {
            "Content-Type": "application/json",
            "Accept": "application/json, text/event-stream",
            "User-Agent": f"beforewear-python/{SDK_VERSION}",
        }
        if token is not None:
            headers["Authorization"] = f"Bearer {_sanitize_token(token)}"
        self._http = httpx.Client(timeout=timeout, transport=transport, headers=headers)

    def close(self) -> None:
        self._http.close()

    def call(self, tool: str, arguments: dict[str, Any] | None = None) -> tuple[dict[str, Any], list[dict[str, Any]]]:
        req_id = next(self._ids)
        body = {
            "jsonrpc": "2.0",
            "id": req_id,
            "method": "tools/call",
            "params": {"name": tool, "arguments": {k: v for k, v in (arguments or {}).items() if v is not None}},
        }
        host = urllib.parse.urlparse(self.url).netloc or self.url
        try:
            answer = self._http.post(self.url, content=json.dumps(body))
        except (httpx.HTTPError, httpx.InvalidURL) as exc:
            raise TransportError(f"failed calling {tool} at {host}: {_redact(str(exc)) or type(exc).__name__}") from exc

        retry_header = _parse_retry_after(answer.headers.get("retry-after"))
        if answer.status_code == 401:
            raise NotAuthorized(_redact(_message(answer)) or "the token is missing, unknown, revoked, or not Beforewear's")
        if answer.status_code == 429:
            raise RateLimited(
                _redact(_message(answer)) or "rate limit reached — try again later",
                retry_after=retry_header,
            )
        try:
            answer.raise_for_status()
        except httpx.HTTPError as exc:
            extra = _redact(_message(answer))
            suffix = f": {extra}" if extra else ""
            raise TransportError(f"server returned HTTP {answer.status_code} for {tool}{suffix}") from exc

        reply = _reply(answer.text)
        reply_id = reply.get("id")
        if reply_id is not None and reply_id != req_id:
            raise ProtocolError(f"mismatched JSON-RPC reply id for {tool}: expected {req_id}, got {reply_id}")
        if "error" in reply:
            err = reply["error"] if isinstance(reply["error"], dict) else {}
            msg = str(err.get("message") or "the server refused the call")
            if err.get("code") == -32001:
                raise NotAuthorized(msg)
            raise Refused(msg)

        result = reply.get("result") or {}
        if not isinstance(result, dict):
            raise ProtocolError(f"unexpected result envelope for {tool}")
        content = result.get("content") or []
        if not isinstance(content, list):
            raise ProtocolError(f"unexpected content list for {tool}")
        text = " ".join(
            block.get("text", "") for block in content if isinstance(block, dict) and block.get("type") == "text"
        ).strip()
        if result.get("isError"):
            _raise_tool_error(tool, text, result=result, retry_after=retry_header)

        structured = result.get("structuredContent")
        if structured is None:
            try:
                structured = json.loads(text) if text else {}
            except ValueError:
                structured = {}
        if not isinstance(structured, dict):
            raise ProtocolError(f"expected object payload from {tool}")
        return structured, content


def _reply(text: str) -> dict[str, Any]:
    """Parse a JSON-RPC reply sent as JSON or as a server-sent event (strict CR/LF, multi-line data events)."""
    lines = text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    events: list[str] = []
    current_data: list[str] = []
    for line in lines:
        if line == "":
            if current_data:
                events.append("\n".join(current_data))
                current_data = []
        elif line.startswith("data:"):
            current_data.append(line[5:].removeprefix(" "))
    if current_data:
        events.append("\n".join(current_data))
    raw = events[-1] if events else text
    try:
        parsed = json.loads(raw)
    except ValueError as exc:
        raise ProtocolError(f"could not parse server response as JSON: {exc}") from exc
    if not isinstance(parsed, dict):
        raise ProtocolError("server JSON-RPC reply was not a JSON object")
    return parsed


def _message(answer: httpx.Response) -> str:
    try:
        payload = answer.json()
    except ValueError:
        return ""
    if not isinstance(payload, dict):
        return ""
    if isinstance(payload.get("message"), str) and payload["message"]:
        return payload["message"]
    err = payload.get("error")
    if isinstance(err, dict) and isinstance(err.get("message"), str):
        return err["message"]
    return ""


def _parse_retry_after(value: str | None) -> int | None:
    if not value:
        return None
    try:
        parsed = float(value.strip())
    except ValueError:
        return None
    if not math.isfinite(parsed) or parsed < 0:
        return None
    return int(parsed)


def _raise_tool_error(
    tool: str,
    text: str,
    *,
    result: dict[str, Any],
    retry_after: int | None,
) -> None:
    meta = result.get("_meta") if isinstance(result.get("_meta"), dict) else {}
    structured = result.get("structuredContent") if isinstance(result.get("structuredContent"), dict) else {}
    raw_code = structured.get("code") or meta.get("code")
    code: str | None = str(raw_code) if raw_code else None
    detail = _FASTMCP_WRAP_RE.sub("", text).strip() if text else f"{tool} was refused"

    if code is None:
        match = _ERROR_PREFIX_RE.match(detail)
        if match and match.group(1) in _KNOWN_ERROR_CODES:
            code = match.group(1)
            detail = match.group(2).strip() or detail

    retry = retry_after
    for source in (structured, meta):
        if retry is None and source.get("retry_after_seconds") is not None:
            retry = _parse_retry_after(str(source["retry_after_seconds"]))

    lower = detail.lower()
    # Rate limits take priority over mcp/www_authenticate (visitor daily limits send both Retry-After and www_authenticate).
    if retry is not None or code == "rate_limited" or "workers are busy" in lower or "try again in a minute" in lower:
        raise RateLimited(detail, retry_after=retry, code=code or "rate_limited")
    if "mcp/www_authenticate" in meta or code in {"missing_scope", "forbidden"}:
        raise NotAuthorized(detail)
    if code in {"budget_exceeded", "insufficient_credits"} or "balance is" in lower or "insufficient balance" in lower:
        raise NotEnoughFunds(detail, code=code or "insufficient_credits")
    raise Refused(detail, code=code)


def _validate(model_cls: Any, payload: Any) -> Any:
    try:
        return model_cls.model_validate(payload)
    except ValidationError as exc:
        raise ProtocolError(f"unexpected {model_cls.__name__} response shape: {exc}") from exc


def _decode_image_b64(block: dict[str, Any]) -> bytes:
    raw = block.get("data")
    if not isinstance(raw, str):
        raise ProtocolError("server returned an image block without base64 data")
    try:
        return base64.b64decode(raw, validate=True)
    except (binascii.Error, ValueError) as exc:
        raise ProtocolError(f"server returned invalid base64 image data: {exc}") from exc


def _sniff_image_mime(data: bytes, fallback_name: str = "") -> str:
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if data.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if data.startswith(b"RIFF") and data[8:12] == b"WEBP":
        return "image/webp"
    if fallback_name:
        guessed = mimetypes.guess_type(fallback_name)[0]
        if guessed and guessed.startswith("image/"):
            return guessed
    return "application/octet-stream"


def _artwork(source: str | Path | bytes | bytearray | Any) -> dict[str, str]:
    """Encode artwork as the server expects: https/data URL, local path, raw bytes, or PIL Image."""
    if isinstance(source, bytes | bytearray):
        raw = bytes(source)
        if not raw:
            raise Refused("artwork bytes are empty")
        if len(raw) > _MAX_ARTWORK_BYTES:
            raise Refused(f"artwork is {len(raw) / (1024 * 1024):.1f} MB; inline artwork is capped at 20 MB.")
        kind = _sniff_image_mime(raw)
        ext = {"image/png": "png", "image/jpeg": "jpg", "image/webp": "webp"}.get(kind, "png")
        encoded = base64.b64encode(raw).decode("ascii")
        name = f"artwork.{ext}"
        return {"download_url": f"data:{kind};base64,{encoded}", "file_id": name, "file_name": name}

    if not isinstance(source, str | Path) and callable(getattr(source, "save", None)):
        buf = io.BytesIO()
        source.save(buf, format="PNG")
        raw = buf.getvalue()
        if len(raw) > _MAX_ARTWORK_BYTES:
            raise Refused(f"artwork image is {len(raw) / (1024 * 1024):.1f} MB; inline artwork is capped at 20 MB.")
        encoded = base64.b64encode(raw).decode("ascii")
        return {
            "download_url": f"data:image/png;base64,{encoded}",
            "file_id": "artwork.png",
            "file_name": "artwork.png",
        }

    text = str(source).strip()
    lower = text.lower()
    if lower.startswith("http://"):
        raise Refused("Artwork URLs must use https:// (plain http:// links are not accepted).")
    if lower.startswith(("https://", "data:")):
        file_id = "artwork.png" if lower.startswith("data:") else (text.rsplit("/", 1)[-1].split("?")[0][:80] or "artwork")
        return {"download_url": text, "file_id": file_id}

    path = Path(text).expanduser()
    if not path.exists():
        raise FileNotFoundError(f"artwork file not found: {text}")
    if not path.is_file():
        raise Refused(f"artwork path is not a regular file: {text}")
    size = path.stat().st_size
    if size == 0:
        raise Refused(f"artwork file is empty: {path.name}")
    if size > _MAX_ARTWORK_BYTES:
        raise Refused(f"{path.name} is {size / (1024 * 1024):.1f} MB; artwork files are capped at 20 MB.")
    raw = path.read_bytes()
    kind = _sniff_image_mime(raw, path.name)
    encoded = base64.b64encode(raw).decode("ascii")
    return {"download_url": f"data:{kind};base64,{encoded}", "file_id": path.name, "file_name": path.name}


def _safe_path(folder: Path, filename: str) -> Path:
    """Resolve ``filename`` strictly inside ``folder``, refusing path traversal or separators."""
    if not filename or "/" in filename or "\\" in filename or filename in {".", ".."}:
        raise ProtocolError(f"server returned an unsafe filename: {filename!r}")
    root = folder.resolve()
    target = (root / filename).resolve()
    if target.parent != root or not target.is_relative_to(root):
        raise ProtocolError(f"server returned a filename outside output folder: {filename!r}")
    return target


def _safe_slug(value: str) -> str:
    return _SAFE_SLUG_RE.sub("-", value.strip()).strip("-") or "item"


def _infer_colour(words: str, colours: list[str], print_kind: str) -> str | None:
    """Pick a colour mentioned in ``words`` if it exists on the garment (skipped for all-over prints)."""
    if not words or not colours or "all-over" in print_kind.lower():
        return None
    lowered = words.lower()
    for candidate in sorted(colours, key=len, reverse=True):
        if re.search(rf"\b{re.escape(candidate.lower())}\b", lowered):
            return candidate
    return None


class _Garments:
    def __init__(self, client: Client) -> None:
        self._client = client

    def find(
        self,
        words: str = "",
        *,
        kind: str | None = None,
        person: str | None = None,
        colour: str | None = None,
        weight: str | None = None,
    ) -> FindResult:
        """Search real library garments in plain words (works with ``Client.open()`` — no account needed)."""
        answer, _ = self._client.call(
            "garment.find",
            {"words": words, "kind": kind, "person": person, "colour": colour, "weight": weight},
        )
        return _validate(FindResult, answer)

    def look(
        self,
        garment_id: str,
        *,
        views: list[str] | None = None,
        colour: str | None = None,
        size: str | None = None,
        design: str | None = None,
        person: str | None = None,
        to: str | Path | None = None,
    ) -> GarmentLook:
        """Render a library garment worn by Beforewear's model (works with ``Client.open()`` — no account needed)."""
        answer, content = self._client.call(
            "garment.look",
            {
                "garment_id": garment_id,
                "views": list(views) if views is not None else None,
                "colour": colour,
                "size": size,
                "design": design,
                "person": person,
            },
        )
        return self._save_open_pictures(GarmentLook, answer, content, to=to)

    def reference(
        self,
        garment_id: str,
        *,
        colour: str | None = None,
        size: str | None = None,
        design: str | None = None,
        to: str | Path | None = None,
    ) -> GarmentReference:
        """Fetch front/back reference photos, facts, and ``must_stay`` rules for an image generator (no account needed)."""
        answer, content = self._client.call(
            "garment.reference",
            {"garment_id": garment_id, "colour": colour, "size": size, "design": design},
        )
        return self._save_open_pictures(GarmentReference, answer, content, to=to)

    def _save_open_pictures(
        self,
        model_cls: type[GarmentLook | GarmentReference],
        answer: dict[str, Any],
        content: list[dict[str, Any]],
        *,
        to: str | Path | None,
    ) -> Any:
        result = _validate(model_cls, answer)
        images = [block for block in content if isinstance(block, dict) and block.get("type") == "image"]
        # Never pair pictures positionally if the server omitted an unreadable image (prevents mislabeling back as front).
        if not images or len(images) != len(result.pictures):
            return result
        folder = Path(to).expanduser() if to is not None else self._client.out_dir.expanduser()
        folder.mkdir(parents=True, exist_ok=True)
        updated: list[LookPicture] = []
        parts = [_safe_slug(result.garment_id), _safe_slug(result.size.lower())]
        if result.colour is not None and result.colour.name:
            parts.append(_safe_slug(result.colour.name.lower()))
        if isinstance(result.design, dict) and result.design.get("name"):
            parts.append(_safe_slug(str(result.design["name"]).lower()))
        prefix = "-".join(parts)
        for pic, block in zip(result.pictures, images, strict=True):
            view = _safe_slug(pic.view)
            path = _safe_path(folder, f"{prefix}-{view}.jpg")
            path.write_bytes(_decode_image_b64(block))
            updated.append(pic.model_copy(update={"path": str(path)}))
        return result.model_copy(update={"pictures": updated})

    def list(self) -> list[Garment]:
        """The library's garments and your approved custom garments, each with its sizes and models."""
        answer, _ = self._client.call("garment.list")
        return [_validate(Garment, item) for item in answer.get("garments", [])]

    def get(self, garment_id: str) -> Garment:
        """One garment: each size's build, check, fit and states."""
        answer, _ = self._client.call("garment.get", {"garment_id": garment_id})
        return _validate(Garment, answer)


class _Fabrics:
    def __init__(self, client: Client) -> None:
        self._client = client

    def list(self) -> list[Fabric]:
        """The library's fabrics, each with its swatch and how many of your garments are made in it."""
        answer, _ = self._client.call("fabric.list")
        return [_validate(Fabric, item) for item in answer.get("fabrics", [])]

    def yours(self) -> list[Fabric]:
        """Your own fabrics (``make``), each with the library fabric it is made from."""
        answer, _ = self._client.call("fabric.list")
        return [_validate(Fabric, item) for item in answer.get("yours", [])]

    def get(self, fabric_id: str) -> Fabric:
        """One fabric's page: fibres, weave/knit, sewing profile, drape physics, look, and garments made in it."""
        answer, _ = self._client.call("fabric.get", {"fabric_id": fabric_id})
        return _validate(Fabric, answer)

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
        """Derive a custom fabric from a buildable library fabric, preserving its simulation drape profile."""
        asked = {
            "based_on": based_on,
            "name": name,
            "colour": colour,
            "texture": texture,
            "roughness": roughness,
            "sheen": sheen,
        }
        answer, _ = self._client.call("fabric.make", {k: v for k, v in asked.items() if v is not None})
        return _validate(Fabric, answer)


class _Presets:
    def __init__(self, client: Client) -> None:
        self._client = client

    def list(self, kind: str | None = None) -> list[Preset]:
        """Patterns and motifs apply directly; murals and abstracts supply prompts for ``designs.generate``."""
        answer, _ = self._client.call("preset.list", {"kind": kind})
        return [_validate(Preset, item) for item in answer.get("presets", [])]


class _Designs:
    def __init__(self, client: Client) -> None:
        self._client = client

    def _design(self, tool: str, arguments: dict[str, Any]) -> Design:
        answer, _ = self._client.call(tool, arguments)
        return _validate(Design, answer)

    def list(self, limit: int = 20) -> list[Design]:
        """Your saved designs, most recently updated first (without layers; ``get`` includes layers and areas)."""
        answer, _ = self._client.call("design.list", {"limit": limit})
        return [_validate(Design, item) for item in answer.get("designs", [])]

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
        """Create a new design on a garment at one size."""
        return self._design(
            "design.create",
            {
                "garment_id": garment_id,
                "size": size,
                "name": name,
                "base_colour": base_colour,
                "preset_id": preset,
                **({"rib": rib} if rib else {}),
            },
        )

    def update(
        self,
        design_id: str,
        *,
        name: str | None = None,
        base_colour: str | None = None,
        preset: str | None = None,
        rib: str | None = None,
    ) -> Design:
        """Update a design's name, base colour, rib colour, or full-garment pattern preset."""
        return self._design(
            "design.update",
            {
                "design_id": design_id,
                "name": name,
                "base_colour": base_colour,
                "preset_id": preset,
                **({"rib": rib} if rib else {}),
            },
        )

    def place(
        self,
        design_id: str,
        area: str | None = None,
        *,
        artwork: str | Path | bytes | bytearray | Any | None = None,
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
        """Place a new layer (artwork file/bytes/PIL Image/https URL, lettering, or motif preset) or edit an existing one."""
        return self._design(
            "design.place",
            {
                "design_id": design_id,
                "area": area,
                "artwork": _artwork(artwork) if artwork is not None else None,
                "text": text,
                "preset_id": preset,
                "width_cm": width_cm,
                "x": x,
                "y": y,
                "rotate": rotate,
                "colour": colour,
                "name": name,
                "layer_id": layer,
            },
        )

    def remove(self, design_id: str, layer: str) -> Design:
        """Remove a layer from the design."""
        return self._design("design.remove", {"design_id": design_id, "layer_id": layer})

    def delete(self, design_id: str) -> None:
        """Delete a design."""
        self._client.call("design.delete", {"design_id": design_id})

    def generate(self, design_id: str, prompt: str) -> Generation:
        """Start the AI design generator; charges the organization balance once drawn."""
        answer, _ = self._client.call("design.generate", {"design_id": design_id, "prompt": prompt})
        return _validate(Generation, answer)

    def generation(self, handle: str, *, wait_sec: int = 0) -> Generation:
        """Poll a generation run (long-polling up to 50 s)."""
        answer, _ = self._client.call("design.get_generation", {"handle": handle, "wait_sec": wait_sec})
        return _validate(Generation, answer)

    def wait(self, run: Generation | str, *, timeout: float = 1200.0) -> Design:
        """Poll until a generation run finishes and return the updated Design; tolerates transient network errors."""
        handle = run.handle if isinstance(run, Generation) else run
        deadline = time.monotonic() + max(0.0, timeout)
        transient_failures = 0
        while True:
            remaining = max(0.0, deadline - time.monotonic())
            wait_sec = min(50, int(remaining))
            try:
                state = self.generation(handle, wait_sec=wait_sec)
                transient_failures = 0
            except (TransportError, RateLimited) as exc:
                transient_failures += 1
                if transient_failures > 3 or time.monotonic() >= deadline:
                    raise
                delay = exc.retry_after if isinstance(exc, RateLimited) and exc.retry_after is not None else 2 * transient_failures
                time.sleep(min(float(delay), max(0.0, deadline - time.monotonic())))
                continue
            if state.done:
                if state.status != "complete" or state.design is None:
                    raise Refused(state.error or "the design generator could not complete this design")
                return state.design
            if time.monotonic() >= deadline:
                raise TransportError(f"the design generator is still drawing ({handle})")

    def export(self, design_id: str, *, to: str | Path | None = None) -> PrintFiles:
        """Export print-ready piece PNGs (150 dpi) in a ZIP saved to ``to`` (folder or explicit ``.zip`` path)."""
        answer, _ = self._client.call("design.export", {"design_id": design_id, "format": "print_files"})
        link = answer.get("url")
        if not isinstance(link, str) or not link:
            raise ProtocolError("server returned design.export response without a download url")
        raw_name = str(answer.get("file_name") or f"{_safe_slug(design_id)}-print-files.zip")
        if to is not None and str(to).lower().endswith(".zip"):
            path = Path(to).expanduser()
            path.parent.mkdir(parents=True, exist_ok=True)
        else:
            folder = Path(to).expanduser() if to is not None else self._client.out_dir.expanduser()
            folder.mkdir(parents=True, exist_ok=True)
            safe_name = _safe_path(folder, raw_name).name
            short_id = _safe_slug(design_id)[:8]
            if short_id and short_id not in safe_name:
                stem, suffix = Path(safe_name).stem, Path(safe_name).suffix or ".zip"
                safe_name = f"{stem}-{short_id}{suffix}"
            path = _safe_path(folder, safe_name)
        self._client.download(link, path)
        return _validate(
            PrintFiles,
            {"path": str(path), "files": answer.get("files", []), "readme": answer.get("readme", "")},
        )


def _build_file(uri: str | Path, role: str) -> dict[str, str]:
    """Encode a build file as an https/data URL, validating local files and the 30 MB inline ceiling."""
    text = str(uri).strip()
    lower = text.lower()
    if lower.startswith("http://"):
        raise Refused(f"Build {role} URLs must use https:// (plain http:// links are not accepted).")
    if lower.startswith("https://"):
        name = text.rsplit("/", 1)[-1].split("?")[0] or f"{role}.bin"
        return {"role": role, "download_url": text, "file_name": name}
    if lower.startswith("data:"):
        header = text.split(",", 1)[0]
        mime = header[5:].split(";", 1)[0] if len(header) > 5 else ""
        ext = mimetypes.guess_extension(mime) if mime else None
        return {"role": role, "download_url": text, "file_name": f"{role}{ext or '.bin'}"}
    path = Path(text).expanduser()
    if not path.exists():
        raise FileNotFoundError(f"{role} file not found: {text}")
    if not path.is_file():
        raise Refused(f"{role} path is not a regular file: {text}")
    size = path.stat().st_size
    if size > _MAX_INLINE_BYTES:
        raise Refused(
            f"{path.name} is {size / (1024 * 1024):.1f} MB; inline build files are capped at 30 MB "
            "(host larger files over https://)."
        )
    kind = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
    data = base64.b64encode(path.read_bytes()).decode("ascii")
    return {"role": role, "download_url": f"data:{kind};base64,{data}", "file_name": path.name}


def _many(files: str | Path | list[str | Path] | tuple[str | Path, ...] | None) -> list[str | Path]:
    if files is None:
        return []
    return list(files) if isinstance(files, list | tuple) else [files]


class _Builds:
    def __init__(self, client: Client) -> None:
        self._client = client

    def _check_max_spend(
        self,
        cap_dollars: float | None,
        sizes: list[str] | None = None,
        *,
        fallback_build_id: str | None = None,
        fallback_attr: str | None = None,
    ) -> None:
        limit = self._client.max_spend
        if limit is None:
            return
        if cap_dollars is not None:
            if cap_dollars > limit:
                raise Refused(
                    f"Build cap ${cap_dollars:.2f} exceeds Client(max_spend=${limit:.2f}).",
                    code="max_spend_exceeded",
                )
            return
        if sizes:
            est = self.price(sizes)
            if est.cap_dollars > limit:
                raise Refused(
                    f"Default build cap ${est.cap_dollars:.2f} for {', '.join(est.sizes)} exceeds "
                    f"Client(max_spend=${limit:.2f}). Pass an explicit cap<=max_spend or raise max_spend.",
                    code="max_spend_exceeded",
                )
            return
        if fallback_build_id and fallback_attr:
            prior = self.get(fallback_build_id)
            follow = getattr(prior, fallback_attr, None)
            if follow is not None and follow.cap_cents is not None:
                inferred = follow.cap_cents / 100.0
                if inferred > limit:
                    raise Refused(
                        f"Default follow-up build cap ${inferred:.2f} exceeds Client(max_spend=${limit:.2f}).",
                        code="max_spend_exceeded",
                    )
                return
        raise Refused(
            f"Client(max_spend=${limit:.2f}) requires an explicit cap (or explicit sizes) so the server cannot infer a higher cap.",
            code="max_spend_exceeded",
        )

    def price(self, sizes: list[str]) -> Price:
        """Estimate build cost, runtime, and default cap for ``sizes`` (free)."""
        answer, _ = self._client.call("build.price", {"sizes": list(sizes)})
        return _validate(Price, answer)

    def starts(self) -> list[BuildStart]:
        """List library and own drafted garments that ``builds.request(start="library", start_from=...)`` can fork."""
        answer, _ = self._client.call("build.list", {"limit": 1})
        return [_validate(BuildStart, item) for item in answer.get("starts", [])]

    def handles(self, garment: str, size: str) -> GarmentHandles:
        """Inspect editable measurement handles, hard/soft limits, and coupled moves for a drafted garment size."""
        answer, _ = self._client.call("build.handles", {"garment": garment, "size": size})
        return _validate(GarmentHandles, answer)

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
        colour: str | dict[str, Any] | None = None,
        rib: str | dict[str, Any] | None = None,
        computer: str | None = None,
        start: str | None = None,
        start_from: str | None = None,
        changes: dict[str, Any] | None = None,
        quality: str = "final",
        idempotency_key: str | None = None,
    ) -> Build:
        """Queue a custom garment build from patterns, a 3D model, or a forked library/own garment (``start="library"``)."""
        self._check_max_spend(cap, sizes)
        files = [_build_file(f, "pattern") for f in _many(pattern)]
        files += [_build_file(f, "model") for f in _many(model)]
        files += [_build_file(f, "chart") for f in _many(chart)]
        files += [_build_file(f, "photos") for f in _many(photos)]
        resolved_start = start or ("library" if start_from else "model" if model else "pattern")
        said: dict[str, Any] = {
            "name": name,
            "sizes": list(sizes) if sizes else None,
            "cap_dollars": cap,
            "technique": technique,
            "fabric": fabric,
            "computer": computer,
            "colour": colour,
            "rib": rib,
            "start_from": start_from,
            "changes": changes,
            "quality": quality if quality != "final" else None,
            "idempotency_key": idempotency_key,
        }
        payload: dict[str, Any] = {
            "words": words,
            "start": resolved_start,
            **({"files": files} if files else {}),
            **{k: v for k, v in said.items() if v is not None},
        }
        answer, _ = self._client.call("build.request", payload)
        return _validate(Build, answer)

    def get(self, build_id: str) -> Build:
        answer, _ = self._client.call("build.get", {"build_id": build_id})
        return _validate(Build, answer)

    def list(self, limit: int = 20) -> list[Build]:
        answer, _ = self._client.call("build.list", {"limit": limit})
        return [_validate(Build, item) for item in answer.get("builds", [])]

    def fabrics(self) -> list[str]:
        """IDs of fabrics a build may use (``fabrics.list()`` gives full cards)."""
        answer, _ = self._client.call("build.list", {"limit": 1})
        return list(answer.get("fabrics", []))

    def answer(
        self,
        build_id: str,
        answers: list[str] | str,
        *,
        idempotency_key: str | None = None,
    ) -> Build:
        """Submit human answers to ``Build.questions`` (one per question in order) to resume a paused build."""
        given = [answers] if isinstance(answers, str) else list(answers)
        answer, _ = self._client.call(
            "build.answer",
            {"build_id": build_id, "answers": given, "idempotency_key": idempotency_key},
        )
        return _validate(Build, answer)

    def send(
        self,
        build_id: str,
        *,
        pattern: str | Path | list[str | Path] | None = None,
        chart: str | Path | list[str | Path] | None = None,
        sizes: list[str] | None = None,
        cap: float | None = None,
        idempotency_key: str | None = None,
    ) -> Build:
        """Start a follow-up build for sizes refused due to missing files (``Build.to_send``)."""
        self._check_max_spend(cap, sizes, fallback_build_id=build_id, fallback_attr="to_send")
        files = [_build_file(f, "pattern") for f in _many(pattern)]
        files += [_build_file(f, "chart") for f in _many(chart)]
        said = {
            "sizes": list(sizes) if sizes else None,
            "cap_dollars": cap,
            "idempotency_key": idempotency_key,
        }
        answer, _ = self._client.call(
            "build.send",
            {"build_id": build_id, "files": files, **{k: v for k, v in said.items() if v is not None}},
        )
        return _validate(Build, answer)

    def again(
        self,
        build_id: str,
        *,
        cap: float | None = None,
        idempotency_key: str | None = None,
    ) -> Build:
        """Rebuild the unfinished sizes of a stopped or capped build (``Build.to_build_again``)."""
        self._check_max_spend(cap, fallback_build_id=build_id, fallback_attr="to_build_again")
        answer, _ = self._client.call(
            "build.again",
            {"build_id": build_id, "cap_dollars": cap, "idempotency_key": idempotency_key},
        )
        return _validate(Build, answer)

    def promote(
        self,
        build_id: str,
        *,
        sizes: list[str] | None = None,
        cap: float | None = None,
        computer: str | None = None,
        idempotency_key: str | None = None,
    ) -> Build:
        """Promote a finished ``quality="draft"`` preview build to full production resolution."""
        self._check_max_spend(cap, sizes, fallback_build_id=build_id, fallback_attr="to_promote")
        answer, _ = self._client.call(
            "build.promote",
            {
                "build_id": build_id,
                "sizes": list(sizes) if sizes else None,
                "cap_dollars": cap,
                "computer": computer,
                "idempotency_key": idempotency_key,
            },
        )
        return _validate(Build, answer)

    def wait(
        self,
        build: Build | str,
        *,
        poll_sec: float = 15.0,
        timeout: float = 7200.0,
        stop_on_asking: bool = True,
        on_update: Callable[[Build], None] | None = None,
    ) -> Build:
        """Poll a build until it finishes (or pauses in ``asking`` when ``stop_on_asking=True``)."""
        build_id = build.id if isinstance(build, Build) else build
        deadline = time.monotonic() + max(0.0, timeout)
        transient_failures = 0
        while True:
            try:
                current = self.get(build_id)
                transient_failures = 0
            except (TransportError, RateLimited) as exc:
                transient_failures += 1
                if transient_failures > 3 or time.monotonic() >= deadline:
                    raise
                delay = (
                    float(exc.retry_after)
                    if isinstance(exc, RateLimited) and exc.retry_after is not None
                    else max(poll_sec, float(2 * transient_failures))
                )
                time.sleep(min(delay, max(0.0, deadline - time.monotonic())))
                continue
            if on_update is not None:
                on_update(current)
            if current.state in _TERMINAL_BUILD_STATES or (stop_on_asking and current.state == "asking"):
                return current
            if time.monotonic() >= deadline:
                raise TransportError(f"build {build_id} did not finish within {timeout:g}s (state={current.state})")
            time.sleep(min(poll_sec, max(0.05, deadline - time.monotonic())))

    def cancel(self, build_id: str) -> Build:
        """Cancel a queued, running, or waiting build."""
        answer, _ = self._client.call("build.cancel", {"build_id": build_id})
        return _validate(Build, answer)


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
        to: str | Path | None = None,
    ) -> Mockup:
        """Render the garment's models wearing ``design_id`` and save JPEGs to ``to`` (or ``client.out_dir``)."""
        answer, content = self._client.call(
            "mockup.render", {"design_id": design_id, "kind": kind, "models": models, "views": views}
        )
        raw_pictures = answer.get("pictures", [])
        images = [block for block in content if isinstance(block, dict) and block.get("type") == "image"]
        if not isinstance(raw_pictures, list) or len(images) != len(raw_pictures):
            raise ProtocolError(
                f"mockup.render returned {len(images)} image(s) for {len(raw_pictures) if isinstance(raw_pictures, list) else '?'} picture metadata entries"
            )
        folder = Path(to).expanduser() if to is not None else self._client.out_dir.expanduser()
        folder.mkdir(parents=True, exist_ok=True)
        pictures: list[Picture] = []
        did = _safe_slug(design_id)
        for picture, block in zip(raw_pictures, images, strict=True):
            if not isinstance(picture, dict) or "model" not in picture or "view" not in picture:
                raise ProtocolError("mockup.render returned picture metadata missing model or view")
            model = _safe_slug(str(picture["model"]))
            view = _safe_slug(str(picture["view"]))
            path = _safe_path(folder, f"{did}-{model}-{view}.jpg")
            path.write_bytes(_decode_image_b64(block))
            pictures.append(Picture(model=str(picture["model"]), view=str(picture["view"]), path=str(path)))
        return Mockup(design_id=design_id, kind=answer.get("kind", kind), pictures=pictures)


class _Balance:
    def __init__(self, client: Client) -> None:
        self._client = client

    def get(self) -> Balance:
        answer, _ = self._client.call("balance.get")
        return _validate(Balance, answer)


class Client:
    """Typed client for Beforewear's hosted MCP protocol.

    - ``Client("vbl_pat_...")`` or ``Client()`` (reads ``BEFOREWEAR_TOKEN``): authenticated org client.
    - ``Client.open()``: unauthenticated live client for ``garments.find``, ``garments.look``, and ``garments.reference``.
    - ``Client.offline()``: local in-memory ``StandIn`` mock server for offline development and tests.
    """

    def __init__(
        self,
        token: str | None = None,
        *,
        url: str = URL,
        out_dir: str | Path = "beforewear-output",
        timeout: float = 120.0,
        max_spend: float | None = None,
        transport: httpx.BaseTransport | None = None,
        _open: bool = False,
        _allow_file_downloads: bool = False,
    ) -> None:
        resolved_token: str | None = token
        if not _open:
            if resolved_token is None:
                resolved_token = os.environ.get("BEFOREWEAR_TOKEN")
            if resolved_token is None:
                raise NotAuthorized(
                    "a token is required: pass Client('vbl_pat_...') or set BEFOREWEAR_TOKEN "
                    "(use Client.open() for free no-account garment lookup, or Client.offline() for the local mock server)"
                )
            resolved_token = _sanitize_token(resolved_token)
        else:
            resolved_token = None

        if max_spend is not None and (not math.isfinite(max_spend) or max_spend < 0):
            raise ValueError("max_spend must be a finite number >= 0")

        self.wire = Wire(url, resolved_token, transport=transport, timeout=timeout)
        self.out_dir = Path(out_dir)
        self.max_spend = max_spend
        self._allow_file_downloads = _allow_file_downloads
        self.garments = _Garments(self)
        self.fabrics = _Fabrics(self)
        self.presets = _Presets(self)
        self.designs = _Designs(self)
        self.mockups = _Mockups(self)
        self.balance = _Balance(self)
        self.builds = _Builds(self)

    @classmethod
    def open(
        cls,
        *,
        url: str = URL,
        out_dir: str | Path = "beforewear-output",
        timeout: float = 120.0,
        transport: httpx.BaseTransport | None = None,
    ) -> Client:
        """Connect to Beforewear's Open Garment Door without a token (``garments.find/look/reference``)."""
        return cls(None, url=url, out_dir=out_dir, timeout=timeout, transport=transport, _open=True)

    @classmethod
    def offline(
        cls,
        *,
        out_dir: str | Path = "beforewear-output",
        timeout: float = 120.0,
        standin: Any | None = None,
        max_spend: float | None = None,
    ) -> Client:
        """Connect to the built-in in-memory ``StandIn`` server for offline tests and examples."""
        from beforewear.standin import StandIn

        server = standin if standin is not None else StandIn()
        return cls(
            StandIn.TOKEN,
            out_dir=out_dir,
            timeout=timeout,
            max_spend=max_spend,
            transport=httpx.MockTransport(server),
            _allow_file_downloads=True,
        )

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *_: object) -> None:
        self.close()

    def close(self) -> None:
        """Close the underlying HTTP connection pool."""
        self.wire.close()

    def call(self, tool: str, arguments: dict[str, Any] | None = None) -> tuple[dict[str, Any], list[dict[str, Any]]]:
        """Call any protocol tool by name and return ``(structured_answer, content_blocks)``."""
        return self.wire.call(tool, arguments)

    def ping(self) -> bool:
        self.call("ping")
        return True

    def download(self, link: str, path: Path) -> None:
        """Download a file from a server link (``file://`` is permitted only in ``Client.offline()``)."""
        lower = link.strip().lower()
        if lower.startswith("file://"):
            if not self._allow_file_downloads:
                raise Refused("refusing file:// download from a remote server")
            kept = Path(link.strip()[len("file://") :])
            if not kept.is_file():
                raise Refused(f"the file is not on disk at {kept}")
            path.write_bytes(kept.read_bytes())
            return
        parsed = urllib.parse.urlparse(link.strip())
        if parsed.scheme.lower() != "https" or not parsed.netloc:
            raise Refused(f"refusing non-https download link (scheme={parsed.scheme or 'none'})")
        host = parsed.netloc
        tmp = path.with_name(f".{path.name}.part")
        try:
            with (
                httpx.Client(timeout=max(300.0, self.wire._timeout), transport=self.wire._transport) as dl_http,
                dl_http.stream("GET", link.strip()) as download,
            ):
                download.raise_for_status()
                with tmp.open("wb") as out:
                    for chunk in download.iter_bytes():
                        out.write(chunk)
            os.replace(tmp, path)
        except (httpx.HTTPError, httpx.InvalidURL) as exc:
            tmp.unlink(missing_ok=True)
            raise TransportError(f"failed downloading export from {host}: {type(exc).__name__}") from exc
        except Exception:
            tmp.unlink(missing_ok=True)
            raise
