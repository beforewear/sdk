# Contributing to Beforewear SDK

Contributions, bug reports, and documentation improvements are welcome!

## Local Setup

Requires Python 3.11+.

```bash
git clone https://github.com/beforewear/sdk.git
cd sdk
python -m venv .venv
source .venv/bin/activate
python -m pip install -e ".[dev]"
pytest
```

## Keeping the Protocol, Client, StandIn, and Tests in Sync

This SDK is a thin typed wrapper over the Beforewear protocol documented in
[`docs/PROTOCOL.md`](docs/PROTOCOL.md). When changing or adding a tool call,
update all four places together:

1. [`docs/PROTOCOL.md`](docs/PROTOCOL.md) — protocol specification
2. [`src/beforewear/client.py`](src/beforewear/client.py) & [`src/beforewear/models.py`](src/beforewear/models.py) — client methods and Pydantic models
3. [`src/beforewear/standin.py`](src/beforewear/standin.py) — offline in-memory stand-in handler
4. [`tests/test_client.py`](tests/test_client.py) — automated tests (note that CI executes both `examples/` and the first Python snippet in `README.md`)

## Code Style & Checks

- Formatting/linting targets a 120-character line length (`[tool.ruff]` in `pyproject.toml`).
- Ensure `pytest` passes on Python 3.11+ before opening a pull request.

## License & Code of Conduct

By contributing, you agree that your contributions are licensed under the
**Apache License, Version 2.0** ([`LICENSE`](LICENSE)). Please follow our
[Code of Conduct](CODE_OF_CONDUCT.md) in all interactions.
