# Data Model: Honor Unchanged Attestations for Key NPC Dossier Carryover

**Feature**: `061-npc-attestation-carryover`  
**Date**: 2026-12-14  
**Spec**: [spec.md](spec.md) | **Research**: [research.md](research.md)

No on-disk schema changes or migrations are introduced. This feature reads existing on-disk artifacts (published NPC dossiers, corpus `manifest.json`, optional `publish_log.json`, and existing delta unchanged-attestation JSON records) and extends the in-memory `PublishedView` / `KeyNpc` structures and report/run-record outputs.

---

## 1. Existing On-Disk Artifacts (Read-Only)

### 1.1 Published NPC Dossier (`docs/npcs/<slug>.md`)

- **Header line (line 1)**:
  ```text
  <!-- published by summary_native npc-publish | source: summary_native | npc: <name> | range: ch<NNN>-<NNN> | ... | verify: <verdict> | published sha256: <64-hex> -->
  ```
- **Body**: Everything after the first `\n`.
- **Integrity invariant (for attestation matching)**:
  - `body_sha, header_sha = npc_publish.published_body_sha(text)`
  - Valid for attestation binding iff `body_sha is not None`, `header_sha is not None`, `body_sha == header_sha`, and (on GM builds when `publish_log.json` under `npc_root` is readable and contains `slug`) `log[slug].get("published_sha256") == body_sha`. When `reader is not None` (restricted audience), `publish_log.json` is never read from raw disk.
- **Immutability rule (FR-010)**: Carryover NEVER modifies the dossier file, its header range, or `publish_log.json`.

### 1.2 Unchanged Attestation (`docs/npcs/summary_native/delta/attestations/<id>.json`)

Produced by `pipelines/summary_native/delta/attest.py` (`Attestation` Pydantic model):

| Field | Type | Validation Rule for Carryover |
| --- | --- | --- |
| `id` | `str` | Must be a non-empty string (e.g., `att-davra-jassur-a1b2c3d4e5f6-1`). Recorded in build reports. |
| `slug` | `str` | Must match the published dossier's slug (or canonicalized `subject` matches the dossier's canonical NPC name). |
| `subject` | `str` | Canonical display name of the NPC. |
| `publication_sha256` | `str` | Must be lowercase 64-hex and equal the published dossier's current `body_sha`. |
| `horizon` | `int \| None` | Informational (the unchanged horizon). |
| `added_sources` | `list[dict]` | Each entry is `{"path": str, "sha256": str}`. A chapter `c` with `(rel_path, cur_sha)` is covered iff at least one entry has a valid 64-hex `sha256 == cur_sha`. An entry whose normalized `path` matches `rel_path` with a different `sha256` signals a stale summary. |
| `reason` | `str` | Must be a non-empty string (stripped). Never emitted into restricted-audience reports or outputs. |
| `scope` | `str` | Must equal `"unchanged_through_added_sources"`. Any other scope is ignored. |
| `plan_id` | `str \| None` | Optional delta plan identifier. |
| `created_at` | `str` | ISO-8601 timestamp. |

Malformed JSON files, unreadable files, non-dict payloads, or records missing required fields are skipped defensively (fail closed).

### 1.3 Corpus Manifest (`<range_dir>/manifest.json`)

Read in `synth.py` after `check_fresh(...)` confirms disk parity:

| Field | Type | Usage |
| --- | --- | --- |
| `files[].chapter` | `int` | Added chapter number key in `chapter_sources`. |
| `files[].path` | `str` | Campaign-relative POSIX path of the chapter summary (used for stale-summary diagnostics). |
| `files[].sha256` | `str` | Current 64-hex SHA-256 digest of the chapter summary file (must match `added_sources[].sha256`). |

---

## 2. In-Memory Structures (`pipelines/summary_native/key_npcs.py`)

### 2.1 `PublishedView` (existing, optional fields added)

| Field | Type | Description |
| --- | --- | --- |
| `name` | `str` | NPC name from publish header. |
| `slug` | `str` | Dossier file stem. |
| `range` | `str` | Published range (`chNNN-NNN`). |
| `verify` | `str` | Verification verdict from header (`pass` required). |
| `identity` | `str` | Normalized `## Identity` body. |
| `state` | `str` | Normalized `## Last Observed State` body. |
| `body_sha` | `str \| None = None` | SHA-256 of body below line 1 (computed during `_read_sections`). |
| `header_sha` | `str \| None = None` | `published sha256` recorded in line 1 (computed during `_read_sections`). |

