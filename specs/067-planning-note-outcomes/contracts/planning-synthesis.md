# Contract: Planning Synthesis

## Author and preview

Stage and apply a note through the existing `summary_native authority record` workflow or the Authority Ledger panel. A staged planning overlay can include the following fields alongside the existing record metadata.

```yaml
plot_order:
  before: neverwinter-commission
  after: missing-caravan
planning_date: "2026-10-02"
planning_chapter: 54
```

The authorized selection preview shows the concrete note, its classification and source, and any explicit plot pair and prep timing. Use the existing reviewed `selection_sha256` with `summary_native synth planning --authority-selection`. Changing a record requires the regular ledger review and freshness checks. A user can run planning from the existing Summary Native view with the reviewed selection.

## Generate and inspect

| Condition | Observable result |
|-----------|-------------------|
| Applicable approved pair | Active Plots reflects the relative order. The draft identifies the reviewed planning source and the run records the applied pair. |
| No applicable pair | The recency baseline determines the order. |
| Cycle or unavailable plot | A pre-synthesis diagnostic identifies authorized affected records and what requires review. Affected constraints are set aside. The draft indicates the activity-based fallback where applicable. Unrelated constraints still apply. |
| Effective `OPEN`, `PREP` or `OVERLAY` input | The draft shows a labeled, source-linked note block within DM Notes. Open questions remain unresolved even with empty generated prose. Source content is rendered without changing the surrounding outline. |
| Older or same-session future prep | CLI and browser output show a possible-already-played warning with the note and comparison before synthesis. The run record preserves it. |
| Date cannot be checked | The authorized GM sees an explicit unable-to-check warning and reason. The planning classification remains in place. |
| Future prep | The timing produces no stale warning. |
| Restricted run | The audience sees only authorized note anchors, order effects, source references and diagnostics. A mixed-file selection with sufficient authorized reviewed coverage uses only that coverage. The existing generic refusal still applies when required coverage is absent. |

The current `/run/synth/planning` route streams CLI output using the existing event envelope. Warnings are nonfatal and require no new command, flag, response format, or browser-only policy. Normal authority, input-validation and freshness refusals still apply. A run marked stale cannot replace the last current draft or serve as a current reviewed result.
