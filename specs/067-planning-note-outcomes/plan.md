# Implementation Plan: Planning Note Outcomes

**Branch** `codex/516-planning-note-outcomes` | **Date** 2026-12-16 | **Spec** [Planning Note Outcomes](spec.md)

## Summary

Finish #516 in the existing Summary Native planning run. Use the selected, approved authority records to order eligible plots and produce a labeled, source-linked planning block. Compare selected future prep against the latest included chapter and its authored session date. Stream diagnostics before synthesis and retain them in the run record.

## Technical Context

| Area | Existing system and target |
|------|----------------------------|
| Language | Python 3.10+ pipeline and FastAPI subprocess routes, Vue 3 and TypeScript |
| Dependencies | Pydantic 2, existing YAML reader, Python standard library dates and graph traversal, existing SSE |
| Storage | Campaign authority ledger and its reviewed note anchors, validated Summary Native corpus, checked notes, planning draft and run JSON |
| Platform | Existing local CLI and Summary Native web interface |
| Testing | Pytest fixtures and captured model calls, route test, Playwright run-stream test, frontend build |
| Performance | No additional model calls or remote requests. Order only the eligible open plots and read date metadata from the validated session inputs. |
| Scope | Planning note selection, Active Plots, DM Notes, warnings and freshness for one selected chapter range and audience at a time |

## Constitution Check

Pre-design and post-design checks pass. The design requires no exemptions.

| Principle | Design check |
|-----------|--------------|
| I. Disk is Truth, the Model is a Draft | The authored ledger, note anchors, and session summaries supply the inputs. The output is a draft. |
| II. The Human Checkpoint is Non-Negotiable | Ledger stage/apply approves an explicit order. The renderer has no authority to infer, change, or settle it. |
| III. Retrieval and Render are Separated | Resolve audience, note bytes, scope, ordering, and dates before handing checked play evidence to render jobs. |
| IV. Verbatim is Sacred | Preserve cited play evidence and source links. Quote labeled reviewed note sections in Markdown that preserves their hierarchy without allowing injected draft headings. |
| V. One Seam per Boundary | Use the authority readers, corpus loader, and existing model backend. |
| VI. CLI is the Engine, UI is a Face | The CLI computes and emits diagnostics. The router forwards them through the existing stream. |
| VII. Extract Once, Synthesize Deliberately | Reuse the checked extraction and existing synthesis jobs. |
| VIII. State is Discoverable | Store ordering evidence, warnings, date basis, and note provenance in the run record. |
| IX. The UI Mechanizes; Claude Converses | The existing ledger panel stages the authored record. The planning UI displays reviewed inputs and results. |
| X. Selection is Explicit; There is No Silent “All” | Retain the configured exact-file or scoped-glob selection and reviewed selection digest. |
| XI. Parity is Bidirectional | Cover the CLI and web review, generation stream, and draft view in the same delivery. |
| XII. One Spelling per Option | Use the same optional authority fields in every entry point. The existing synthesis options suffice. |
| XIII. Breaking State Changes Migrate Out of Band | New note fields are optional and omitted when unset. Older records keep their canonical digests. The design adds no breaking state change. |
| XIV. Every CLI Command Is Discoverable Through `cg` | Extend the existing authority and synthesis commands. |
| XV. The Architecture Map Moves With the Code | Work fits current pipeline, router, and view boundaries. |

## Project Structure

### Documentation

```text
specs/067-planning-note-outcomes/
├── spec.md
├── plan.md
├── research.md
├── data-model.md
├── contracts/planning-synthesis.md
├── quickstart.md
└── checklists/requirements.md
```

### Source Code

```text
pipelines/summary_native/
├── authority.py             # Optional authored note metadata
├── authority_cli.py         # Review and preview payloads
├── authority_inputs.py      # Audience-scoped selection and captured provenance
├── corpus.py / parse.py    # Reuse validated summary inputs and Date metadata
├── freshness.py            # Existing run/draft freshness gate
├── synth.py                # Plan before invoking render jobs
├── planning_outcomes.py    # Resolve reviewed plot order, labeled notes, and prep timing
├── state_sections.py       # Assemble ordered plots
└── thread_attach.py        # Existing eligible plots and recency baseline
server/routers/summary_native.py
frontend/src/views/grounding/SummaryNative.vue
frontend/src/components/AuthorityLedgerPanel.vue
frontend/src/components/shared/RunPanel.vue
tests/test_summary_native_authority_*.py
frontend/e2e/summary-native-state.spec.ts
docs/cli/summary_native_authority.md
```

**Structure decision** — Keep the ordering and prep comparison adjacent to Summary Native planning, with one reviewed input snapshot per run. Reuse the current command and route, and keep browser changes to displaying the new reviewed metadata and stream output.

## Implementation Sequence

1. Extend reviewed note metadata and the existing preview. Confirm digest compatibility for legacy records and exercise the GM-only and mixed-audience selection cases before building output.
2. Resolve explicit order constraints after attaching checked notes to ratified open threads. Use the resolved order for both planning prompts and final rendering. Add fallback diagnostics and retain source references for applied constraints.
3. Assemble labeled prospective and unresolved material under DM Notes from reviewed sections. Remove planning-only inputs from history-facing render jobs and keep structural fallbacks available when a model body is absent or rejected.
4. Derive the latest validated session reference, emit prep diagnostics through the run stream before model construction, and keep the basis with run provenance and freshness checks.
5. Verify the representative campaign fixture, audience negatives, recorded run data, CLI/web parity, and the GM review exercise in the [quickstart](quickstart.md).

## Complexity Tracking

No constitution exceptions.
