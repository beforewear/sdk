"""Comprehensive tests for Beforewear's Python SDK against StandIn, server contract payloads, and MockTransports."""

from __future__ import annotations

import base64
import os
import shutil
import subprocess
import sys
import tomllib
import zipfile
from pathlib import Path
from typing import Any

import httpx
import pytest

from beforewear import (
    Build,
    Client,
    Layer,
    NotAuthorized,
    NotEnoughFunds,
    ProtocolError,
    RateLimited,
    Refused,
    TransportError,
    __version__,
)
from beforewear.client import _reply
from beforewear.standin import StandIn

REPO = Path(__file__).resolve().parents[1]


@pytest.fixture
def bw(tmp_path: Path) -> Client:
    with Client.offline(out_dir=tmp_path) as client:
        yield client


def _plain(tmp_path: Path, name: str = "boxy_tee.dxf") -> Path:
    plain = tmp_path / name
    plain.write_bytes(b"0\nSECTION\n0\nEOF\n")
    return plain


def test_package_version_matches_pyproject() -> None:
    pyproject = tomllib.loads((REPO / "pyproject.toml").read_text())
    assert __version__ == pyproject["project"]["version"]


def test_explicit_client_modes_token_hygiene_and_headers(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("BEFOREWEAR_TOKEN", raising=False)
    with pytest.raises(NotAuthorized, match="a token is required"):
        Client()

    # Token with internal whitespace/newline is rejected WITHOUT leaking the secret
    secret = "vbl_pat_super_secret\ninjected"
    with pytest.raises(NotAuthorized) as exc:
        Client(secret)
    assert "super_secret" not in str(exc.value)

    seen_headers: list[dict[str, str]] = []
    server = StandIn()

    def spy(request: httpx.Request) -> httpx.Response:
        seen_headers.append(dict(request.headers))
        return server(request)

    # Trailing newline on token from env/secret file is stripped cleanly
    monkeypatch.setenv("BEFOREWEAR_TOKEN", f"  {StandIn.TOKEN}\n")
    with Client(transport=httpx.MockTransport(spy)) as authed:
        assert authed.ping() is True
    assert seen_headers[-1]["authorization"] == f"Bearer {StandIn.TOKEN}"
    assert seen_headers[-1]["user-agent"].startswith("beforewear-python/")

    # Plain http:// server URL is refused for non-localhost hosts, allowed for localhost
    with pytest.raises(Refused, match="https://"):
        Client(StandIn.TOKEN, url="http://mcp.beforewear.com/")
    with Client(StandIn.TOKEN, url="http://localhost:8000/mcp/", transport=httpx.MockTransport(spy)) as local:
        assert local.ping() is True

    # Client.open() never sends Authorization, allows open-door tools, and refuses account tools
    with Client.open(transport=httpx.MockTransport(spy)) as visitor:
        found = visitor.garments.find("heavyweight black hoodie")
        assert found.garments and found.garments[0].garment_id == "vb-py-aop-hood"
        assert "authorization" not in seen_headers[-1]
        with pytest.raises(NotAuthorized):
            visitor.designs.list()


def test_open_garment_door_find_look_reference_and_distinct_colour_files(tmp_path: Path) -> None:
    with Client.open(out_dir=tmp_path, transport=httpx.MockTransport(StandIn())) as bw:
        found = bw.garments.find("heavyweight black hoodie")
        assert found.garments[0].garment_id == "vb-py-aop-hood"
        assert "all-over" in found.garments[0].print_kind

        # Saving two colours of the same garment writes distinct non-overwriting JPEGs
        black_look = bw.garments.look("vb-ts-cotton-tee", views=["front"], colour="black", size="L", to=tmp_path / "look")
        cream_look = bw.garments.look("vb-ts-cotton-tee", views=["front"], colour="cream", size="L", to=tmp_path / "look")
        assert black_look.pictures[0].path != cream_look.pictures[0].path
        assert Path(black_look.pictures[0].path).read_bytes().startswith(b"\xff\xd8")
        assert Path(cream_look.pictures[0].path).read_bytes().startswith(b"\xff\xd8")

        ref = bw.garments.reference("vb-py-aop-hood", size="M", to=tmp_path / "ref")
        assert len(ref.pictures) == 2
        assert ref.facts and ref.must_stay and ref.may_change
        block = ref.prompt_block()
        assert "AOP Hoodie (size M)" in block
        assert "Must stay unchanged:" in block


def test_mismatched_image_counts_never_mislabel_views(tmp_path: Path) -> None:
    jpg = base64.b64encode(b"\xff\xd8\xff\xd9").decode("ascii")

    def partial_look(_: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "jsonrpc": "2.0",
                "id": 1,
                "result": {
                    "structuredContent": {
                        "garment_id": "vb-py-aop-hood",
                        "name": "AOP Hoodie",
                        "size": "M",
                        "pictures": [
                            {"view": "front", "url": "https://beforewear.com/f.jpg"},
                            {"view": "back", "url": "https://beforewear.com/b.jpg"},
                        ],
                    },
                    "content": [{"type": "image", "data": jpg, "mimeType": "image/jpeg"}],
                },
            },
        )

    with Client.open(out_dir=tmp_path, transport=httpx.MockTransport(partial_look)) as bw:
        look = bw.garments.look("vb-py-aop-hood", views=["front", "back"])
        assert [p.path for p in look.pictures] == [None, None]

    def partial_mockup(_: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "jsonrpc": "2.0",
                "id": 1,
                "result": {
                    "structuredContent": {
                        "design_id": "d1",
                        "kind": "on_model",
                        "pictures": [{"model": "male", "view": "front"}, {"model": "male", "view": "back"}],
                    },
                    "content": [{"type": "image", "data": jpg, "mimeType": "image/jpeg"}],
                },
            },
        )

    with (
        Client("vbl_pat_test", out_dir=tmp_path, transport=httpx.MockTransport(partial_mockup)) as c,
        pytest.raises(ProtocolError, match="1 image"),
    ):
        c.mockups.render("d1", views=["front", "back"])


