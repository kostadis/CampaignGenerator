# Feature Specification: Known-Additions Registry Triage

**Feature Branch**: `064-known-additions-triage`

**Created**: 2026-12-14

**Status**: Draft

**Input**: User description: "Reconcile vtt-spell-pass known additions with the entity registry (#141): keep the campaign's VTT known-additions list for real spoken terms that do not all belong in the entity registry, harden known-additions parsing for slash-separated bold variants and escaped apostrophes, feed unpromoted known-additions entries into the entity triage candidate queue across all corpus modes, drop entries already settled as registered entities, party characters, or non-entities, and flag stale known-additions entries that conflict with glossary wrong-forms as fix-at-source rather than proposing them as new entities."

## Clarifications

### Session 2026-12-15

- Q: When you confirm a spoken term in the VTT known-additions list as real vocabulary that should not become a campaign entity, where should that "don't promote" ruling be recorded so triage stops re-asking about it? → A: Mark it directly inside `notes/vtt_known_additions.md` (under a dedicated VTT-only / non-entity section or inline marker) so the ruling stays co-located with the entry and is never lost, while keeping the entity registry untouched.
- Q: How should a VTT-only (do-not-register) entry be marked inside `notes/vtt_known_additions.md` so entity triage skips it? → A: Support both a dedicated `## VTT-only` heading (case-insensitive) and an inline `[vtt-only]` tag (case-insensitive) on any bullet line.
- Q: If a term is marked `vtt-only` in `notes/vtt_known_additions.md` and later appears in a session summary or derived corpus, should entity triage still surface it from the session output or suppress it everywhere? → A: Suppress it across all triage sources (both `notes/vtt_known_additions.md` and session outputs) so one ruling settles the term everywhere.
- Q: If `notes/vtt_known_additions.md` contains an un-bolded bullet like `- Overbright — Underdark slang`, should the tool ignore it or parse `Overbright` as an entry? → A: Require `**bold**` around entry names (`- **Name** ...`) and ignore un-bolded bullets and prose.
- Q: How should a GM mark an entry as `vtt-only` inside `notes/vtt_known_additions.md`, and should this feature stay strictly on the existing CLI and MCP triage surface without a Web UI? → A: Add a dedicated deterministic subcommand on the existing entity-registry CLI/MCP surface to tag matching entries `[vtt-only]` in `notes/vtt_known_additions.md` (while continuing to recognize hand-edited `## VTT-only` sections and inline `[vtt-only]` tags), strictly CLI + MCP only (explicit GM ruling: no Web UI).

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Surface Unpromoted VTT Known Additions for Entity Triage (Priority: P1)

During transcript cleanup, the Game Master (GM) confirms newly heard proper nouns and valid spoken terms as real (not transcription garbles) by recording them in the campaign's VTT known-additions list. Later, when the GM runs entity triage to keep the campaign's canonical entity registry current, every entry from that known-additions list that has not yet been decided automatically appears in the triage queue alongside candidates from session outputs, carrying the exact known-additions file and line as provenance. The GM can then decide once per item whether to promote it into the entity registry (as a new entity or alias), mark it inside the known-additions list as VTT-only / non-entity so it stays out of the entity registry while remaining active for transcript cleanup, or defer it.

**Why this priority**: This closes the core authority gap tracked in issue #141. Without it, real names confirmed during transcript cleanup remain stranded in a separate list unless they later happen to appear as a standalone dossier heading, forcing manual cross-checking across two files.

**Independent Test**: Can be fully tested by placing unpromoted entries in a campaign's known-additions list, generating the triage candidate queue, and verifying that each unpromoted entry appears with its file-and-line provenance and near-miss hint, across campaigns using summary-native, ensemble, or legacy summary corpora (and even when no session outputs have been generated yet).

**Acceptance Scenarios**:

1. **Given** a campaign with an entity registry and a VTT known-additions list containing an unpromoted proper noun, **When** the GM generates the entity triage candidate queue in summary-native, ensemble, or legacy summary mode, **Then** that name appears in the candidate queue with the known-additions file and line listed among its sources, and the known-additions file is recorded as a queue input source.
2. **Given** a known-additions entry whose name also appears in session outputs, **When** the GM generates the triage candidate queue, **Then** the entry is merged into a single candidate whose occurrence count reflects both sources and whose source list cites both the session output and the known-additions line.
3. **Given** a known-additions entry that closely resembles an already-registered entity name, **When** the GM generates the triage candidate queue, **Then** the candidate includes the same near-miss similarity hint as any other unknown surface form, unless the GM has already recorded the pair as distinct or rejected.
4. **Given** a campaign that has no VTT known-additions file, **When** the GM generates the triage candidate queue, **Then** queue generation succeeds unchanged without warning or error and does not list the absent file among its input sources.

---

### User Story 2 - Keep VTT-Only Vocabulary Out of the Registry Without Repeating Prompts (Priority: P1)

Not every real term recorded during transcript cleanup belongs in the campaign's canonical entity registry (for example, in-world slang, minor one-off throwaway terms, or generic collectives). When the GM marks such an entry as VTT-only / non-entity directly inside the known-additions list, that ruling stays permanently co-located with the term so it is never lost and the entity registry stays untouched. Once an entry is either marked VTT-only inside the known-additions list or already settled in the entity registry (as a canonical entity, approved alias, or existing non-entity ruling) or party roster, future triage runs automatically omit it while the term remains active in the known-additions list for transcript cleanup and name resolution.

**Why this priority**: Co-equal P1 because the GM explicitly requires that not everything in the known-additions list be forced into the entity registry and that VTT-only rulings stay co-located with the known-additions entries so state never gets lost.

**Independent Test**: Can be fully tested by adding entries to the known-additions list corresponding to (a) a registered entity, (b) a registered alias, (c) a player character or player-character alias, (d) an entry marked VTT-only inside the known-additions list, and (e) an existing registry non-entity ruling, then generating the triage queue and verifying that none of them surface while all remain intact for name resolution and transcript cleanup.

**Acceptance Scenarios**:

1. **Given** a known-additions entry whose name matches a registered canonical entity or approved alias (case- and punctuation-insensitively), **When** the GM generates the triage candidate queue, **Then** that entry is omitted from the queue.
2. **Given** a known-additions entry whose name matches a declared player character or player-character alias, **When** the GM generates the triage candidate queue, **Then** that entry is omitted from the queue.
3. **Given** a known-additions entry marked as VTT-only directly inside the known-additions file, **When** the GM generates the triage candidate queue (even if the same term also appears in session outputs), **Then** that term is omitted from the queue across all sources without requiring any write to the entity registry, while still resolving as known vocabulary during name lookup and transcript cleanup.
4. **Given** a known-additions entry that matches an existing non-entity ruling in the entity registry, **When** the GM generates the triage candidate queue, **Then** that entry is omitted from the queue.
5. **Given** an unpromoted known-additions entry in `notes/vtt_known_additions.md`, **When** the GM invokes the dedicated VTT-only marking action for that name, **Then** the matching bullet line is tagged `[vtt-only]` without altering other lines or the entity registry, repeated invocations are idempotent, and subsequent triage runs omit the term across all sources.

---

### User Story 3 - Detect Stale Known-Additions Entries That Contradict the Corrections Glossary (Priority: P2)

A name originally ruled "real" during an earlier transcript cleanup pass can later be recognized as a transcription garble and added as a wrong-form in the campaign's transcription corrections glossary. Under the established authority rule, the glossary wins on transcription errors. When such a stale entry still sits in the known-additions list, triage must never propose promoting that misspelling into the entity registry; instead, it surfaces the entry as a source-cleanup finding pointing to the known-additions line and naming the glossary's canonical correction so the GM can remove the stale line at the source.