### 2.2 `AttestationCheck` (new internal value object)

Result of evaluating unchanged-attestation coverage for one published NPC against `touched_chapters: set[int]`:

| Field | Type | Description |
| --- | --- | --- |
| `status` | `Literal["covered", "missing", "stale_dossier", "stale_summary", "incomplete"]` | Classification outcome. |
| `attestation_ids` | `tuple[str, ...] = ()` | Ordered, deduplicated covering attestation IDs when `status == "covered"` (or partially covered). |
| `uncovered_chapters` | `tuple[int, ...] = ()` | Sorted touched chapter numbers lacking valid coverage. |
| `stale_chapters` | `tuple[int, ...] = ()` | Sorted touched chapter numbers where a valid-dossier attestation matched the path with a different `sha256`. |

### 2.3 `KeyNpc` (existing, extended)

| Field | Type | Description |
| --- | --- | --- |
| `name` | `str` | Selected NPC canonical name. |
| `stem` | `str` | Corpus dossier stem. |
| `slug` | `str` | Published dossier slug. |
| `reason` | `str` | Selection reason (`tracked`, `named`, `recent`, `recurring`). |
| `last_seen` | `int = 0` | Latest chapter in corpus dossier. |
| `view` | `PublishedView \| None = None` | Usable published dossier view, or `None` if unusable/missing. |
| `missing` | `str \| None = None` | Specific refusal reason when `view is None`. |
| `carried_from` | `str \| None = None` | Prior published range when `view.range != target_range`. |
| `carried_attestations` | `tuple[str, ...] = ()` | Covering unchanged-attestation ID(s) when carried over via attestation; empty for untouched carryover or same-range publications. |
| `published_sha` | `str \| None = None` | Published dossier `body_sha` when an intact published dossier (`body_sha == header_sha`) was refused due to added-chapter mentions, so refusal guidance can print a copy-pasteable `--publication` digest. |

---

## 3. State Transitions / Decision Flow

For each published dossier candidate `(v, previous_since, previous_until)` against target range `(since, until)`:

```text
1. Verification check:
   v.verify != "pass"
     --> UNUSABLE: "failed verification (published with verify: <v.verify>; published for <v.range>, build <rng>)"

2. Exact range check:
   v.range == rng
     --> USABLE (same-range; carried_from=None, carried_attestations=())

3. Boundary checks:
   previous_since != since OR previous_until >= until OR results is None
     --> UNUSABLE: "published for <v.range>, not <rng>"

4. Mention check over added chapters (previous_until < ch <= until):
   touched = _touched_chapters(v.name, previous_until, until, results, forms)
   touched is empty
     --> USABLE (untouched carryover; carried_from=v.range, carried_attestations=())

5. Attestation check (touched is non-empty):
   a. Restricted audience without authorized attestation paths (reader is not None and not attestation_paths)
      OR chapter_sources is None / missing any touched chapter:
        --> UNUSABLE (fail closed: missing)
   b. Evaluate matching-scope attestations for v.slug:
      - If dossier body_sha != header_sha (or disagrees with publish_log) and any attestation exists for v.slug,
        OR all matching-scope attestations for v.slug have publication_sha256 != body_sha:
        --> UNUSABLE (stale_dossier)
      - Else match each c in sorted(touched) against current-dossier attestations' added_sources:
        - All c covered -> USABLE (attested carryover; carried_from=v.range, carried_attestations=covering_ids)
        - Some/all uncovered and any uncovered c matches a stale path -> UNUSABLE (stale_summary, naming stale chapters)
        - Some covered, some uncovered (none stale) -> UNUSABLE (incomplete, naming uncovered chapters)
        - None covered -> UNUSABLE (missing)
```

---

## 4. Downstream Output Artifacts (Extended, Backwards-Compatible)

- **`key_npcs_report.md` & `planning_npcs_report.md`**:
  - Untouched carryover: `- <Name>: carried over from <chAAA-BBB>`
  - Attested carryover: `- <Name>: carried over from <chAAA-BBB> (unchanged attestation: <att-id-1>, ...)`
- **`state/missing_dossiers.json` & `state/planning_missing_dossiers.json`**:
  - Existing schema `{range, refused, npcs: [{name, state}]}` unchanged; `state` carries the refined diagnostic string (R5).
- **`state/runs/<run-id>/record.json`**:
  - Under `key_npcs.selected[]`, add `"carried_from": k.carried_from` and `"carried_attestations": list(k.carried_attestations)` alongside existing `name`, `reason`, `dossier`, `sha256`, `missing`.
