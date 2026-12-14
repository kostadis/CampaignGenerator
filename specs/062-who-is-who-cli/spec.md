# Feature Specification: Campaign-Agnostic Who-Is-Who Identity Resolution

**Feature Branch**: `062-who-is-who-cli`

**Created**: 2026-12-14

**Status**: Draft

**Input**: GitHub issue [#712](https://github.com/kostadis/CampaignGenerator/issues/712) — "Who-is-who: promote the unnamed-identity experiment to a campaign-agnostic CLI" (see also `docs/design/WhoIsWho.md`).

## Clarifications

### Session 2026-12-14

- **Q1 (Source texts & cross-chapter corpus scope)**: Use authoritative session summaries (`summaries/`) by default — with cross-chapter search querying the campaign's indexed summary corpus (plus lexical fallback) — and provide an explicit `--source chapters` opt-in for unrecorded `docs/chapters/` prose. Each run uses a single declared source layer with no silent fallback between summaries and chapter splits.
- **Q2 (Web UI parity — Constitution Principle XI)**: Full parity required — ship the four-stage CLI, standalone `review-pages` cards, and a CampaignGenerator web interface surface that lets the GM configure, trigger, and monitor `prepare`, `run`, `evaluate`, and `cards` (including recording completed rulings) while keeping all GM judgment in review-pages, CLI, or chat.

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Prepare and Run Unnamed-Character Proposals for Any Campaign (Priority: P1)

A Game Master (GM) working on any campaign has a list of unnamed-character questions — mentions such as "the corpulent man", "the barbarian", or an unattributed line of dialogue — and wants the system to propose whether each unnamed mention is a known character, using that campaign's actual party roster and canon rather than a hard-coded campaign setup. The GM prepares a frozen question package from the campaign workspace and questions file, then runs the proposal pass across both the single-chapter context arm and the question-only control arm so the GM can verify that proposals come from the chapter text rather than question framing.

**Why this priority**: Today the method only works out of the box on Curse of the Hags because the party roster and input file paths are hard-coded. Making preparation and execution campaign-agnostic is the foundational capability that unlocks reuse across every campaign without hand-crafting payloads.

**Independent Test**: Run preparation and execution against a non-Curse-of-the-Hags campaign workspace (such as a fixture with a different party roster, registry, and no optional known-additions file) using a supplied questions file. Confirm the frozen payload contains that campaign's party and canon candidates, excludes prior agent guesses, produces separate single-chapter and question-only outputs, and keeps campaign prose and raw responses out of version control.

**Acceptance Scenarios**:

1. **Given** a campaign workspace with `config/party.yaml`, `docs/entity_registry.yaml`, authoritative session summaries, and a questions file containing `{id, chapter, surface, question}` entries, **When** the GM prepares a run with default settings, **Then** the system resolves each question's chapter text from the campaign's authoritative summaries, builds the party description from `config/party.yaml`, records content hashes for every source file used, and freezes the prepared package before any model call.
2. **Given** an unrecorded campaign workspace whose prose lives in `docs/chapters/`, **When** the GM prepares a run with the explicit chapters-source option (`--source chapters`), **Then** the system resolves each question's text strictly from `docs/chapters/` without silently falling back to or mixing with session summaries.
3. **Given** a campaign workspace that does not have an optional known-additions file, **When** the GM prepares a run, **Then** preparation succeeds using `config/party.yaml` and `docs/entity_registry.yaml` without error; when a known-additions file is present, its entries are also included as canon candidates.
4. **Given** a questions file that includes prior reviewer or agent notes, **When** the GM runs proposals, **Then** prior guesses and reasoning are withheld from the model inputs so the model evaluates each question strictly from the supplied text and canon entries.
5. **Given** a prepared run, **When** the GM executes both the single-chapter context arm and the question-only control arm, **Then** both arms run with identical decision instructions, each arm's results are stored separately, and re-running retains already-completed chapter results unless the GM explicitly chooses to overwrite them.

---

### User Story 2 - Resolve Cross-Chapter Clues with Forward-Leak Marking (Priority: P2)

A GM encounters unnamed characters whose identity cannot be proven from the question's own chapter alone — for example, a Chapter 25 mention of "the little girl from the Island with the pact to Tiamat" whose name only appears in Chapter 3, or a figure whose true name is only revealed several chapters later. The GM runs a cross-chapter arm that gathers the strongest matching passages from other chapters during preparation, passes those chapter-labelled passages alongside the question's own chapter, requires every evidence quote to cite its chapter, and explicitly marks any clue drawn from a later chapter as a forward clue.

**Why this priority**: In the `todq` trial, 6 of 7 questions came back ambiguous or unresolved under single-chapter context alone because the identifying clue lived in another chapter. Cross-chapter retrieval is the primary capability jump over the original experiment, and forward-leak marking prevents later-chapter knowledge from contaminating earlier chapter summaries.

**Independent Test**: Prepare and evaluate a fixture with three questions: one resolved in the same chapter, one resolved by an earlier chapter (e.g., Chapter 25 referencing a Chapter 3 character), and one resolved only by a later chapter (e.g., Chapter 5 referencing a reveal in Chapter 18). Confirm that the cross-chapter arm retrieves the matching earlier and later passages during preparation, cites the exact source chapter for every quote, resolves the earlier-chapter case cleanly, and flags the later-chapter case as a forward clue.

**Acceptance Scenarios**:

1. **Given** a question in Chapter 25 whose surface phrase shares distinctive cues with a named character introduced in Chapter 3, **When** the GM prepares and runs the cross-chapter arm alongside the single-chapter and question-only controls, **Then** preparation freezes the top chapter-labelled corpus hits into the run package, and the cross-chapter arm returns a proposal whose evidence quotes explicitly cite Chapter 3.
2. **Given** a cross-chapter proposal whose supporting quote comes from a chapter numbered later than the question's chapter, **When** the run is evaluated, **Then** the evidence and proposal are explicitly marked as relying on a later-chapter (forward) clue so the GM can rule on identity while being warned not to rewrite the earlier chapter's summary with future knowledge.
3. **Given** a cross-chapter preparation run where no other chapter matches the surface's distinctive cues, **When** the cross-chapter arm runs, **Then** the question still runs cleanly using its own chapter and canon entries without failing or inventing external passages.

---

### User Story 3 - Deterministically Verify Proposals and Control Abstention (Priority: P2)

Before spending time reviewing proposals, the GM runs a deterministic verification pass over the completed run. The verifier checks that every question was answered once, that every surface phrase and evidence quote actually appears verbatim in its cited chapter, that proposed candidates come from supplied canon or cited text, that positive identifications have evidence, and that the question-only control arm abstains as expected. The GM receives a concise verification summary highlighting valid proposals, errors, forward clues, canon-note dependencies, and arm-by-arm comparisons.

**Why this priority**: Model output is an unreviewed draft until checked against source text. Deterministic verification catches paraphrased quotes, wrong chapter citations, ungrounded candidates, and framing leaks before any proposal reaches GM review.

**Independent Test**: Feed fixture outputs containing (a) a valid exact quote, (b) a quote differing only in curly versus straight punctuation, (c) a fabricated or paraphrased quote, (d) a quote attributed to the wrong chapter, (e) a positive identification with no evidence, and (f) a later-chapter clue. Confirm each case is classified and reported accurately without calling a model.

**Acceptance Scenarios**:

1. **Given** a model response whose surface phrase or evidence quote does not appear in its cited chapter text, **When** the GM evaluates the run, **Then** the verifier flags the referent with a specific traceability error and does not treat it as a clean verified proposal.
2. **Given** an evidence quote that matches its cited chapter text except for curly versus straight quotation marks or apostrophes, **When** the GM evaluates the run, **Then** the verifier recognizes the match and records the source chapter's exact wording without falsely rejecting the quote.
3. **Given** a positive identification (`same_referent` or `overlap_or_membership`) with zero verified evidence quotes or a candidate absent from both supplied canon and cited text, **When** the GM evaluates the run, **Then** the verifier flags the violation clearly in the report.
4. **Given** completed single-chapter, question-only, and cross-chapter arms, **When** the GM evaluates the run, **Then** the report summarizes per-arm relation counts, confidence breakdown, error counts, control-arm abstention rate, and any proposals that depend on a canon note or a later-chapter clue.

---

### User Story 4 - Review Proposals on Cards and Record Durable GM Rulings (Priority: P3)

After verification, the GM generates review cards for the verified proposals, reviews each card (seeing the exact before-to-after identity mapping, chapter-cited evidence quotes, forward-clue and canon-note warnings, a suggested decision, and explicit keep-as-is or custom choices), and records the finalized rulings into the campaign's `docs/identity/identity_rulings.yaml`. Existing rulings are preserved, no chapter or summary file is modified automatically, and every identity change reflects an explicit GM decision.

**Why this priority**: Proposals have zero authority until the GM rules on them. Turning evaluated proposals into review cards and persisting approved rulings into `docs/identity/identity_rulings.yaml` closes the loop from raw question to reusable campaign canon while keeping the GM in complete control.

**Independent Test**: Generate review cards from an evaluated fixture run (including a same-chapter proposal, a cross-chapter earlier clue, a later-chapter forward clue, and a canon-note-dependent proposal), supply a saved set of GM decisions (approve, keep-as-is, and custom identity), record them against a fixture campaign containing pre-existing rulings, and confirm `docs/identity/identity_rulings.yaml` preserves prior rulings, appends the new GM rulings with chapter citations and forward-leak flags, and leaves all chapter, summary, and registry files untouched.

**Acceptance Scenarios**:

1. **Given** an evaluated run with positive identification proposals, **When** the GM generates review cards, **Then** each card displays the question, chapter, exact before-to-after identity mapping, chapter-cited evidence quotes, any forward-clue or canon-note warning, a suggested decision, and explicit options to approve, keep as unnamed/as-is, reject, or supply a custom identity.
2. **Given** saved GM decisions from completed review cards, **When** the GM records rulings to the campaign workspace, **Then** approved and custom identity rulings are persisted to `docs/identity/identity_rulings.yaml` with full provenance (chapter, surface, ruled candidate, relation, cited evidence chapters, and whether any evidence came from a later chapter), while rejected or keep-as-is rulings are recorded as declined/kept rather than applied as identities.
3. **Given** a campaign workspace that already has rulings in `docs/identity/identity_rulings.yaml`, **When** new rulings are recorded, **Then** unrelated prior rulings remain intact and are never silently overwritten; if a ruling targets a question or surface already ruled, the conflict is surfaced explicitly rather than silently clobbered.
4. **Given** unreviewed proposals or saved rulings, **When** any stage of this workflow runs, **Then** no chapter text, session summary, or entity registry entry is modified automatically.

---

### User Story 5 - Configure, Trigger, and Monitor Stages from the Web Interface (Priority: P3)

A GM who prefers driving CampaignGenerator workflows from the browser wants to configure inputs (campaign, questions file, source layer, arms, explicit chapter selection, model/backend/effort, overwrite flag), invoke `prepare`, `run`, `evaluate`, `cards`, and ruling recording, stream progress, inspect per-stage status and verification counts, and open the generated standalone review pages — without having to memorize command-line flags, and without losing the ability to drop to the command line or chat between any two stages.

**Why this priority**: CampaignGenerator's constitution requires bidirectional parity between command-line capabilities and the web interface so no workflow or flag becomes an orphaned CLI-only capability. Keeping every stage's handoff on disk ensures the GM can freely alternate between the web interface, the command line, and chat.

**Independent Test**: Open the Who-Is-Who view in the web interface against a fixture campaign, select a questions file, source layer, explicit chapter subset, and arms, run `prepare → run → evaluate → cards`, verify live output and on-disk artifacts match the CLI run identically, confirm an empty chapter selection is refused rather than silently expanding to all chapters, and verify a run prepared from the CLI is immediately visible and resumable in the web interface.

**Acceptance Scenarios**:

1. **Given** a campaign loaded in the web interface, **When** the GM configures a questions file, source mode (`summaries` or `chapters`), arms, and model/backend/effort and invokes each stage, **Then** the web interface executes the exact same underlying engine as the command line, streams progress, displays verification summaries, and exposes the generated review cards.
2. **Given** a run already prepared or partially completed at the command line, **When** the GM opens that run in the web interface, **Then** its current stage status, completed chapters/arms, evaluation counts, and available review cards are discovered directly from disk and resumable without re-running completed work.
3. **Given** the GM selects no chapters or leaves a required explicit selection empty in the web interface, **When** attempting to start a run, **Then** the interface refuses the run and explains what selection is missing rather than silently expanding to all chapters.
4. **Given** an evaluated run with generated review cards, **When** the GM reviews and decides on proposals, **Then** adjudication happens in the standalone review pages (or at the CLI/chat), and the web interface provides a clear trigger to record the saved decisions into `docs/identity/identity_rulings.yaml` without embedding autonomous approval logic.

---

### Edge Cases

- **Missing or malformed campaign files**: What happens when `config/party.yaml`, `docs/entity_registry.yaml`, or a chapter referenced by a question is missing or unreadable? Preparation MUST fail clearly naming the missing path and affected question ID before any model call is attempted.
- **Selected source layer missing (no silent fallback)**: What happens when the GM runs in default `summaries/` mode on an unrecorded campaign whose chapters only exist in `docs/chapters/` (or vice versa)? Preparation MUST refuse with a clear message naming the missing source files and the explicit `--source` flag rather than silently falling back to the other layer.
- **Duplicate or invalid question IDs**: What happens when the questions file contains duplicate `id` values, missing required fields (`id`, `chapter`, `surface`, `question`), or an empty question list? Preparation MUST refuse to proceed with a clear validation error rather than silently skipping rows or running against all chapters.
- **Empty explicit selection**: What happens when the GM filters by chapter or question and passes an empty selection, or passes a filter matching zero questions? The run MUST refuse with a clear message rather than silently expanding to every chapter in the campaign.
- **Malformed or partial model output**: What happens when a model returns invalid structure, drops a question ID, or duplicates a question ID? The runner retries once, preserves any failed attempt for inspection, reports the chapter as failed, and leaves other chapters' completed results intact.
- **Quote appears in a different chapter than cited**: What happens when a cross-chapter quote exists verbatim in Chapter 4 but the model cites Chapter 3? Verification MUST flag the citation mismatch (and, where detectable, report which supplied chapter actually contains the quote).
- **Multiple evidence quotes spanning earlier and later chapters**: What happens when a proposal cites one quote from an earlier chapter and one from a later chapter? Each quote records its own chapter relation (`earlier`, `same`, `later`), and the proposal carries a forward-clue flag whenever any supporting quote comes from a later chapter.
- **Unsafe run directory inside version control**: What happens when the GM specifies a run output directory inside a git-tracked campaign or repository path that is not ignored? The tool MUST refuse or block writing private campaign text, prompts, and raw responses into a tracked location unless the destination is ignored/private.
- **Surface appears multiple times in a chapter**: What happens when the surface phrase (e.g., "the mage") occurs more than once in the same chapter? The card and ruling preserve the question ID and surrounding context excerpt so the GM can distinguish which mention is being ruled on.
- **Optional known-additions file absent**: Campaigns without `notes/vtt_known_additions.md` MUST prepare cleanly using only `config/party.yaml` and `docs/entity_registry.yaml`.

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001**: The system MUST provide a four-stage workflow — `prepare`, `run`, `evaluate`, and `cards` (including recording completed GM decisions) — that operates against any campaign workspace specified via `--campaign-dir` without hard-coded campaign names, party members, or campaign-specific file paths.
- **FR-002**: During `prepare`, the system MUST read an explicit questions file whose entries specify `id`, `chapter`, `surface`, and `question`, validate required fields and unique IDs, resolve the source text for each referenced chapter from the campaign's authoritative session summaries (`summaries/`) by default or from `docs/chapters/` when the GM explicitly selects `--source chapters`, enforce single-source provenance per run with no silent fallback between summaries and chapter splits, and refuse to run if the question list is empty or if any referenced chapter is absent from the selected source layer.
- **FR-003**: During `prepare`, the system MUST build the party context dynamically from the campaign's `config/party.yaml` and assemble canon candidates from `config/party.yaml`, `docs/entity_registry.yaml`, and — when present — optional campaign known-additions notes, without failing when optional notes are absent.
- **FR-004**: During `prepare`, the system MUST freeze the full input package and cryptographic content hashes of every source text used before any model call is made, and MUST exclude any prior agent guesses or earlier reviewer arguments from the model-facing question records.
- **FR-005**: During `prepare`, the system MUST refuse to overwrite an existing run directory unless the GM explicitly passes a force-overwrite option.
- **FR-006**: During `prepare`, the system MUST support building a cross-chapter evidence bundle for each question by searching within the single declared source layer (indexed corpus search with lexical fallback when using `summaries/`; exact/lexical cue search across `docs/chapters/` when using `--source chapters`) for distinctive cues from the question's surface and text, freezing the top chapter-labelled passages into the run package so retrieval is completed and inspectable before any model call begins.
- **FR-007**: During `run`, the system MUST support three selectable arms sharing the same decision instructions and relation vocabulary (`same_referent`, `distinct_referents`, `overlap_or_membership`, `ambiguous`):
  1. **Single-chapter context arm** (question's own chapter + question + canon candidates) as baseline;
  2. **Question-only arm** (question + canon candidates, no chapter text) as framing/prior-knowledge control;
  3. **Cross-chapter arm** (question's own chapter + frozen chapter-labelled cross-chapter hits + question + canon candidates) requiring every evidence quote to cite its chapter.
- **FR-008**: During `run`, the system MUST allow the GM to specify model, backend, and reasoning effort explicitly, filter explicitly to a subset of chapters without silently falling back to all chapters when a filter is empty or unmatched, retain already-completed chapter+arm results on re-run unless explicitly forced, and preserve failed attempts on disk when a chapter call fails after retry.
- **FR-009**: The system MUST keep all campaign text, prepared payloads, prompts, and raw model responses out of version control by writing run artifacts to a private/ignored run directory and refusing to write them into a tracked repository location that is not git-ignored.
- **FR-010**: During `evaluate`, the system MUST deterministically verify every completed arm without making model calls, checking: complete and duplicate-free question coverage, valid relation and confidence values, verbatim substring presence of every reported surface and evidence quote in its cited chapter text (allowing typographic curly-versus-straight quote/apostrophe normalization during matching while recording exact source text), presence of at least one verified evidence quote for every positive identification (`same_referent` or `overlap_or_membership`), and candidate grounding in either supplied canon or cited chapter text.
- **FR-011**: During `evaluate`, the system MUST inspect the cited chapter of every cross-chapter evidence quote relative to the question's chapter, classify each quote as `earlier`, `same`, or `later`, and explicitly flag any proposal supported by a `later`-chapter quote as a forward-leak clue so the GM can use it for identity rulings while knowing the earlier chapter's own summary must not be rewritten with future knowledge.
- **FR-012**: During `evaluate`, the system MUST flag proposals whose reasoning or candidate match relies on a canon note rather than chapter text, and MUST produce an arm-by-arm summary showing relation distributions, confidence breakdowns, verification error counts, and control-arm abstention.
- **FR-013**: During `cards`, the system MUST emit review-pages-compatible review cards for GM adjudication showing, for each reviewable proposal: question ID and chapter, surface in context, exact before-to-after identity mapping, chapter-cited verified evidence quotes, explicit badges for forward-leak (later-chapter) clues and canon-note dependencies, a suggested decision ("guess"), and explicit options to approve, keep-as-is, reject, or enter a custom identity.
- **FR-014**: The system MUST provide a deterministic step to record saved GM review decisions into the campaign's `docs/identity/identity_rulings.yaml`, preserving all unrelated existing rulings, surfacing conflicts with already-ruled items explicitly rather than silently overwriting them, and storing provenance (question ID, chapter, surface, ruled identity or keep/reject status, relation, cited evidence chapters, forward-clue flag, and decision timestamp).
- **FR-015**: No stage of the workflow MUST remove an identity decision from the GM or automatically modify campaign chapters, session summaries, or `docs/entity_registry.yaml`; model outputs remain unreviewed proposals until explicitly ruled by the GM.
- **FR-016**: All CLI options shared with existing CampaignGenerator tools (such as `--campaign-dir`, model/backend/effort selection, and `--force`) MUST use the established project option names and semantics with no dialect drift.
- **FR-017**: The CampaignGenerator web interface MUST expose the full workflow (`prepare`, `run`, `evaluate`, `cards`, and ruling recording) with full option parity (including source mode, arms, explicit chapter selection, model/backend/effort, and overwrite flag), executing the same underlying CLI engine, discovering run state from disk so runs can move freely between CLI and web UI, refusing empty explicit selections, and linking to standalone review pages for GM adjudication without absorbing judgment into the web UI.

### Key Entities *(include if feature involves data)*

- **Identity Question**: A GM-posed inquiry about an unnamed or ambiguous mention; attributes include unique `id`, source `chapter`, exact `surface` phrase, natural-language `question`, and optional human-only context notes (never forwarded to the model).
- **Frozen Run Package**: An immutable pre-execution snapshot stored outside version control, containing the campaign party roster, per-chapter source texts, matched canon candidates, optional frozen cross-chapter evidence hits with chapter labels, and cryptographic content hashes of all source inputs.
- **Cross-Chapter Hit**: A chapter-labelled text excerpt retrieved during preparation from another chapter in the campaign corpus based on distinctive cues from a question; carries its source chapter number, source file reference, and exact excerpt text.
- **Identity Proposal**: A model-generated, unreviewed candidate resolution for one referent within a question under a specific arm; attributes include `surface`, `candidate`, `relation` (`same_referent`, `distinct_referents`, `overlap_or_membership`, `ambiguous`), `confidence`, `reason`, and chapter-cited `evidence` quotes.
- **Verification Record**: The deterministic evaluation output for a proposal, capturing quote-traceability results, candidate grounding status, per-quote temporal relation (`earlier` / `same` / `later`), forward-leak flag, canon-note dependency flag, and any validation errors.
- **Review Card**: A GM-facing adjudication item derived from verified proposals, presenting before-to-after identity mapping, verified quotes with chapter labels, warning flags (forward clue, canon note), suggested guess, and explicit decision choices.
- **Identity Ruling**: A GM-authorized record persisted in `docs/identity/identity_rulings.yaml`, capturing the final human decision (approved identity, custom identity, keep-as-is, or rejected), source chapter and surface, relation, cited evidence chapters, forward-clue flag, and provenance metadata.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: A GM can run the full `prepare → run → evaluate → cards` workflow on any campaign workspace with a valid `config/party.yaml`, `docs/entity_registry.yaml`, and questions file with zero code edits and zero hand-authored payload files.
- **SC-002**: 100% of proposals sent to review cards have every surface phrase and every evidence quote deterministically verified against its cited chapter text; zero fabricated or uncited quotes pass evaluation unflagged.
- **SC-003**: 100% of cross-chapter evidence quotes sourced from a chapter numbered later than the question's chapter are automatically flagged as forward clues in both the evaluation report and the generated review cards.
- **SC-004**: On a cross-chapter benchmark set (including cases like `todq` Chapter 25 referencing a character named in Chapter 3), the cross-chapter arm surfaces the relevant prior-chapter passage in the frozen payload and resolves cases that the single-chapter baseline leaves ambiguous, while the question-only control arm maintains near-total abstention (confirming answers come from text evidence rather than framing).
- **SC-005**: Re-running execution on a partially completed or already-completed run makes zero redundant model calls for completed chapter+arm pairs unless overwrite is explicitly requested.
- **SC-006**: 0% of campaign prose, prompts, or raw model responses are written into git-tracked files, and 0% of campaign chapters, summaries, or entity registry entries are altered without an explicit GM ruling.
- **SC-007**: Recording GM rulings from a completed review session preserves 100% of unrelated prior entries in `docs/identity/identity_rulings.yaml` and records full chapter-citation and forward-clue provenance for every newly ruled item.
- **SC-008**: Every CLI stage and user-facing option (source mode, arms, explicit chapter selection, model/backend/effort, overwrite) is reachable from the CampaignGenerator web interface with identical on-disk outputs, and any run started from the CLI can be inspected and continued from the web interface (and vice versa) with zero lost state.

## Assumptions

- **Unnamed-character scope for v1**: This specification promotes the unnamed-character identity workflow (`experiments/20261107-unnamed-identity/`). Masked-name disambiguation (e.g., hiding and re-attributing two known names like Marron/Merrin from `experiments/20261107-aasimar-control-resolution/`) is out of scope for v1 and can be added as a separate mode later if needed.
- **No automatic text rewriting**: Consistent with the Curse of the Hags workflow, unnamed mentions remain unnamed in source chapters and summaries; GM rulings are recorded as authoritative metadata in `docs/identity/identity_rulings.yaml` for downstream consumers (such as summary-native NPC dossiers). Applying any manual text edits to source chapters or summaries remains outside this tool.
- **Default review-card filter**: By default, `cards` emits review cards for verified positive identifications (`same_referent` and `overlap_or_membership`) from the selected arm (preferring cross-chapter when present, or the single-chapter context arm otherwise), while `distinct_referents`, `ambiguous`, and errored items remain inspectable in the evaluation report (with an option to include non-positive proposals if desired).
- **Graceful search fallback within the selected source layer**: In default `summaries/` mode, when an indexed semantic corpus search is unavailable or not yet built for a campaign, cross-chapter preparation falls back cleanly to exact/lexical cue matching over the campaign's session summaries rather than failing hard. In explicit `--source chapters` mode, cross-chapter preparation searches `docs/chapters/` directly via lexical/exact-cue matching so source provenance stays uniform per run.
- **Existing review-pages ecosystem**: Generated review cards follow the existing standalone paginated review-pages flow used across CampaignGenerator so the GM can review and save decisions using the familiar review workflow, whether launched from the CLI or from the web interface.