**Why this priority**: Prevents the exact regression documented in prior campaign cleanup (stale known-additions entries silently conflicting with glossary repairs or accidentally promoting a garble into the registry as a new entity or alias).

**Independent Test**: Can be fully tested by placing a term in the known-additions list that is also listed as a wrong-form in the campaign's transcription corrections glossary, generating the triage queue, and verifying it is flagged for source cleanup with the glossary's canonical form rather than presented as a normal entity candidate.

**Acceptance Scenarios**:

1. **Given** a known-additions entry that matches a wrong-form in the campaign's transcription corrections glossary, **When** the GM generates the triage candidate queue, **Then** the candidate is marked as requiring a fix at source, cites the known-additions file and line, and reports the glossary's canonical correction so the GM knows to remove the stale known-additions line rather than register it.
2. **Given** a known-additions entry that matches a wrong-form in the glossary AND whose canonical target is already in the registry, **When** the GM generates the triage candidate queue, **Then** the stale wrong-form is still flagged for source cleanup (because it remains a live contradiction in the known-additions file).
3. **Given** a campaign with no transcription corrections glossary, **When** the GM generates the triage candidate queue, **Then** known-additions entries are processed normally without error.

---

### User Story 4 - Parse Real-World Known-Additions Formatting Consistently (Priority: P2)

Campaign known-additions lists accumulate hand- and skill-authored markdown bullets over many sessions, including single bold names, multiple bold names separated by slashes, multiple slash-separated variants inside a single bold span, and escaped apostrophes. Both name resolution and triage candidate discovery must interpret all of these documented formats consistently so no variant is lost or mangled with stray escape characters or unsplit slash runs.

**Why this priority**: Existing real campaign files already use slash-separated variants inside a single bold span and escaped apostrophes. Without consistent parsing, multi-variant entries fail to match already-registered entities (causing false duplicates in triage) or fail to resolve during name lookup.

**Independent Test**: Can be fully tested by parsing a known-additions file containing single-name bullets, separate bold slash-delimited bullets, single-bold slash-delimited bullets, and escaped apostrophes, and verifying that both name resolution and triage candidate generation extract the exact normalized individual names.

**Acceptance Scenarios**:

1. **Given** a known-additions bullet containing slash-separated variants inside one bold span (e.g., `- **Whistlerites / Miloites / Protanthians** — cult names`), **When** the file is parsed for name resolution or triage candidate discovery, **Then** each variant (`Whistlerites`, `Miloites`, `Protanthians`) is extracted as an independent candidate name associated with that line.
2. **Given** a known-additions bullet containing separate bold spans separated by slashes (e.g., `- **Name A** / **Name B** — note`), **When** the file is parsed, **Then** both `Name A` and `Name B` are extracted as independent candidate names.
3. **Given** a known-additions bullet containing an escaped apostrophe (e.g., `- **Drow\'s Rest** — tavern`), **When** the file is parsed, **Then** the extracted name is unescaped (`Drow's Rest`) before matching against known names, the glossary, and the registry.

---

### Edge Cases

