# CLI and Editor Contracts

## CLI

```text
cg sd_sense_check scan --dir SESSION [--raw FILE] [--record FILE]
    [--skip-before SECONDS | --session-trims FILE]
    [--config FILE] [--backend NAME] [--model NAME]

cg sd_sense_check record --dir SESSION --report FILE --decisions FILE
    [--dry-run]

cg sd_corrections apply --dir SESSION
```

- `scan` requires a single session path, resolves raw and record identity like `sd_corrections`, and checks that any existing cleaned tape being assessed agrees with the effective record. Multiple possible sources require explicit `--raw`; an existing cleaned tape with unexplained differences requires reconciliation through the current corrections workflow.
- Boundary inputs share the spell-pass option spellings. When no boundary flag is supplied, use a matching entry in the campaign's `notes/session_start_trims.json` if present. The report includes the chosen source, boundary, scope, ranked candidate coverage, and its own path. Each scan writes a distinct report under the selected session so saved decisions can continue referring to that report.
- Context is limited to the selected cue and up to four neighboring cues in either direction within the effective scan boundary. Only preselected cues are assessment targets. They are assessed in batches of at most ten. This stage reads no recap or downstream artifacts. A malformed model result cannot approve text and is recorded against the affected candidates.
- `record` consumes explicit decisions bound to one report and resolves the ledger from the report's source snapshot. It performs full validation before any write. `--dry-run` performs the same checks and reports the planned ledger changes. `record` writes no VTT. Afterward, the existing corrections command regenerates the cleaned transcript.
- Exit 0 for a completed scan or successful record operation. Exit 2 for invalid input, stale evidence, or a conflicting record decision. Exit 3 for incomplete assessment, with a report when the source parsed. An incomplete report may support review of evaluated findings when the GM explicitly selects them. Remaining scope stays visible.

## Session Doc Editor

Provide Scan and Record actions in the transcript workflow before enhancement. The selected session, source and record overrides, the boundary controls, applicable model settings, and the saved review inputs mirror the CLI. Expose record dry-run and the existing regeneration command.

The scene editor router forwards selected campaign-relative file inputs into CLI arguments through the existing subprocess runner. It streams CLI results and returns the durable report path. The UI displays coverage, cue numbers, timestamps, and the readback result. The GM supplies the saved decision file. Neither the route nor the frontend adjudicates a cue, appends corrections independently, or rescans a transcript to apply decisions.
