# Beforewear Python SDK

**Typed Python client for [Beforewear](https://beforewear.com) — garments built from sewing patterns, fabrics, designs, on-model mockups, print-ready exports, AI design generation, and custom garment builds.**

*Beforewear SDK by [Beforewear](https://beforewear.com) (Algorithmic Labs, LLC)*

[![License: Apache-2.0](https://img.shields.io/badge/License-Apache--2.0-blue.svg)](LICENSE)
[![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-blue.svg)](pyproject.toml)
[![Version 0.2.0](https://img.shields.io/badge/version-0.2.0-blue.svg)](CHANGELOG.md)

---

Beforewear uses one protocol across three surfaces: **Beforewear Studio** (the web app), the hosted **MCP server** at `https://mcp.beforewear.com/` (for AI assistants via OAuth or scripts via personal tokens), and this **Python SDK**. See [`docs/PROTOCOL.md`](docs/PROTOCOL.md) for the complete protocol reference.

This package is a lightweight typed client (`httpx` + `pydantic`) — all garment simulation, rendering, and print-file generation run on Beforewear's hosted servers. It also includes an in-memory offline server (`beforewear.standin.StandIn`) so you can run examples and write tests without a token or network access.

---

## Installation

Requires Python 3.11+.

```bash
python -m pip install "git+https://github.com/beforewear/sdk"
```

For local development and running tests:

```bash
git clone https://github.com/beforewear/sdk.git
cd sdk
python -m pip install -e ".[dev]"
```

---

## Quickstart

Calling `Client()` with no arguments connects to the built-in offline stand-in server. Pass a personal token (`Client("vbl_pat_...")`) to run against Beforewear's hosted server:

```python
from beforewear import Client

bw = Client()  # offline stand-in server; use Client("vbl_pat_...") for Beforewear's hosted server
hoodie = bw.garments.get("vb-py-aop-hood")
fleece = bw.fabrics.get(hoodie.fabric_page)  # fibres, GSM, drape physics, swatch, and garments made in it
lemons = next(p for p in bw.presets.list(kind="pattern") if p.name == "Lemons")

design = bw.designs.create(hoodie.id, "L", "Club hoodie", preset=lemons.id)
design = bw.designs.place(design.id, "left sleeve", text="CLUB 26", width_cm=18, rotate=True, colour="cream")
design = bw.designs.place(design.id, layer=design.layers[-1].id, y=0.4)  # reposition down the sleeve

shots = bw.mockups.render(design.id, views=["front", "back"])  # JPEGs saved to beforewear-output/
files = bw.designs.export(design.id)  # 150 dpi print-ready PNGs per piece in a ZIP
print(design.url)  # open directly in Beforewear Studio
```

---

## Authentication & Scopes

Create a Personal Access Token (`vbl_pat_...`) in [Beforewear Studio](https://beforewear.com) under **Connect**, then pass it to `Client`:

```python
from beforewear import Client

bw = Client("vbl_pat_...", out_dir="output")
```

- Every authenticated request acts on behalf of the Beforewear organization that owns the token.
- Assistant OAuth tokens issued for `https://mcp.beforewear.com/` are also accepted.
- `Client()` does not read environment variables automatically; pass `os.environ["BEFOREWEAR_TOKEN"]` explicitly (as shown in [`examples/`](examples/)).

| Scope | Access |
| --- | --- |
| `garment:read` | Read library & custom garments, fabrics, and build status |
| `design:read` | List and inspect designs and presets |
| `design:write` | Create, update, place/remove layers, delete, export, and generate designs |
| `mockup:write` | Render on-model mockup images |
| `balance:read` | Read organization balance and recent ledger entries |
| `build:write` | Request/manage custom garment builds (holds budget cap) and create custom fabrics |

Personal tokens created in Studio include all six scopes; OAuth assistant tokens hold the scopes approved by the user.

---

## Core Workflows

### Custom Fabrics (`bw.fabrics`)

Inspect library fabrics or derive a custom-coloured / custom-finish fabric from any `buildable` library fabric (preserving its simulation drape profile):

```python
fabrics = bw.fabrics.list()
navy_fleece = bw.fabrics.make(
    "poly_fleece_250",
    "Navy fleece",
    colour="#1f2a44",
    roughness=0.6,
)
```

### AI Design Generation (`bw.designs.generate` / `wait`)

Generate artwork across all garment pieces from a text prompt (or from a `mural` / `abstract` preset). Generation charges the organization balance and typically takes several minutes on the hosted server:

```python
prompt = next(p.words for p in bw.presets.list(kind="mural"))
run = bw.designs.generate(design.id, prompt)
design = bw.designs.wait(run)  # polls until complete; raises Refused on failure
```

### Custom Garment Builds (`bw.builds`)

Turn your own sewing patterns (DXF or PDF) or 3D garment meshes (GLB or OBJ) into graded, simulated Beforewear garments:

```python
estimate = bw.builds.price(["S", "M", "L"])
print(estimate.said)  # e.g. "About $18.51 for 3 sizes, about 45 min"

build = bw.builds.request(
    "A women's boxy tee, printed all over. Drop shoulder, cropped.",
    pattern=["boxy_tee_S.dxf", "boxy_tee_M.dxf", "boxy_tee_L.dxf"],
    chart="chart.pdf",
)
print(bw.builds.get(build.id).state)  # "requested" -> "running" -> "built"
bw.builds.cancel(build.id)  # before a worker starts, releases the entire cap hold
```

How builds work:

- **Inferred defaults:** Any fields you omit are inferred just as in Studio — garment name from your description, sizes from pattern filenames (e.g. `boxy_tee_XS.dxf`), print technique (`aop` / `dtg`) and fabric from your description, and spending cap from `bw.builds.price(...)`.
- **Budget cap:** The cap (in USD) is held on your organization balance when requested. The build bills for compute and AI work used, stops automatically at the cap, and releases any unused hold.
- **Interactive questions (`state == "asking"`):** When information only the designer can provide is missing (such as size-chart units), the build pauses with zero charges while waiting. Read `build.questions` and resume with `bw.builds.answer(build.id, ["Inches"])`.
- **Missing files (`stage.send` / `build.to_send`):** If an ended build refuses specific sizes due to a missing pattern piece or chart row, `stage.send` names what is needed and `build.to_send` estimates the follow-up cost. Start a follow-up build for those sizes with `bw.builds.send(build.id, pattern="boxy_tee_2XL_sleeve.dxf")`.
- **Visual review:** Completed sizes appear under your garment in Studio for visual approval before entering `bw.garments.list()`.

---

## API Overview

| Namespace | Methods |
| --- | --- |
| `bw.garments` | `list()`, `get(garment_id)` |
| `bw.fabrics` | `list()`, `yours()`, `get(fabric_id)`, `make(based_on, name, colour?, texture?, roughness?, sheen?)` |
| `bw.presets` | `list(kind?)` (`"pattern"`, `"motif"`, `"mural"`, `"abstract"`) |
| `bw.designs` | `list(limit?)`, `get(design_id)`, `create(...)`, `update(...)`, `place(...)`, `remove(design_id, layer)`, `delete(design_id)`, `generate(design_id, prompt)`, `generation(handle, wait_sec?)`, `wait(run, timeout?)`, `export(design_id, to?)` |
| `bw.mockups` | `render(design_id, models?, views?, kind="on_model")` |
| `bw.builds` | `price(sizes)`, `request(words, pattern?, model?, chart?, photos?, ...)`, `get(build_id)`, `list(limit?)`, `fabrics()`, `answer(build_id, answers)`, `send(build_id, pattern?, chart?, sizes?, cap?)`, `cancel(build_id)` |
| `bw.balance` | `get()` |
| `bw` | `ping()`, `call(tool, arguments?)` (low-level escape hatch for any protocol tool) |

All responses are typed Pydantic v2 models (`Garment`, `Fabric`, `Design`, `Build`, `Mockup`, `PrintFiles`, `Balance`, etc.) configured with `extra="allow"` for forward compatibility with new server fields.

---

## Error Handling

All SDK exceptions inherit from `BeforewearError`:

| Exception | Meaning |
| --- | --- |
| `NotAuthorized` | Missing, unknown, revoked, or non-Beforewear token (`HTTP 401`) |
| `Refused` | Request rejected by the server (e.g. unknown garment, invalid area or size); `str(err)` explains why |
| `NotEnoughFunds` | Subclass of `Refused`; organization balance is insufficient (top up in Studio → Account) |

---

## Offline Mode, Examples & Tests

`Client()` with no token routes every call through `beforewear.standin.StandIn` over `httpx.MockTransport`, exercising the full client serialization, Pydantic validation, and error-handling path completely offline with placeholder images and ZIP files.

Run the examples (offline by default, or live with `BEFOREWEAR_TOKEN`; see [`examples/README.md`](examples/README.md) for all six scripts):

```bash
python examples/dress_a_garment.py     # design, place logo & text, render mockups, export ZIP
python examples/batch_colourways.py    # 3-colourway capsule batch with motifs & per-colourway exports
python examples/custom_fabric.py       # inspect drape physics & create a custom-dyed fabric
python examples/build_from_pattern.py  # price, request & cancel a custom garment build
python examples/generate.py            # AI design generation from a mural preset
python examples/error_handling.py      # ping, raw call(), and typed exception handling
```

To run against Beforewear's hosted server:

```bash
BEFOREWEAR_TOKEN=vbl_pat_... python examples/dress_a_garment.py
```

Run the test suite:

```bash
python -m pip install -e ".[dev]"
pytest
```

---

## Documentation

- [`docs/PROTOCOL.md`](docs/PROTOCOL.md) — Complete Beforewear tool, resource, scope, and MCP protocol specification.
- [`examples/README.md`](examples/README.md) — Runnable scripts and environment variables.
- [`CHANGELOG.md`](CHANGELOG.md) — Release history.
- [`CONTRIBUTING.md`](CONTRIBUTING.md) — Development setup and contribution guidelines.
- [`SECURITY.md`](SECURITY.md) — Responsible security vulnerability disclosure.

---

## License & Terms

This SDK is licensed under the **Apache License, Version 2.0** ([`LICENSE`](LICENSE), [`NOTICE`](NOTICE)).
The Apache-2.0 license covers this client library only. Use of Beforewear's hosted servers, garment library, designs, builds, and rendered assets is governed by the [Beforewear Terms of Service](https://beforewear.com/terms).