- **Duplicate entries inside the known-additions file:** If the same name appears on multiple lines of the known-additions file, it must appear once in the triage queue with its combined count and all matching file-and-line citations.
- **Empty or headings-only known-additions file:** A known-additions file containing only headings, blank lines, or prose without bulleted bold entries contributes zero candidates and does not error.
- **Minimum occurrence threshold:** When the GM explicitly raises the minimum occurrence count filter above 1, a known-additions-only entry with a single occurrence respects that filter unless it is a stale glossary wrong-form (or accumulates additional occurrences from session outputs); under the default threshold of 1, every unpromoted entry surfaces.
- **Glossary wrong-form vs. registered entity overlap:** If a stale known-additions entry is a glossary wrong-form that was not yet removed from the registry's aliases (a prior cleanup breach), it is already handled by registry cleanup; triage should not crash or emit duplicate candidate records.
- **Multi-word names vs. short single tokens:** Multi-word proper nouns in the known-additions list (including titles or short words like `First Reader` or `Drow's Rest`) are taken as whole declared names from the bullet rather than re-tokenized into individual words, and are not dropped by single-token text-scanning heuristics.
- **VTT-only entry vs. glossary wrong-form:** Even if a known-additions entry is marked as VTT-only / non-entity inside the known-additions file, if the transcription corrections glossary later maps it as a wrong-form, the glossary still wins and the entry surfaces as a source-cleanup finding.
- **Marking a missing or conflicting entry VTT-only:** Invoking the dedicated VTT-only marking action for a name not found in the known-additions file, or for a name that contradicts a glossary wrong-form, must fail clearly without modifying any file; invoking it on an entry already marked VTT-only (either inline or under `## VTT-only`) must be a safe no-op with no duplicate tag.
- **Read-only guarantee:** Generating the triage candidate queue must never modify the known-additions file, the transcription corrections glossary, or the entity registry.

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001**: System MUST read the campaign's VTT known-additions list (when present) during entity triage candidate generation across all corpus selection modes (summary-native, ensemble, and legacy summaries), without requiring any new flag or manual preprocessing step.
- **FR-002**: System MUST extract every bold bullet entry from the known-additions list, splitting both separate bold spans (`**A** / **B**`) and slash-delimited names inside a single bold span (`**A / B**`), unescaping markdown-escaped apostrophes (`\'` → `'`), and ignoring un-bolded bullets and non-bullet prose, consistently across both name resolution and triage candidate generation.
- **FR-003**: System MUST treat each extracted known-additions name as a complete surface form (rather than splitting it into isolated words) and record its file-and-line provenance in the candidate's source list.
- **FR-004**: System MUST omit from the triage candidate queue across all sources (both the known-additions file and session outputs) any surface form that is marked as VTT-only inside the known-additions file (either placed under a `## VTT-only` section heading, matched case-insensitively, or carrying an inline `[vtt-only]` tag, matched case-insensitively, on its bullet line), or that already resolves to a registered entity, a registered alias, a declared player character or player-character alias, or an explicit non-entity ruling in the entity registry—except when the known-additions entry contradicts a glossary wrong-form under FR-006.
- **FR-005**: System MUST support marking entries directly inside the known-additions file via either a `## VTT-only` section heading or an inline `[vtt-only]` bullet tag so that those rulings remain co-located with the term, suppress future triage prompts without modifying the entity registry, and keep the term active as known vocabulary for name resolution and transcript cleanup. Generating the triage candidate queue itself MUST remain strictly read-only on all campaign files.
- **FR-006**: System MUST cross-check extracted known-additions names against wrong-forms in the campaign's transcription corrections glossary (when present). Any match MUST be flagged as requiring a fix at source (rather than proposed as a new entity candidate), MUST include the glossary's canonical replacement target and the conflicting known-additions file-and-line provenance, and MUST surface even when the minimum occurrence filter is raised above 1 or when the glossary's canonical target is already registered.
- **FR-007**: System MUST record the known-additions file in the triage queue's input-sources metadata whenever at least one entry is read from it, and MUST omit it when the file is absent or contains no parseable entries.
- **FR-008**: System MUST merge known-additions candidates with matching surface forms discovered in session outputs so the GM sees one deduplicated candidate entry combining all source citations and occurrence counts.
- **FR-009**: System MUST compute near-miss similarity hints for unpromoted known-additions candidates against the existing entity registry using the same rules and settled-pair suppressions applied to all other triage candidates.
- **FR-010**: System MUST NEVER auto-promote known-additions entries into the entity registry or auto-edit the known-additions file during queue generation; all promotion, VTT-only marking, and source-cleanup decisions remain explicit human checkpoints.
- **FR-011**: System MUST provide a dedicated, validated write action on the existing entity-registry CLI and MCP surfaces that marks a matching bold entry in the known-additions file with an inline `[vtt-only]` tag, preserving all other file content verbatim, acting idempotently when the entry is already marked VTT-only (inline or under a `## VTT-only` heading), refusing without modification when the name is absent or matches a glossary wrong-form, and never modifying the entity registry.

