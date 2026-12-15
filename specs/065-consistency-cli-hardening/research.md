# Phase 0 Research: Consistency Check CLI Hardening

## R1. Root Cause of `No issues found.` False Negatives Across the Codebase

- **Decision**: Centralize finding parsing in `campaignlib/consistency.py` (`parse_consistency_findings`) and adopt colon-resilient field matching (`**Field**` and `**Field:**`) across both single-document parsing (`check_consistency.py`, `sd_consistency.py`) and grouped protocol validation (`campaignlib/consistency.py::_validate_body` and `normalize_grouped_response`).
- **Rationale**: Codebase audit found four literal `.count("**Location**")` call sites:
  1. `session_doc/check_consistency.py:301`
  2. `session_doc/sd_consistency.py:129`
  3. `campaignlib/consistency.py:170` (`_validate_body`)
  4. `campaignlib/consistency.py:321` (`normalize_grouped_response`)
  Real runs documented in `#217` and the `/consistency-check` skill show frontier models routinely place the colon inside bold (`**Location:**`, `**Issue:**`) or emit numbered/heading structures (`### 1. ...`, `**1. ...**`, `1. **...**`) without `**Location**`. Counting only `**Location**` turns valid reports into silent false zeros (or spurious `GroupedConsistencyProtocolError` rejections in grouped mode).
- **Alternatives considered**:
  - *Prompt-only tightening*: Rejected — even explicit prompt examples (`- **Location**:`) still drift across models and runs. Parsing must tolerate harmless bold/colon placement while keeping grouped-mode field completeness and verbatim `Target text` verification strict.
  - *Patching only `check_consistency.py`*: Rejected — leaves `sd_consistency.py` and grouped mode broken with duplicated counting logic.

## R2. Single-Document Fallback Counting Without Sub-Bullet Overcounting

- **Decision**: Use a deterministic priority cascade in `parse_consistency_findings(report: str)`:
  1. **Field-marker match (`field_marker`)**: Count non-overlapping matches of `**Location**` / `**Location:**` (regex `(?i)\*\*Location:?\*\*`). When `> 0`, this is exact and immune to 4× sub-bullet overcounting even when wrapped under `### N. Title` headings.
  2. **Explicit clean check (`clean`)**: If primary count is `0` and the report clearly declares no findings (e.g. `CLEAN`, `No issues found`, `No consistency issues found`, `No factual errors`, `No discrepancies found` with no numbered/heading findings), return `issue_count=0, count_method="clean", unparsed=False`.
  3. **Heading fallback (`heading_fallback`)**: Count `^###\s+\S` headings (e.g. `### 1. Wrong name`), which naturally counts findings rather than their sub-bullets.
  4. **Numbered finding fallback (`numbered_fallback`)**: Count `^\s*(?:\d+\.\s+\*\*|\*\*\d+\.\s+)` lines (e.g. `1. **Wrong name**` or `**1. Moesko is a half-orc**`).
  5. **Bullet fallback (`bullet_fallback`)**: Count `^\s*[-*]\s+\*\*` lines ONLY when none of the above matched (and exclude lines that look like sub-field labels like `Issue`/`Evidence`/`Suggested fix` when paired, though those would already hit `field_marker`).
  6. **Unparsed warning (`unparsed`)**: If `report.strip()` is non-empty and none of 1–5 matched, return `issue_count=0, count_method="unparsed", unparsed=True`. Callers print a warning rather than `"No issues found."`.
- **Rationale**: Mirrors the four real report shapes measured on `out-of-the-abyss` ch47–48 (colon-inside-bold, colon-outside-bold, `### N.` + sub-bullets, and `**N. ...**`) without risking either a false zero or a 4× overcount.
- **Alternatives considered**:
  - *LLM post-parser*: Rejected — violates Principle II/cost discipline for a purely deterministic text-inspection problem.

## R3. Provenance Manifest Format & Compatibility with `/consistency-check`

- **Decision**: Emit a YAML document rooted at `consistency_check:` matching the schema already established by `/consistency-check` (`<report-stem>.sources.yaml` when `--output` is set; `<first-doc-stem>.consistency_sources.yaml` otherwise), populated atomically via `atomic_write_text` ONLY on successful completion.
- **Rationale**: Reusing the existing `consistency_check:` top-level schema (`timestamp`, `campaign`, `document_checked`, `documents_checked`, `report`, `config`, `model`, `backend`, `grouped`, `issues_found`, `count_method`, `unparsed`, `entity_registry_used`, `sources.auto_loaded`, `sources.context`, plus an explicitly unpopulated `adjudication: {status: pending, rulings: []}`) means skills, humans, and Web UI runs produce one uniform provenance format. Each source carries `label`, `path`, `resolved_path`, `chars` (Python `len(text)`), and `sha256` (UTF-8 digest of the exact loaded content).
- **Alternatives considered**:
  - *JSON-only manifest*: Rejected — campaign workspaces use YAML for structured metadata (`entity_registry.yaml`, `thread_registry.yaml`, `*.sources.yaml`) so humans can read and append adjudication rulings cleanly.
  - *Auto-filling rulings from findings*: Rejected — violates Principle II and FR-008; adjudication is strictly human.

## R4. Structured `--json` Stream Separation

- **Decision**: When `--json` is passed to `check_consistency`, route human-readable header/progress/report banners to `sys.stderr` and emit a single valid JSON object to `sys.stdout` on completion.
- **Rationale**: Ensures `check_consistency ... --json | jq ...` or subprocess `json.loads(proc.stdout)` works reliably without banner text corrupting JSON parsing, while preserving live diagnostic visibility on `stderr`.
- **Alternatives considered**:
  - *`--json-out FILE` only*: Rejected — `--json` to stdout is the standard convention across CampaignGenerator CLIs (`thread_registry ... --json`, `cg` commands, etc.), while `--write-manifest` handles on-disk persistence.

## R5. Web UI Parity (Constitution Principle XI) & Mneme Corpus Boundary

- **Decision**:
  1. Update `server/routers/scene_editor.py::_build_check_consistency_cmd` to pass `--write-manifest` so every Session Doc Editor consistency check automatically writes `<narration_dir>/consistency_report.sources.yaml` beside `consistency_report.md`, and its existing SSE log stream automatically displays the accurate finding count and explicit loaded-context source list.
  2. Explicitly record `--json` as a CLI/skill-automation-only flag exempt from separate UI chrome under Constitution Principle XI.
  3. Keep corpus/prep discovery out of CampaignGenerator so Mneme (`mneme corpus toc`) remains the single authority for campaign corpus membership (no Split-Brain `notes/` globbing).
- **Rationale**: Delivers all human-facing improvements across CLI, Web UI, and skills in one cohesive change without redundant UI controls or competing corpus authorities.
- **Alternatives considered**:
  - *Adding a standalone `consistency_mcp.py`*: Rejected by GM decision (wrong fit for long-running LLM calls; breaks CLI↔UI parity; 5th per-campaign stdio server tax).
  - *Adding `notes/` globbing inside `check_consistency.py`*: Rejected by GM decision (violates Mneme's consumer contract and creates Split-Brain).
