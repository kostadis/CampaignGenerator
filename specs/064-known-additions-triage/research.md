# Phase 0 Research: Known-Additions Registry Triage

**Feature**: `064-known-additions-triage` | **Date**: 2026-12-15 | **Spec**: [spec.md](./spec.md)

## Research Decisions

### D1. Single Parser Ownership for `notes/vtt_known_additions.md`

- **Decision:** Extend `entity_registry/resolve.py:parse_known_additions(path: Path)` as the single canonical parser consumed by both Tier 5 name resolution (`resolve.py`) and entity triage (`registry.py`).
- **Rationale:** `resolve.py` already parses `notes/vtt_known_additions.md` (`_BULLET_RE` + `re.findall(r"\*\*([^*]+)\*\*", raw)`), caches it via `_known_additions_cached`, and is already imported inside `entity_registry/`. Extending it in place satisfies Constitution Principle V (One Seam per Boundary) and guarantees that name resolution, `triage-candidates`, and `mark-vtt-only` never diverge on slash-splitting, apostrophe unescaping, or `vtt-only` recognition.
- **Alternatives considered:**
  - *Separate parser in `registry.py`:* Rejected — creates two parsers of the same markdown file that will drift (Split-Brain).
  - *Reusing `pipelines/who_is_who/sources.py:_parse_known_additions`:* Rejected — `who_is_who` converts entries into `CanonCandidate` objects with synthetic first-token aliases tailored to unnamed-identity matching; `resolve.py` owns the neutral raw-entry parser.

### D2. Multi-Variant Bold Parsing & Escaped Apostrophes

- **Decision:** Keep strict matching on bolded markdown bullets (`^-\s+\*\*`), extract every `**...**` span on the line, split each span on `/`, strip whitespace, unescape `\'` → `'`, and drop empty/duplicate names (case-insensitively per bullet). Ignore un-bolded bullets, headings, blank lines, and non-bullet prose.
- **Rationale:** Matches the GM's Q4 clarification (bold-only bullets prevent freeform notes from becoming bogus entity candidates) while handling all three documented bold formats: `- **Name** — note`, `- **A** / **B** — note`, and `- **A / B** — note`, plus markdown-escaped apostrophes like `Drow\'s Rest`.
- **Alternatives considered:**
  - *Parsing un-bolded `- Name — note` bullets:* Explicitly rejected by GM in Q4 to avoid false positives from prose notes (older un-bolded entries will be cleaned up separately).

### D3. In-File `VTT-Only` Disposition Detection

- **Decision:** Recognize `vtt_only: bool` on each parsed entry when EITHER:
  1. The bullet appears inside a markdown section whose heading title (with leading `#` and surrounding whitespace stripped) matches `vtt-only` case-insensitively (`## VTT-only`, `### vtt-only`, etc.), remaining active until the next heading of equal or shallower depth (`len(hashes) <= vtt_only_level`), OR
  2. The bullet line carries an inline `[vtt-only]` tag (matched case-insensitively, stripped from the returned `note` field and never parsed as part of a name).
- **Rationale:** Directly implements Q1 and Q2 clarifications. Adding `"vtt_only": bool` to each dict returned by `parse_known_additions()` is strictly additive and preserves backward compatibility with existing callers (`_t5_known_additions` and `canonical_catalog` still resolve VTT-only terms at Tier 5 as known vocabulary).
- **Alternatives considered:**
  - *Storing non-entity rulings in `docs/entity_registry.yaml`'s `not_entities:` section:* Rejected by GM in Q1 — co-locating the ruling inside `notes/vtt_known_additions.md` ensures state is never lost and keeps the entity registry untouched.
  - *Section-only or inline-tag-only:* Rejected by GM in Q2 — supporting both lets the GM either keep session grouping via `[vtt-only]` or group slang together under `## VTT-only`.

### D4. Glossary Wrong-Form Matching Without False Positives on Canonical Punctuation

- **Decision:** Build a glossary lookup helper from `resolve.parse_glossary(campaign_dir / "notes" / "vtt_transcription_corrections.md")`:
  1. Collect all canonical forms (lowercased, whitespace-collapsed). If a known-additions name matches any canonical form directly (case-insensitively, whitespace-collapsed), it is **not** a wrong-form.
  2. Otherwise, check each glossary row's `wrong` list: match by case-insensitive whitespace-collapsed equality, OR by `norm_subject(name) == norm_subject(wrong)` provided `norm_subject(wrong) != norm_subject(canonical)` (so punctuation-only repairs like `Drows Rest → Drow's Rest` match `Drows Rest` as wrong without misflagging `Drow's Rest`).
