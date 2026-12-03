# Copilot privacy and configuration

**Offline composer** uses deterministic local rules to draft voltage, resistance, and temperature CSV procedures. The template finder uses the same local catalog. Select **Preview draft** to review proposed steps and changes to limits and units. Apply the entire draft or selected compatible step changes. The editor validates the proposal and saves an accepted version. To execute it, use the separate Run Simulation button.

The offline explanation uses the selected run's numeric values, steps and diagnostic codes. It cites step IDs and reports the bounds. Review the comparison or stored evidence when interpreting causes.

## Optional inference provider

Install with `uv sync --locked --extra ai` for a source install. Set the following in the service's environment using your local secret manager or terminal session.

| Variable | Purpose |
| --- | --- |
| `OPENBENCH_AI_URL` | Your authorized OpenAI-compatible HTTPS API root, including its version path. A local loopback HTTP endpoint is also accepted. |
| `OPENBENCH_AI_MODEL` | An account-authorized model supporting the Chat Completions JSON object response format. |
| `OPENBENCH_AI_KEY` | Session credential for that endpoint. Keep it out of files and shell history. |

Selecting **Configured inference provider** and requesting a draft sends your prompt and the supported workflow schema. Requesting an explanation sends a bounded subset of one run's evidence. Payloads omit raw files, workflow text, recorded notes, workspace paths, hardware addresses, and credentials. Review the prompt before submitting. The configured service's pricing and retention rules apply. The client requests at most 3,500 output tokens with a 15-second client timeout and one request in flight. Cancel discards in-flight output. The remote server may already have received or processed the request.

The SDK integration was exercised against mocked HTTP. No authenticated provider verification was performed. The app defaults to the offline composer on each opening, and a provider error is shown in the UI.

The local workspace records invocation type, outcome, elapsed time, and provider-reported token counts when available. It does not store prompts or responses in that record. For an optional local cost estimate, set `OPENBENCH_AI_INPUT_USD_PER_MILLION` and `OPENBENCH_AI_OUTPUT_USD_PER_MILLION` to the rates you have verified for your configured model. The cost field stays absent when rates or token counts are unavailable. Actual billing is determined by the provider.

## Local model

Install the optional AI dependency and start an OpenAI-compatible server on loopback with a model you have already installed and licensed for your use. Set `OPENBENCH_LOCAL_AI_MODEL` to the server's model name. The default endpoint for **Local model** is `http://127.0.0.1:11434/v1`. Set `OPENBENCH_LOCAL_AI_URL` if your server uses another port or path. This mode accepts numeric loopback addresses and shares the same JSON proposal validation. There is no model download or hosted fallback. The local integration is covered by transport tests. An installed model and server are needed for a live verification.
