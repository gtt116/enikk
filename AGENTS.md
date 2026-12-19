# AGENTS.md

Guidance for AI coding agents working in the Enikk repository. This file covers repository-level knowledge; machine-specific notes (local file locks, local-only files) live outside the repo.

## Development commands

Windows repository. Python 3.12 locally; CI also checks 3.11.

We recommend a dedicated `.venv` in the repository root for development.

```powershell
.\scripts\fetch_hermes.ps1
uv sync --locked --extra dev --python 3.12
```

Run the checks from the repository root.

```powershell
& .\.venv\Scripts\python.exe -m ruff check .  # lint — CI blocks on this
& .\.venv\Scripts\python.exe -m mypy enikk tests  # type check — CI blocks on this (CI runs mypy over enikk/ and tests/)
& .\.venv\Scripts\python.exe -m pytest tests\ -q  # full suite, ~75 s (loads ONNX/OCR models)
.\build.bat  # dev build: exe + installer + zip, ~5 min
```

Run ruff + mypy + pytest locally before pushing; CI repeats all of them on Python 3.11 and 3.12.

## Tests

Every change that adds or alters behavior must ship with tests. A feature PR without new or updated tests is incomplete, and a bug fix without a regression test is not finished.

- New module, HTTP endpoint, CLI command, or UI behavior: add a test file under `tests/` or extend the closest existing one, mirroring the module name (for example `enikk/cli.py` -> `tests/test_cli_workflow.py`, `enikk/automation.py` -> `tests/test_automation_cli.py`).
- Bug fix: add a test that fails before the fix and passes after it.
- HTTP surface: assert method and path, request validation boundaries, the success envelope, and at least one failure code; assert the endpoint still appears in the OpenAPI schema when clients depend on it.
- Desktop input, capture, and window logic: unit-test the decision logic with fakes, and state in the PR what still needs live validation on a real desktop.
- Keep tests deterministic and headless: no reliance on the real desktop session, wall-clock sleeps, or network unless the test is explicitly marked and skipped when unavailable.
- End-to-end CLI tests live in `tests/e2e/` and drive a real web UI fixture with real input. They are marked `e2e`, require `ENIKK_E2E=1`, and inject real mouse input into the current desktop, so run them on an unlocked interactive session with no other automation driving the same desktop:

  The fixture starts its own `enikk --service-only` with a fresh home under the pytest temp tree, so tests never read or write the real user home and can run back to back with a clean runtime file.

  ```powershell
  $env:ENIKK_E2E = "1"; $env:ENIKK_CLI = "dist\enikk\enikk.exe"   # Packaged CLI is optional
  & .\.venv\Scripts\python.exe -m pytest tests\e2e -q
  ```

  `--service-only` skips the desktop mutex and refuses to start only when its own home already has a live automation runtime file (`ENIKK_UNAVAILABLE`, code 2), so a test service with a fresh home can run beside the desktop app. The input lock is per process, so still make sure no other automation drives the same desktop while an e2e run is in progress.
- `ruff`, `mypy`, and `pytest` must all pass locally and in CI on Python 3.11 and 3.12.

## Developer mode: isolated service-only Enikk

To develop or verify an automation, HTTP, or MCP integration without touching the normal Enikk
process or its user data, start a service-only instance with its own fresh home directory:

```powershell
$devHome = Join-Path $env:TEMP "enikk-dev-home"
& .\.venv\Scripts\python.exe -m enikk --service-only --home-dir $devHome
```

Wait for `$devHome\automation-runtime.json`. It contains this instance-specific `port`, `token`,
`pid`, and `protocols`; use them for HTTP calls, and read the contract at
`http://127.0.0.1:<port>/api/automation/openapi.json` (also written to
`$devHome\automation-openapi.json`).

`--service-only` skips the desktop mutex and refuses to start only when its own home already has
a live automation runtime file, so a fresh-home developer instance can run beside the normal
desktop Enikk. It still shares the Windows session and desktop with the regular Enikk, while the
input lock is per process: never let both instances inject input at the same time. Stop the
developer instance and delete its temporary home when finished; do not treat this as a
multi-instance production setup.

When targeting the developer instance with the CLI or `mcp`, pass the same `--home-dir $devHome`
before the subcommand.

## CLI compatibility

- Use best-effort compatibility for the CLI, MCP adapter, and desktop service. Preserve existing commands, defaults, and response fields. Prefer additive changes and keep older protocol revisions usable whenever their behavior can be preserved.
- Choose a shared automation protocol independently of product versions and git hashes. Use the original protocol for peers that predate negotiation. Report the unsupported protocol or operation and a recovery step when there is no safe equivalent.
- Keep authentication, process identity, Windows session, and target checks intact. Never replay an input to test compatibility. Cover mixed builds, legacy peers, and genuinely incompatible requests in regression tests.

## Branches, PRs, CI

- `main` is protected (3 required status checks: CI 3.11, CI 3.12, Build). All changes go through pull requests, typically from `codex/`-prefixed branches.
- Push an explicit branch (`git push -u origin <branch>`); a bare `git push` uses matching refs and may try to push unrelated stale branches.
- A bare `git push` stays unsafe even with `--force-with-lease`: under `push.default=matching` it pushes every local branch that also exists on the remote, force-updating the ones that diverged. Always name the refspec.
- Every push/PR runs two workflows: **CI** (lint + type check + tests) and **Build** (PyInstaller + Inno Setup installer + smoke test; artifacts land in the Actions run, not Releases).
- Typical CI failures: ruff unused imports in new test files; mypy narrowing errors in `controller.py`.

## Versioning

Versions derive from git tags — never hand-bump a version constant. `enikk/version.py` resolves in order:

1. Frozen build: `BUILD_VERSION` stamped in `enikk/_build_version.py` by `scripts/build_version.ps1` before PyInstaller runs (only read when `sys.frozen`).
2. Source checkout: live `git describe --tags --long` from the repo root.
3. Fallback: `_FALLBACK_VERSION` (installs without git metadata).

Format: `0.11.1+36.g8da3119` (nearest tag + commits since it + short hash; a PEP 440 local version, so update checks compare correctly). An exact tag match builds as the bare tag, e.g. `0.12.0`.

- Dev builds: version computed automatically from HEAD.
- Release: `git tag v0.12.0 && git push origin v0.12.0` — CI runs `build.bat --release`, which refuses unless HEAD is exactly on a tag, and publishes the GitHub Release with the zip and installer.

## Frontend (Tailwind)

Runtime serves the committed compiled stylesheet `enikk/static/vendor/tailwind.css`; there is no npm dependency at runtime. Build sources live in `frontend/`. After changing Tailwind classes or theme config: `cd frontend; npm install; npm run build`, then commit the regenerated `tailwind.css`. New utility classes do not exist until the stylesheet is rebuilt.

Dark mode: `document.documentElement.classList` toggle persisted in `localStorage['enikk-dark']`.

## Language

- Source code is English: identifiers, comments, docstrings, log messages, and technical error text such as error codes and API or tool failures.
- User-facing copy may be localized. Web UI strings live in `enikk/static/js/i18n.js`; user-visible messages such as IM replies and native dialogs may stay in the user's language.
- Pull request titles, descriptions, review comments, and review replies are English. Chat with the user can stay in their language.
- Commit messages follow the English conventional-commit prefixes below.

## Commit conventions

- Conventional-commit prefixes: `feat:`, `fix:`, `refactor:`, `chore:`, `style:`, `test:`.
- Do not add AI attribution, `Co-Authored-By`, or "generated with" lines to commit messages.
