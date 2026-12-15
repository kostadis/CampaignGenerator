# Feature Specification: Consistency Check CLI Hardening

**Feature Branch**: `065-consistency-cli-hardening`

**Created**: 2026-12-15

**Status**: Draft

**Input**: User description: "Fixing the `**Location:**` parser bug, listing loaded context files, and adding `--write-manifest` and `--json` on the CLI itself solves the actual problem for CLI, Web UI, and skills — fixing the real problems behind #217 without building an MCP server or duplicating Mneme's declared corpus discovery."

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Accurate Finding Detection and Loaded-Context Confirmation (Priority: P1)

When a GM or post-session operator runs a consistency audit on one or more session documents (from the command line, through the Web UI, or through a review skill), they need the summary banner to accurately report how many findings are in the report regardless of minor bold/colon formatting differences (such as a colon placed inside bold text like `**Location:**` instead of outside like `**Location**:`), and they need the run output to list every context document that was actually loaded rather than showing only an opaque total count.

**Why this priority**: A false "No issues found." banner on a report containing a dozen real continuity errors actively misleads the operator and forces manual grepping on every single run. Similarly, showing only a numeric count of context documents hides silently missing glossaries or prep files until after a paid model run has already completed. Fixing both immediately improves every CLI, Web UI, and skill run.

**Independent Test**: Run a consistency audit against mock/canned model outputs covering colon-outside-bold (`**Location**:`), colon-inside-bold (`**Location:**`), numbered/heading findings without `**Location**` labels, and genuinely clean reports, and confirm the reported count, issue preview lines, and printed list of loaded context documents match the actual inputs and report body every time.

**Acceptance Scenarios**:

1. **Given** a single-document audit whose report lists 5 findings formatted with `**Location:**` and `**Issue:**` (colon inside bold), **When** the audit finishes, **Then** the summary reports 5 potential issues and lists all 5 issue summary lines rather than reporting "No issues found."
2. **Given** a multi-document grouped audit whose sections use colon-inside-bold field labels (`**Location:**`, `**Target text:**`, `**Issue:**`, `**Evidence:**`, `**Suggested fix:**`), **When** the response is validated, **Then** the audit accepts the well-formed findings and reports the exact count without rejecting the run for punctuation placement.
3. **Given** a single-document audit whose report uses numbered headings or bulleted findings without `**Location**` labels (and does not declare the document clean), **When** the audit finishes, **Then** the summary does not falsely claim "No issues found." — it either reports the parsed count with the detected delimiter or flags that unparsed findings appear in the body for manual review.
4. **Given** any consistency audit (single or multi-document) with default grounding documents, authoritative canon, and explicit additional context files, **When** the run starts, **Then** the run header lists every loaded context source (label, resolved path, and character count) before waiting for the audit result.

---

### User Story 2 - Reproducible Provenance Manifest and Structured Run Summary (Priority: P2)

When an operator or automated workflow runs a consistency audit, they want the tool itself to optionally record a verifiable provenance manifest beside the report (capturing what target document(s) were audited, which exact context files and versions were loaded, which model/backend ran, and how many findings were parsed) and optionally emit a structured machine-readable summary, so provenance is produced deterministically by the tool rather than hand-transcribed in prose.

**Why this priority**: Hand-written provenance files drift, omit files, or copy wrong counts from prose banners. Recording the source half deterministically ensures every audited document has an auditable lineage while leaving all adjudication decisions exclusively to the human GM.

**Independent Test**: Run a consistency audit with manifest output and structured summary output enabled, then verify the generated manifest records the exact target document(s), every loaded context file with character count and content fingerprint, configuration path, backend/model, finding count, and an empty/pending human-adjudication section without modifying any target document or existing human rulings.

**Acceptance Scenarios**:

