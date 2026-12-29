# Beforewear Protocol Specification

Beforewear exposes one shared tool protocol across three surfaces:

1. **Beforewear Studio** — the web application at [beforewear.com](https://beforewear.com).
2. **Hosted MCP Server** — JSON-RPC over HTTP/SSE at `https://mcp.beforewear.com/` (unauthenticated **Open Garment Door** for discovery/reference tools, or authenticated via Personal Access Token; `https://mcp.beforewear.com/mcp/` prompts MCP assistants to sign in via OAuth on connect).
3. **Python SDK & CLI** — typed wrapper (`beforewear.Client`, `Client.open()`, `Client.offline()`) and `beforewear` CLI in this repository.

Every authenticated call acts on behalf of the single Beforewear organization that owns the token.

> **Assistant-only MCP display tools (not wrapped in the Python SDK):**
> - `design.show(design_id)` and `garment.show(garment_id, size)` return a compact summary plus a Beforewear Studio link for chat hosts. (They do not return signed 3D viewer asset URLs.)

---

## Resources

| Resource | Description | Identifier |
| --- | --- | --- |
| **Garment** | A simulated garment with graded, checked sizes and named print areas. Includes Beforewear library garments and custom garments created by your builds. | Key string (e.g. `vb-py-aop-hood`) |
| **Fabric** | A library textile with fibre composition, construction, weight (GSM), yarn, finish, drape physics, visual texture, sewing profile, Studio swatch image (40 cm draped square, requires Studio sign-in), and garments made in it. Custom fabrics (`fabric.make`) inherit drape from a buildable library fabric with your own name, colour, and finish. | ID string (e.g. `cotton_jersey_combed_142`; custom fabrics use `own-` + 10 hex digits; referenced via a garment's `fabric_page`) |
| **Design** | A design on one garment at one size: base colour, optional dyed-to-order rib colours (`pieces`), and ordered print layers. Opens directly in Studio via `url`. | UUID |
| **Layer** | A single layer on a design: `print` (full-garment pattern preset), `artwork` (uploaded image), `motif` (preset graphic), `lettering` (text), or `generated` (AI design generator output). | Short ID (e.g. `l3`) |
| **Preset** | Ready-made assets: `pattern` and `motif` apply directly at no charge; `mural` and `abstract` provide prompts for `design.generate`. | UUID |
| **Mockup** | Rendered on-model preview JPEGs (`on_model`, up to 800 px wide) using the garment's models (male for men's, female for women's, both for unisex). Returned inline; not persisted server-side. | Ephemeral (returned in tool response) |
| **Print files** | Print-ready PNG per garment piece at 150 dpi packaged in a ZIP archive with a `README.txt` (read the included README for production notes and seam/bleed guidance). | Temporary download URL (valid 1 hour) |
| **Balance** | Organization USD balance and recent transaction history. | One per organization |
| **Build** | An asynchronous custom-garment build job from your sewing patterns, 3D model, or a forked library/own drafted garment (`start="library"`), bounded by a spending cap and producing a custom garment in your organization. | UUID |

### Print Areas & Layer Coordinates

Print areas use human-readable names such as `front`, `back`, `left sleeve` (wearer's left), `right hood`, and `pocket`. Each `Design.areas` entry lists the valid area names and physical dimensions in centimetres (`width_cm`, `height_cm`).

Layer placement uses normalized coordinates for the layer's center relative to the area (`x` from left as viewed, `y` from top) and physical width in centimetres (`width_cm`). When the server clamps or adjusts a placement, it reports the adjustment in `Design.note`.

---

## Open Garment Door Tools (No Account Required)

Calling `https://mcp.beforewear.com/` **without** an `Authorization` header enables three read-only visitor tools (subject to daily visitor rate limits; calling any account tool without auth returns HTTP `401` with JSON-RPC error code `-32001`). Wrapped in the Python SDK via `Client.open()` and exposed via the `beforewear` CLI.

| Tool | Description | Cost |
| --- | --- | --- |
| `garment.find(words?, kind?, person?, colour?, weight?)` | Searches real library garments in plain words and returns up to four matches with sizes, colours, fabrics, weights, preview pictures, and Beforewear garment pages. | Free (no auth) |
| `garment.look(garment_id, views?, colour?, size?, design?, person?)` | Renders a library garment worn by Beforewear's model (`views`: `front`, `side`, `back`, `torso`) and returns inline preview JPEGs (up to 800 px wide) plus structured metadata and licence terms. | Free (no auth) |
| `garment.reference(garment_id, colour?, size?, design?)` | Returns front and back on-model preview JPEGs (up to 800 px wide) alongside `facts`, `must_stay` construction rules, and `may_change` fields so image and video generators stay faithful to the physical garment. | Free (no auth) |

---

## Core Authenticated Tools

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
| `design.place(design_id, area, artwork \| text \| preset_id, width_cm?, x?, y?, rotate?, colour?, name?)` | Adds a layer to `area`: an `artwork` image (attached file, HTTPS URL, or `data:` URL; Python SDK also accepts raw `bytes` or PIL Images up to 20 MB), `text` lettering, or a `motif` preset. Clamped to printable bounds. | Free |
| `design.place(design_id, layer_id, ...)` | Moves, resizes, rotates, or recolours an existing layer, or updates lettering text. | Free |
| `design.remove(design_id, layer_id)` | Removes a layer from the design. | Free |
| `design.delete(design_id)` | Deletes the design. | Free |
| `design.generate(design_id, prompt)` | Runs the AI design generator from text `prompt` onto the design's pieces (or revises an existing generated design). The `generated` layer sits beneath uploaded artwork, motifs, and lettering. Asynchronous; typically takes several minutes. | Per-generation price from balance |
| `design.get_generation(handle, wait_sec?)` | Polls a generation run (long-polling up to 50 s); returns the updated `Design` with its `generated` layer once complete. | Free |
| `design.export(design_id, format="print_files")` | Generates print-ready piece PNGs (150 dpi) in a ZIP archive behind a 1-hour download URL. Requires `design:read`. | Free |
| `mockup.render(design_id, kind="on_model", models?, views?)` | Renders on-model preview JPEGs (up to 800 px wide) inline in the response. Supported `views`: `front`, `side`, `back`, `torso`. | Free |
| `design.show(design_id)` | Assistant-only (MCP): returns a compact summary and Studio link for the design. Not wrapped in the Python SDK. | Free |
| `garment.show(garment_id, size)` | Assistant-only (MCP): returns a compact summary and Studio link for a built garment size. Not wrapped in the Python SDK. | Free |
| `balance.get` | Returns the organization balance (in cents, USD) and recent ledger entries. | Free |
| `ping` | Connectivity and auth health check. | Free |

---

## Custom & Parametric Garment Build Tools

Custom garments are built asynchronously via `build.request` (matching Studio's **New garment** flow). Files can be supplied as HTTPS URLs (up to 100 MB) or inline `data:` URLs (up to 30 MB).

| Tool | Description | Cost |
| --- | --- | --- |
| `build.price(sizes)` | Estimates cost, duration (`said`, e.g. `"About $37.02 for 6 sizes, about 1 h 30 min"`), default spending cap (`cap_dollars`), and current organization balance. | Free |
| `build.handles(garment, size)` | Returns editable parametric measurement handles (`name`, `label`, `cm`, `hard`/`soft` bounds, `range`, coupled `moves`, plain-English `said`) and per-build/per-size estimate rates for a drafted library or own garment size. | Free |
| `build.request(words, pattern?, model?, files?, name?, sizes?, technique?, fabric?, colour?, rib?, cap_dollars?, computer?, start?, start_from?, changes?, quality?, idempotency_key?)` | Queues a custom garment build from sewing patterns (`start="pattern"`, DXF or PDF), a 3D mesh (`start="model"`, GLB or OBJ), or a forked drafted garment (`start="library"`, `start_from=<key>`, optional `changes` dict with `options`, `zip_length_cm`, `cut_as`, and `measures` entries supporting `by_cm`, `by_in`, `cm`, `in`, `at`, `sizes`, `why`). Set `quality="draft"` for a faster coarse-mesh preview (promotable later via `build.promote`). `technique` is `aop` or `dtg`; `fabric` accepts any `buildable` fabric ID; `computer` defaults to `a10g`. | Cap held; billed for compute & AI work used |
| `build.get(build_id)` | Returns current build state (`requested`, `running`, `asking`, `built`, `refused`, `failed`, `stopped`, `cancelled`), human-readable `changes` (`list[str]`), per-size progress (`stages`), recent worker log lines (`feed`), pending `questions`, spending cap/hold/charges, ETA/projection (`estimate_cents`, `projected_cents`, `to_go_seconds`), follow-up metadata (`to_send`, `to_build_again`, `to_promote`, `follows`, `followed_by`), and garment status. | Free |
| `build.list(limit?)` | Lists your organization's builds (latest first) alongside currently buildable `fabrics` IDs and modifiable `starts` (exposed in Python as `builds.fabrics()` and `builds.starts()`). | Free |
| `build.answer(build_id, answers, idempotency_key?)` | Submits user answers to pending `questions` (one string per question in order, max 500 chars each) and re-queues the build. | Free while waiting; billed once at build completion |
| `build.send(build_id, pattern?, files?, sizes?, cap_dollars?, idempotency_key?)` | Starts a follow-up build for sizes refused in an ended build due to missing files (`to_send`), combining the original files with newly supplied ones. Returns the new `Build` (`follows` references the prior build). A build may be followed once. | New cap held; billed for the follow-up build only |
| `build.again(build_id, cap_dollars?, idempotency_key?)` | Rebuilds the unfinished sizes of a stopped or capped build (`to_build_again`), preserving already-finished sizes. | New cap held; billed for remaining sizes only |
| `build.promote(build_id, sizes?, cap_dollars?, computer?, idempotency_key?)` | Promotes a finished `quality="draft"` preview build (`to_promote`) to full production mesh resolution. | New cap held; billed for production build |
| `build.cancel(build_id)` | Cancels a build: if still `requested`, ends immediately and releases the full cap hold; if `running`, stops at the worker's next checkpoint; if `asking`, ends immediately. | Billed only for work already used |

### Build Defaults, Idempotency & Spending Caps

Omitted parameters in `build.request` are inferred as in Studio:

- **Name:** derived from the opening phrase of `words`.
- **Sizes:** parsed from pattern filenames (e.g. `tee_XS.dxf` → `XS`).
- **Technique & fabric:** inferred from `words` (defaults to `aop` and the default buildable fabric).
- **Cap (`cap_dollars`):** defaults to `1.5×` the `build.price` estimate rounded up to the nearest `$10`.
- **Idempotency (`idempotency_key`):** Supported on `build.request`, `build.answer`, `build.send`, `build.again`, and `build.promote`. Send the same key when retrying the exact same build call so replays return the cached result without duplicate cap holds (reusing a key with different arguments is refused).

### Interactive Questions (`state == "asking"`)

When a garment specification requires human input (such as unspecified size-chart units or a missing size row), the build pauses in state `asking` with zero charges accruing. Present each item in `build.questions` (including `question`, `detail`, `sizes`, and optional `answers` choices) to the user and submit their exact responses via `build.answer`. If unanswered for 7 days, the build stops and bills only for work already performed.

### Refused, Stopped & Draft Follow-Ups (`send`, `again`, `promote`)

- **Refused sizes (`to_send` → `build.send`):** When individual sizes fail due to a missing pattern piece or chart row, supply the missing file via `build.send` without disturbing completed sizes.
- **Capped/stopped builds (`to_build_again` → `build.again`):** Resume only the unfinished sizes of an interrupted or cap-stopped build.
- **Draft previews (`to_promote` → `build.promote`):** Review a coarse `quality="draft"` build first, then promote chosen sizes to full production resolution.

### Billing & Visual Approval

- **Stopped at cap:** charged the cap.
- **Cancelled:** charged only for compute/AI work used (zero if cancelled while `requested`).
- **Refused or failed:** charged nothing.
- **Approval:** Completed sizes are attached to your garment and wait for human visual review on the garment's **Make** tab in Studio (no API tool approves looks). Once a size is approved, the garment appears in `garment.list` and can be used with `design.create`.

---

## Scopes

| Scope | Grants |
| --- | --- |
| `garment:read` | Reading garments, fabrics, handles, and builds |
| `design:read` | Reading designs, presets, and exporting print files (`design.export`) |
| `design:write` | Creating, editing, deleting, and generating designs |
| `mockup:write` | Rendering on-model mockups |
| `balance:read` | Reading organization balance and ledger entries |
| `build:write` | Requesting/managing builds (which hold balance caps) and creating custom fabrics |

Personal access tokens created in Studio (**Connect**) hold all six scopes; OAuth assistant tokens hold only the scopes granted by the user.

---

## Errors & Rate Limits

Server refusals return a plain-English explanation, optionally prefixed with a structured code (`not_found`, `invalid_argument`, `missing_scope`, `forbidden`, `plan_required`, `rate_limited`, `budget_exceeded`, `insufficient_credits`, `upstream_failed`) and/or HTTP status (`401`, `429`) with `Retry-After`. The Python SDK maps these to typed exceptions inheriting from `BeforewearError`:

- `NotAuthorized` — missing, malformed, unknown, revoked, or insufficient token (`HTTP 401`, `-32001`, `missing_scope`, `forbidden`, or `mcp/www_authenticate` without `Retry-After`).
- `Refused` — tool call rejected by the server (`str(err)` contains the server message; `err.code` carries the structured code when present).
- `NotEnoughFunds` — subclass of `Refused` raised when the organization balance cannot cover the operation (`budget_exceeded`, `insufficient_credits`, or balance insufficiency message; add funds in Studio → Account).
- `RateLimited` — subclass of `Refused` raised on `HTTP 429`, visitor daily limits (`Retry-After`), or `rate_limited` refusals (`err.retry_after` exposes the server's `Retry-After` seconds when provided).
- `TransportError` — network, TLS, timeout, or unexpected HTTP status errors.
- `ProtocolError` — malformed JSON/SSE framing, unsafe server filename, or schema mismatch.
