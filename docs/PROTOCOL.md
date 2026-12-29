# Beforewear Protocol Specification

Beforewear exposes one shared tool protocol across three surfaces:

1. **Beforewear Studio** — the web application at [beforewear.com](https://beforewear.com).
2. **Hosted MCP Server** — JSON-RPC over HTTP/SSE at `https://mcp.beforewear.com/` (for scripts using a personal access token, or assistants using OAuth; `https://mcp.beforewear.com/mcp/` prompts assistants to sign in on connect).
3. **Python SDK** — typed wrapper (`Client(token=...)`) in this repository.

Every authenticated call acts on behalf of the single Beforewear organization that owns the token.

> **Assistant-only MCP tools (not wrapped in the Python SDK):**
> - **Unauthenticated discovery tools** (rate-limited daily): `garment.find`, `garment.look`, and `garment.reference` let AI assistants search library garments, view them on Beforewear models, and fetch visual references without a token.
> - **Interactive 3D MCP Apps tools**: `design.show(design_id)` and `garment.show(garment_id, size)` return a compact summary plus a Studio link and signed 1-hour 3D viewer asset URLs in `_meta["beforewear/view"]` for MCP hosts that render interactive widgets.

---

## Resources

| Resource | Description | Identifier |
| --- | --- | --- |
| **Garment** | A simulated garment with graded, checked sizes and named print areas. Includes Beforewear library garments and custom garments created by your builds. | Key string (e.g. `vb-py-aop-hood`) |
| **Fabric** | A library textile with fibre composition, construction, weight (GSM), yarn, finish, drape physics, visual texture, sewing profile, Studio swatch image (40 cm draped square, requires Studio sign-in), and garments made in it. Custom fabrics (`fabric.make`) inherit drape from a buildable library fabric with your own name, colour, and finish. | ID string (e.g. `cotton_jersey_combed_142`; custom fabrics use `own-` + 10 hex digits; referenced via a garment's `fabric_page`) |
| **Design** | A design on one garment at one size: base colour, optional dyed-to-order rib colours (`pieces`), and ordered print layers. Opens directly in Studio via `url`. | UUID |
| **Layer** | A single layer on a design: `print` (full-garment pattern preset), `artwork` (uploaded image), `motif` (preset graphic), `lettering` (text), or `generated` (AI design generator output). | Short ID (e.g. `l3`) |
| **Preset** | Ready-made assets: `pattern` and `motif` apply directly at no charge; `mural` and `abstract` provide prompts for `design.generate`. | UUID |
| **Mockup** | Rendered on-model images (`on_model`) using the garment's models (male for men's, female for women's, both for unisex). Returned inline; not persisted server-side. | Ephemeral (returned in tool response) |
| **Print files** | Production-ready PNG per garment piece at 150 dpi packaged in a ZIP archive with a `README.txt`. | Temporary download URL (valid 1 hour) |
| **Balance** | Organization USD balance and recent transaction history. | One per organization |
| **Build** | An asynchronous custom-garment build job from your sewing patterns or 3D model, bounded by a spending cap and producing a custom garment in your organization. | UUID |

### Print Areas & Layer Coordinates

Print areas use human-readable names such as `front`, `back`, `left sleeve` (wearer's left), `right hood`, and `pocket`. Each `Design.areas` entry lists the valid area names and physical dimensions in centimetres (`width_cm`, `height_cm`).

Layer placement uses normalized coordinates for the layer's center relative to the area (`x` from left as viewed, `y` from top) and physical width in centimetres (`width_cm`).

---

## Core Tools

| Tool | Description | Cost |
| --- | --- | --- |
| `garment.list` | Lists garments available to design on: your organization's custom garments first (`own`, showing sizes whose look you approved), followed by Beforewear library garments, with sizes and available models. | Free |
| `garment.get(garment_id)` | Returns full details for one garment (custom or library), including per-size build, QA check, fit, and state metadata. | Free |
| `fabric.list` | Lists library fabrics (cards with Studio swatch URLs, visible garment counts, and `buildable` flag; rib fabrics are trim bands only and never buildable as body fabric) plus your custom fabrics in `yours` (with `based_on` reference, colour, and no swatch URL). | Free |
| `fabric.get(fabric_id)` | Returns the full fabric page: card fields, `structure`, `yarn`, `finish`, `sewn` (sewing profile ID & name), `drape`, `look`, and IDs of visible garments made in it. Profile pages (`profile=true`) list library fabrics sewn with that profile; custom fabrics also include `own_look` (`texture`, `roughness`, `sheen`). | Free |
| `fabric.make(based_on, name, colour?, texture?, roughness?, sheen?)` | Creates a custom fabric derived from a `buildable` library fabric, inheriting its simulation drape while setting your own `name`, optional `colour` (`#rrggbb`; undyed if omitted), and visual overrides (`texture` in `0.5`–`2.0`× relief scale, `roughness` in `0.05`–`1.0`, `sheen` in `0.0`–`1.0`). DTG builds using it default to its colour unless overridden. Requires `build:write`. | Free |
| `preset.list(kind?)` | Lists presets, optionally filtered by `kind`: `pattern` (with repeat cm & default background), `motif` (with width cm), `mural`, or `abstract` (prompt text for `design.generate`). | Free |
| `design.list(limit?)` | Lists your designs ordered most-recently-saved first (summary fields without `layers` or `areas`). | Free |
| `design.get(design_id)` | Returns a single design with its base colour, rib colours (`pieces`), `layers`, `areas`, and Studio `url`. | Free |
| `design.create(garment_id, size, name, base_colour?, preset_id?, rib?)` | Creates a design. A `pattern` preset prints over the full garment on its default background unless `base_colour` is supplied. On dyed-to-order garments, `rib` sets collar/cuffs/hem band colour (`#rrggbb`, colour name, or `"same"` to reset); blank and all-over-print (`aop`) garments do not accept `rib`. | Free |
| `design.update(design_id, name?, base_colour?, preset_id?, rib?)` | Updates a design's name, base colour, rib colour, or full-garment pattern preset. | Free |
| `design.place(design_id, area, artwork \| text \| preset_id, width_cm?, x?, y?, rotate?, colour?, name?)` | Adds a layer to `area`: an `artwork` image (attached file, HTTPS URL, or `data:` URL), `text` lettering, or a `motif` preset. Clamped to printable bounds. | Free |
| `design.place(design_id, layer_id, ...)` | Moves, resizes, rotates, or recolours an existing layer, or updates lettering text. | Free |
| `design.remove(design_id, layer_id)` | Removes a layer from the design. | Free |
| `design.delete(design_id)` | Deletes the design. | Free |
| `design.generate(design_id, prompt)` | Runs the AI design generator from text `prompt` onto the design's pieces (or revises an existing generated design). Asynchronous; typically takes several minutes. | Per-generation price from balance |
| `design.get_generation(handle, wait_sec?)` | Polls a generation run (long-polling up to 50 s); returns the updated `Design` with its `generated` layer once complete. | Free |
| `design.export(design_id, format="print_files")` | Generates print-ready piece PNGs (150 dpi) in a ZIP archive behind a 1-hour download URL. | Free |
| `mockup.render(design_id, kind="on_model", models?, views?)` | Renders on-model mockup JPEGs inline in the response. Supported `views`: `front`, `side`, `back`, `torso`. | Free |
| `design.show(design_id)` | Assistant-only (MCP Apps): renders the design in 3D via Studio's viewer widget, or returns the Studio link. Not wrapped in the Python SDK. | Free |
| `garment.show(garment_id, size)` | Assistant-only (MCP Apps): renders a built garment size in 3D with per-piece colours. Not wrapped in the Python SDK. | Free |
| `balance.get` | Returns the organization balance (in cents, USD) and recent ledger entries. | Free |
| `ping` | Connectivity and auth health check. | Free |

---

## Custom Garment Build Tools

Custom garments are built asynchronously via `build.request` (matching Studio's **New garment** flow). Files can be supplied as HTTPS URLs (up to 100 MB) or inline `data:` URLs (up to 30 MB).

| Tool | Description | Cost |
| --- | --- | --- |
| `build.price(sizes)` | Estimates cost, duration (`said`, e.g. `"About $37.02 for 6 sizes, about 1 h 30 min"`), default spending cap (`cap_dollars`), and current organization balance. | Free |
| `build.request(words, pattern?, model?, files?, name?, sizes?, technique?, fabric?, colour?, rib?, cap_dollars?, computer?, start?)` | Queues a custom garment build from sewing patterns (`start="pattern"`, DXF or PDF) or a 3D mesh (`start="model"`, GLB or OBJ), with optional size charts and reference photos. `technique` is `aop` or `dtg`. `fabric` accepts any `buildable` fabric ID (legacy sewing-profile IDs are also accepted). For `dtg` garments, `colour` sets dyed garment colour and `rib` sets collar/cuff/hem colour (`#rrggbb` or `{"name", "hex"}`). `computer` defaults to `a10g`. | Cap held; billed for compute & AI work used |
| `build.get(build_id)` | Returns current build state (`requested`, `running`, `asking`, `built`, `refused`, `failed`, `stopped`, `cancelled`), per-size progress (`stages`), recent worker log lines (`feed`), pending `questions`, spending cap/hold/charges, follow-up metadata (`to_send`, `follows`, `followed_by`), and garment status. | Free |
| `build.list(limit?)` | Lists your organization's builds (latest first) alongside currently buildable `fabrics` IDs. | Free |
| `build.answer(build_id, answers)` | Submits user answers to pending `questions` (one string per question in order, max 500 chars each) and re-queues the build. | Free while waiting; billed once at build completion |
| `build.send(build_id, pattern?, files?, sizes?, cap_dollars?)` | Starts a follow-up build for sizes refused in an ended build due to missing files (`to_send`), combining the original files with newly supplied ones. Returns the new `Build` (`follows` references the prior build). A build may be followed once. | New cap held; billed for the follow-up build only |
| `build.cancel(build_id)` | Cancels a build: if still `requested`, ends immediately and releases the full cap hold; if `running`, stops at the worker's next checkpoint; if `asking`, ends immediately. | Billed only for work already used |

### Build Defaults & Spending Caps

Omitted parameters in `build.request` are inferred as in Studio:

- **Name:** derived from the opening phrase of `words`.
- **Sizes:** parsed from pattern filenames (e.g. `tee_XS.dxf` → `XS`).
- **Technique & fabric:** inferred from `words` (defaults to `aop` and the default buildable fabric).
- **Cap (`cap_dollars`):** defaults to `1.5×` the `build.price` estimate rounded up to the nearest `$10`.

### Interactive Questions (`state == "asking"`)

When a garment specification requires human input (such as unspecified size-chart units or a missing size row), the build pauses in state `asking` with zero charges accruing. Present each item in `build.questions` (including `question`, `detail`, `sizes`, and optional `answers` choices) to the user and submit their exact responses via `build.answer`. If unanswered for 7 days, the build stops and bills only for work already performed.

### Refused Sizes & Follow-Up Builds (`build.send`)

If individual sizes cannot be built from the supplied files, those stages end as `refused` and name the missing item in `stage.send`. Once the build ends, `build.to_send` summarizes the refused sizes, estimated cost, and default cap. Supplying the missing file via `build.send` launches a follow-up build for those sizes without disturbing sizes already completed by the prior build.

### Billing & Visual Approval

- **Stopped at cap:** charged the cap.
- **Cancelled:** charged only for compute/AI work used (zero if cancelled while `requested`).
- **Refused or failed:** charged nothing.
- **Approval:** Completed sizes are attached to your garment and wait for human visual review on the garment's **Make** tab in Studio (no API tool approves looks). Once a size is approved, the garment appears in `garment.list` and can be used with `design.create`.

---

## Scopes

| Scope | Grants |
| --- | --- |
| `garment:read` | Reading garments, fabrics, and builds |
| `design:read` | Reading designs and presets |
| `design:write` | Creating, editing, deleting, exporting, and generating designs |
| `mockup:write` | Rendering on-model mockups |
| `balance:read` | Reading organization balance and ledger entries |
| `build:write` | Requesting/managing builds (which hold balance caps) and creating custom fabrics |

Personal access tokens created in Studio (**Connect**) hold all six scopes; OAuth assistant tokens hold only the scopes granted by the user.

---

## Errors

Server refusals return a plain-English sentence explaining the cause (e.g. unknown garment ID, unbuilt size, invalid area name, insufficient balance). The Python SDK maps these to typed exceptions:

- `NotAuthorized` — missing, unknown, revoked, or invalid token (`HTTP 401`).
- `Refused` — tool call rejected by the server (`str(err)` contains the server message).
- `NotEnoughFunds` — subclass of `Refused` raised when the organization balance cannot cover the operation (add funds in Studio → Account).