1. **Given** an operator requests a provenance manifest alongside a saved consistency report, **When** the audit completes successfully, **Then** the tool writes a paired provenance manifest containing the run timestamp, campaign root, audited document path(s), report path, configuration path, backend/model, parsed finding count (plus parsing method), and the exact list of loaded context sources with character counts and content digests.
2. **Given** a consistency audit fails (missing input, backend error, or rejected grouped response), **When** the run exits with an error, **Then** no provenance manifest is written or overwritten for the failed run.
3. **Given** an operator requests machine-readable summary output, **When** the audit completes, **Then** the output includes structured fields for audited documents, loaded context sources, backend/model, report path, finding count, parsed issue previews, and run warnings (such as unparsed output, skipped duplicate context files, skipped pronoun checks, or archived prior human rulings), while backend stderr warnings remain visible on the error stream without corrupting structured stdout.
4. **Given** an existing provenance manifest at the target manifest path already contains human-authored adjudication rulings (non-empty `rulings` or non-`pending` status), **When** a new run writes a manifest to that same path, **Then** the tool preserves the prior manifest verbatim as a timestamped sibling archive before writing the new manifest, emits a clear warning naming the archive path, never invents or fills human adjudication rulings, and never applies edits to the audited document.

---

### Edge Cases

- **Mixed formatting within a single report**: A model mixes `**Location**:` on finding 1 and `**Location:**` on finding 2. Both findings must be counted consistently without double-counting or dropping either.
- **Unstructured negative vs. clean reports**: A genuinely clean report ("No consistency issues found." / "CLEAN" / "No issues were found in this recap.") must report 0 issues; a non-empty report containing narrative findings that omitted `**Location**` labels must NOT confidently declare "No issues found."
- **Sub-bullet overcounting**: Reports using `### 1. Title` with four sub-bullets (`- **Location:**`, `- **Issue:**`, `- **Evidence:**`, `- **Suggested fix:**`) must count as 1 finding, not 4.
- **Duplicate or overlapping context files**: Passing the same context file twice (or passing a file already loaded as baseline canon/grounding) must not double-count it in the loaded-context list or provenance manifest.
- **Filenames with spaces or nested paths**: Handout and prep paths containing spaces must display and serialize cleanly in both human-readable and machine-readable outputs.
- **Grouped audit protocol failure**: If a multi-document grouped audit fails validation, neither the report nor any provenance manifest is written to the target output paths.
- **Non-autonomous boundary**: The tool must never edit or auto-fix the audited session document, nor fabricate human adjudication rulings in a provenance manifest.

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001 (Finding parser — punctuation resilience)**: The consistency finding parser MUST recognize required field markers (`Location`, `Issue`, `Evidence`, `Suggested fix`, and `Target text` / `Affected documents` in grouped audits) whether the colon appears outside the bold markers (`**Location**:`) or inside them (`**Location:**`), across both single-document and multi-document grouped audits.
- **FR-002 (Finding parser — no silent false zero)**: In single-document audits, when no `Location` field markers are found in a report that does not clearly indicate a clean result, the summary MUST NOT print "No issues found." — it MUST either parse findings via structured fallback markers (recording which delimiter was counted) or explicitly warn that the report body contains unparsed text requiring manual inspection.
- **FR-003 (Issue summary preview accuracy)**: When findings are detected, the issue preview printed in the summary banner MUST match both colon-outside-bold (`**Issue**:`) and colon-inside-bold (`**Issue:**`) lines, whether unprefixed, bulleted, or numbered.
- **FR-004 (Explicit loaded-context listing)**: Every consistency audit run MUST display the exact list of loaded context sources (label/role, path, and character count) in the run header before waiting on the audit result, deduplicating any repeated paths cleanly.
- **FR-005 (Scope of capabilities)**: Beyond the finding parser fix and explicit loaded-context header, this feature MUST include (1) optional deterministic provenance manifest output paired with the saved report and (2) optional structured machine-readable summary output. Corpus and session-prep discovery is explicitly out of scope so Mneme's declared corpus remains the single authority without Split-Brain filesystem globbing.
- **FR-006 (Web UI parity boundary — Constitution Principle XI)**: The Session Doc Editor Web UI's consistency audit run MUST automatically surface the accurate finding count and explicit loaded-context source list in its live output stream and write the paired provenance manifest alongside its saved consistency report. Machine-readable structured output is explicitly ruled a CLI/skill-automation-only capability under Constitution Principle XI (recorded in the plan and parity exemption record rather than omitted silently).
- **FR-007 (Deterministic provenance manifest)**: When manifest writing is requested (or invoked by the Session Doc Editor audit run) and an audit succeeds, the tool MUST write an atomic provenance manifest recording objective run metadata (timestamp, campaign root, audited target path(s), report path, config path, backend, model, finding count, counting method, and each loaded context source's label, path, character count, and content digest) while leaving all human adjudication sections explicitly unpopulated/pending. If the target manifest path already exists with human-authored adjudication rulings (non-empty `rulings` or non-`pending` status), the tool MUST preserve the prior manifest verbatim as a timestamped sibling archive before replacing it and emit a warning naming the archive path.
- **FR-008 (No autonomous fixing)**: The consistency workflow MUST remain read-only with respect to audited session documents and MUST never apply automated edits or invent adjudication rulings.
- **FR-009 (Backwards compatibility & discoverability)**: Existing invocations of the consistency audit command (single-document, multi-document grouped, batch mode, and Web UI subprocess invocation) MUST continue to work without breaking flags, exit codes, or `cg` command discovery.

### Key Entities *(include if feature involves data)*

- **Parsed Finding Summary**: The structured interpretation of a consistency report containing finding count, detection method/delimiter (e.g., field-marker, fallback heading/numbered, clean, or unparsed), and extracted issue preview lines.
- **Loaded Context Source**: An individual document actually included in the audit context, identified by role/label (authoritative canon, configured grounding document, or explicit context), resolved path, character count, and content digest.
- **Provenance Manifest**: The reproducible record paired with a consistency report capturing objective run inputs and outcomes (separate from human-authored adjudication rulings).

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: 100% of consistency reports formatted with colon-inside-bold (`**Location:**` / `**Issue:**`) or colon-outside-bold (`**Location**:` / `**Issue**:`) report the exact true finding count (0% false-zero rate on those formats, down from 100% false-zero on colon-inside-bold today).
- **SC-002**: 0% of non-clean single-document reports with alternative heading/numbered formats produce a false "No issues found." banner.
- **SC-003**: Operators can verify every single loaded context file (path and character count) directly from the run output in under 5 seconds without inspecting temporary logs or counting arguments by hand.
- **SC-004**: Any generated provenance manifest matches 100% of the actual context files, character counts, and finding counts from the run, with zero manual transcription steps required for the sources section.

## Assumptions

- **No MCP server**: This feature explicitly rejects creating a standalone `consistency_mcp` server (resolving the real underlying pain points of #217 directly in the consistency tool and shared helpers so CLI, Web UI, and skills all benefit).
- **No competing prep discovery (Mneme owns corpus authority)**: Session-prep and party discovery remains owned by Mneme's declared corpus (`mneme corpus toc`) as consumed by the `/consistency-check` skill; CampaignGenerator does not glob `notes/` or create a second authority for campaign corpus membership.
- **Already-resolved #217 items stay intact**: Strict `config/config.yaml` validation (`ConfigLocationError`), accumulating `--context` flags, required auto-loading of `docs/entity_registry.yaml`, and `stop_reason == "max_tokens"` gating on `claude-code` (#210) are already implemented and remain preserved.
- **Human adjudication remains external**: VTT adjudication and applying fixes to session recaps remain human-gated steps outside this tool.
- **Existing `cg` registration**: `check_consistency` is already registered in `cg`; any new capabilities live as flags/subcommands on the existing consistency workflow rather than introducing hidden unregistered scripts (Constitution Principle XIV).
