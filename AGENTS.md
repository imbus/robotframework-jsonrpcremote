# Repository Guidelines

This file is a short orientation layer for automated contributors. For complete contributor details, see [CONTRIBUTING.md](CONTRIBUTING.md).

## Quick Orientation

robotframework-jsonrpcremote is a [uv](https://github.com/astral-sh/uv) workspace (monorepo) implementing a Robot Framework remote library over JSON-RPC 2.0.

- Client library (the importable `JsonRpcRemote`): `src/JsonRpcRemote/`
- Protocol definitions: `packages/protocol/src/robot_jsonrpcremote_protocol/`
- JSON-RPC peer (asyncio): `packages/jsonrpcpeer/src/jsonrpcpeer/`
- Server runtime (`robot-jsonrpcremote-server` CLI): `packages/server/src/robot_jsonrpcremote_server/`
- Examples: `examples/simple-robot-jsonrpcserver/` (Python) and `examples/node-robot-jsonrpcserver/` (Node.js, TypeScript run directly)
- Unit tests (pytest): `tests/`, a folder per package
- Robot Framework integration tests: `atests/`, a folder per topic
- Documentation site (Starlight, published to <https://imbus.github.io/robotframework-jsonrpcremote/>): `docs/`

## Project Language

English is the project language. Write everything that goes into the repository or onto GitHub in English: code, comments and docstrings, documentation, commit messages, pull requests and issues, and the OpenSpec artifacts under `openspec/`. This holds regardless of the language you use in conversation.

## Task Routing

- Client library:
	- Owning path: `src/JsonRpcRemote/`.
- Server runtime:
	- Owning path: `packages/server/src/robot_jsonrpcremote_server/`.
- JSON-RPC peer:
	- Owning path: `packages/jsonrpcpeer/src/jsonrpcpeer/`.
- Protocol:
	- Owning path: `packages/protocol/src/robot_jsonrpcremote_protocol/`. It is the source of truth shared by client and server — keep both sides compatible when changing it.
- Examples:
	- Owning path: `examples/`.
- Tests:
	- Unit tests live in `tests/` (pytest), in a folder per package: `peer/`, `protocol/`, `client/` and `server/`, plus `examples/` for the example servers, `docs/` for the examples of the documentation site and `atests/` for the tools of the Robot tests. The shared helpers, such as `fake_server.py`, sit in `tests/` itself, which pytest puts on the module search path. Add or update the unit tests for any Python change.
	- End-to-end behavior is covered by Robot Framework suites in `atests/`, in a folder per topic: `keywords/`, `values/`, `library/`, `logging/`, `failures/`, `connection/`, `stdio/` and `pipe/`. The libraries that the tests run are in `atests/libraries/`, the tools of the suites in `atests/resources/`, and `atests/resources/paths.py` gives the suites these folders. `__init__.robot` starts a shared server for the suites that start none of their own.
	- Add or change a Robot test when the changed behavior can be observed from Robot Framework: keyword calls with their arguments and results, log messages, execution errors, the library import, Libdoc or the output files. When such a change adds none, say why. Behavior that only shows inside a package is covered by unit tests; the Robot suites still run as a regression check.
	- Run each new test against the code without the part of the change it covers and see it fail there; failing against the unchanged code alone does not show which part a test covers.
- Documentation site:
	- Owning path: `docs/`, with the pages in `docs/src/content/docs/` and their runnable examples in `docs/examples/<name>/`, which `tests/docs/test_docs_examples.py` runs on Linux, macOS and Windows.
	- When a change has user-visible behavior, update the pages and their runnable examples in the same change; review the implementation against them. The overview pages, that is the home page, the page Why JsonRpcRemote and the README, describe JsonRpcRemote as it is meant to be; guides and references describe what works today, without listing gaps or giving workarounds; the page Status and roadmap (`docs/src/content/docs/roadmap.mdx`) says what is available and what is planned. Every change that implements a feature updates the documentation, the roadmap included.
- Generated or ignored outputs (do not commit by hand):
	- Build artifacts in `dist/`, Robot output in `results/`, and the various caches are gitignored.

## Common Commands

All commands run inside the project environment via `uv run` (or after activating `.venv`).

- `uv sync --all-extras --all-packages --dev`
	- One-time setup: create `.venv` and install the client, all workspace packages, and the dev tools.
- `uv run --all-packages pytest`
	- Unit tests (collected from `tests/`). Run on every change. `--all-packages` is required: `uv run` targets the workspace root and re-syncs exactly, so the server package would otherwise be pruned (`ModuleNotFoundError`).
- `uv run --all-packages robotcode run`
	- Robot Framework integration tests under `atests/`. Output is written to `results/` by default.
- `uv run ruff check .`
	- Lint.
- `uv run ruff format .` / `uv run ruff format --check .`
	- Apply / verify formatting.
- `uv run mypy`
	- Type checking (strict). Targets are configured via `files` in `[tool.mypy]`, so no arguments are needed. This is the authoritative type-check gate.
- `uv run robocop check` / `uv run robocop format`
	- Lint / format the `.robot` files in `atests/` (optional).
- `uv build --all-packages`
	- Build wheels and sdists of the four packages into `dist/`. The examples are no members of the workspace and are not built.
- `npm ci` and `npm run check` in `examples/node-robot-jsonrpcserver/`
	- Install the packages of the example server in Node.js, which its tests and suites need, and check its types with `tsc`. Without them, the tests and suites of the example skip, except in CI.
- `npm ci` and `npm run build` in `docs/`
	- Install and build the documentation site; the build fails on broken internal links. `npm run dev` serves it locally.
- `uv run --all-packages pytest tests/docs/test_docs_examples.py`
	- Run the examples of the site against the current code, with the commands of their pages; the container image of the page "Server in a container" is documented, not run.

## Commits and Pull Requests

These rules are required by the contribution guide; follow them for every change.

- **Conventional Commits** are required (`type(scope): subject`). Allowed types and scopes are listed in [CONTRIBUTING.md § Commit Messages](CONTRIBUTING.md#commit-messages) — scopes are `client`, `server`, `peer`, `protocol`, `examples`, `tests`, `docs`, `build`.
- **Cryptographically signed commits** are mandatory (`git commit -S`, GPG/SSH). This is separate from the DCO `Signed-off-by` trailer (`-s`).
- **AI / tooling disclosure** is required when an AI agent contributed substantially. See [AI_POLICY.md](AI_POLICY.md).
- Keep changes focused. No unrelated refactors or formatting noise in the same PR.

## Agent Notes

- Make small, focused changes and avoid unrelated refactors.
- Before opening a PR, make sure `uv run --all-packages pytest`, `uv run ruff check .`, and `uv run mypy` pass; run `uv run --all-packages robotcode run` for changes that affect client/server behavior.
- Update [CONTRIBUTING.md](CONTRIBUTING.md) when contributor rules change; update this file when the orientation, task routing, or common commands change.