- **Rationale:** Pure `norm_subject` matching would collapse `Drows Rest` and `Drow's Rest` to the same key (`drowsrest`) and falsely flag the canonical form as wrong. Checking exact canonical equality first and gating `norm_subject` matching on distinct keys eliminates that hazard cleanly.
- **Alternatives considered:**
  - *Exact case-insensitive match only:* Misses minor punctuation/hyphenation drift on known misspellings (e.g., `Jam-Jar` vs `Jam Jar`).
  - *Pure `norm_subject` match:* False-positives on punctuation-only corrections.

### D5. Integration into `cmd_triage_candidates()` and Candidate Merging

- **Decision:** In `entity_registry/registry.py:cmd_triage_candidates()`:
  1. Always inspect `campaign_dir / "notes" / "vtt_known_additions.md"` across all `--source` modes (`auto`, `summary-native`, `ensemble`, legacy summaries) when the file exists.
  2. Parse entries via `resolve.parse_known_additions()` and glossary rows via `resolve.parse_glossary()`.
  3. If at least one bold entry was parsed, append `"notes/vtt_known_additions.md"` to `generated_from`.
  4. For every entry with `vtt_only=True` whose name is **not** a glossary wrong-form, add `norm_subject(name)` to `known` — suppressing it across **all** triage sources (known-additions AND session outputs, Q3).
  5. Deduplicate candidates by `norm_subject(surface)` when merging known-additions entries with session-output surfaces so one surface never produces two queue items; accumulate `count` and union `sources` (`notes/vtt_known_additions.md:<line>`).
  6. When a known-additions name hits a glossary wrong-form, emit a single candidate marked `"kind": "fix_at_source"`, `"glossary_canonical": <canonical>`, `"glossary_source": "notes/vtt_transcription_corrections.md:<line>"` — bypassing `--min-count` and `known` suppression so active contradictions between the glossary and known-additions always surface (FR-006).
- **Rationale:** Keeps candidate schema backward-compatible (existing fields unchanged; `kind: "fix_at_source"` already exists at line 1513 of `registry.py`; `glossary_canonical` and `glossary_source` are additive metadata on glossary conflicts) while satisfying FR-001 through FR-010 cleanly.
- **Alternatives considered:**
  - *Passing `notes/vtt_known_additions.md` through `spell_canon.proper_noun_counts()` raw text tokenizer:* Rejected — breaks multi-word names (`First Reader`, `Drow's Rest`), loses line provenance, and turns prose notes into fake candidates (violates FR-002/FR-003).

### D6. Deterministic `mark-vtt-only` CLI Subcommand + MCP Wrapper

- **Decision:** Add `registry mark-vtt-only <campaign_dir> <names...>` to `entity_registry/registry.py` (wrapped with `_campaign_locked(exclusive=True)`) and `registry_mark_vtt_only_tool(names: list[str])` to `entity_registry/registry_mcp.py`.
  - Validates every requested name before writing anything: missing file, unmatched name, or glossary wrong-form conflict aborts with exit code 1 and zero disk changes.
  - Matches target names against parsed bold entries via `norm_subject`.
  - For each matched line not already `vtt_only`, appends ` [vtt-only]` to that line (stripping trailing spaces, preserving the file's line endings and every other line verbatim). Already-marked lines (inline `[vtt-only]` or inside `## VTT-only`) are left unchanged (idempotent).
  - Writes atomically via temp file + `os.replace` in the same directory (`notes/`), only when at least one line changed, and never writes `docs/entity_registry.yaml`.
- **Rationale:** Matches sibling verbs (`mark-not-entity`, `mark-distinct`, `mark-rejected`) under Constitution Principle XII, gives `/entity-triage` a validated write-back over both CLI and MCP (Principle VI), and keeps `notes/vtt_known_additions.md` safe from hand-edit formatting drift.
- **Alternatives considered:**
  - *Moving lines into a `## VTT-only` section programmatically:* Rejected — destroys the GM's session/chronological grouping and makes diffs noisy; appending `[vtt-only]` in place is minimal, reversible, and preserves context.