def test_a_garment_is_dressed_shown_and_exported(bw: Client, tmp_path: Path) -> None:
    hoodie = bw.garments.get("vb-py-aop-hood")
    assert [s.size for s in hoodie.sizes] == ["XS", "S", "M", "L", "XL", "2XL"]
    lemons = bw.presets.list(kind="pattern")[0]

    design = bw.designs.create(hoodie.id, "l", "Club kit", preset=lemons.id)
    assert (design.size, design.base_colour, design.layers[0].kind) == ("L", "#1f2a44", "print")
    logo = tmp_path / "logo.png"
    logo.write_bytes(b"\x89PNG\r\n\x1a\nfake")
    design = bw.designs.place(design.id, "front", artwork=logo, width_cm=24)
    design = bw.designs.place(design.id, "left sleeve", text="CLUB", rotate=True)
    word = design.layers[-1]
    assert (word.kind, word.area, word.rotate, word.width_cm) == ("lettering", "left sleeve", True, 20.0)
    design = bw.designs.place(design.id, layer=word.id, y=0.6, colour="cream")
    assert (design.layers[-1].y, design.layers[-1].colour) == (0.6, "#e9e4d6")
    design = bw.designs.remove(design.id, design.layers[0].id)
    assert [layer.kind for layer in design.layers] == ["artwork", "lettering"]
    assert design.say == 'navy base. my logo on the front, 24 cm wide. "CLUB" on the left sleeve, 20 cm wide'

    # mockups.render(..., to=...) writes into custom folder without mutating bw.out_dir
    shots_dir = tmp_path / "custom-shots"
    shots = bw.mockups.render(design.id, views=["front", "side"], to=shots_dir)
    assert bw.out_dir == tmp_path
    assert [(p.model, p.view) for p in shots.pictures] == [("male", "front"), ("male", "side")]
    assert all(Path(p.path).parent == shots_dir.resolve() for p in shots.pictures)
    assert all(Path(p.path).read_bytes().startswith(b"\xff\xd8") for p in shots.pictures)

    # Exporting two designs into the same folder produces distinct, non-overwriting ZIPs with valid PNGs
    second = bw.designs.create(hoodie.id, "L", "Second kit", base_colour="sage")
    files1 = bw.designs.export(design.id)
    files2 = bw.designs.export(second.id)
    assert files1.path != files2.path
    with zipfile.ZipFile(files1.path) as archive:
        assert "README.txt" in archive.namelist()
        front_png = archive.read("front.png")
        assert front_png.startswith(b"\x89PNG\r\n\x1a\n") and b"IEND" in front_png
    assert files1.files[0].piece == "front"

    # Explicit .zip destination path is honored directly
    explicit_zip = tmp_path / "named" / "exact-export.zip"
    files3 = bw.designs.export(design.id, to=explicit_zip)
    assert Path(files3.path) == explicit_zip and explicit_zip.is_file()

    assert len(bw.designs.list()) == 2
    bw.designs.delete(design.id)
    bw.designs.delete(second.id)
    assert bw.designs.list() == []


