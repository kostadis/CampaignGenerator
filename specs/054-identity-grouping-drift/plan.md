# Implementation Plan: Keep transcription garbles out of identity drift

**Branch** `054-identity-grouping-drift`
**Date** 2026-12-04
**Spec** [Feature spec](spec.md)

## Summary

Remove the untyped ensemble map from identity grouping and presence comparisons. Keep independent identity findings, expose skipped-source diagnostics in the CLI and ensemble status, and guard the existing identity projection destination against known transcription data.

## Technical Context

**Language and tests** Python 3.10+, pytest, existing Vue tests for the ensemble panel.
**Entry points** `entity_registry/registry.py` owns collection and projection. The MCP wrappers use the same CLI handlers. The ensemble status endpoint calls the shared collector.
**Storage** Registry YAML, reviewed identity artifacts, transcription glossary, and two existing JSON map paths. No stored schema change.
**Constraints** Preserve the raw projection shape, preserve existing reviewed-source applicability in ensemble and Summary Native workflows, and avoid interpreting an untyped map as identity evidence.

## Constitution Check

- **I, II.** The registry, recorded identity rulings, and glossary retain their own authority. Diagnostics and projection preflight consume recorded evidence with no automated identity rulings.
- **III, VI.** Collection and classification stay in the registry engine. CLI, MCP, and the ensemble UI consume the same logic.
- **VIII, IX.** An excluded source has an explicit explanation. The UI displays the result without offering a mutation.

The design passes these checks before and after design. It adds no model calls or writes to the source evidence.

## Project Structure

```text
entity_registry/registry.py              # shared checks and projection guard
entity_registry/resolve.py               # existing glossary parser, reused as appropriate
entity_registry/registry_mcp.py           # tool descriptions and existing CLI dispatch
server/routers/ensemble.py                # shared result forwarding
frontend/src/views/ensemble/              # skipped-source display and response type
tests/test_registry_import.py
tests/test_registry_mcp.py
tests/test_ensemble_registry_endpoint.py
```

## Delivery

1. Add regression fixtures for #216, existing reviewed grouping sources, and presence accounting. Replace tests that use the untyped ensemble map as proof of identity with tests using reviewed identity artifacts.
2. Separate source diagnostics from actionable findings. Include them in the CLI/MCP report and the ensemble status panel without changing the existing clean predicate.
3. Guard projection before either output is written. Exercise distinct files, recognized conflicts, malformed destinations, and stale identity output.
4. Run the [quickstart](quickstart.md) and confirm downstream consistency behavior.

## Design Artifacts

[Research](research.md) · [Data model](data-model.md) · [Interface contract](contracts/registry-check-project.md) · [Validation guide](quickstart.md)
