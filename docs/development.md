# Development and release

The dependency lockfiles are `uv.lock` and `package-lock.json`. The source toolchain is recorded in `.python-version` and `.node-version`. Use current uv with the lockfile support shown in CI. On macOS or Linux, `scripts/dev`, `scripts/test`, and `scripts/demo` are convenience commands for the equivalent terminal commands.

```sh
uv sync --locked --all-extras
uv run ruff check openbench tests scripts
uv run ruff format --check openbench tests scripts
uv run --extra ai python -m pytest --cov=openbench.engine --cov=openbench.validation --cov-branch
npm ci
npm run build
npx playwright install chromium
npm test
uv run python scripts/benchmark.py
```

In PowerShell, run those same commands and invoke `uv run openbench serve --workspace ./demo` directly. Linux Chromium CI uses `npx playwright install --with-deps chromium`. The [.github workflow](../.github/workflows/ci.yml) defines a Linux browser check and Linux, macOS, and Windows core jobs. See the [implementation status](../IMPLEMENTATION_STATUS.md) for platforms actually exercised.

The browser suite can capture screenshots and performance evidence. Set `OPENBENCH_CAPTURE=1` in the same shell before `npm test` (`$env:OPENBENCH_CAPTURE = '1'` in PowerShell). It uses a disposable local workspace and the built frontend. The 1,280-, 1,024-, and tablet-width screenshots were captured this way.

## Local release process

1. Verify the simulator acceptance matrix and review locked licenses and advisories. Confirm the product name and proposed Apache licensing before publishing releases.
2. Regenerate workflow and run schemas.
3. Run `npm run build`, then `uv build --no-sources`.
4. Run `uv run python scripts/release.py` in a fresh `dist` staging directory. The local bundle includes the wheel, source archive, schema, example procedures, notices and test record with checksums.
5. Smoke-test the wheel in a fresh environment and open the report from disk. Keep logs from the actual platform and record unverified capabilities.

```sh
uv run openbench schema docs/workflow-1.0.schema.json
uv run openbench schema docs/run-1.0.schema.json --kind run
```