def test_artwork_accepts_bytes_pil_and_rejects_bad_inputs(bw: Client, tmp_path: Path) -> None:
    design = bw.designs.create("vb-py-aop-hood", "M", "Artwork modes")

    design = bw.designs.place(design.id, "front", artwork=b"\x89PNG\r\n\x1a\nraw", width_cm=20)
    assert design.layers[-1].kind == "artwork"

    class FakeImage:
        def save(self, buf: Any, format: str = "PNG") -> None:
            assert format == "PNG"
            buf.write(b"\x89PNG\r\n\x1a\npil")

    design = bw.designs.place(design.id, "back", artwork=FakeImage(), width_cm=22)
    assert len(design.layers) == 2

    with pytest.raises(Refused, match="https://"):
        bw.designs.place(design.id, "front", artwork="HTTP://example.com/logo.png")
    with pytest.raises(Refused, match="empty"):
        bw.designs.place(design.id, "front", artwork=b"")
    with pytest.raises(FileNotFoundError):
        bw.designs.place(design.id, "front", artwork=tmp_path / "missing.png")
    with pytest.raises(Refused, match="not a regular file"):
        bw.designs.place(design.id, "front", artwork=tmp_path)


def test_the_generator_draws_below_artwork_and_rejects_idempotency_key(bw: Client) -> None:
    design = bw.designs.create("vb-py-aop-hood", "M", "Drawn")
    design = bw.designs.place(design.id, "front", text="TOP TEXT", width_cm=20)
    before = bw.balance.get().balance_cents

    # Matches real server: design.generate is not idempotent and rejects idempotency_key
    with pytest.raises(Refused, match="idempotency_key"):
        bw.call("design.generate", {"design_id": design.id, "prompt": "x", "idempotency_key": "k1"})

    run = bw.designs.generate(design.id, "lemon groves")
    drawn = bw.designs.wait(run)
    assert [layer.kind for layer in drawn.layers] == ["generated", "lettering"]
    assert "front" in drawn.layers[0].areas
    assert bw.balance.get().balance_cents == before - 35


def test_parametric_library_fork_draft_promote_send_again_and_max_spend(tmp_path: Path) -> None:
    server = StandIn()
    with Client.offline(out_dir=tmp_path, standin=server, max_spend=25.0) as bw:
        starts = bw.builds.starts()
        assert starts and starts[0].key == "vb-py-aop-hood" and starts[0].handles is True

        handles = bw.builds.handles("vb-py-aop-hood", "M")
        assert handles.size == "M"
        assert [h.name for h in handles.handles] == ["sleeve_length", "body_length", "chest_width"]
        assert handles.handles[0].hard is not None and handles.handles[0].hard.min_cm == 50.0
        assert handles.handles[1].moves[0].name == "pocket_height"

        # max_spend refuses explicit over-cap AND refuses missing cap+sizes on pattern request
        with pytest.raises(Refused, match="max_spend") as exc:
            bw.builds.request("Expensive", start="library", start_from="vb-py-aop-hood", sizes=["M"], cap=50.0)
        assert exc.value.code == "max_spend_exceeded"
        with pytest.raises(Refused, match="max_spend"):
            bw.builds.request("Unbounded", pattern=_plain(tmp_path, "tee_M.dxf"))
        assert bw.builds.list() == []

        # Draft parametric fork returns human-readable list[str] changes (matching live server)
        before = bw.balance.get().balance_cents
        changes = {
            "options": {"front": "quarter_zip", "pocket": "none"},
            "zip_length_cm": 22,
            "measures": {"sleeve_length": {"by_cm": -2.0, "why": "Athletic fit"}},
        }
        b1 = bw.builds.request(
            "Quarter-zip athletic fork",
            start="library",
            start_from="vb-py-aop-hood",
            sizes=["M"],
            changes=changes,
            quality="draft",
            cap=10.0,
            idempotency_key="qzip-1",
        )
        assert b1.changes == ["Front: Quarter zip, 22 cm", "Pocket: No pocket", "Sleeve length: -2.0 cm"]
        # Same key + same args replays cleanly
        b2 = bw.builds.request(
            "Quarter-zip athletic fork",
            start="library",
            start_from="vb-py-aop-hood",
            sizes=["M"],
            changes=changes,
            quality="draft",
            cap=10.0,
            idempotency_key="qzip-1",
        )
        assert b1.id == b2.id
        assert bw.balance.get().balance_cents == before - 1000
        # Same key + DIFFERENT args is refused (matching real server)
        with pytest.raises(Refused, match="different arguments"):
            bw.builds.request(
                "Different words",
                start="library",
                start_from="vb-py-aop-hood",
                sizes=["M"],
                changes=changes,
                quality="draft",
                cap=10.0,
                idempotency_key="qzip-1",
            )

        # Simulate draft completion -> builds.wait() -> builds.promote()
        server.builds[b1.id]["state"] = "built"
        server.builds[b1.id]["held_cents"] = 0
        server.builds[b1.id]["to_promote"] = {"sizes": ["M"], "cents": 617, "seconds": 892, "cap_cents": 1000}
        seen_states: list[str] = []
        done = bw.builds.wait(b1, poll_sec=0.01, on_update=lambda cur: seen_states.append(cur.state))
        assert done.state == "built" and seen_states == ["built"]

        promoted = bw.builds.promote(done.id, sizes=["M"], cap=10.0, idempotency_key="promote-1")
        assert promoted.follows == done.id and promoted.quality in (None, "final")

        # Simulate asking state -> builds.wait(stop_on_asking=True) -> builds.answer()
        server.builds[promoted.id]["state"] = "asking"
        server.builds[promoted.id]["questions"] = [{"question": "Units?", "answers": ["cm", "in"], "sizes": ["M"]}]
        asking = bw.builds.wait(promoted, poll_sec=0.01, stop_on_asking=True)
        assert asking.state == "asking" and asking.questions[0].question == "Units?"
        resumed = bw.builds.answer(promoted.id, ["cm"], idempotency_key="ans-1")
        assert resumed.state == "requested"

        # Simulate stopped build with cap_cents exceeding max_spend -> refused without cap; allowed when <= max_spend
        server.builds[promoted.id]["state"] = "stopped"
        server.builds[promoted.id]["held_cents"] = 0
        server.builds[promoted.id]["to_build_again"] = {"sizes": ["M"], "cents": 617, "seconds": 892, "cap_cents": 4000}
        with pytest.raises(Refused, match="max_spend"):
            bw.builds.again(promoted.id)

        server.builds[promoted.id]["to_build_again"]["cap_cents"] = 1000
        server.balance_cents = 2500
        retried = bw.builds.again(promoted.id, idempotency_key="again-1")
        assert retried.follows == promoted.id and retried.state == "requested"

        # Simulate refused size -> builds.send() succeeds
        server.builds[retried.id]["state"] = "built"
        server.builds[retried.id]["to_send"] = {"sizes": ["L"], "cents": 617, "seconds": 892, "cap_cents": 1000}
        sent = bw.builds.send(retried.id, pattern=_plain(tmp_path, "sleeve_L.dxf"), idempotency_key="send-1")
        assert sent.follows == retried.id and sent.sizes == ["L"]


