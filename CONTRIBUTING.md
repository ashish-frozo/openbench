# Contributing to OpenBench

Start with the [quickstart](docs/quickstart.md) and [architecture](docs/architecture.md). Use Python 3.12, Node 24 and the committed lockfiles. Run `scripts/test` on macOS or Linux, or the equivalent commands in the [development guide](docs/development.md).

Good first contributions include a benign synthetic template, a keyboard or screen-reader improvement, a test of an export format, or a clearer resource preview. Keep examples reproducible and distinguish a simulator result from verified physical evidence.

For a bug, provide the platform, OpenBench version, exact reproduction steps and a sanitized workflow or small synthetic CSV. If a run artifact is needed, review its values and metadata before attaching it.

Review changes for backward-compatible schema imports, reproducibility, error paths, cancellation and accessible keyboard behavior. Add specific regression coverage for changed behavior. Changes to simulator data should explain the resulting numeric differences and retain the old fixture ID if existing evidence depends on it.
