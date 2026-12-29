# Examples

Runnable Python scripts demonstrating Beforewear SDK & CLI workflows — from zero-auth image-model grounding to parametric garment forks, declarative drops, vision agents, and CI release merch.

Pass `--offline` to any flagship showcase script (`01`–`05`) — or run the 6 core scripts without `BEFOREWEAR_TOKEN` — to run locally against the built-in `StandIn` mock server with no token or charges. Set `BEFOREWEAR_TOKEN` to a Personal Access Token from [Beforewear Studio](https://beforewear.com) (**Connect**) to run against Beforewear's hosted server.

## Flagship Showcase Workflows

| Script | What it demonstrates | Auth / Hosted cost |
| --- | --- | --- |
| [`01_ground_image_model.py`](01_ground_image_model.py) | Uses `Client.open()` (zero auth) to search real garments (`garments.find`), preserve requested colour for dyed blanks, save front/back on-model reference JPEGs (`garments.reference`), and write a JSON manifest + `.prompt_block()` for FLUX, Gemini, or OpenAI Image. Pass `--offline` for mock mode. | **No token** / Free |
| [`02_fork_garment_fit.py`](02_fork_garment_fit.py) | "A PR for clothes": lists modifiable garments (`builds.starts`), inspects measurement handles (`builds.handles`), estimates cost (`builds.price`), and requests a `quality="draft"` parametric fork (`start="library"`, quarter-zip, no pocket, `-2 cm` sleeves) with a deterministic `idempotency_key` and `max_spend`. Live runs stay dry-run unless `--confirm` is passed. | PAT / Free in dry-run; cap held with `--confirm` |
| [`03_drop_from_yaml.py`](03_drop_from_yaml.py) | Builds an entire multi-SKU capsule drop from [`drop_manifest.json`](drop_manifest.json) (JSON or YAML), surfaces `Design.note` placement feedback, retries `RateLimited` across create/place/render/export, and saves mockups (`to=`) + collision-free ZIPs into per-SKU folders. | PAT / Free |
| [`04_vision_design_agent.py`](04_vision_design_agent.py) | Self-critiquing vision design agent: places a chest graphic intentionally low, renders an on-model photo, critiques it with Claude Vision (`ANTHROPIC_API_KEY`) or a deterministic offline critic, adjusts the layer in place, and re-renders a before/after series. | PAT / Free (+ optional Anthropic API) |
| [`05_wear_your_github.py`](05_wear_your_github.py) | Pure-stdlib 52×7 commit-grid PNG generator (seeded by handle or loaded from real counts via `--activity-json`) placed on a real sewn hoodie, rendered on-model, and exported as 150 dpi piece print files. Paired with self-contained [`release_merch_action.yml`](release_merch_action.yml) for automated GitHub Release merch. | PAT / Free |

## Core Reference Examples

| Script | What it demonstrates | Auth / Hosted cost |
| --- | --- | --- |
| [`dress_a_garment.py`](dress_a_garment.py) | Fetches the AOP Hoodie (`vb-py-aop-hood`), creates a navy size-L design, places `logo.png` on the front and rotated lettering on the left sleeve, repositions the lettering, renders front/back on-model mockups, and exports print-ready piece PNGs in a ZIP archive. | PAT / Free |
| [`batch_colourways.py`](batch_colourways.py) | Batch-creates a 3-colourway capsule collection with logo artwork, motif presets, and colour-matched sleeve lettering; renders mockups and exports print-ready ZIPs into per-colourway subfolders using `to=`. | PAT / Free |
| [`custom_fabric.py`](custom_fabric.py) | Lists library fabrics, inspects full drape physics & visual relief (`fabrics.get`), derives a custom-dyed fabric (`fabrics.make`), and lists organization fabrics (`fabrics.yours`). | PAT / Free |
| [`build_from_pattern.py`](build_from_pattern.py) | Estimates build price & cap (`builds.price`), lists buildable fabric IDs, requests a custom garment build from DXF pattern files (`builds.request`), checks `builds.get`, and cancels cleanly before start (`builds.cancel`). Live runs stay dry-run unless `--confirm`, `--words`, and `--pattern` are passed. | PAT / Free in dry-run; cap held with `--confirm` |
| [`generate.py`](generate.py) | Reads a mural preset prompt, runs the AI design generator (`designs.generate` + `designs.wait`), and renders front/back/side on-model mockups. | PAT / Charges balance for 1 generated design |
| [`error_handling.py`](error_handling.py) | Demonstrates `ping()`, raw `bw.call(...)`, Open Garment Door auth boundaries, and deterministic offline tests for `NotAuthorized`, `Refused`, `NotEnoughFunds`, and `RateLimited`. | Offline mock / Free |

## Zero-Auth CLI

```bash
beforewear find "heavyweight black hoodie"
beforewear look "heavyweight black hoodie" --views front back --out examples/output/cli
beforewear reference "heavyweight black hoodie" --size L --out examples/output/cli

# Offline smoke test with no network:
beforewear --offline look "heavyweight black hoodie"
```

## Running the Scripts

```bash
# Offline (against built-in StandIn mock server)
python examples/01_ground_image_model.py --offline "heavyweight black hoodie"
python examples/02_fork_garment_fit.py --offline
python examples/03_drop_from_yaml.py --offline
python examples/04_vision_design_agent.py --offline
python examples/05_wear_your_github.py --offline --user octocat
python examples/dress_a_garment.py
python examples/batch_colourways.py
python examples/custom_fabric.py
python examples/build_from_pattern.py
python examples/generate.py
python examples/error_handling.py

# Live — zero-account Open Garment Door (no token needed!)
python examples/01_ground_image_model.py "heavyweight black hoodie"

# Live — authenticated against https://mcp.beforewear.com/
BEFOREWEAR_TOKEN=vbl_pat_... python examples/02_fork_garment_fit.py      # dry-run inspect + price
BEFOREWEAR_TOKEN=vbl_pat_... python examples/03_drop_from_yaml.py
BEFOREWEAR_TOKEN=vbl_pat_... python examples/05_wear_your_github.py --user octocat
BEFOREWEAR_TOKEN=vbl_pat_... python examples/dress_a_garment.py
```

Environment variables supported by the example scripts:

- `BEFOREWEAR_TOKEN` — Personal Access Token (`vbl_pat_...`). Showcase scripts `02`–`05` require `BEFOREWEAR_TOKEN` unless `--offline` is passed; core scripts fall back to `Client.offline()` when unset; `01_ground_image_model.py` uses `Client.open()` unless `--offline` is passed.
- `BEFOREWEAR_URL` — Optional server URL override (defaults to `https://mcp.beforewear.com/`).
- `ANTHROPIC_API_KEY` — Optional; enables live Claude Vision critique in `04_vision_design_agent.py` (`ANTHROPIC_MODEL` defaults to `claude-sonnet-5-6`).

Rendered mockups and exported print-file ZIPs are written to `examples/output/`.