def test_real_server_build_contract_payload() -> None:
    """Validate an authentic origin/master build payload shape (including list[str] changes)."""
    payload = {
        "id": "0d7b2b74-1c5e-4e43-8a9a-1f90c0e11111",
        "garment": "short-sleeved-hoodie",
        "name": "Short-sleeved hoodie",
        "technique": "aop",
        "start": "library",
        "start_from": {"key": "vb-py-aop-crew-m", "name": "AOP Crew"},
        "changes": ["Sleeve length: -2.0 cm"],
        "quality": "draft",
        "wearer": "male",
        "check": None,
        "sizes": ["S", "M", "L"],
        "fabric": "poly_fleece_250",
        "fabric_name": "Polyester fleece, smooth face",
        "fabric_page": "poly_fleece_250",
        "colour": None,
        "rib": None,
        "note": "The pullover, sleeves 2 cm shorter",
        "computer": "a10g",
        "cap_cents": 2000,
        "files": {},
        "state": "requested",
        "said": "",
        "seconds": 0,
        "charged_cents": 0,
        "held_cents": 2000,
        "stages": [],
        "feed": [],
        "questions": [],
        "to_send": None,
        "to_build_again": None,
        "to_promote": None,
        "follows": None,
        "followed_by": None,
        "status": {"kind": "building", "words": "Waiting for its computer"},
        "url": "https://beforewear.com/studio/garments/short-sleeved-hoodie",
    }
    build = Build.model_validate(payload)
    assert build.changes == ["Sleeve length: -2.0 cm"]
    assert build.start_from == {"key": "vb-py-aop-crew-m", "name": "AOP Crew"}


