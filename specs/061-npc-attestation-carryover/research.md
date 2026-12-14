# Research: Honor Unchanged Attestations for Key NPC Dossier Carryover

**Feature**: `061-npc-attestation-carryover`  
**Date**: 2026-12-14  
**Spec**: [spec.md](spec.md)

All technical questions from the specification were resolved directly against the CampaignGenerator codebase (`pipelines/summary_native/key_npcs.py`, `pipelines/summary_native/synth.py`, `pipelines/summary_native/corpus.py`, `pipelines/summary_native/npc_publish.py`, `pipelines/summary_native/delta/attest.py`, `pipelines/summary_native/delta/npc_baseline.py`, `pipelines/summary_native/authority_inputs.py`, `server/routers/summary_native.py`, and `frontend/src/views/grounding/SummaryNative.vue`). No `NEEDS CLARIFICATION` items remain.

---

## R1. Per-Chapter Mention Detection (`_touched_chapters`)

- **Decision**: Replace the boolean `_touched(...) -> bool` check in `pipelines/summary_native/key_npcs.py` with a per-chapter collector `_touched_chapters(name, after, until, results, forms) -> set[int]` that returns the sorted set of added chapter numbers (`after < chapter <= until`) in which any checked note names the NPC (by canonical subject or whole-word match on any registered alias in `note.text`). Keep `_touched(...)` as a thin wrapper (`bool(_touched_chapters(...))`) if any internal caller or test invokes it directly.
- **Rationale**:
  - FR-001, FR-003, and FR-005 require knowing *which specific added chapters* mention the NPC so that:
    1. Untouched added chapters (e.g., ch 81 when only ch 80 mentions the NPC) never require an attestation (US1 scenario 3).
    2. Multiple attestations covering different added chapters (e.g., ch 80 and ch 81) combine cleanly (US1 scenario 4).
    3. Incomplete coverage can name the exact uncovered chapter(s) in the refusal diagnostic (US2 scenario 4, FR-007).
  - Note that a single checked note can cite multiple chapters (e.g., `[ch 070 / end; ch 071 / end]`); `_touched_chapters` must inspect every citation in `notes.cites(note.text)` and record every cited chapter satisfying `after < chapter <= until` whenever the note's subject or text matches the NPC.
- **Alternatives considered**:
  - *Keep boolean `_touched` and require attestations to cover every chapter in `(previous_until, until]`*: Rejected because it violates FR-003 (would unnecessarily break carryover when ch 81 is added and never mentions the NPC after ch 80 was attested).
  - *Narrow `_touched` to ignore mentions inside other NPCs' notes*: Explicitly rejected by GM ruling Q1 (Option A) to preserve Constitution Principle II (human checkpoint).

---

## R2. Published Dossier Content Fingerprint & Integrity Binding

- **Decision**: Compute `(body_sha, header_sha) = npc_publish.published_body_sha(text)` from the exact dossier text already read by `_read_sections` / `published_view` (or extend `PublishedView` / an internal read helper so each published dossier is read once per pass). An unchanged attestation matches the published dossier only when:
  1. `body_sha is not None and header_sha is not None and body_sha == header_sha` (proving the dossier body on disk has not been hand-edited away from its publish header), AND
  2. `rec.get("publication_sha256") == body_sha` (matching the exact 64-character lowercase hex digest that `delta/attest.py:attest()` binds to `bl.publication["body_sha256"]`).
- **Rationale**:
  - In `pipelines/summary_native/delta/attest.py` (lines 61–65) and `pipelines/summary_native/delta/npc_baseline.py` (lines 124–133), `publication_sha256` is ALWAYS the SHA-256 of the dossier body below line 1 (`npc_publish.published_body_sha(text)[0]`), NOT the SHA-256 of the whole file including the comment header. Matching against `published_body_sha` ensures exact parity with `delta npc attest`.
  - Requiring `body_sha == header_sha` when evaluating attestations catches hand-edited dossiers even if `publish_log.json` is absent or unread, while keeping same-range and untouched-carryover behavior backwards-compatible with existing unit-test fixtures that use synthetic header digests (e.g., `'1' * 64` in `tests/test_summary_native_key_npcs.py`).
  - Additionally, if `publish_log.json` is readable and contains an entry for `v.slug` whose `published_sha256` disagrees with `body_sha`, treat the attestation as stale (published dossier mismatch) rather than trusting an out-of-sync file.
