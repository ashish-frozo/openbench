# Local-first architecture

Both entry points call the same typed workflow validator and engine. The browser submits an immutable workflow revision to the loopback server. A worker persists ordered events and results in the selected SQLite workspace. The CLI can run the same YAML directly and writes the same evidence formats. Reports read the run snapshot and stored values.

A linear sequence constrains references to earlier steps and makes both keyboard ordering and Git review practical. An optional flow view can depict these dependencies without introducing a second authoring model. SQLite keeps history transactional without a separate service. The simulator and CSV are the core data sources. The optional copilot creates reviewable drafts.

## Workbench design

The operator sees the sequence and selected step side by side at 1280×800. A single run action stays in the top bar. At 1024 pixels, the inspector and console remain accessible in the layout. On tablets the panels stack. Neutral paper and deep green frame the workspace, with monospace readings and a compact timeline styled after a lab notebook. The empty state leads to a working simulator project. A verdict always appears as text, and partial runs retain any samples already received.

## Run-first workspace

The default view supports opening a template, running it, reading the latest result, changing a single range, and rerunning it. It puts the verdict, observed value, and saved limits in the same results panel. The editable settings are separate so they cannot be mistaken for earlier run evidence. The full sequence editor, resources, and copilot stay under Edit workflow. Run history is available from either view. Check the layout at 1280×800 and 390×844, including the first run, failed limits, canceled runs, and keyboard navigation.
