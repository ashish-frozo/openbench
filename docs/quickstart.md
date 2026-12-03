# First run

1. Start the local service using the [setup commands](../README.md) and open the link shown by Uvicorn.
2. Select **Start with example** for Voltage stability. The Run view opens with the meter setup and pass limits visible.
3. Select **Run Simulation**. The five readings are 3.29, 3.31, 3.30, 3.28 and 3.32 V. The average is 3.30 V and the configured range of 3.20–3.40 V passes.
4. In **Measurement setup**, set **Lower limit (V)** to 3.35. Select **Run Simulation** again. The app saves the new revision and the unchanged samples fail the new range.
5. Select **History**, select **Compare last two runs**. The observed value is stable. The limits and workflow revisions differ.
6. Select **Download report (HTML)** for a standalone report. **Other exports** contains JSON, CSV, and JUnit. To repeat the procedure elsewhere, download the saved YAML.

Open **Edit workflow** to show the step palette. It can build a workflow from scratch. Use the insertion buttons between steps, drag with a pointer or move steps with the labelled arrow buttons. References must point to earlier enabled steps. The flow view shows the same sequence with its referenced inputs.

## Check your own CSV

Choose **Use my CSV** on the Projects screen. Select a file, preview its rows, and choose the numeric column and measurement unit. Enter the lower and upper limits for the **average**, then create the measurement and run it.

For example, a column named `chamber_c` with readings of 20, 22, and 24 averages 22 °C and passes an inclusive 18–26 °C range. The result identifies the recorded file and column. Use **Change CSV** under **Measurement setup** to select the next recording. The previous result keeps its original source until you run again.

## Build an operator panel

Choose **Customize panel** in the Run view, then **Add display**. Bind each display to a measurement or bind a number control to a workflow parameter. A parameter control sets the value for the next run. Use the arrows and **Full row** to arrange the displays. Select **Finish layout** to operate the panel. Layouts are saved per project in the current browser.

**Moving average** plots the trailing mean and uses the available readings while the window fills. **Linear fit** overlays an ordinary least-squares line against sample index and gives its slope and R². **Amplitude spectrum** plots a one-sided FFT, including DC, with a rectangular window and zero-padding to the next power of two. Frequencies use the meter's configured sample interval, or cycles per sample when the source has no interval. These analyses describe the displayed samples. The workflow's assertion blocks determine the run verdict.

## Share a workflow procedure

Open **Edit workflow → Procedure library → Create from workflow**. Choose a contiguous step range and select **Review ports**. Name the procedure and its inputs and outputs, then save it. Inputs refer to earlier measurements, scalar results, or range-check statuses outside the selected range. Referenced simulator resources and threshold parameters travel with the steps. Import any required CSV data into the destination workspace separately.

**Export procedure library** saves a versioned JSON file. Import it in another browser or project and select a procedure. Available bindings match the earlier output type and unit. Select **Insert procedure** to expand the steps and inspect the named output mappings. By default the new steps go at the end. Selecting **Add block** between existing steps chooses that insertion point. Each insertion gets independent IDs and parameters. To compose procedures, capture an expanded group in another procedure. Saved workflows and the CLI execute the expanded copies without relying on the library file.

## 90-second demo

| Time | Action |
| --- | --- |
| 0–10s | Open the welcome screen and choose Voltage stability. |
| 10–25s | Show the measurement setup and start the simulation. Show the 3.30 V PASS. |
| 25–40s | Change the lower limit to 3.35 V and show the resulting FAIL. |
| 40–55s | Compare the two runs. Open the assertion evidence and show the unchanged measurements and changed bound. |
| 55–70s | Open **Edit workflow**, then Copilot, and request a five-reading voltage workflow, inspect the diff, then apply the draft. Select Run Simulation deliberately. |
| 70–90s | Export HTML or JUnit and the YAML. Run that YAML using the seed and command from the report. |

For a shorter 30–60 second recording, record the browser and terminal at 1280×800 from step 2 through the comparison and export. Keep the Simulation label visible. If using a borrowed or customer workflow, use a sanitized synthetic equivalent. To capture the built-in flows and screenshots automatically, run the browser suite with `OPENBENCH_CAPTURE=1` as shown in the development guide.

[Watch the recorded simulator demo](evidence/demo.mp4). To record again, build the browser bundle, install Chromium with Playwright, then run `node scripts/capture-demo.mjs`. The script uses a disposable local workspace.

## Build an operator executable

For a workflow made in the browser, save it and select **Download saved workflow with CSV files** in the editor. Extract the ZIP and use its workflow.yaml in place of the example below. From the project checkout, run:

```sh
uv run --extra operator-build openbench build-operator examples/voltage-stability/workflow.yaml --out dist/operators
dist/operators/voltage-stability --out ./operator-run
```

The program embeds the workflow, its active CSV inputs, simulator fixtures and Python runtime. An operator can run it without installing OpenBench or Python. Each invocation writes the usual evidence artifacts into a fresh directory and returns the standard verdict exit code. Build separately on each target operating system and architecture. The executable uses a console interface. On Windows its name ends in `.exe`.
