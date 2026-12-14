# Data Model: Campaign-Agnostic Who-Is-Who Identity Resolution

**Feature**: `062-who-is-who-cli`  
**Date**: 2026-12-14  
**Spec**: [spec.md](./spec.md)

All runtime artifacts containing campaign prose, prompts, and raw model responses live strictly inside the operator-chosen `--run` directory (which MUST be outside git or git-ignored). The only file written into a campaign workspace by this workflow is `<campaign-dir>/docs/identity/identity_rulings.yaml`, and ONLY during the explicit `record` step after GM adjudication.

## 1. Questions File (Input to `prepare`)

Format: JSON or YAML list (or `{ "questions": [...] }` mapping).

### `IdentityQuestion`

| Field | Type | Required | Rules |
| ----- | ---- | -------- | ----- |
| `id` | `str` | Yes | Non-empty, unique across the file (`^[A-Za-z0-9][A-Za-z0-9_.-]*$`) |
| `chapter` | `int` | Yes | Positive integer (`>= 1`) matching a chapter in the selected `--source` layer |
| `surface` | `str` | Yes | Non-empty exact phrase or dialogue line from that chapter |
| `question` | `str` | Yes | Non-empty GM-facing question describing what needs identification |
| `reviewer_evidence` | `str \| None` | No | Optional human-only context note (used only for canon-candidate matching; **never** sent to the model) |

**Validation rules**:
- Empty question list → policy refusal (exit 2).
- Malformed JSON/YAML, duplicate `id`, invalid field type, or missing required field → schema validation error (exit 1) naming offending rows.
- Chapter absent from selected `--source` layer → policy refusal (exit 2) naming the missing chapter and active `--source` (no silent fallback to the other layer).

---

## 2. Frozen Run Package (Output of `prepare`, Input to `run` / `evaluate`)

Stored in `<run>/`:
- `payload.json` — immutable prepared input snapshot
- `input_hashes.json` — SHA-256 digests of every source file consumed
- `registration.json` — SHA-256 digests of `payload.json` and `input_hashes.json`, plus run metadata

### `FrozenRunPackage` (`payload.json`)

| Field | Type | Description |
| ----- | ---- | ----------- |
| `schema_version` | `int` | `1` |
| `campaign_name` | `str` | Display name derived from `config/party.yaml` or campaign directory |
| `source_mode` | `"summaries" \| "chapters"` | Single declared source layer for the entire run |
| `source_root_rel` | `str` | Campaign-relative directory (`summaries/...` or `docs/chapters`) |
| `cross_chapter_enabled` | `bool` | `True` when `max_cross_hits > 0`; `False` when `--max-cross-hits 0` disables cross-chapter retrieval |
| `party` | `list[PartyMember]` | Dynamically loaded from `config/party.yaml` (`name`, `aliases`, `note`, `role`) |
| `chapters` | `dict[str, ChapterPayload]` | Keyed by zero-padded chapter key (e.g., `"03"`, `"25"`) |
| `cross_chapter_sources` | `dict[str, SourceSnapshot]` | Full text + filename + SHA-256 for any other chapter cited in frozen cross-chapter hits, enabling deterministic verbatim verification in `evaluate` |

### `ChapterPayload`

| Field | Type | Description |
| ----- | ---- | ----------- |
| `chapter` | `int` | Chapter number |
| `file` | `str` | Campaign-relative filename within `source_root_rel` |
| `sha256` | `str` | SHA-256 of the raw source file bytes |
| `text` | `str` | Full UTF-8 text of the chapter from the selected source layer |
| `questions` | `list[PreparedQuestion]` | Questions belonging to this chapter |

### `PreparedQuestion`

| Field | Type | Description |
| ----- | ---- | ----------- |
| `id` | `str` | Stable question ID |
| `surface` | `str` | Exact surface string from the questions file |
| `question` | `str` | GM-facing question |
| `reviewer_evidence` | `str \| None` | Preserved for human card context; stripped before building model prompts |
| `canon_candidates` | `list[CanonCandidate]` | Matched entries from `party.yaml`, `entity_registry.yaml`, and optional `vtt_known_additions.md` |
| `cross_chapter_hits` | `list[CrossChapterHit]` | Frozen top-K passages from other chapters in the same source layer (empty list if `--no-cross-chapter` or no cues match) |

### `CanonCandidate`

