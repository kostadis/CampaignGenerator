# Data Model: Known-Additions Registry Triage

**Feature**: `064-known-additions-triage` | **Date**: 2026-12-15 | **Spec**: [spec.md](./spec.md)

## Entities & Shapes

### 1. Parsed Known-Additions Entry (`entity_registry/resolve.py:parse_known_additions`)

Returned as a `list[dict]` (in file line order) from `notes/vtt_known_additions.md`.

| Field | Type | Constraints / Semantics |
|-------|------|-------------------------|
| `names` | `list[str]` | Non-empty list of unescaped (`\'` → `'`), whitespace-trimmed surface names extracted from every `**...**` span on the bullet line, with each span split on `/`. Deduplicated case-insensitively per line while preserving first-seen order. |
| `note` | `str` | Trailing description text after the first bold span, with any inline `[vtt-only]` tag stripped and leading/trailing spaces/dashes trimmed. |
| `line` | `int` | 1-based line number in `notes/vtt_known_additions.md`. |
| `evidence` | `str` | Exact stripped bullet line from the file (verbatim). |
| `vtt_only` | `bool` | `True` iff the bullet lies under a `## VTT-only` (level ≥ 2, case-insensitive) section heading OR contains an inline `[vtt-only]` tag (case-insensitive); otherwise `False`. |

**Validation / Parsing Rules:**
- Only lines matching `^-\s+\*\*` (after stripping leading/trailing whitespace) are parsed; un-bolded bullets, blank lines, headings, and prose are ignored.
- Section heading tracking: any markdown heading `^(#{1,6})\s+(.+?)\s*#*$` updates the active `vtt_only_level`:
  - If title (casefolded, stripped) == `"vtt-only"` and `vtt_only_level is None`: set `vtt_only_level = len(hashes)`.
  - Else if `vtt_only_level is not None` and `len(hashes) <= vtt_only_level`: clear `vtt_only_level = None`.
- Inline tag regex: `re.compile(r"\[vtt-only\]", re.IGNORECASE)` checked on the bullet text outside bold spans.

### 2. Glossary Wrong-Form Match (internal helper in `entity_registry/resolve.py` or `entity_registry/registry.py`)

Derived read-only from `resolve.parse_glossary(campaign_dir / "notes" / "vtt_transcription_corrections.md")`.

| Field | Type | Semantics |
|-------|------|-----------|
| `canonical` | `str` | Authoritative bolded right-hand spelling from the glossary row. |
| `line` | `int` | 1-based line number in `notes/vtt_transcription_corrections.md`. |
| `source` | `str` | `"notes/vtt_transcription_corrections.md:<line>"`. |

**Resolution Rule:**
- A surface `s` is **never** a wrong-form if `_fold(s)` equals `_fold(row["canonical"])` for any glossary row (where `_fold` collapses internal whitespace and casefolds).
- Otherwise `s` matches a wrong-form `w` in `row["wrong"]` iff `_fold(s) == _fold(w)` OR (`norm_subject(s) == norm_subject(w)` and `norm_subject(w) != norm_subject(row["canonical"])`).

### 3. Triage Candidate Record (emitted in `triage-candidates` JSON payload)

Extends the existing candidate object in `cmd_triage_candidates()` without breaking any existing field:

| Field | Type | Presence | Semantics |
|-------|------|----------|-----------|
| `surface` | `str` | Always | Display surface form (merged by `norm_subject` across session outputs and known-additions). |
| `norm` | `str` | Always | `norm_subject(surface)`. |
| `count` | `int` | Always | Total occurrences across all contributing sources (each known-additions line contributes `+1`). |
| `sources` | `list[str]` | Always | Sorted unique provenance labels (including `"notes/vtt_known_additions.md:<line>"`). |
| `near_miss` | `dict \| None` | Always | `{"name": str, "ratio": float}` or `None`, computed identically across all candidates. |
| `kind` | `"fix_at_source"` | Optional | Present on malformed `*(...)*` surfaces (existing) AND on known-additions entries that match a glossary wrong-form (new). |
| `glossary_canonical` | `str` | Optional | Present only when `kind == "fix_at_source"` due to a glossary wrong-form contradiction; names the glossary's canonical spelling. |
| `glossary_source` | `str` | Optional | Present alongside `glossary_canonical`; `"notes/vtt_transcription_corrections.md:<line>"`. |

### 4. State Transitions for a Known-Additions Term

```text
[VTT Spell Pass confirms spoken term]
        │
        ▼
  Unpromoted bullet in notes/vtt_known_additions.md  (vtt_only=False)
        │
        ├──► glossary later records term as wrong-form
        │        └─► triage-candidates flags `kind: "fix_at_source"` + glossary_canonical
        │            (even if marked vtt_only or canonical already registered)
        │            └─► GM removes stale line from notes/vtt_known_additions.md
        │
        ├──► GM promotes via `registry add` / `registry alias`
        │        └─► resolves in `known` → omitted from future triage-candidates
        │
        └──► GM marks VTT-only via `registry mark-vtt-only` (or manual `[vtt-only]` / `## VTT-only`)
                 └─► `vtt_only=True` in notes/vtt_known_additions.md
                 └─► added to `known` during triage-candidates → omitted across ALL sources
                 └─► stays active at Tier 5 in resolve_name() and VTT spell-pass
                 └─► docs/entity_registry.yaml remains untouched
```
