# OpenBench implementation status

The supplied PRD is the acceptance contract. The workspace initially contained the PRD and no application files.

## Execution plan

1. Define typed workflow contracts, deterministic examples, safe imports and validation tests.
2. Build the shared simulator runtime, CLI and evidence exports. Verify all terminal outcomes.
3. Add transactional workspace persistence, run recovery, localhost API and event replay.
4. Connect the visual editor, run console, history and comparison. Verify real browser journeys.
5. Add reviewed copilot proposals, optional configured provider and evaluation cases.
6. Verify the acceptance matrix, document exact commands and produce a local release bundle.

P1 bench work follows simulator acceptance and requires owner equipment. External validation and publishing require separate coordination.

## Implemented

- Versioned YAML and run evidence schemas, bounded imports, typed references and thresholds.
- A shared simulator and CSV engine with all eight step types, bounded execution, cancellation, partial results, deterministic values, and replay commands in exported evidence.
- Loopback API with a per-process session, revisioned SQLite workspaces, event replay, interruption recovery, single active run, and explicit baseline approval.
- Visual workflow editor with sequence and flow views, typed inspector, keyboard and pointer ordering, resources, run history, drafting, review, and exports. Copilot invocation statistics stay in the local workspace.
- The Run view shows the verdict, plotted readings, pass limits, and report. History compares recent runs. Edit workflow opens the full editor.
- CLI, source and wheel builds, a local release bundle, setup instructions, and CI jobs.
- Browser CSV import with a numeric-column preview, reusable step blocks with remapped dependencies, and an optional loopback inference provider.

## 0.2.0 local feature release

The editor supports inline blocks, data connections, pass/fail paths, bounded fixed-count repeats, scale/offset calculations and paused step-through runs. The Run view supports custom operator panels and signal inspection. The CLI can run independent simulations concurrently and build a native operator program. The browser can export saved workflows with their CSV inputs and share procedure libraries.

The optional supervised meter preview reads one stored DC voltage value from a manually selected SDM3055. Its transport and reply parsing can be exercised without equipment. Physical function and acquisition timing remain unverified.

On macOS arm64 the full Python suite passed 105 tests and the production browser suite passed 19 tests. The standalone voltage executable produced a PASS report without invoking the OpenBench CLI. A separate CSV executable replayed its bundled input. A TCP loopback instrument emulator verified the optional VISA transport and stored-reading parser. Real devices, other native build targets, continuous synchronized acquisition and real-time/FPGA deployment remain unverified or unsupported.

## Earlier release verification

| Check | Observed result |
| --- | --- |
| Python test suite on macOS 27.0.1 arm64 | 77 passed with the optional provider SDK installed. |
| Python test suite on Debian 12 arm64 Linux | 77 passed in a disposable container from a clean source copy. |
| Core engine and validation coverage | 86% branches and 89% combined from pytest-cov. |
| Chromium Playwright | Nine tests passed on macOS for 0.1.2. Six passed on Debian 12 arm64 Linux for the 0.1.0 release. Browser evidence includes desktop, compact-desktop, and tablet captures. |
| Fresh source installs | Locked installation, production web build, workflow validation, and CLI PASS on macOS and Debian 12 arm64 Linux. |
| Wheel-only installs | Bundled index and hashed JS served. The CLI demo generated a PASS at 3.30 V on macOS and Linux, with no Node build in the wheel test environment. |
| Dependency advisory checks | npm reported zero advisories for its lockfile. pip-audit found zero known vulnerabilities for 26 runtime distributions resolved on macOS, including the optional provider. |
| Local performance | Apple M4, 16 GB, Python 3.12.14, Node 24.22.3. The 100-step editor was ready in 115 ms after navigation. Selection p95 was 37 ms across 30 actions including two animation frames. A 10,000-sample export took 0.211 s and the workspace occupied 37,164,811 bytes after checkpointing. |

A [recorded demo](docs/evidence/demo.mp4) shows a passing run, a limit change, comparison, copilot review, and report export. The [acceptance matrix](docs/validation.md) maps PRD scenarios to actual tests. See [browser captures](docs/evidence/) and the [performance procedure](docs/development.md).

## Deferred and unverified

- P1 live hardware integration remains open pending a preconfigured owner meter and supervised validation. No physical equipment was connected. Reusable blocks are stored per browser origin. The loopback inference option passed transport tests and awaits a live installed model.
- The optional hosted provider passed mocked HTTP tests for valid output, malformed JSON, oversize responses, timeouts, cancellation, unsupported steps, and redirects. A real endpoint requires an owner-configured model and an authorized account.
- A Windows core job is defined in CI. It has not been run here. Accessibility verification used keyboard interaction, an accessibility-tree snapshot, and axe. A manual assistive-technology test has not been run.
- External engineer onboarding measurements, customer validation and product-name clearance remain separate from the local build. No external publication or deployment was made.

## Verification commands

```sh
uv lock --check
uv sync --locked --all-extras
uv run --no-sync ruff check openbench tests scripts
uv run --no-sync ruff format --check openbench tests scripts
uv run --no-sync python -m pytest --cov=openbench.engine --cov=openbench.validation --cov-branch
npm ci
npm run build
npx playwright install chromium
npm test
uv run --no-sync openbench validate examples/voltage-stability/workflow.yaml
uv run --no-sync openbench run examples/voltage-stability/workflow.yaml --seed 42 --out ./smoke
uv run --no-sync python scripts/benchmark.py
uv build --no-sources
uv run --no-sync python scripts/release.py
```
