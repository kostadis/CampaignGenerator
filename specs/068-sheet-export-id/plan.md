# Implementation Plan: Attribute Sheets by Export ID

**Branch** `codex/312-sheet-export-id` | **Spec** [Attribute Sheets by Export ID](spec.md)

## Summary

Make roster-backed `dnd_sheet` imports resolve the submitted D&D Beyond export ID to one character in `party.yaml` before starting the conversion backend. Preflight the selected set, report invalid or competing inputs, and pass only eligible inputs to the existing locked archive-and-replace path. Expose the optional character ID in the existing party roster editor and stream the same outcomes through the Setup page.

## Technical Context

| Area | Existing system and target |
|------|----------------------------|
| Runtime | Python 3.10+, Pydantic and YAML roster models, FastAPI subprocess route, Vue 3 and TypeScript |
| Storage | Campaign `config/party.yaml`, source PDFs, live Markdown sheets, existing level archive directories |
| Interfaces | Existing `dnd_sheet` command, Setup → D&D Sheet page and shared party roster editor |
| Performance | One bounded in-memory preflight over the selected PDFs and roster. No model initialization if roster preflight admits no input. |
| Verification | Pytest for CLI, roster persistence and router forwarding, Vitest for the roster editor, Chromium for the conversion workflow at 1280×720 and 1024×600 |
| Scope | Deterministic attribution and per-file custody in roster mode. Preserve existing independent explicit-output conversions. |

## Constitution Check

Pre-design and post-design checks pass.

| Principle | Design check |
|-----------|--------------|
| I. Disk is Truth, the Model is a Draft | The authored party roster owns the mapping and destination. Rendered Markdown is output. |
| II. The Human Checkpoint is Non-Negotiable | The GM binds the ID to a character and selects inputs before conversion. The model cannot choose the destination. |
| III. Retrieval and Render are Separated | The CLI resolves input identity and destination before invoking the existing renderer. |
| IV. Verbatim is Sacred | No change to source PDFs or transcript handling. The existing sheet renderer and roster reconciliation continue to own the generated wording. |
| V. One Seam per Boundary | Reuse the existing backend client and conversion call. |
| VI. CLI is the Engine, UI is a Face | Keep attribution in the CLI. The Setup route forwards paths and streams outcomes. |
| VII. Extract Once, Synthesize Deliberately | One conversion per eligible input and zero for preflight refusals. |
| VIII. State is Discoverable | Persist the mapping in party config and show matched destinations, refusals and outcomes per file. |
| IX. The UI Mechanizes; Claude Converses | The existing editor saves the same file the CLI reads. Sharing a player does not collapse character mappings. |
| X. Selection is Explicit; There is No Silent “All” | Inspect the explicit path list. An empty selection starts no conversion. |
| XI. Parity is Bidirectional | Both CLI and Setup support the same roster-backed import. The party editor exposes the optional ID. |
| XII. One Spelling per Option | Keep the existing flags and use `dndbeyond_id` consistently on character records. |
| XIII. Breaking State Changes Migrate Out of Band | The optional field is additive. A missing field remains valid roster data. Legacy renamed PDFs receive a refusal in roster mode. |
| XIV. Every CLI Command Is Discoverable Through `cg` | Extend the existing registered `dnd_sheet` command. |
| XV. The Architecture Map Moves With the Code | Existing package, route and frontend boundaries suffice. |
| XVI. Consistent UI and Reachable Controls | Reuse roster inputs, path fields and streamed feedback. Visually review both declared desktop sizes and test reaching diagnostics and actions by pointer and keyboard. |

## Project Structure

### Documentation (this feature)

```text
specs/068-sheet-export-id/
├── spec.md
├── plan.md
├── research.md
├── data-model.md
├── contracts/sheet-import.md
└── quickstart.md
```

### Source Code (repository root)

```text
campaignlib/party_config.py
campaignlib/sheet_naming.py
pipelines/content_ingest/dnd_sheet.py
server/party_config_service.py
server/routers/setup.py
frontend/src/components/shared/PartyConfigEditor.vue
frontend/src/views/setup/DndSheet.vue
tests/test_party_config.py
tests/test_party_config_service.py
tests/test_sheet_naming.py
tests/test_dnd_sheet.py
tests/test_setup_routes.py
frontend/src/components/shared/PartyConfigEditor.test.ts
frontend/e2e/dnd-sheet.spec.ts
```

Keep output-mode selection in the existing command and pass identical rules through the web adapter. Keep character-ID parsing and destination verification model-free. Preserve the existing sheet destination check, name/player stamping, and archive transaction.

## Implementation Sequence

1. Add optional ID parsing, persistence and editable roster coverage. Reject new duplicate mappings on roster writes. Inspect hand-edited duplicate mappings by ID during importer preflight so unaffected inputs can still be reported and converted.
2. Preflight submitted original basenames, readable source paths, unique roster matches, validated destinations and collisions before creating the model client. Treat an explicitly supplied missing or invalid roster as a roster error.
3. Give each eligible input a fixed destination and reuse the existing conversion, roster-owned metadata and locked archive installation. Report per-file failures and preserve safe outcomes for other files.
4. Update import guidance, confirm CLI/web parity, and exercise the tests and visual review described in the [quickstart](quickstart.md).

## Complexity Tracking

No constitution exceptions. ID attribution removes Feature 008’s prior reliance on model output for destination selection.