| Field | Type | Description |
| ----- | ---- | ----------- |
| `name` | `str` | Canonical name |
| `aliases` | `list[str]` | Declared aliases |
| `type` | `str` | `"pc"`, registry entity type (`"npc"`, `"faction"`, etc.), or `"known_addition"` |
| `source` | `"party" \| "registry" \| "known_addition"` | Origin file for auditability |
| `note` | `str \| None` | Brief canon note if present |

### `CrossChapterHit`

| Field | Type | Description |
| ----- | ---- | ----------- |
| `chapter` | `int` | Source chapter number (`!= question.chapter`) |
| `file` | `str` | Campaign-relative filename within the selected source layer |
| `excerpt` | `str` | Verbatim window/paragraph sliced directly from the source file on disk |
| `retrieval_method` | `"mempalace" \| "lexical"` | How the candidate passage was surfaced |
| `matched_cues` | `list[str]` | Distinctive terms/phrases that triggered this hit |
| `score` | `float` | Deterministic ranking score |

---

## 3. Per-Chapter, Per-Arm Execution Artifacts (Output of `run`)

Stored in `<run>/<arm>/` where `<arm>` ∈ `{"context", "question_only", "cross_chapter"}`:
- `<chapter_key>.response.json` — parsed, coverage-checked model JSON
- `<chapter_key>.response.txt` — raw model text output
- `<chapter_key>.record.json` — execution provenance record
- `failed-attempts/<chapter_key>.attempt-<N>.txt` + `<chapter_key>.failure.txt` — preserved when parsing or coverage fails

### `IdentityProposal` (per referent inside `<chapter_key>.response.json`)

| Field | Type | Rules |
| ----- | ---- | ----- |
| `surface` | `str` | Exact short text from the question's chapter referring to the unnamed entity |
| `candidate` | `str \| None` | Supplied canon name, name in cited chapter text(s), or `null` |
| `relation` | `"same_referent" \| "distinct_referents" \| "overlap_or_membership" \| "ambiguous"` | Closed vocabulary |
| `confidence` | `"high" \| "medium" \| "low"` | Closed vocabulary |
| `evidence` | `list[EvidenceQuote]` | Required non-empty for `same_referent` and `overlap_or_membership` |
| `reason` | `str` | 1–2 sentences explaining evidence and remaining uncertainty |

### `EvidenceQuote`

| Field | Type | Rules |
| ----- | ---- | ----- |
| `chapter` | `int` | Required in `cross_chapter` arm; defaults to question's chapter in `context` arm |
| `quote` | `str` | Must appear verbatim in the cited chapter's source text (typographic quote normalization permitted during matching) |

### `ExecutionRecord` (`<chapter_key>.record.json`)

| Field | Type | Description |
| ----- | ---- | ----------- |
| `chapter` | `str` | Zero-padded chapter key |
| `arm` | `str` | Arm name |
| `backend` | `str` | Resolved backend name |
| `model` | `str \| None` | Resolved effective model |
| `effort` | `str \| None` | Resolved backend effort if set |
| `payload_sha256` | `str` | SHA-256 of `payload.json` |
| `system_sha256` | `str` | SHA-256 of rendered dynamic system prompt |
| `prompt_sha256` | `str` | SHA-256 of rendered user prompt |
| `response_sha256` | `str` | SHA-256 of `<chapter_key>.response.json` |
| `attempts` | `int` | `1` or `2` |
| `completed_at` | `str` | ISO-8601 UTC timestamp |

---

## 4. Verification Report (Output of `evaluate`)

Stored in `<run>/report.json` and `<run>/report.md`.

### `VerificationRow`

| Field | Type | Description |
| ----- | ---- | ----------- |
| `chapter` | `int` | Question's chapter |
| `id` | `str` | Question ID |
| `question` | `str` | GM-facing question |
| `arm` | `str` | Arm evaluated |
| `surface` | `str` | Reported surface |
| `verbatim_surface` | `str \| None` | Exact source substring matched from disk |
| `candidate` | `str \| None` | Proposed candidate |
| `relation` | `str` | Relation label |
| `confidence` | `str` | Confidence label |
| `reason` | `str` | Model's reason |
| `evidence` | `list[VerifiedQuote]` | Each quote enriched with `verbatim_quote`, `matched` (`bool`), `normalized_quotes` (`bool`), `temporal_relation` (`"earlier" \| "same" \| "later"`), `found_in_other_chapter` (`int \| None`) |
| `has_forward_leak` | `bool` | `True` if any verified quote has `temporal_relation == "later"` |
| `forward_leak_chapters` | `list[int]` | Sorted distinct later chapter numbers cited |
| `canon_note_dependent` | `bool` | `True` when candidate is grounded only via canon note and absent from verified chapter text(s) |
| `errors` | `list[str]` | Deterministic validation failures (empty list = clean verified row) |

