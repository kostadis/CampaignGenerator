# Implementation Plan — Transcript sense check

**Branch** `codex/481-transcript-sense-check` · **Date** December 16, 2026 · [Spec](spec.md)

## Summary

Add a sense-check stage after the spell pass and before Stage 0 consistency and enhancement. Scan the effective transcript locally for sound-alike words, rules-context substitutions, and nearby repetitions with changed wording. A bounded model pass triages those candidates. The GM reviews exact cues and records approved wording through the existing transcript correction ledger.

## Technical Context

| Area | Design |
| --- | --- |
| Language | Python 3.10+ for the CLI and engine. Vue and TypeScript for the existing Session Doc Editor. |
| Dependencies | Existing VTT parser and correction models, CampaignGenerator backend adapters, registry and glossary readers, subprocess runner, and atomic file writer. Keep phonetics available in the installed CLI without loading a personal skill directory. |
| Storage | Versioned JSON run report and saved review decisions alongside the selected session. Existing version 1 correction record holds approved cue wording. |
| Testing | Pytest with a sanitized fixture and stubbed backend. Separate replay against the authorized campaign checkout. Existing editor unit and route tests cover invocation. |
| Budget | One session per invocation. Reference targets remain at most 100 model-assessed cues and at most 40 cues presented for review. Candidate limits and assessed coverage appear in the report. |
| Scope | One discovery engine, an explicit record step, and existing transcript regeneration. Source audio access is optional and read-only. |

## Constitution Check

| Principle | Before research and after design |
| --- | --- |
| I, II, IV — Custody, GM decision, verbatim | Pass. Findings are draft artifacts. Explicit decisions bind exact source text and never overwrite raw evidence. |
| III, V — Retrieval and adapter boundaries | Pass. Local vocabulary and candidate discovery complete before calling model adapters. The model receives only bounded candidate evidence. |
| VI, VIII, IX, XI — CLI and UI | Pass. The CLI owns validation and follows the existing file-backed session workflow. The editor exposes both operations and their inputs through the subprocess runner. The reviewer supplies the decisions. |
| VII, X — Reuse and explicit selection | Pass. One explicit session is scanned, and the record step uses a saved report and decisions without invoking a model again. |
| XII, XIII — Option and storage compatibility | Pass. Reuse the existing session, model, and boundary option vocabulary. The version 1 correction schema is unchanged. |
| XIV, XV — Command discovery and architecture | Pass. Add the command to `cg` discovery, update the pipeline order and architecture map, and record the discovery and custody boundary in an ADR. |

## Project Structure

### Documentation

- [Research and decisions](research.md)
- [Data model](data-model.md)
- [CLI and editor contracts](contracts/cli-and-editor.md)
- [Quickstart validation](quickstart.md)

### Source Code

- `session_doc/sd_sense_check.py` owns command parsing and orchestration. A sibling sense-check module owns candidate discovery and assessed results.
- `campaignlib/vtt.py` and `campaignlib/transcript_corrections.py` remain the sources for cue and correction semantics. Add a narrowly scoped merge operation for approved edits and share the record-write guard with the existing import command.
- `pyproject.toml` and `pipelines/cli.py` register the command.
- `server/routers/scene_editor.py` and `frontend/src/views/session/SessionDocEditor.vue` expose the scan and record invocations.
- `docs/design/SkillPipelineOrder.md`, `docs/core/architecture.md`, the architecture decision records, and the transcript corrections guide document the integration.
- `tests/` covers candidate logic, reports, custody, and CLI/server parity. `frontend/src/` covers editor invocation and outcome presentation.

## Delivery Sequence

1. Establish the three-cue fixture, independent controls, and exact reference replay inputs. Prove local ranking admits the target cues under the candidate budget before tuning model prompts.
2. Implement scan, bounded model triage, and run reports. Exercise empty, incomplete, and over-budget runs.
3. Implement approved-record integration and verify that the existing regeneration CLI materializes the expected VTT.
4. Expose invocation in the editor and command discovery, update architecture and pipeline docs, and run the replay and control checks.

## Complexity Tracking

No constitution exceptions required.
