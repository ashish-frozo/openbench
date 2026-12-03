# OpenBench 0.1.2 validation

The release uses the PRD's acceptance IDs. The evidence below concerns the local simulator and project-local CSV. Test names are in [browser tests](../tests/e2e/workbench.spec.ts), [workspace tests](../tests/integration/test_workspace.py), [engine tests](../tests/unit/test_engine.py), and [copilot tests](../tests/unit/test_copilot.py).

| ID | Evidence |
| --- | --- |
| A01 | Clean macOS and Debian source installations, wheel-only serve smoke, and welcome-to-template browser run. |
| A02 | API and CLI observed exactly 3.30 V and PASS for the standard fixture. Browser captured the PASS console. |
| A03 | Low fixture integration test observed exactly 3.11 V, FAIL and OUT_OF_RANGE. |
| A04 | Timeout fixture recorded ERROR and READ_TIMEOUT. JUnit contained an error. |
| A05 | API and browser stops retained samples and CANCELED. Fake-clock test verified meter closure. |
| A06 | Bounded loader, API import, and semantic tests covered malformed YAML, wrong unit, backward references and reversed limits with error paths. |
| A07 | Keyboard reordered a referenced step. Validation blocked Run until Undo restored order. |
| A08 | Mid-run browser reload restored the chart. The final run contained unique ordered event IDs. API replay honored Last-Event-ID. |
| A09 | Integration test changed and saved a limit while a run was active. Stored evidence retained the old hash, limit and PASS result. |
| A10 | Identical fixed-seed runs produced a comparable result with zero numeric delta. Browser compared PASS and FAIL under the same measurement definition. |
| A11 | A changed fixture hash produced a comparison warning and withheld numeric deltas. Live mode produced an explicit unavailable response. |
| A12 | Stored steps, samples, events and verdict matched run.json, samples.csv, HTML and JUnit. Manifest hashes matched downloaded bytes. Chromium rendered the HTML. |
| A13 | Integration tests rejected an out-of-workspace path and oversize import. YAML tests rejected duplicate keys, aliases and tags. |
| A14 | Two simultaneous requests produced one accepted run and one conflict. Same-key retries were deduplicated. A changed request with the prior key received a conflict. |
| A15 | A real service subprocess was stopped after recording samples. Restart marked it INTERRUPTED, retained samples and produced evidence without adding a run. |
| A16 | Browser identified Offline composer and generated an editable draft. Integrated no-key draft test observed no new project or run. |
| A17 | Browser discarded and applied a preview, then took a separate action to run it. |
| A18 | SDK tests exercised malformed JSON, oversize response, timeout, unsupported step, cancellation and redirects over mock HTTP. |
| A19 | Ten synthetic explanation cases confirmed that injected text in a note was excluded from the inference evidence. Template-based draft evaluation rejected unsupported operations. |
| A20 | Both UI and API stated that a live adapter was unavailable. The CLI exited with an error for live mode. |
| A21 | Keyboard focus and reorder passed. Form labels and text verdicts were found through accessible selectors and the Chromium accessibility tree. Axe returned zero violations on the desktop PASS view. |
| A22 | Playwright blocked every non-loopback request while completing onboarding, run, edit, comparison, export and offline draft. No non-loopback request occurred. |
| A23 | Exported workflow run from the CLI matched the API's exact sample values, limits, verdict and workflow hash with seed 42. |
| A24 | Invalid fixture and NaN simulation yielded BAD_SAMPLE. CSV parsing retained earlier finite readings when a later value was invalid. |
| A25 | HTML escaped user markup. CSV formula sanitization preserved numeric negatives and escaped formula-like strings. |
| A26 | P1 hardware profile. NOT RUN. See [driver contract](driver-contract.md). |
| A27 | API canceled a seven-second wait, preserving terminal evidence in under the test's 600 ms bound. |
| A28 | Unapproved baseline request conflicted. Confirmed approval stored the run and operator note in SQLite. |
| A29 | Browser ran a 100-step workflow. The backend performance script ran 100 steps and exported 10,000 samples. |
| A30 | Browser and ten synthetic evidence tests cited the relevant step and correct observation and thresholds without assigning a cause. |

The offline composer evaluation includes 20 prompts. All 10 supported prompts produced the expected draft. All 10 ambiguous or unsupported prompts were rejected or returned validation feedback. The hosted adapter's results concern an HTTP test transport with fabricated credentials.

See the [verification status](../IMPLEMENTATION_STATUS.md) for passed commands and untested environments.


For 0.1.1, two additional browser cases cover real CSV file import and replay, plus reusable block capture, reload, independent references, and execution. The local provider test verifies a loopback-only request without hosted credentials. A real local model was unavailable.


For 0.1.2, the default Run view covers the simulation, editable limits, the exact limits saved with a result, report download, and last-two-runs comparison. The same sequence passed on desktop and phone without opening the editor. The browser suite retains separate coverage for editing, CSV import, reusable blocks, cancellation, and copilot. These are OpenBench workflow tests. No comparative LabVIEW usability study has been run.