### `ArmSummary`

- `missing_chapters`: `list[str]`
- `referents`: `int`
- `relations`: `dict[str, int]`
- `positive_by_confidence`: `dict[str, int]`
- `rows_with_errors`: `int`
- `forward_leak_positives`: `int`
- `canon_note_positives`: `int`
- `control_abstention_rate`: `float` (computed for `question_only`)
- `cross_chapter_lift`: `dict` (questions `ambiguous` in `context` that became verified positive in `cross_chapter`, split into earlier-only vs. forward-clue)

---

## 5. Review Cards Bundle (Output of `cards`)

Stored in `<cards-out>/` (default `<run>/cards/`):
- `review_items.json` — strictly conforms to `review-pages/references/inputs.md` (`reviewKind: "decision"`, `title`, `reviewId`, `lede`, `footer`, `items[]`)
- `review_map.json` — keyed by item ID (`<question_id>#<referent_index>` or `<question_id>` when unique), storing exact non-edit ruling targets:
  - `scope`: human-readable scope string
  - `question_id`, `chapter`, `surface`, `source_mode`, `arm`
  - `approve`: `{status: "ruled", candidate, relation, evidence_chapters, has_forward_leak, forward_leak_chapters, canon_note_dependent}`
  - `picks`: explicit action mappings for `"Keep unnamed (as-is)"` (`status: "keep_unnamed"`) and `"Distinct / not this character"` (`status: "rejected"`)
  - `allow_custom_candidate`: `true`
- Optional `<cards-out>/bundle/` when `--build-bundle` invokes `review-pages`'s `build_pages.py`

---

## 6. Campaign Identity Rulings (Output of `record`)

Stored in `<campaign-dir>/docs/identity/identity_rulings.yaml`.

### Custom Identity Decision Input Shape (`--decisions`)

In addition to standard `review-pages` `read_results.py` verdicts (`approve`, `reject`, `pick`, `discuss`), `who_is_who record` accepts an explicit custom-identity entry in `--decisions` (so raw `discuss` prose is never heuristically parsed):

```json
{
  "id": "q-ch25-little-girl",
  "decision": "custom",
  "custom_candidate": "Elisande",
  "relation": "same_referent",
  "note": "Confirmed from Ch. 3 island pact"
}
```

- `relation` defaults to `"same_referent"` and MUST be `"same_referent"` or `"overlap_or_membership"`.
- Entries with `decision: "discuss"` are never auto-applied and are always returned in `pending_discuss`.

```yaml
version: 1
rulings:
  - id: q-ch25-little-girl
    chapter: 25
    surface: "the little girl from the Island with the pact to Tiamat"
    status: ruled               # ruled | keep_unnamed | rejected
    candidate: Elisande         # null when keep_unnamed or rejected
    relation: same_referent     # same_referent | overlap_or_membership | distinct_referents | unresolved
    source_mode: summaries      # summaries | chapters
    evidence_chapters: [3, 25]
    has_forward_leak: false
    forward_leak_chapters: []
    summary_rewrite_allowed: true   # false whenever has_forward_leak is true
    canon_note_dependent: false
    decision_source: review_pages   # review_pages | gm_custom
    review_id: todq-who-is-who-20261214
    decided_at: "2026-12-14T06:00:00Z"
    note: null
    supersedes: null            # populated only when --force overrides an existing ruling
```

**State transitions**:
1. `unprepared` → (`prepare`) → `prepared` (`payload.json` + `input_hashes.json` frozen)
2. `prepared` → (`run`) → `partial` or `executed` (`<arm>/*.response.json` written; resumable)
3. `partial | executed` → (`evaluate`) → `evaluated` (`report.json` + `report.md` written)
4. `evaluated` → (`cards`) → `cards_emitted` (`review_items.json` + `review_map.json` written; optional HTML bundle built)
5. `cards_emitted` + GM review → (`record`) → campaign rulings updated (`docs/identity/identity_rulings.yaml` atomically written; `status.stage` remains `"cards_emitted"` for the `--run` dir while `rulings_count` and `recorded_review_ids` reflect the campaign's persisted rulings; unresolved `discuss` items remain pending and are reported explicitly)