### Key Entities *(include if feature involves data)*

- **Known-Additions Entry**: A GM-confirmed spoken term recorded during transcript cleanup in the campaign's known-additions list, containing one or more surface names, an optional context note, its exact line provenance, and an optional in-file VTT-only / non-entity disposition. Represents "real spoken term, not a transcription error," which may or may not belong in the entity registry.
- **Triage Candidate**: An unresolved surface form presented to the GM for a one-time identity ruling (promote as new entity, attach as alias, mark as VTT-only / non-entity, defer, or fix at source), carrying normalized key, occurrence count, source provenance list, optional near-miss hint, and optional source-cleanup classification.
- **Glossary Wrong-Form**: A transcription error recorded in the campaign's corrections glossary mapped to its authoritative canonical spelling; takes precedence over any conflicting entry in the known-additions list.
- **VTT-Only Disposition**: An in-file `## VTT-only` section placement or inline `[vtt-only]` bullet tag (both matched case-insensitively) inside the known-additions list recording that a confirmed spoken term is intentionally excluded from the entity registry while remaining active for transcript cleanup and name resolution.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: 100% of unpromoted entries in a campaign's known-additions list (including slash-separated variants and escaped apostrophes) appear in the entity triage queue on the next triage run with exact file-and-line provenance, requiring zero manual flattening or cross-checking steps from the GM.
- **SC-002**: 0% of known-additions entries marked VTT-only inside the known-additions list—or already settled as a registered entity, registered alias, player character, or registry non-entity—re-appear in subsequent triage runs, while 100% of VTT-only entries remain active in the known-additions list for transcript cleanup and name resolution without modifying the entity registry.
- **SC-003**: 100% of stale known-additions entries that conflict with a transcription glossary wrong-form are surfaced as source-cleanup findings with their glossary canonical target, and 0% are presented as candidates for new-entity registration.
- **SC-004**: Generating the triage queue introduces no mutations to any campaign file (known-additions list, glossary, or entity registry) and adds negligible overhead (completing within 1 second on a campaign with hundreds of known-additions entries and glossary rows).

## Assumptions

- **Single authority boundary remains intact:** The transcription corrections glossary remains authoritative for transcription errors, the entity registry remains authoritative for canonical campaign entities, and the known-additions list remains the lightweight holding pen for confirmed spoken terms from transcript cleanup—including co-located VTT-only / non-entity rulings so they are never lost and do not bloat the entity registry.
- **Explicit CLI + MCP-only delivery (no Web UI):** Per the GM's explicit ruling during clarification (2026-12-15), this feature stays strictly on the existing entity-registry CLI and MCP surfaces—extending the existing triage candidate queue, name-resolution parser, and adding one validated subcommand/tool for marking entries VTT-only—with no Web UI view, no new top-level command, and no breaking on-disk schema changes (no migration required).
- **Documented bullet format:** Known-additions entries follow the markdown bullet format with bolded names (`- **Name** — note`, `- **A** / **B** — note`, or `- **A / B** — note`). Un-bolded bullets, headings, blank lines, and non-bullet prose are ignored (a one-time cleanup of older un-bolded lines in existing campaign files may be done separately).
- **Occurrence counting with minimum-count filtering:** Each occurrence of a name in the known-additions list contributes a count of 1 (combining with occurrences from session outputs when present). Under the default minimum count of 1, every unpromoted entry surfaces; if the GM explicitly raises the minimum count filter, normal known-additions entries obey that filter while stale glossary wrong-forms always surface as source-cleanup findings because they represent active contradictions.
- **Skill-side docs outside this repo:** Any follow-up wording updates to the `vtt-spell-pass` skill notes (which live in the sibling `mytools` repository) are outside the code scope of this repository, though this feature removes the limitation those notes currently call out (`CampaignGenerator#141`).
