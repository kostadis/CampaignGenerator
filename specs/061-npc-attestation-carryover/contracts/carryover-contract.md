# Interface Contract: Key NPC Dossier Carryover & Attestation Verification

**Feature**: `061-npc-attestation-carryover`  
**Date**: 2026-12-14  
**Spec**: [spec.md](spec.md) | **Data Model**: [data-model.md](data-model.md)

---

## 1. CLI Contract (`summary_native synth world_state` / `summary_native synth planning`)

- **Flags**: **Unchanged.** No new CLI flag or config option is added (Constitution Principles XI & XII).
- **Exit Codes**:
  - `0`: Build succeeds (including when one or more selected Key NPCs are carried over via valid unchanged attestations).
  - `2`: Build refuses before any model call or draft write when one or more selected Key NPCs lack a usable dossier (and `--fallback-npc-lines` was not passed).

### Refusal Diagnostic Strings (`KeyNpc.missing` & `missing_dossiers.json[].state`)

All added-chapter mention refusals preserve the prefix `published for <prior_range>, not <target_range>; checked notes name this NPC in the added chapters` and append the exact failure cause:

| Condition | Exact `missing` String |
| --- | --- |
| Mentioned in added chapters, no attestation covers them | `published for <prior>, not <target>; checked notes name this NPC in the added chapters (no covering unchanged attestation)` |
| Dossier modified/republished since attestation (or hand-edited header mismatch) | `published for <prior>, not <target>; checked notes name this NPC in the added chapters; unchanged attestation is stale (published dossier changed)` |
| Added chapter summary edited since attestation | `published for <prior>, not <target>; checked notes name this NPC in the added chapters; unchanged attestation is stale (added chapter summary changed: ch <NNN>[, ...])` |
| Some mentioned added chapters covered, others uncovered | `published for <prior>, not <target>; checked notes name this NPC in the added chapters; unchanged attestation is incomplete (uncovered added chapters: ch <NNN>[, ...])` |
| Failed verification (even if attestation exists) | `failed verification (published with verify: <verdict>; published for <prior>, build <target>)` |
| Different start chapter or future end chapter | `published for <prior>, not <target>` |

### Refusal Guidance (`key_npcs.refusal_message`)

When at least one missing NPC in `plan` has an added-chapter mention refusal (`checked notes name this NPC in the added chapters` in `k.missing`), `refusal_message()` outputs the existing draft/verify/compose/publish lines AND appends one copy-pasteable attestation command per such NPC (substituting `k.published_sha` when the published dossier header/body is intact, else `<published-sha256>`):

```text
or, if an NPC is unchanged through the added chapter(s), attest them via the delta workflow:
  summary_native delta npc attest --plan <plan-id> "<name>" --publication <k.published_sha or <published-sha256>> --reason "<why unchanged>"
or pass --fallback-npc-lines to write a code-built line (no dossier) for each of them.
```

*(Existing tests checking `npc-draft`, `npc-verify`, `npc-compose`, `npc-publish`, and `--fallback-npc-lines` continue to pass unchanged.)*

---

## 2. Python Module Contract (`pipelines/summary_native/key_npcs.py`)

### `_touched_chapters`

```python
def _touched_chapters(
    name: str,
    after: int,
    until: int,
    results: Sequence[notes.CheckedChunk],
    forms: dict[str, str],
) -> set[int]:
    """Added chapter numbers (after < ch <= until) in which any checked note names this NPC."""
```

`_touched(...) -> bool` remains available as `bool(_touched_chapters(...))`.

### `published_dossiers`

```python
def published_dossiers(
    campaign: Path,
    rng: str,
    *,
    results: Sequence[notes.CheckedChunk] | None = None,
    forms: dict[str, str] | None = None,
    paths: Sequence[Path] | None = None,
    reader=None,
    chapter_sources: dict[int, tuple[str, str]] | None = None,
    npc_root: Path | None = None,
    attestation_paths: Sequence[Path] | None = None,
) -> tuple[dict[str, PublishedView], dict[str, str]]:
```

- Return signature remains `(usable, unusable)` so every existing caller remains source-compatible.
- Optional companion helper (or internal map returned to `plan_key_npcs`) exposes `{canon_key: tuple[str, ...]}` of covering attestation IDs for attested carryovers and `{canon_key: str}` of intact `published_sha` digests for added-chapter-refused dossiers without breaking the 2-tuple public signature of `published_dossiers`.
- **`npc_root` & `publish_log.json` rule**: When `npc_root` is `None`, it defaults to `Path(campaign) / schema.DEFAULT_NPC_ROOT`. On GM builds (`reader is None`), if `publish_log.json` is absent or unreadable, degrade safely without refusing (matching `key_npcs.py:316-319`); when readable and containing `slug`, require `log[slug].get("published_sha256") == body_sha` to validate an attestation.
- **Restricted-audience invariant**: When `reader is not None`, `published_dossiers` MUST NOT call `.glob()` or `.read_text()` on the raw filesystem under `docs/npcs/summary_native/delta/attestations/` or read `publish_log.json` from raw disk. It reads attestations ONLY from `attestation_paths` via `reader` (and when `attestation_paths` is `None` or empty, treats no attestations as authorized and fails closed).

### `plan_key_npcs` & `plan_planning_npcs`

- Accept optional `chapter_sources: dict[int, tuple[str, str]] | None = None` and `attestation_paths: Sequence[Path] | None = None` (defaulting to `None`).
- Populate `KeyNpc.carried_attestations: tuple[str, ...]` with the ordered covering attestation ID(s) when a dossier is carried over via unchanged attestation, or `()` otherwise.
- `synth.py` passes `chapter_sources={int(f["chapter"]): (str(f["path"]), str(f["sha256"])) for f in manifest["files"]}` (and `attestation_paths=()` when `support is not None`) to both `plan_key_npcs` and `plan_planning_npcs`.

---

## 3. Report & Provenance Contract

### `key_npcs_report.md` & `planning_npcs_report.md`

Under `## Selected (order)`:
- Untouched carryover:
  `- <Name>: carried over from <chAAA-BBB>`
- Attested carryover:
  `- <Name>: carried over from <chAAA-BBB> (unchanged attestation: <att-id-1>[, <att-id-2>])`
- GM attestation `reason` text is NEVER written to restricted-audience outputs or reports.

### `record.json` (`key_npcs.selected[]`)

Each entry retains existing keys and adds carryover provenance:
```json
{
  "name": "Davra Jassur",
  "reason": "recurring",
  "dossier": "docs/npcs/davra-jassur.md",
  "sha256": "<file-sha256>",
  "missing": null,
  "carried_from": "ch002-079",
  "carried_attestations": ["att-davra-jassur-a1b2c3d4e5f6-1"]
}
```

---

## 4. UI / Server Contract

- `server/routers/summary_native.py` requires **no route changes**: it invokes `summary_native synth` via subprocess and already serves `missing_dossiers` / `planning_missing_dossiers` and `key_npcs_report.md` / `planning_npcs_report.md`.
- `frontend/src/views/grounding/SummaryNative.vue` requires **no schema changes**: it already displays each `{name, state}` in `missing_dossiers` / `planning_missing_dossiers`.
- `frontend/src/views/grounding/DeltaRun.vue` already provides the attestation form (`POST /plans/{plan_id}/npc/{subject}/attest`).
