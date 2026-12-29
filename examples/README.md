# Examples

Runnable Python scripts demonstrating common Beforewear SDK workflows.

Each script runs **offline** by default against the built-in `StandIn` mock server (no token required, no charges). Set `BEFOREWEAR_TOKEN` to a Personal Access Token from [Beforewear Studio](https://beforewear.com) (**Connect**) to run against Beforewear's hosted server.

| Script | What it demonstrates | Hosted cost |
| --- | --- | --- |
| [`dress_a_garment.py`](dress_a_garment.py) | Fetches the AOP Hoodie (`vb-py-aop-hood`), creates a navy size-L design, places `logo.png` on the front and rotated lettering on the left sleeve, repositions the lettering, renders front/back on-model mockups, and exports print-ready piece PNGs in a ZIP archive. | Free |
| [`batch_colourways.py`](batch_colourways.py) | Batch-creates a 3-colourway capsule collection with logo artwork, motif presets, and colour-matched sleeve lettering; renders mockups and exports print-ready ZIPs into per-colourway subfolders. | Free |
| [`custom_fabric.py`](custom_fabric.py) | Lists library fabrics, inspects full drape physics & visual relief (`fabrics.get`), derives a custom-dyed fabric (`fabrics.make`), and lists organization fabrics (`fabrics.yours`). | Free |
| [`build_from_pattern.py`](build_from_pattern.py) | Estimates build price & cap (`builds.price`), lists buildable fabric IDs, requests a custom garment build from DXF pattern files (`builds.request`), checks `builds.get`, and cancels cleanly before start (`builds.cancel`). Live runs stay dry-run unless `--confirm` is passed. | Free in dry-run; cap held with `--confirm` |
| [`generate.py`](generate.py) | Reads a mural preset prompt, runs the AI design generator (`designs.generate` + `designs.wait`), and renders front/back/side on-model mockups. | Charges organization balance for 1 generated design |
| [`error_handling.py`](error_handling.py) | Shows `ping()`, raw `bw.call(...)`, and deterministic offline tests for `NotAuthorized`, `Refused`, and `NotEnoughFunds` using `StandIn` + `httpx.MockTransport`. | Free (offline mock) |

## Running

```bash
# Offline (against StandIn mock server)
python examples/dress_a_garment.py
python examples/batch_colourways.py
python examples/custom_fabric.py
python examples/build_from_pattern.py
python examples/generate.py
python examples/error_handling.py

# Live (against https://mcp.beforewear.com/)
BEFOREWEAR_TOKEN=vbl_pat_... python examples/dress_a_garment.py
BEFOREWEAR_TOKEN=vbl_pat_... python examples/batch_colourways.py
BEFOREWEAR_TOKEN=vbl_pat_... python examples/custom_fabric.py
BEFOREWEAR_TOKEN=vbl_pat_... python examples/build_from_pattern.py   # dry-run price check
BEFOREWEAR_TOKEN=vbl_pat_... python examples/generate.py             # charges balance
```

Environment variables supported by the example scripts:

- `BEFOREWEAR_TOKEN` — Personal Access Token (`vbl_pat_...`). When unset, scripts run offline.
- `BEFOREWEAR_URL` — Optional server URL override (defaults to `https://mcp.beforewear.com/`).

Rendered mockups and exported print-file ZIPs are written to `examples/output/`.
