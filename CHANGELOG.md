# Changelog

All notable changes to the Beforewear Python SDK are documented in this file.

The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [0.2.0] - 2026-12-28

Initial public release of the **Beforewear Python SDK** (`beforewear`),
published by Algorithmic Labs, LLC (Beforewear).

### Added

- Typed Python client (`beforewear.Client`) speaking the Beforewear MCP/JSON-RPC
  protocol (`docs/PROTOCOL.md`) over `httpx` with Pydantic v2 response models
  (`extra="allow"` for forward compatibility).
- Resource namespaces:
  - `garments` (`list`, `get`)
  - `fabrics` (`list`, `yours`, `get`, `make`)
  - `presets` (`list`)
  - `designs` (`list`, `get`, `create`, `update`, `place`, `remove`, `delete`,
    `generate`, `generation`, `wait`, `export`)
  - `mockups` (`render`)
  - `builds` (`price`, `request`, `get`, `list`, `fabrics`, `answer`, `send`,
    `cancel`)
  - `balance` (`get`)
  - Low-level `call(tool, arguments)` and `ping()`.
- Typed exception hierarchy (`BeforewearError`, `NotAuthorized`, `Refused`,
  `NotEnoughFunds`).
- Built-in offline mock server (`beforewear.standin.StandIn`) for local testing
  and six runnable examples (`examples/dress_a_garment.py`,
  `examples/batch_colourways.py`, `examples/custom_fabric.py`,
  `examples/build_from_pattern.py`, `examples/generate.py`,
  `examples/error_handling.py`) that run without network access or charges.
- PEP 561 `py.typed` marker and protocol specification (`docs/PROTOCOL.md`).
