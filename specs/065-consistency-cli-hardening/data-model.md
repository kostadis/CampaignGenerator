# Phase 1 Data Model: Consistency Check CLI Hardening

All types live in `campaignlib/consistency.py` as pure, deterministic, stdlib-only dataclasses (zero LLM calls, zero network I/O).

## Entities

### 1. `ParsedFindingSummary`

Represents the deterministic parse of a consistency report body.

| Field | Type | Constraints / Semantics |
|---|---|---|
| `issue_count` | `int` | `>= 0`. Exact count of detected findings (`0` when `clean` or `unparsed`). |
| `count_method` | `str` | One of `"field_marker"`, `"heading_fallback"`, `"numbered_fallback"`, `"bullet_fallback"`, `"clean"`, `"unparsed"`. |
| `issue_lines` | `tuple[str, ...]` | Extracted one-line preview strings (normalized/stripped) for terminal summary and JSON output. |
| `unparsed` | `bool` | `True` iff `count_method == "unparsed"` (non-empty report neither matched any finding delimiter nor declared itself clean). |

**Validation & Invariants**:
- If `count_method == "field_marker"`, `issue_count > 0` and equals the number of `**Location**` / `**Location:**` occurrences.
- If `count_method == "clean"`, `issue_count == 0` and `unparsed is False`.
- If `count_method == "unparsed"`, `issue_count == 0` and `unparsed is True`; callers MUST emit an explicit manual-review warning instead of `"No issues found."`.

### 2. `LoadedContextSource`

Represents one context document actually included in the model prompt.

| Field | Type | Constraints / Semantics |
|---|---|---|
| `label` | `str` | Logical label (`"entity_registry"`, `"campaign_state"`, `"world_state"`, or filename/label for explicit `--context` files). |
| `role` | `str` | `"auto_loaded"` (required baseline canon/grounding) or `"context"` (explicitly passed via `--context`). |
| `path` | `str` | Operator-facing path (campaign-relative when inside `campaign_root`, otherwise passed path). |
| `resolved_path` | `str` | Absolute `Path.resolve()` string for unambiguous auditing. |
| `chars` | `int` | Exact Python `len(text)` of the text included in the prompt (matches telemetry character unit). |
| `sha256` | `str` | Lowercase hex SHA-256 digest of the UTF-8 encoded text included in the prompt. |

**Validation & Invariants**:
- No two entries share the same `resolved_path` within one run (deduplicated preserving first occurrence order; duplicate explicit `--context` paths emit a single stderr note and are skipped).
- Every entry in `LoadedContextSource` corresponds 1:1 to a context block actually sent to the model.

### 3. `GroupedConsistencyResult` (extended existing dataclass)

Existing dataclass in `campaignlib/consistency.py`, extended with backward-compatible defaults:

| Field | Type | Constraints / Semantics |
|---|---|---|
| `report` | `str` | Marker-free rendered Markdown report. |
| `issue_count` | `int` | Exact count of `**Location**` / `**Location:**` findings across all validated sections. |
| `issue_lines` | `tuple[str, ...]` | Default `()`. Extracted `**Issue**` / `**Issue:**` preview lines across sections. |

### 4. Provenance Manifest (`<report-stem>.sources.yaml`)

Serialized YAML object with top-level key `consistency_check`:

```yaml
consistency_check:
  schema_version: 1
  timestamp: "2026-12-15T07:40:00+00:00"
  campaign: "phandalin"
  campaign_root: "/abs/path/to/campaign"
  document_checked: "summaries/007/session-summary.md"   # first target (compat)
  documents_checked:                                     # always a list (1+ targets)
    - path: "summaries/007/session-summary.md"
      resolved_path: "/abs/path/to/campaign/summaries/007/session-summary.md"
      chars: 18420
      sha256: "<64-hex>"
  grouped: false
  report: "summaries/007/consistency_report.md"          # null if --output omitted
  report_resolved_path: "/abs/path/to/campaign/summaries/007/consistency_report.md"
  config: "config/config.yaml"
  config_resolved_path: "/abs/path/to/campaign/config/config.yaml"
  backend: "claude-code"
  model: "claude-opus-4-8"
  issues_found: 5
  count_method: "field_marker"
  unparsed: false
  entity_registry_used: true
  sources:
    auto_loaded:
      - label: "entity_registry"
        path: "docs/entity_registry.yaml"
        resolved_path: "/abs/path/to/campaign/docs/entity_registry.yaml"
        chars: 9120
        sha256: "<64-hex>"
      - label: "campaign_state"
        path: "docs/campaign_state.md"
        resolved_path: "/abs/path/to/campaign/docs/campaign_state.md"
        chars: 21044
        sha256: "<64-hex>"
      - label: "world_state"
        path: "docs/world_state.md"
        resolved_path: "/abs/path/to/campaign/docs/world_state.md"
        chars: 33210
        sha256: "<64-hex>"
    context:
      - label: "party.md"
        path: "docs/party.md"
        resolved_path: "/abs/path/to/campaign/docs/party.md"
        chars: 8412
        sha256: "<64-hex>"
  adjudication:
    status: "pending"
    rulings: []
```

**State & Write Rules**:
- Written atomically via `atomic_write_text` ONLY after the model call and any grouped protocol validation succeed (and after `--output` is written, if requested).
- **Human-ruling archive guard**: If the target manifest path already exists and parses as YAML whose `consistency_check.adjudication.rulings` is non-empty or whose `consistency_check.adjudication.status` is not `"pending"`, `write_provenance_manifest()` first copies its exact existing bytes to a timestamped sibling archive (`<base>.prior-<YYYYMMDDTHHMMSSZ>.sources.yaml` — appending a counter if that name already exists) and returns the archive path so the caller emits a stderr warning and records it in `--json` `warnings`.
- Never modifies or writes to any audited target document.
- Never populates `adjudication.rulings` autonomously.
