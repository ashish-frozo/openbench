# OpenBench

From bench to build pipeline. Author an electronics measurement in a visual workspace, run it locally with deterministic synthetic data, and repeat it in CI from the same workflow YAML.

[![Animated OpenBench demo showing a simulated voltage test pass, then fail after the lower limit changes](docs/evidence/demo-preview.gif)](docs/evidence/demo.mp4)

[Watch the recorded demo](docs/evidence/demo.mp4) to see a passing run, a limit change, and the resulting failure.

## Start the workspace

Install uv, Python 3.12.14, and Node.js 24.22.3 for a source build. Run these commands from the repository.

```sh
uv python install
uv sync --locked
npm ci
npm run build
uv run openbench serve --workspace ./demo
```

Open [the local workbench](http://127.0.0.1:8765) and select **Start with example**, then **Run Simulation**. The Voltage stability example reads five synthetic values and passes at a mean of **3.30 V**. Change the lower limit to **3.35 V** under **Measurement setup** and run again. Open **History** and choose **Compare last two runs**. Open **Edit workflow** to inspect the sequence or download the saved YAML for Git or CI.

A prebuilt wheel already includes the browser assets. From the unzipped local bundle, install it with `uv tool install ./openbench-0.2.0-py3-none-any.whl --python 3.12`, then run `openbench serve --workspace ./demo`. Initial dependency installation can require registry access. The simulator, workspace, reports, and offline composer run locally afterwards.

## Run headlessly

```sh
uv run openbench validate examples/voltage-stability/workflow.yaml
uv run openbench run examples/voltage-stability/workflow.yaml --seed 42 --out ./artifacts
uv run openbench demo --out ./demo-cli
```

Run output includes HTML and Word reports, JSON, CSV, JUnit, and a SHA-256 file manifest. Use a fresh output directory for each execution. [Other templates](examples/) cover synthetic resistance and temperature CSV analysis.

## Connect an MCP client

Add OpenBench as a local stdio server in your MCP client. Replace the directory with the absolute path to your checkout. The client launches the server on demand.

```json
{
  "mcpServers": {
    "openbench": {
      "command": "uv",
      "args": ["--directory", "/absolute/path/to/openbench", "run", "--locked", "--extra", "mcp", "openbench", "mcp"]
    }
  }
}
```

Try asking your client to list the templates, fetch and validate `voltage-stability`, run it, then repeat with `min_v` set to 3.35. The tools are `list_templates`, `get_template`, `validate_workflow`, and `run_simulation`. Each run returns its verdict, applied parameters, workflow hash and step results. Results stay in the client session. CSV inputs default to the bundled example directory. To read your own CSV measurements, append `"--workspace", "/absolute/path/to/measurement-folder"` to the arguments. The client can read measurement data from that directory through workflows.

## Workflow tools

Use **Edit workflow** to add conditional paths, repeat blocks or debug a simulation one block at a time. The Run view offers a customizable operator panel with filters, spectra, gauges and fitted trends. Procedures can be shared as files. The CLI can run independent simulation workflows in parallel and build a standalone operator executable. [Workflow reference](docs/workflows.md) · [Operator quickstart](docs/quickstart.md) · [Batch execution](docs/runs-and-ci.md)

## Project details

- [Quickstart and local demo](docs/quickstart.md)
- [Workflow fields and fixtures](docs/workflows.md)
- [Run evidence, Git, and CI](docs/runs-and-ci.md)
- [Copilot privacy and configuration](docs/ai-privacy.md)
- [Architecture](docs/architecture.md), [driver contract](docs/driver-contract.md), and [development and release](docs/development.md)
- [Implementation and verification status](IMPLEMENTATION_STATUS.md)

The simulator has limits of 100 steps, 10,000 samples and a two-minute runtime. A supervised experimental command previews one stored DC reading from a manually selected SDM3055. Physical instrument validation remains pending. The configured AI provider is optional and the offline composer uses local rules. See the implementation status for platform and provider verification.

Stop the local service with Ctrl+C. A wheel installation can be removed with `uv tool uninstall openbench`. For a source install, remove the generated `.venv` and `node_modules` directories if no longer needed. Workspace history and exports are user data. Back them up before removing a workspace.

Core source is offered under [Apache 2.0](LICENSE). See the [third-party notices](THIRD_PARTY_NOTICES.md) and [contribution guide](CONTRIBUTING.md).
