# Changelog

All notable changes to the Beforewear Python SDK are documented in this file.

The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [0.2.0] - 2026-12-29

Initial public release of the **Beforewear Python SDK & CLI** (`beforewear`),
published by Algorithmic Labs, LLC (Beforewear).

### Added

- **Three explicit client modes** (`beforewear.Client`):
  - `Client("vbl_pat_...")` or `Client()` (reads `BEFOREWEAR_TOKEN`, raising
    `NotAuthorized` if unset) for authenticated calls to `https://mcp.beforewear.com/`.
  - `Client.open()` for zero-account access to Beforewear's Open Garment Door
    (`garments.find`, `garments.look`, `garments.reference`).
  - `Client.offline()` for deterministic local tests and examples against the
    built-in in-memory `beforewear.standin.StandIn` server.
- **Zero-account CLI (`beforewear`)** with `find`, `look`, and `reference`
  subcommands (`--offline`, `--json`, `--out`, `--url`, `--version`) for
  instant `uvx beforewear look "heavyweight black hoodie"` usage.
- **Parametric & draft garment builds (`bw.builds`)**:
  - `starts()`, `handles(garment, size)`, `request(..., start="library", start_from=..., changes=..., quality="draft"|"final", idempotency_key=...)`,
    `again(...)`, `promote(...)`, and `wait(build, stop_on_asking=True, on_update=...)`.
  - Optional per-call client-side `Client(max_spend=...)` USD cap guard and
    `idempotency_key` support on idempotent build mutations (`request`,
    `answer`, `send`, `again`, `promote`).
- **Resource namespaces & ergonomic file handling**:
  - `garments` (`find`, `look`, `reference`, `list`, `get`) + `GarmentReference.prompt_block()`.
  - `fabrics` (`list`, `yours`, `get`, `make`).
  - `presets` (`list`).
  - `designs` (`list`, `get`, `create`, `update`, `place`, `remove`, `delete`,
    `generate`, `generation`, `wait`, `export`) — `place()` accepts file paths,
    `bytes`, PIL Images, and `https://`/`data:` URLs (up to 20 MB); `export()`
    writes collision-free ZIP filenames or explicit `.zip` destinations atomically.
  - `mockups` (`render(..., to=...)`).
  - `balance` (`get`), plus `ping()`, `call()`, context manager (`with Client(...) as bw:`),
    `close()`, configurable `timeout`, and `User-Agent: beforewear-python/0.2.0`.
- **Typed exception hierarchy & security hardening**:
  - `BeforewearError`, `NotAuthorized`, `Refused(code=...)`, `NotEnoughFunds`,
    `RateLimited(retry_after=..., code=...)`, `TransportError`, `ProtocolError`.
  - Token whitespace/control-character sanitization & Bearer redaction, HTTPS-only
    remote endpoints, strict CR/LF multi-line SSE framing, JSON-RPC reply ID
    verification, server filename path-traversal guards, `file://` restricted to
    `Client.offline()`, plain `http://` link refusal, and 30 MB inline build-file
    validation.
- **Flagship showcase examples, GitHub Action & Agent Kit**:
  - Five showcase examples (`01_ground_image_model.py` through
    `05_wear_your_github.py`, `drop_manifest.json`, `release_merch_action.yml`)
    plus six core reference scripts.
  - [`agents/llms.txt`](agents/llms.txt) and [`agents/mcp_configs.md`](agents/mcp_configs.md)
    for Claude Code, Codex CLI, Cursor, and Windsurf.
- PEP 561 `py.typed` marker and updated [`docs/PROTOCOL.md`](docs/PROTOCOL.md).