- **Alternatives considered**:
  - *Require `npc_baseline.baseline_for(...)` with full draft-lineage validation inside `published_dossiers()`*: Rejected as too brittle for `synth`: `baseline_for` requires `publish_log.json` AND local `draft/<stem>.md` files under `npc_root/<range>/draft/`, which may not exist in minimal fixtures or remote-synced workspaces where only the published dossier and attestations are present, and `key_npcs.py:319` already establishes that the published dossier header is the authority for `synth`. Checking `body_sha == header_sha` (plus `publish_log.json` consistency when present) strictly enforces FR-002 and FR-006 without spurious failures.

---

## R3. Mapping Added Chapters to Current Summary Source Digests

- **Decision**: Pass an explicit `chapter_sources: dict[int, tuple[str, str]] | None = None` (mapping `chapter_number -> (campaign_relative_posix_path, current_sha256)`) from `synth.py` into `plan_key_npcs()` / `plan_planning_npcs()` / `published_dossiers()`. In `synth.py`, build `chapter_sources` directly from the already-loaded and freshness-checked corpus `manifest["files"]` (`{int(f["chapter"]): (str(f["path"]), str(f["sha256"])) for f in manifest["files"]}`), after `check_fresh(report, range_dir, root, manifest, registry_path)` has verified that every summary file on disk still matches `manifest["files"]`.
- **Rationale**:
  - `corpus.py:524-531` already records `{"path": pf.path, "chapter": pf.prefix_chapter, "sha256": sha256_file(...)}` for every chapter in `since..until` inside `range_dir/manifest.json`.
  - `synth.py:766-771` ALREADY loads `manifest` and runs `check_fresh(...)` before `plan_key_npcs`, so every `(path, sha256)` in `manifest["files"]` is guaranteed to equal the live file on disk for the active build.
  - When a unit test calls `published_dossiers(..., chapter_sources=...)` directly, passing `chapter_sources` makes testing deterministic and avoids implicit disk-glob assumptions.
  - If `chapter_sources` is `None` (e.g., an older caller that does not pass chapter source digests), attestation coverage cannot prove that any added chapter's current summary matches an attestation, so attestation lookup fails closed (cannot satisfy touched chapters).
- **Alternatives considered**:
  - *Have `key_npcs.py` re-glob `summaries/` on disk to find chapter files*: Rejected because `summaries_dir` is configurable (`--summaries` / `config.yaml`) and `key_npcs.py` does not own summary discovery; reading the freshness-verified `manifest["files"]` in `synth.py` is the single source of truth (Constitution Principle I & V).

---

## R4. Attestation Loading, Validation, and Cumulative Coverage

