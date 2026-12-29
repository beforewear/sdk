# Beforewear Python SDK & CLI

**Headless apparel infrastructure in Python — real garments built from sewing patterns, physically simulated across graded sizes, with on-model mockups, 150 dpi piece print files, AI design generation, and parametric garment builds.**

*Beforewear SDK by [Beforewear](https://beforewear.com) (Algorithmic Labs, LLC)*

[![License: Apache-2.0](https://img.shields.io/badge/License-Apache--2.0-blue.svg)](https://github.com/beforewear/sdk/blob/main/LICENSE)
[![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-blue.svg)](https://github.com/beforewear/sdk/blob/main/pyproject.toml)
[![Version 0.2.0](https://img.shields.io/badge/version-0.2.0-blue.svg)](https://github.com/beforewear/sdk/blob/main/CHANGELOG.md)

---

Beforewear exposes **one shared protocol** across three surfaces: **Beforewear Studio** (the web app), the hosted **MCP server** at `https://mcp.beforewear.com/` (for AI assistants via Open Garment Door or OAuth, and scripts via personal access tokens), and this **Python SDK & CLI**. See [`docs/PROTOCOL.md`](https://github.com/beforewear/sdk/blob/main/docs/PROTOCOL.md) for the complete protocol reference, or [`agents/mcp_configs.md`](https://github.com/beforewear/sdk/blob/main/agents/mcp_configs.md) to wire Claude Code, Codex, or Cursor in 10 seconds.

This package is a lightweight typed client (`httpx` + `pydantic`) — all cloth physics, rendering, and print-file generation run on Beforewear's hosted servers. It also ships an in-memory offline stand-in server (`beforewear.standin.StandIn`) for zero-network unit tests and CI.

---

## Try It in 10 Seconds (No Account Required)

Beforewear's **Open Garment Door** lets anyone — or any AI image/video workflow — search real sewn garments, render on-model preview looks (JPEGs up to 800 px wide), and fetch front/back reference photos with exact construction constraints, with **zero API key**:

```bash
# Search real garments, save on-model JPEGs, or pull an image-generator reference block
uvx beforewear look "heavyweight black hoodie"
uvx beforewear reference "heavyweight black hoodie" --size L
```

Install the SDK & CLI into your project (requires Python 3.11+):

```bash
python -m pip install beforewear
```

For local development and running tests:

```bash
git clone https://github.com/beforewear/sdk.git
cd sdk
python -m pip install -e ".[dev]"
```

---

## Three Explicit Client Modes

The SDK never silently falls back between live and offline servers. Choose your mode explicitly:

| Mode | Constructor | Auth required | What it hits |
| --- | --- | --- | --- |
| **Authenticated** | `Client("vbl_pat_...")` or `Client()` (reads `BEFOREWEAR_TOKEN`) | Yes (PAT or OAuth) | Hosted `https://mcp.beforewear.com/` on behalf of your organization |
| **Open Garment Door** | `Client.open()` | **No** | Hosted `https://mcp.beforewear.com/` for free `garments.find`, `garments.look`, and `garments.reference` |
| **Offline Mock** | `Client.offline()` | No | Local in-memory `beforewear.standin.StandIn` over `httpx.MockTransport` for tests & CI |

All three modes support the context manager protocol (`with Client(...) as bw:`) and `timeout=`. `Client` and `Client.offline()` also accept `max_spend=` — a per-build-call USD cap ceiling checked before any `builds.request`, `builds.send`, `builds.again`, or `builds.promote` call.

---

## Quickstart

Run this immediately — offline via `Client.offline()`, or switch the first line to `Client("vbl_pat_...")` (or `Client()` with `BEFOREWEAR_TOKEN` set) to run on Beforewear's hosted server:

```python
from beforewear import Client

with Client.offline() as bw:  # use Client("vbl_pat_...") for Beforewear's hosted server
    hoodie = bw.garments.get("vb-py-aop-hood")
    fleece = bw.fabrics.get(hoodie.fabric_page)  # fibres, GSM, drape physics, swatch, and garments made in it
    lemons = next(p for p in bw.presets.list(kind="pattern") if p.name == "Lemons")

    design = bw.designs.create(hoodie.id, "L", "Club hoodie", preset=lemons.id)
    design = bw.designs.place(design.id, "left sleeve", text="CLUB 26", width_cm=18, rotate=True, colour="cream")
    design = bw.designs.place(design.id, layer=design.layers[-1].id, y=0.4)  # reposition down the sleeve

    shots = bw.mockups.render(design.id, views=["front", "back"])  # preview JPEGs saved to beforewear-output/
    files = bw.designs.export(design.id)  # 150 dpi piece PNGs in a ZIP archive with README.txt
    print(design.url)  # open directly in Beforewear Studio
```

---

## Core Workflows

### 1. Ground Image & Video Models in Real Garments (Zero Auth)

Stop image and video generators from hallucinating pocket shapes, collar widths, or seams. Fetch front/back on-model reference JPEGs (preview renders up to 800 px wide) plus structured `facts` and `must_stay` rules with no token:

```python
from beforewear import Client

with Client.open(out_dir="refs") as bw:
    found = bw.garments.find("black cotton tee")
    pick = found.garments[0]
    colour = "black" if "Black" in pick.colours else None
    ref = bw.garments.reference(pick.garment_id, colour=colour, size="L")
    for pic in ref.pictures:
        print(pic.view, "->", pic.path)
    print(ref.prompt_block())  # paste alongside the reference JPEGs in FLUX / Gemini / OpenAI Image
```

### 2. Fork a Garment's Fit & Style ("A Pull Request for Clothes")

Inspect modifiable drafted garments (`builds.starts()`), read their exact measurement handles and hard/soft sewing limits (`builds.handles()`), preview fit changes as a coarse `quality="draft"` build, and promote finished drafts to production resolution (`builds.promote()`):

```python
from beforewear import Client

with Client(max_spend=30.0) as bw:
    base = bw.builds.starts()[0]
    handles = bw.builds.handles(base.key, "M")
    print([(h.name, h.cm, h.range) for h in handles.handles])

    draft = bw.builds.request(
        "Quarter-zip athletic hoodie with 2 cm shorter sleeves",
        start="library",
        start_from=base.key,
        sizes=["M", "L"],
        changes={
            "options": {"front": "quarter_zip", "pocket": "none"},
            "zip_length_cm": 22,
            "measures": {"sleeve_length": {"by_cm": -2.0, "why": "Cleaner wrist break"}},
        },
        quality="draft",
        idempotency_key="athletic-qzip-v1",
    )
    print(draft.changes)  # e.g. ["Front: Quarter zip, 22 cm", "Pocket: No pocket", "Sleeve length: -2.0 cm"]
    # Wait until finished (or paused in state="asking" for human input), then promote:
    # done = bw.builds.wait(draft)
    # prod = bw.builds.promote(done.id, sizes=["M", "L"])
```

### 3. Custom Fabrics (`bw.fabrics`)

Inspect library fabrics (fibres, GSM, cantilever bending length, surface relief) or derive a custom-dyed / custom-finish fabric from any `buildable` library fabric while preserving its physical drape profile:

```python
fabrics = bw.fabrics.list()
navy_fleece = bw.fabrics.make(
    "poly_fleece_250",
    "Navy fleece",
    colour="#1f2a44",
    roughness=0.6,
)
```

### 4. AI Design Generation (`bw.designs.generate` / `wait`)

Generate artwork across all garment pieces from a text prompt (or a `mural` / `abstract` preset). Generation charges the organization balance and typically takes several minutes on the hosted server:

```python
prompt = next(p.words for p in bw.presets.list(kind="mural"))
run = bw.designs.generate(design.id, prompt)
design = bw.designs.wait(run)  # long-polls until complete; raises Refused on failure
```

### 5. Custom Garment Builds from Sewing Patterns or 3D Models (`bw.builds`)

Turn your own sewing patterns (DXF or PDF) or 3D garment meshes (GLB or OBJ) into graded, simulated Beforewear garments:

```python
estimate = bw.builds.price(["S", "M", "L"])
print(estimate.said)  # e.g. "About $18.51 for 3 sizes, about 45 min"

build = bw.builds.request(
    "A women's boxy tee, printed all over. Drop shoulder, cropped.",
    sizes=["S", "M", "L"],
    pattern=["boxy_tee_S.dxf", "boxy_tee_M.dxf", "boxy_tee_L.dxf"],
    chart="chart.pdf",
)
print(bw.builds.get(build.id).state)  # "requested" -> "running" -> "built"
bw.builds.cancel(build.id)  # before a worker starts, releases the entire cap hold
```

How builds work:

- **Inferred defaults:** Omitted fields are inferred just as in Studio — garment name from your description, sizes from pattern filenames (e.g. `boxy_tee_XS.dxf`), print technique (`aop` / `dtg`) and fabric from your description, and spending cap from `bw.builds.price(...)`.
- **Budget cap:** The cap (in USD) is held on your organization balance when requested. The build bills for compute and AI work used, stops automatically at the cap, and releases any unused hold.
- **Interactive questions (`state == "asking"`):** When information only the designer can provide is missing (such as size-chart units), the build pauses with zero charges while waiting. Read `build.questions` and resume with `bw.builds.answer(build.id, ["Inches"])`.
- **Follow-ups (`send` & `again`):** Supply missing files for refused sizes via `bw.builds.send(build.id, pattern=...)`, or resume unfinished sizes of a stopped/capped build via `bw.builds.again(build.id, cap=...)`.
- **Visual review:** Completed sizes appear under your garment in Studio for human visual approval before entering `bw.garments.list()`.

---

## Showcase Examples & Agent Kit

All 11 examples work offline with `--offline` (or unset `BEFOREWEAR_TOKEN` for the 6 core scripts) and run live against Beforewear when `BEFOREWEAR_TOKEN` is set. See [`examples/README.md`](https://github.com/beforewear/sdk/blob/main/examples/README.md) for full run commands.

### Flagship Showcase Workflows

| Example | What it does | Auth |
| --- | --- | --- |
| [`examples/01_ground_image_model.py`](https://github.com/beforewear/sdk/blob/main/examples/01_ground_image_model.py) | Search real garments, save front/back reference JPEGs, and emit a prompt block + JSON manifest to ground FLUX, Gemini, or OpenAI Image | **None** (`Client.open()`) |
| [`examples/02_fork_garment_fit.py`](https://github.com/beforewear/sdk/blob/main/examples/02_fork_garment_fit.py) | "A PR for clothes": inspect measurement handles (`builds.handles`) and fork a pullover hoodie into a quarter-zip with `-2 cm` sleeves | PAT (`build:write`) |
| [`examples/03_drop_from_yaml.py`](https://github.com/beforewear/sdk/blob/main/examples/03_drop_from_yaml.py) | Build an entire multi-SKU capsule drop from [`drop_manifest.json`](https://github.com/beforewear/sdk/blob/main/examples/drop_manifest.json) with `RateLimited` backoff, placement notes, and per-SKU folders | PAT |
| [`examples/04_vision_design_agent.py`](https://github.com/beforewear/sdk/blob/main/examples/04_vision_design_agent.py) | Self-critiquing vision-in-the-loop design agent: place logo → render on-model photo → inspect with Claude Vision (or offline critic) → adjust → re-shoot | PAT (+ optional `ANTHROPIC_API_KEY`) |
| [`examples/05_wear_your_github.py`](https://github.com/beforewear/sdk/blob/main/examples/05_wear_your_github.py) | Pure-stdlib 52×7 commit-grid PNG generator (seeded by handle or loaded via `--activity-json`), placed on a real sewn hoodie, rendered on-model, and exported as 150 dpi print files (+ self-contained [`release_merch_action.yml`](https://github.com/beforewear/sdk/blob/main/examples/release_merch_action.yml)) | PAT |

### Core Reference Examples

| Example | What it demonstrates |
| --- | --- |
| [`examples/dress_a_garment.py`](https://github.com/beforewear/sdk/blob/main/examples/dress_a_garment.py) | Base colour, logo artwork (`bytes`/path/PIL), rotated sleeve lettering, on-model mockups, and 150 dpi ZIP export |
| [`examples/batch_colourways.py`](https://github.com/beforewear/sdk/blob/main/examples/batch_colourways.py) | Multi-colourway capsule loop with motif presets and per-SKU `to=` folders |
| [`examples/custom_fabric.py`](https://github.com/beforewear/sdk/blob/main/examples/custom_fabric.py) | Inspect fabric drape physics and derive a custom-dyed fabric (`fabrics.make`) |
| [`examples/build_from_pattern.py`](https://github.com/beforewear/sdk/blob/main/examples/build_from_pattern.py) | Price, request, inspect, and cancel a custom build from DXF sewing patterns (dry-run safe on live) |
| [`examples/generate.py`](https://github.com/beforewear/sdk/blob/main/examples/generate.py) | Run the AI design generator (`designs.generate` + `designs.wait`) and render 3-angle mockups |
| [`examples/error_handling.py`](https://github.com/beforewear/sdk/blob/main/examples/error_handling.py) | Deterministic offline testing for `NotAuthorized`, `Refused`, `NotEnoughFunds`, `RateLimited`, and Open Garment Door auth boundaries |

### Agent Kit (`agents/`)

- [`agents/llms.txt`](https://github.com/beforewear/sdk/blob/main/agents/llms.txt) — Compact LLM/agent context sheet for Beforewear SDK, CLI, and MCP.
- [`agents/mcp_configs.md`](https://github.com/beforewear/sdk/blob/main/agents/mcp_configs.md) — Copy-paste setup for Claude Code, Codex CLI, Cursor, and Windsurf.

---

## Authentication & Scopes

Create a Personal Access Token (`vbl_pat_...`) in [Beforewear Studio](https://beforewear.com) under **Connect**, then export `BEFOREWEAR_TOKEN` or pass it directly to `Client("vbl_pat_...")`. Assistant OAuth tokens issued for `https://mcp.beforewear.com/mcp/` are also accepted.

| Scope | Access |
| --- | --- |
| `garment:read` | Read library & custom garments, fabrics, handles, and build status |
| `design:read` | List and inspect designs, presets, and export print files (`design.export`) |
| `design:write` | Create, update, place/remove layers, delete, and generate designs |
| `mockup:write` | Render on-model mockup images |
| `balance:read` | Read organization balance and recent ledger entries |
| `build:write` | Request/manage custom garment builds (holds budget cap) and create custom fabrics |

Personal tokens created in Studio include all six scopes; OAuth assistant tokens hold the scopes approved by the user.

---

## API Overview

| Namespace | Methods |
| --- | --- |
| `bw.garments` | `find(...)`, `look(...)`, `reference(...)` *(no auth)*; `list()`, `get(garment_id)` |
| `bw.fabrics` | `list()`, `yours()`, `get(fabric_id)`, `make(based_on, name, colour?, texture?, roughness?, sheen?)` |
| `bw.presets` | `list(kind?)` (`"pattern"`, `"motif"`, `"mural"`, `"abstract"`) |
| `bw.designs` | `list(limit?)`, `get(design_id)`, `create(...)`, `update(...)`, `place(...)`, `remove(design_id, layer)`, `delete(design_id)`, `generate(design_id, prompt)`, `generation(handle, wait_sec?)`, `wait(run, timeout?)`, `export(design_id, to?)` |
| `bw.mockups` | `render(design_id, models?, views?, kind="on_model", to?)` |
| `bw.builds` | `price(sizes)`, `starts()`, `handles(garment, size)`, `request(...)`, `get(build_id)`, `list(limit?)`, `fabrics()`, `answer(build_id, answers, idempotency_key?)`, `send(...)`, `again(build_id, cap?, idempotency_key?)`, `promote(build_id, sizes?, cap?, computer?, idempotency_key?)`, `wait(build, poll_sec?, timeout?, stop_on_asking?, on_update?)`, `cancel(build_id)` |
| `bw.balance` | `get()` |
| `bw` | `ping()`, `call(tool, arguments?)`, `close()` (and `with Client(...) as bw:`) |

All responses are typed Pydantic v2 models configured with `extra="allow"` and forward-compatible string enums so installed clients keep validating responses as the server adds fields.

---

## Error Handling

All protocol and API exceptions raised by the SDK inherit from `BeforewearError` (passing a nonexistent local file path raises Python's standard `FileNotFoundError`):

| Exception | Meaning |
| --- | --- |
| `NotAuthorized` | Missing, malformed, unknown, revoked, or insufficient token (`HTTP 401`, `missing_scope`, `forbidden`, or account-only tool called via `Client.open()`) |
| `Refused` | Tool call refused by the server (e.g. unknown garment, invalid area/size, or local `max_spend` guard); carries optional `.code` |
| `NotEnoughFunds` | Subclass of `Refused`; organization balance cannot cover the operation (`budget_exceeded` / `insufficient_credits`; top up in Studio → Account) |
| `RateLimited` | Subclass of `Refused`; HTTP 429, visitor daily limit (`Retry-After`), or `rate_limited` refusal; exposes `.retry_after` (seconds, when provided) |
| `TransportError` | Network, TLS, timeout, or unexpected HTTP status error communicating with Beforewear |
| `ProtocolError` | Malformed JSON/SSE framing, unsafe server filename, or unexpected payload schema |

---

## Documentation

- [`docs/PROTOCOL.md`](https://github.com/beforewear/sdk/blob/main/docs/PROTOCOL.md) — Complete Beforewear tool, resource, scope, and MCP protocol specification.
- [`examples/README.md`](https://github.com/beforewear/sdk/blob/main/examples/README.md) — All 11 runnable scripts, CLI commands, and environment variables.
- [`agents/llms.txt`](https://github.com/beforewear/sdk/blob/main/agents/llms.txt) & [`agents/mcp_configs.md`](https://github.com/beforewear/sdk/blob/main/agents/mcp_configs.md) — Ready-made LLM & MCP host integration kit.
- [`CHANGELOG.md`](https://github.com/beforewear/sdk/blob/main/CHANGELOG.md) — Release history.
- [`CONTRIBUTING.md`](https://github.com/beforewear/sdk/blob/main/CONTRIBUTING.md) — Development setup and contribution guidelines.
- [`SECURITY.md`](https://github.com/beforewear/sdk/blob/main/SECURITY.md) — Responsible security vulnerability disclosure.

---

## License & Terms

This SDK is licensed under the **Apache License, Version 2.0** ([`LICENSE`](https://github.com/beforewear/sdk/blob/main/LICENSE), [`NOTICE`](https://github.com/beforewear/sdk/blob/main/NOTICE)).
The Apache-2.0 license covers this client library only. Use of Beforewear's hosted servers, garment library, designs, builds, and rendered assets is governed by the [Beforewear Terms of Service](https://beforewear.com/terms).
