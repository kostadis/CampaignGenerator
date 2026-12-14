# Quickstart Validation Guide: Honor Unchanged Attestations for Key NPC Dossier Carryover

**Feature**: `061-npc-attestation-carryover`  
**Spec**: [spec.md](spec.md) | **Contract**: [contracts/carryover-contract.md](contracts/carryover-contract.md)

---

## Prerequisites

- Working directory: feature worktree `worktrees/061-npc-attestation-carryover` on branch `061-npc-attestation-carryover`.
- Test environment: `/home/kostadis/.venv/bin/pytest` (verified to import `pipelines.summary_native` from the worktree via `tests/conftest.py`).

---

## Validation Scenarios

### 1. Deterministic Guard & Existing Regression Suite

Run the LLM-isolation guard and existing Key NPC / carryover / delta-attestation tests:

```bash
cd /home/kostadis/src/CampaignGenerator/worktrees/061-npc-attestation-carryover
pytest -q \
  tests/test_summary_native_no_llm.py \
  tests/test_summary_native_key_npcs.py \
  tests/test_summary_native_planning.py \
  tests/test_summary_native_routes.py \
  tests/test_summary_native_followups.py \
  tests/test_delta_attest.py
```

**Expected outcome**: All existing tests pass; `test_summary_native_no_llm.py` confirms `key_npcs.py` remains free of model calls and forbidden imports.

---

### 2. US1 — Attested Carryover in `world_state` and `planning` (Including Multi-Chapter & Remote Latch)

Validate through targeted unit and CLI integration tests (see [contracts/carryover-contract.md](contracts/carryover-contract.md)):

1. **Incidental mention + valid attestation (`world_state` & `planning`)**:
   - Fixture with a verified published dossier for `ch002-079`, a chapter 80 checked note mentioning the NPC (or alias) inside another NPC's note, remote-publication latch file present, and a valid `delta npc attest` record bound to `published_body_sha` and chapter 80's current summary `sha256`.
   - Run `summary_native synth world_state` and `summary_native synth planning` for `ch002-080`.
   - **Expected**: Exit code `0` for both; dossier from `ch002-079` reused without `--fallback-npc-lines`; published dossier bytes and header untouched (FR-010).
2. **Multi-chapter mixed coverage**:
   - Ch. 80 mentioned + attested, Ch. 81 untouched -> build for `ch002-081` succeeds.
   - Ch. 80 mentioned + attested (`att-1`), Ch. 81 mentioned + attested (`att-2`), both bound to the same `publication_sha256` -> build for `ch002-081` succeeds and records both attestation IDs.

---

### 3. US2 — Fail-Closed Staleness, Completeness, and Refusal Guidance

Run builds against negative fixtures and assert exit code `2` before any model call or draft file write:

1. **No attestation**: Refuses with `(no covering unchanged attestation)` and includes `summary_native delta npc attest` guidance alongside `npc-draft..npc-publish`.
2. **Edited chapter summary**: Chapter 80 summary modified after attestation (and corpus rebuilt) -> refuses with `unchanged attestation is stale (added chapter summary changed: ch 080)`.
3. **Modified or republished dossier**: Published dossier body/header changed after attestation -> refuses with `unchanged attestation is stale (published dossier changed)`.
4. **Incomplete multi-chapter coverage**: Ch. 80 attested, Ch. 81 mentioned without attestation -> refuses with `unchanged attestation is incomplete (uncovered added chapters: ch 081)`.
5. **Failed verification / wrong start / future end / malformed JSON / wrong scope**: All refuse; zero silent carryovers.
6. **Restricted audience (`audience != "gm"`)**: Attestation files on disk are NOT read when absent from `SupportSnapshot`; build fails closed and never leaks GM `reason` text.

---

### 4. US3 — Build Report & Run Provenance

Inspect `key_npcs_report.md`, `planning_npcs_report.md`, and `state/runs/<run-id>/record.json` after a successful build containing both an untouched carried-over NPC and an attested carried-over NPC:

- **Expected**:
  - Untouched NPC line: `- <NPC A>: carried over from ch002-079`
  - Attested NPC line: `- <NPC B>: carried over from ch002-079 (unchanged attestation: <att-id>)`
  - `record.json` records `carried_from` and `carried_attestations` for each selected NPC.