def test_security_sse_download_redaction_and_wait_resilience(tmp_path: Path) -> None:
    # 1. Multi-line SSE data + U+2028/U+0085 inside JSON strings
    sse = 'event: message\r\ndata: {"jsonrpc":"2.0","id":1,\r\ndata: "result":{"text":"line\u2028sep\u0085ok"}}\r\n\r\n'
    parsed = _reply(sse)
    assert parsed["result"]["text"] == "line\u2028sep\u0085ok"

    # 2. Mismatched JSON-RPC id raises ProtocolError
    def wrong_id(_: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"jsonrpc": "2.0", "id": 999, "result": {"structuredContent": {}}})

    with (
        Client("vbl_pat_test", transport=httpx.MockTransport(wrong_id)) as c,
        pytest.raises(ProtocolError, match="mismatched JSON-RPC reply id"),
    ):
        c.ping()

    # 3. Malicious export filename traversal is rejected with ProtocolError
    def evil_export(_: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "jsonrpc": "2.0",
                "id": 1,
                "result": {
                    "structuredContent": {
                        "url": "https://example.com/ok.zip",
                        "file_name": "../../escape.zip",
                        "files": [],
                    }
                },
            },
        )

    with (
        Client("vbl_pat_test", out_dir=tmp_path, transport=httpx.MockTransport(evil_export)) as client,
        pytest.raises(ProtocolError, match="unsafe filename"),
    ):
        client.designs.export("d1")

    # 4. Signed download error never leaks query params and leaves no .part file
    def fail_dl(_: httpx.Request) -> httpx.Response:
        return httpx.Response(503, text="unavailable")

    out_zip = tmp_path / "export.zip"
    with Client("vbl_pat_test", out_dir=tmp_path, transport=httpx.MockTransport(fail_dl)) as remote:
        with pytest.raises(Refused, match="file://"):
            remote.download("FILE:///etc/passwd", out_zip)
        with pytest.raises(Refused, match="non-https"):
            remote.download("HTTP://example.com/file.zip", out_zip)
        with pytest.raises(TransportError) as exc:
            remote.download("https://signed.example.com/a.zip?X-Amz-Signature=SECRET_SIG", out_zip)
        assert "signed.example.com" in str(exc.value)
        assert "SECRET_SIG" not in str(exc.value)
        assert not out_zip.exists() and not out_zip.with_name(".export.zip.part").exists()

    # 5. Build file guards: http:// rejected, >30 MB sparse file rejected before upload, clean data: name
    with Client.offline(out_dir=tmp_path) as bw:
        with pytest.raises(Refused, match="https://"):
            bw.builds.request("Tee", sizes=["M"], cap=10, pattern="HTTP://example.com/p.dxf")
        huge = tmp_path / "huge.dxf"
        with huge.open("wb") as handle:
            handle.truncate(31 * 1024 * 1024)
        with pytest.raises(Refused, match="30 MB"):
            bw.builds.request("Tee", sizes=["M"], cap=10, pattern=huge)
        data_build = bw.builds.request(
            "Tee",
            sizes=["M"],
            cap=10,
            pattern="data:application/pdf;base64,JVBERi0xLjQK",
        )
        assert data_build.files["pattern"][0].name == "pattern.pdf"

    # 6. builds.wait() tolerates a transient network error and succeeds on the next poll
    calls = 0

    def flaky_build(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        req_id = httpx.Response(200, content=request.content).json()["id"]
        if calls == 1:
            return httpx.Response(503, text="temporary outage")
        return httpx.Response(
            200,
            json={
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {
                    "structuredContent": {
                        "id": "b-ok",
                        "garment": "g",
                        "name": "G",
                        "start": "pattern",
                        "computer": "a10g",
                        "cap_cents": 1000,
                        "state": "built",
                    }
                },
            },
        )

    with Client("vbl_pat_test", transport=httpx.MockTransport(flaky_build)) as c:
        done = c.builds.wait("b-ok", poll_sec=0.01, timeout=5.0)
        assert done.state == "built" and calls == 2


def test_error_mapping_real_server_codes_fastmcp_wrapper_and_visitor_limits() -> None:
    layer = Layer.model_validate({"id": "l9", "kind": "embroidery", "area": "front"})
    assert layer.kind == "embroidery"

    # HTTP 429 with Retry-After: inf does not crash with OverflowError
    def http_429_inf(_: httpx.Request) -> httpx.Response:
        return httpx.Response(429, headers={"Retry-After": "inf"}, json={"message": "Slow down"})

    with Client.open(transport=httpx.MockTransport(http_429_inf)) as c:
        with pytest.raises(RateLimited) as exc:
            c.garments.find("hoodie")
        assert exc.value.retry_after is None

    # Visitor daily limit: HTTP 200 isError with BOTH Retry-After header AND mcp/www_authenticate -> RateLimited!
    def visitor_limit(_: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            headers={"Retry-After": "3600"},
            json={
                "jsonrpc": "2.0",
                "id": 1,
                "result": {
                    "isError": True,
                    "content": [{"type": "text", "text": "Daily visitor limit reached."}],
                    "_meta": {"mcp/www_authenticate": ['Bearer realm="beforewear-mcp"']},
                },
            },
        )

    with Client.open(transport=httpx.MockTransport(visitor_limit)) as c:
        with pytest.raises(RateLimited) as exc:
            c.garments.find("hoodie")
        assert exc.value.retry_after == 3600

    # Real server error codes (unwrapped and FastMCP-wrapped)
    def make_err(text: str) -> Any:
        def _handler(_: httpx.Request) -> httpx.Response:
            return httpx.Response(
                200,
                json={"jsonrpc": "2.0", "id": 1, "result": {"isError": True, "content": [{"type": "text", "text": text}]}},
            )

        return _handler

    with (
        Client("vbl_pat_test", transport=httpx.MockTransport(make_err("Error calling tool 'build.list': missing_scope: needs build:write"))) as c,
        pytest.raises(NotAuthorized, match="needs build:write"),
    ):
        c.builds.list()

    with (
        Client("vbl_pat_test", transport=httpx.MockTransport(make_err("forbidden: internal tool"))) as c,
        pytest.raises(NotAuthorized, match="internal tool"),
    ):
        c.builds.list()

    with (
        Client("vbl_pat_test", transport=httpx.MockTransport(make_err("Error calling tool 'design.generate': insufficient_credits: top up"))) as c,
        pytest.raises(NotEnoughFunds, match="top up"),
    ):
        c.designs.generate("d1", "prompt")

    with (
        Client("vbl_pat_test", transport=httpx.MockTransport(make_err("Error calling tool 'garment.find': rate_limited: slow down"))) as c,
        pytest.raises(RateLimited, match="slow down"),
    ):
        c.garments.find("hoodie")

    # HTTP 500 -> TransportError preserving server message; invalid JSON -> ProtocolError
    with (
        Client("vbl_pat_test", transport=httpx.MockTransport(lambda _: httpx.Response(500, json={"message": "boom"}))) as c,
        pytest.raises(TransportError, match="boom"),
    ):
        c.ping()
    with (
        Client("vbl_pat_test", transport=httpx.MockTransport(lambda _: httpx.Response(200, text="not-json"))) as c,
        pytest.raises(ProtocolError),
    ):
        c.ping()


def test_each_refusal_is_its_own_error(bw: Client, tmp_path: Path) -> None:
    with pytest.raises(NotAuthorized):
        Client("vbl_pat_someone_else", transport=httpx.MockTransport(StandIn())).garments.list()
    with pytest.raises(NotAuthorized):
        Client("", transport=httpx.MockTransport(StandIn()))
    with pytest.raises(Refused, match="garment not found") as exc:
        bw.garments.get("vb-unknown")
    assert exc.value.code == "not_found"
    design = bw.designs.create("vb-py-aop-hood", "M", "Kit")
    with pytest.raises(Refused, match="An area is one of"):
        bw.designs.place(design.id, "hood", text="A")
    with pytest.raises(Refused, match="exactly one"):
        bw.designs.place(design.id, "front")
    with pytest.raises(FileNotFoundError):
        bw.designs.place(design.id, "front", artwork=tmp_path / "missing.png")
    poor = StandIn()
    poor.balance_cents = 0
    with Client.offline(standin=poor) as broke, pytest.raises(NotEnoughFunds, match="balance is \\$0.00"):
        broke.designs.generate(broke.designs.create("vb-py-aop-hood", "M", "Kit").id, "words")


def test_dtg_rib_colour_works_and_aop_refuses(bw: Client) -> None:
    tee = bw.designs.create("vb-ts-cotton-tee", "L", "DTG tee", base_colour="navy", rib="cream")
    assert tee.pieces["collar"].colour == "#e9e4d6"
    tee = bw.designs.update(tee.id, rib="same")
    assert tee.pieces == {}

    design = bw.designs.create("vb-py-aop-hood", "M", "Club kit", base_colour="navy")
    assert design.pieces == {}
    with pytest.raises(Refused, match="give its print a background"):
        bw.designs.update(design.id, rib="cream")
    with pytest.raises(Refused, match="give its print a background"):
        bw.designs.create("vb-py-aop-hood", "M", "Club kit", rib="cream")


def test_a_build_is_asked_for_with_a_local_pattern_held_and_cancelled(bw: Client, tmp_path: Path) -> None:
    pattern = _plain(tmp_path)

    build = bw.builds.request(
        "Boxy tee", sizes=["m", "S"], cap=10, pattern=pattern, chart="https://example.com/chart.pdf"
    )

    assert (build.garment, build.state, build.sizes, build.held_cents) == ("boxy-tee", "requested", ["S", "M"], 1000)
    assert sorted(build.files) == ["chart", "pattern"]
    assert build.files["pattern"][0].name == "boxy_tee.dxf"
    assert build.status.kind == "building"
    assert bw.balance.get().balance_cents == 1500
    assert [b.id for b in bw.builds.list()] == [build.id]
    assert bw.builds.fabrics() == ["poly_fleece_250", "cotton_jersey_combed_142"]
    assert (build.fabric, build.fabric_name) == ("poly_fleece_250", "Polyester fleece, smooth face")

    assert bw.builds.cancel(build.id).state == "cancelled"
    assert bw.balance.get().balance_cents == 2500
    with pytest.raises(Refused, match="already ended"):
        bw.builds.cancel(build.id)
    with pytest.raises(NotEnoughFunds, match="the balance is"):
        bw.builds.request("Boxy tee", sizes=["M"], cap=30, pattern=pattern)
    with pytest.raises(Refused, match="Add your sewing pattern"):
        bw.builds.request("Boxy tee", sizes=["M"], cap=10)


def test_a_build_is_asked_for_in_the_persons_words_priced_first(bw: Client, tmp_path: Path) -> None:
    patterns = [_plain(tmp_path, f"boxy_tee_{size}.dxf") for size in ("XS", "XXL")]

    price = bw.builds.price(["2xl", "XS"])
    assert (price.sizes, price.about_cents, price.cap_dollars) == (["XS", "2XL"], 1234, 20)
    assert price.said == "About $12.34 for 2 sizes, about 30 min"

    words = "A women's boxy tee, printed all over. Drop shoulder, cropped."
    build = bw.builds.request(words, pattern=patterns)
    assert (build.name, build.garment, build.sizes, build.computer) == (
        "Women's boxy tee", "womens-boxy-tee", ["XS", "2XL"], "a10g",
    )  # fmt: skip
    assert (build.note, build.held_cents, build.questions) == (words, 2000, [])
    assert bw.balance.get().balance_cents == 500
    with pytest.raises(Refused, match="not waiting for an answer"):
        bw.builds.answer(build.id, "Inches")
    with pytest.raises(Refused, match="once its build has ended"):
        bw.builds.send(build.id, pattern=patterns[1])
    assert bw.builds.cancel(build.id).state == "cancelled"
    with pytest.raises(Refused, match="No size of this build waits for a file"):
        bw.builds.send(build.id, pattern=patterns[1], sizes=["2XL"], cap=10)

    with pytest.raises(Refused, match="Say which sizes"):
        bw.builds.request("A boxy tee", pattern=_plain(tmp_path))
    with pytest.raises(Refused, match="Say what the person wants built"):
        bw.builds.request(" ", pattern=patterns)


def test_a_build_is_asked_in_a_colour_and_its_ribs_own(bw: Client, tmp_path: Path) -> None:
    build = bw.builds.request(
        "A boxy tee, direct to garment", sizes=["M"], cap=10, pattern=_plain(tmp_path),
        colour={"name": "Forest", "hex": "#2F4A33"}, rib="#b8b9b4",
    )  # fmt: skip
    assert build.technique == "dtg"
    assert build.colour.model_dump() == {"name": "Forest", "hex": "#2f4a33"}
    assert build.rib.hex == "#b8b9b4"
    same = bw.builds.request(
        "A tee, dtg", sizes=["M"], cap=1, pattern=_plain(tmp_path), colour="#151515", rib="#151515"
    )
    assert same.rib is None
    plain = bw.builds.request("A plain tee, dtg", sizes=["M"], cap=10, pattern=_plain(tmp_path))
    assert (plain.colour, plain.rib) == (None, None)

    with pytest.raises(Refused, match="give its print a background"):
        bw.builds.request("A boxy tee", sizes=["M"], cap=1, pattern=_plain(tmp_path), colour="#151515")
    with pytest.raises(Refused, match="a colour before its rib"):
        bw.builds.request("A tee, dtg", sizes=["M"], cap=1, pattern=_plain(tmp_path), rib="#b8b9b4")


def test_a_build_reads_the_file_a_refused_size_waits_for() -> None:
    build = Build.model_validate(
        {
            "id": "b1", "garment": "womens-boxy-tee", "name": "Women's boxy tee", "start": "pattern",
            "computer": "a10g", "cap_cents": 1000, "state": "built", "sizes": ["S", "2XL"],
            "stages": [
                {"name": "Size S", "state": "done", "said": "Ready for your review", "step": "handed_over"},
                {"name": "Size 2XL", "state": "refused", "said": "Its pattern has no sleeve piece.", "step": "refused",
                 "reached": "pattern", "send": "the 2XL sleeve piece"},
            ],
            "to_send": {"sizes": ["2XL"], "cents": 617, "seconds": 892, "cap_cents": 1000},
            "follows": None, "followed_by": None, "earlier": [],
        }
    )  # fmt: skip
    assert [stage.send for stage in build.stages] == [None, "the 2XL sleeve piece"]
    assert (build.to_send.sizes, build.to_send.cap_cents) == (["2XL"], 1000)


def test_the_fabrics_are_listed_each_with_its_swatch_and_a_garment_opens_its_own(bw: Client) -> None:
    fabrics = bw.fabrics.list()
    assert [f.id for f in fabrics if f.buildable] == bw.builds.fabrics()
    fleece = fabrics[0]
    assert (fleece.name, fleece.fibres, fleece.gsm, fleece.garments) == (
        "Polyester fleece, smooth face",
        [("polyester", 100)],
        250,
        1,
    )
    assert fleece.swatch["384"].endswith("/studio/files/fabrics/poly_fleece_250-384.webp")

    hoodie = bw.garments.get("vb-py-aop-hood")
    page = bw.fabrics.get(hoodie.fabric_page)
    assert page.garments == ["vb-py-aop-hood"] and not page.profile
    assert (page.sewn.profile, page.sewn.name) == ("polyester_fleece_250gsm", "Polyester fleece, 250 g/m²")
    assert (page.drape.gsm, page.drape.bending_length_cm, page.look.relief) == (250, 3.0, "micro_knit_face")
    assert "shear_n_per_m" in page.drape.general and fleece.drape is None
    rib = bw.fabrics.get("rib_1x1")
    assert rib.drape is None and rib.look.relief == "rib"
    assert not next(f for f in fabrics if f.kind == "rib").buildable
    with pytest.raises(Refused, match="fabric not found"):
        bw.fabrics.get("no_such_fabric")


def test_a_fabric_of_your_own_is_made_from_the_librarys_and_a_build_is_made_in_it(bw: Client, tmp_path: Path) -> None:
    navy = bw.fabrics.make("poly_fleece_250", "Navy fleece", colour="#1F2A44", roughness=0.6)
    assert navy.own and navy.id.startswith("own-") and navy.swatch is None
    assert (navy.based_on.id, navy.colour.hex, navy.own_look) == ("poly_fleece_250", "#1f2a44", {"roughness": 0.6})
    assert [f.id for f in bw.fabrics.yours()] == [navy.id] and bw.fabrics.get(navy.id).name == "Navy fleece"
    assert bw.builds.fabrics()[0] == navy.id
    with pytest.raises(Refused, match="another name"):
        bw.fabrics.make("poly_fleece_250", "navy FLEECE")
    with pytest.raises(Refused, match="a garment can be built in"):
        bw.fabrics.make("rib_1x1", "Rib")

    pattern = _plain(tmp_path, "tee_M.dxf")
    build = bw.builds.request("A boxy tee, printed direct to garment", sizes=["M"], cap=10, pattern=pattern,
                              fabric=navy.id)  # fmt: skip
    assert (build.fabric, build.fabric_name, build.colour.hex) == (navy.id, "Navy fleece", "#1f2a44")


@pytest.mark.parametrize(
    ("script", "extra_args", "expected_output"),
    [
        ("01_ground_image_model.py", ["--offline", "heavyweight black hoodie"], "Must stay unchanged:"),
        ("02_fork_garment_fit.py", ["--offline"], "Queued draft build:"),
        ("03_drop_from_yaml.py", ["--offline"], "Wrote drop report for 3 SKUs"),
        ("04_vision_design_agent.py", ["--offline"], "Approved on round 2!"),
        ("05_wear_your_github.py", ["--offline", "--user", "octocat"], "Print ZIP"),
        ("dress_a_garment.py", [], "mockup male front"),
        ("batch_colourways.py", [], "Total saved designs in session: 3"),
        ("custom_fabric.py", [], "Created custom fabric:"),
        ("build_from_pattern.py", [], "Cancelled build: state=cancelled"),
        ("generate.py", [], "mockup male front"),
        ("error_handling.py", [], "Caught RateLimited"),
    ],
)
def test_all_examples_run_offline(
    script: str,
    extra_args: list[str],
    expected_output: str,
    tmp_path: Path,
) -> None:
    env = {k: v for k, v in os.environ.items() if k not in {"BEFOREWEAR_TOKEN", "BEFOREWEAR_URL", "ANTHROPIC_API_KEY"}}
    env["PYTHONPATH"] = str(REPO / "src")
    args = list(extra_args)
    if script.startswith(("01_", "03_", "04_", "05_")):
        args.extend(["--out", str(tmp_path / "out")])
    done = subprocess.run(
        [sys.executable, str(REPO / "examples" / script), *args],
        check=False,
        capture_output=True,
        text=True,
        env=env,
    )
    try:
        assert done.returncode == 0, f"{script} failed:\nSTDOUT:\n{done.stdout}\nSTDERR:\n{done.stderr}"
        assert expected_output in done.stdout, f"{script} missing {expected_output!r} in:\n{done.stdout}"
    finally:
        out_dir = REPO / "examples" / "output"
        if out_dir.exists():
            shutil.rmtree(out_dir)


def test_the_readme_example_runs_as_written(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(tmp_path)
    readme = (REPO / "README.md").read_text()
    example = readme.split("```python\n", 1)[1].split("```", 1)[0]
    exec(compile(example, "README.md", "exec"), {})  # noqa: S102