- **Decision**: Read attestation records from `<campaign>/docs/npcs/summary_native/delta/attestations/*.json` (using `npc_baseline.ATTESTATIONS_REL`), filtering and validating deterministically without LLM calls:
  1. For GM builds (`reader is None`): iterate `sorted((Path(campaign) / npc_baseline.ATTESTATIONS_REL).glob("*.json"))` if the directory exists.
  2. For restricted-audience builds (`reader is not None`, i.e., `support.bytes_for`): NEVER touch the raw filesystem for `ATTESTATIONS_REL`. Only read files if explicitly passed via `attestation_paths` (which for non-GM audiences is empty/omitted unless explicitly granted by `SupportSnapshot`). This guarantees fail-closed isolation and zero leakage of GM-only files or `reason` strings (FR-011).
  3. Parse each JSON defensively (`OSError`, `ValueError`, non-dict -> skip silently as malformed, never crash, fail closed per FR-006).
  4. Match records belonging to the NPC by `rec.get("slug") == v.slug` (falling back to canonicalized `rec.get("subject")` matching `v.name` casefolded through `forms` when `slug` matches `npc_slug.slug_for(v.name)`).
  5. Require `rec.get("scope") == "unchanged_through_added_sources"`, non-empty string `rec.get("id")`, non-empty `rec.get("reason")` (stripped), and valid 64-hex `rec.get("publication_sha256")`.
  6. Partition matching-scope records for the NPC into:
     - **Current-dossier attestations**: `body_sha == header_sha` (and publish-log consistent when logged) AND `rec["publication_sha256"] == body_sha`.
     - **Superseded-dossier attestations**: `rec["publication_sha256"] != body_sha` (or `body_sha != header_sha`).
  7. For each touched chapter `c` in `sorted(touched_chapters)` with `(rel_path, cur_sha) = chapter_sources[c]`:
     - Chapter `c` is **covered** if any current-dossier attestation has an `added_sources` dict entry with `sha256 == cur_sha` (validated 64-hex). Record the covering attestation ID(s) (selecting the newest matching attestation per chapter in deterministic sorted order, deduplicated preserving order).
     - If chapter `c` is NOT covered, check whether any current-dossier attestation has an `added_sources` entry whose normalized path matches `rel_path` (normalized POSIX relative path, stripped of leading `./`) with a *different* `sha256` -> classify chapter `c` as **stale-summary**.
  8. All touched chapters covered -> carryover succeeds (`view = v`, `carried_from = v.range`, `carried_attestations = tuple(covering_ids)`).
  9. Otherwise -> fail closed with a specific diagnostic reason (see R5).
- **Rationale**:
  - Matching `added_sources` by `sha256 == cur_sha` matches `delta/attest.py:covering_attestation()` (`wanted <= have` by sha256), while using path comparison as a secondary signal accurately detects "added chapter summary changed since attestation" for FR-007 diagnostics.
  - Cumulative coverage across multiple valid attestations for the same `publication_sha256` directly satisfies FR-003 without requiring the GM to re-attest previously attested chapters.
- **Alternatives considered**:
  - *Require a single attestation to list every added chapter*: Rejected because each session's `delta` run creates a separate plan and attestation for that session's new chapter(s); requiring one monolithic attestation would break multi-chapter carryover (US1 scenario 4).
  - *Require exact path equality AND sha256 equality to accept coverage*: Rejected because `delta npc attest` normalizes paths via `_rel(root, s.path)`, while external/symlinked paths could differ in spelling even when the exact file bytes (SHA-256) match. SHA-256 equality over full chapter markdown files is cryptographically unique; path comparison is still used to detect stale summaries when SHA-256 differs.

---

## R5. Diagnostic Reasons & Refusal Guidance

- **Decision**:
  1. Preserve the existing prefix `f"published for {v.range}, not {rng}; "` and include `"checked notes name this NPC in the added chapters"` in the base missing-attestation message so existing tests and operators recognize it immediately, while distinguishing all FR-007 failure causes:
     - **No attestation at all** (or `chapter_sources` absent):  
       `published for {v.range}, not {rng}; checked notes name this NPC in the added chapters (no covering unchanged attestation)`
     - **Hand-edited / modified dossier or attestation bound to older published dossier**:  
       `published for {v.range}, not {rng}; checked notes name this NPC in the added chapters; unchanged attestation is stale (published dossier changed)`
     - **Chapter summary edited after attestation**:  
       `published for {v.range}, not {rng}; checked notes name this NPC in the added chapters; unchanged attestation is stale (added chapter summary changed: ch 080)`
     - **Partial coverage (some touched chapters covered, others uncovered)**:  
       `published for {v.range}, not {rng}; checked notes name this NPC in the added chapters; unchanged attestation is incomplete (uncovered added chapters: ch 081)`
  2. In `refusal_message(plan, since, until, npc_root_flag=None, doc="world_state")`:
     - Keep all existing lines intact (`npc-draft`, `npc-verify`, `npc-compose`, `npc-publish`, `--fallback-npc-lines`).
     - Whenever at least one missing NPC in `plan` was refused due to added-chapter mentions (missing, incomplete, or stale attestation), include a dedicated guidance block showing the delta unchanged-attestation workflow:
       ```text
       or, if an NPC is unchanged through the added chapter(s), attest them via the delta workflow:
         summary_native delta npc attest --plan <plan-id> "<name>" --publication <published-sha256> --reason "<why unchanged>"
       ```
       (naming the specific attested-eligible NPC(s) and, when available from the published dossier header, their exact `<published-sha256>` or placeholder).
- **Rationale**:
  - Directly satisfies FR-007 and FR-008 and breaks the UX dead-end for campaigns with `config/summary-native-publication.json` (remote-publication latch), where `npc-publish` is blocked locally.
  - Preserves 100% of existing assertions in `tests/test_summary_native_key_npcs.py` and `tests/test_summary_native_followups.py`.
  - Also flows automatically into `state/missing_dossiers.json` (and `state/planning_missing_dossiers.json`), which `server/routers/summary_native.py` and `SummaryNative.vue` already read and display (`{name, state}`).
- **Alternatives considered**:
  - *Replace the `npc-draft..npc-publish` lines with `delta npc attest` when the remote-publication latch file exists*: Rejected for two reasons — first, an NPC with a real change in the added chapter still needs drafting/updating (not attestation); second, showing both paths whenever added-chapter mentions triggered the refusal is clearer and keeps refusal formatting uniform across campaigns.

---

## R6. Carryover Provenance in Reports & Synth Run Record

- **Decision**:
  1. Add `carried_attestations: tuple[str, ...] = ()` to `KeyNpc` (default empty tuple, fully backwards-compatible with positional/keyword callers).
  2. In `report_md()` (`key_npcs_report.md`) and `planning_report_md()` (`planning_npcs_report.md`):
     - When `k.carried_from` is set and `k.carried_attestations` is empty (untouched carryover), keep the exact existing line:
       `- {k.name}: carried over from {k.carried_from}`
     - When `k.carried_from` is set and `k.carried_attestations` is non-empty (attested carryover), render:
       `- {k.name}: carried over from {k.carried_from} (unchanged attestation: {', '.join(k.carried_attestations)})`
     - Never emit `rec["reason"]` into restricted-audience reports; IDs only in `report_md` / `planning_report_md`.
  3. In `synth.py`'s run `record.json` under `key_npcs.selected`, include optional `"carried_from": k.carried_from` and `"carried_attestations": list(k.carried_attestations)` when non-empty (or always present/omitted cleanly) so run provenance on disk captures attested carryovers too.
- **Rationale**:
  - Satisfies FR-009, FR-011, and Constitution Principle VIII (*State is Discoverable*).
  - Preserves the exact string `'carried over from ch002-070'` expected by `tests/test_summary_native_followups.py:136`.
- **Alternatives considered**:
  - *Add a separate `## Attested Carryovers` section*: Rejected as unnecessary churn; annotating the existing carryover line keeps `key_npcs_report.md` and `planning_npcs_report.md` compact and immediately readable alongside untouched carryovers.

---

## R7. UI Parity & CLI Surface (Constitution Principles VI, XI, XII)

- **Decision**: Introduce **no new CLI flag** and **no new config key**. All behavior is automatic inside the deterministic dossier-eligibility gate invoked by `summary_native synth world_state` and `summary_native synth planning`.
- **Rationale**:
  - `server/routers/summary_native.py` invokes `summary_native synth ...` via subprocess (Principle VI) and exposes `missing_dossiers` / `planning_missing_dossiers` and `key_npcs_report.md` / `planning_npcs_report.md` directly to `SummaryNative.vue`.
  - `DeltaRun.vue` already exposes `POST /plans/{plan_id}/npc/{subject}/attest` for recording unchanged attestations in the UI.
  - Therefore, both CLI and UI immediately share the exact same carryover behavior, refusal diagnostics, and report output with zero UI-router drift (Principles VI, XI, XII).
- **Alternatives considered**:
  - *Add a `--honor-attestations` opt-in flag*: Rejected — honoring valid GM-signed unchanged attestations should be the default behavior, not an extra flag operators have to remember (Principle VIII & XII).
