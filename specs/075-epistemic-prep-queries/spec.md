# Feature Specification: Verified 'Who Knows What?' & Faction-Asymmetry Prep Queries + Operator Guide

**Feature Branch**: `075-epistemic-prep-queries`

**Created**: 2026-12-31

**Status**: Draft

**Input**: User description: "Sub-issue #827 (parent #824): verified 'Who Knows What?' & faction-asymmetry prep queries (`summary_native epistemic query` with `--secret`, `--actor`, `--faction`, `--matrix`, `--allow-unapproved`, `--json`), refusing dirty/tampered/unapproved ledgers by default, plus operator guide `docs/cli/summary_native_epistemic.md` and multi-chapter Phandalin read-only/temp-copy smoke test."

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Query Secret & Actor Provenance Across Verified Ledger (`--secret` & `--actor`) (Priority: P1)

As a Game Master (GM) preparing a session, I want to query a specific secret (`--secret <id>`) or character (`--actor <name>`) against my verified epistemic ledger and immediately see who knows the truth (with exact chapter, scene, and how they learned it), who holds an active false cover story (vs. a lie they later saw through), whether any knowers are deceased, and who remains unaware—while knowing the tool will refuse to give me stale or unverified answers if any draft chapter is still unapproved or any locked file was edited.

**Why this priority**: Answering *"who knows what, how did they learn it, and who was lied to?"* with exact chapter/scene provenance—and zero risk of reading unapproved draft chapters as canon—is the core session-prep question the entire epistemic trial exists to test.

**Independent Test**: Can be fully tested on an initialized ledger with multiple approved chapters containing direct discoveries, revelations, cover-story deceptions, deaths, and `speakWithDead` events by running `epistemic query --secret <id>` and `epistemic query --actor <name>` (both human text and `--json`), confirming exact provenance and active-vs-superseded deception classification, and confirming refusal when an unapproved draft chapter or modified locked file is present.

**Acceptance Scenarios**:

1. **Given** a clean, verified epistemic ledger with approved chapters, **When** the GM runs `epistemic query --secret <id>`, **Then** the system verifies ledger integrity and displays the secret summary, all knowers grouped by faction (plus unaffiliated knowers) with exact chapter/scene/method provenance and deceased markers, all deceived actors distinguishing active false beliefs from superseded lies (where the listener later learned the truth), and tracked factions/members who still do not know.
2. **Given** a clean, verified epistemic ledger, **When** the GM runs `epistemic query --actor <name-or-alias>`, **Then** the system resolves the actor's canonical identity, displays their life status and faction memberships, lists every secret they know with provenance, lists every active false cover story they currently believe (separately from superseded deceptions), and lists tracked secrets they do not yet know.
3. **Given** an epistemic workspace containing an unapproved candidate `chNNN.json` draft or a modified locked file, **When** the GM runs `epistemic query` without `--allow-unapproved`, **Then** the system refuses with a clear diagnostic naming the unapproved chapter(s) or tampered file(s) and explaining how to approve or pass `--allow-unapproved`.

---

### User Story 2 - Audit Faction Rollups, Internal Asymmetries & Prep Matrix (`--faction` & `--matrix`) (Priority: P2)

As a GM running a multi-faction intrigue campaign, I want to query a specific faction (`--faction <name>`) or print a compact campaign-wide prep table (`--matrix`) so I can spot at a glance what each faction collectively knows, where internal information asymmetries exist inside a faction (e.g., one member knows the truth, one was fed a lie, and two know nothing), and how every tracked secret maps across every faction.

**Why this priority**: Tracking multi-faction intrigue is where human memory breaks down fastest at the table; highlighting internal faction asymmetries turns raw chapter events into actionable roleplay tension during prep.

**Independent Test**: Can be fully tested on a multi-faction ledger where faction members hold asymmetric knowledge and cover stories by running `epistemic query --faction <name>` and `epistemic query --matrix` (human Markdown and `--json`) and verifying member-level provenance, asymmetry flags, and matrix cell rollups.

**Acceptance Scenarios**:

1. **Given** a verified ledger with declared faction memberships (including `"The Party"` and campaign factions), **When** the GM runs `epistemic query --faction <name-or-alias>`, **Then** the system lists all faction members (with life status), highlights internal faction asymmetries (`0 < knowers < total` or active cover-story deceptions held by members), lists uniformly known secrets (`M/M`), and lists completely unknown secrets (`0/M`).
2. **Given** a verified ledger, **When** the GM runs `epistemic query --matrix`, **Then** the system outputs a compact Markdown `Secret × Faction` rollup table (marking uniform knowledge, partial/asymmetric knowledge, active lies, and zero knowledge) alongside a per-secret knowers/deceptions rollup so unaffiliated actors are also visible.

---

### User Story 3 - Preview Unapproved Candidates (`--allow-unapproved`) & Follow Complete Operator Guide (Priority: P3)

As a GM mid-review after extracting a new chapter—or onboarding to the 1-week live trial on *Phandalin*—I want an explicit `--allow-unapproved` preview flag that lets me run any query across approved + unapproved chapters with an unmistakable preview warning (without modifying any ledger files), plus a complete operator manual (`docs/cli/summary_native_epistemic.md`) validated end-to-end against a read-only *Phandalin* snapshot.

**Why this priority**: Gives the GM an explicit "what-if" preview lens before committing a lock while keeping verified canon queries airtight, and ensures the 1-week trial has self-contained documentation for every command, flag, and exit code.

**Independent Test**: Can be fully tested by placing an unapproved candidate `chNNN.json` (and separately a dirty edit) in a workspace, running `epistemic query --matrix --allow-unapproved` (confirming non-mutating preview output stamped as unverified plus violation warnings if any), and running an end-to-end multi-chapter *Phandalin* temporary-copy smoke test covering `init` → `extract`/`approve` → `check` → `query`.

**Acceptance Scenarios**:

1. **Given** a workspace with an unapproved candidate chapter `chNNN.json` or unapproved edits to `secrets.yaml` / `chNNN.json`, **When** the GM explicitly passes `--allow-unapproved` to any `epistemic query` mode, **Then** the system evaluates all on-disk chapters non-destructively (mutating zero files in `docs/epistemic/`), labels the output prominently as an unverified preview (`verified: false`), and includes any continuity violations or lock-drift warnings alongside the query result.
2. **Given** the operator documentation `docs/cli/summary_native_epistemic.md` and documentation index links, **When** an operator follows the documented workflow from `init` through `query` on a multi-chapter campaign copy, **Then** every documented subcommand, flag spelling, and exit code matches actual CLI behavior.

---

### Edge Cases

- **No query mode or multiple query modes selected**: Running `epistemic query` with zero mode flags or more than one of `--secret`, `--actor`, `--faction`, `--matrix` MUST refuse with a clear usage error (exit `2`), preserving `--json` envelope formatting when `--json` is passed.
- **Unknown secret, actor, or faction query target**: Passing a `--secret`, `--actor`, or `--faction` value that does not resolve in the closed vocabulary MUST refuse with `EPISTEMIC_VOCAB_UNKNOWN` (exit `2`) rather than returning an empty success report.
- **Actor lied to earlier who later learned the truth**: When an actor was `deceived` about secret `S` in an earlier scene/chapter and subsequently learned `S` via `discovered`, `revealed`, or `speakWithDead`, queries MUST classify that deception as **superseded** rather than an **active false belief**, so the GM never roleplays an informed character as still fooled.
- **Multiple deceptions on the same actor & secret**: If two speakers (or the same speaker twice) fed cover stories about secret `S` to the same listener, all recorded cover stories and their scene citations MUST be preserved in chronological chapter/event order.
- **Faction with zero declared members or zero tracked secrets**: Queries on a registered faction that currently has zero mapped actor members (or `--matrix` when `secrets: []` or zero approved chapters exist) MUST render valid, explicit empty states (`0/0` or `no tracked secrets`) without crashing or dividing by zero.
- **Multi-faction & unaffiliated actors**: An actor belonging to multiple factions (e.g., both `"The Party"` and `"Harpers"`) MUST contribute to each of their factions' rollups without double-counting total unique knowers on `--secret`, while actors belonging to zero factions appear under unaffiliated knowers/actors.

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001**: System MUST provide `summary_native epistemic query` accepting exactly one explicit query mode flag among `--secret <id>`, `--actor <name>`, `--faction <name>`, and `--matrix`, plus optional `--allow-unapproved`, `--campaign-dir`, `--config`, and `--json` (refusing zero or multiple mode flags with `EPISTEMIC_CONFIG_ERROR`, exit `2`, per Principle X).
- **FR-002**: By default (when `--allow-unapproved` is omitted), `epistemic query` MUST verify full ledger integrity (`locks.json` SHA-256 digests, vocabulary/Lean projections, formal proof build across approved chapters, and absence of symlinks or unapproved `docs/epistemic/chapters/ch*.json` candidate files), refusing with exit `1` (`EPISTEMIC_LOCK_TAMPERED`, `EPISTEMIC_LOCK_MISSING`, `EPISTEMIC_VIOLATION`, `EPISTEMIC_KERNEL_FAILED`, or `EPISTEMIC_UNAPPROVED_CHAPTERS`) if the ledger is dirty, tampered, or contains unapproved chapter drafts.
- **FR-003**: System MUST evaluate epistemic state (`alive`/`dead` actors, ordered knowledge acquisitions with `initial`/`direct`/`revealedBy`/`speakWithDead` provenance, and ordered deception records) deterministically through the formal rule engine without making any model calls (`query` is 100% deterministic and offline).
- **FR-004**: `--secret <id>` MUST resolve `<id>` against tracked secrets (refusing unknown IDs with `EPISTEMIC_VOCAB_UNKNOWN`, exit `2`) and report: secret metadata, all knowers (grouped by faction + unaffiliated, with provenance and life status), active deceptions (listeners who do not know the truth, with speaker, chapter/scene, and verbatim cover story) vs. superseded deceptions (listeners who later learned the truth), faction knowledge/asymmetry breakdown, and unaware actors/factions.
- **FR-005**: `--actor <name>` MUST resolve `<name>` case-insensitively across canonical actor names and declared aliases (refusing unknown names with `EPISTEMIC_VOCAB_UNKNOWN`, exit `2`) and report: canonical identity, life status, faction memberships, known secrets with provenance, active false beliefs/cover stories currently held, superseded historical deceptions, and unknown tracked secrets.
- **FR-006**: `--faction <name>` MUST resolve `<name>` case-insensitively across canonical faction names and aliases including `"The Party"` (refusing unknown factions with `EPISTEMIC_VOCAB_UNKNOWN`, exit `2`) and report: canonical faction identity, member roster (with life status), internal faction asymmetries (secrets where some but not all members know, or where any member holds an active deception), uniformly known secrets (`M/M`), and completely unknown secrets (`0/M` with no active deceptions).
- **FR-007**: `--matrix` MUST render a compact Markdown `Secret × Faction` rollup table (indicating uniform knowledge, partial/asymmetric knowledge, active lies, or zero knowledge per cell) paired with a per-secret knowers and active-deceptions rollup table (plus full structured data under `--json`).
- **FR-008**: When `--allow-unapproved` is explicitly passed, `epistemic query` MUST non-destructively evaluate all on-disk `docs/epistemic/chapters/ch*.json` chapters against the current on-disk vocabulary (`entity_registry.yaml`, `party.yaml`, `planning.yaml`, `secrets.yaml`) without modifying any file in `docs/epistemic/`, stamp both human and `--json` outputs as unverified (`verified: false` + prominent preview banner), and report any lock-drift reasons, unapproved chapter numbers, and non-short-circuited continuity violations alongside the query view (still refusing symlinks, malformed JSON, or out-of-vocabulary references with exit `2`).
- **FR-009**: System MUST ship comprehensive operator documentation at `docs/cli/summary_native_epistemic.md` covering the full `init` / `init --sync` / `extract` / `approve` / `check` / `query` lifecycle, `secrets.yaml` authoring, local and cloud backend usage, `--dump-only`, `--allow-unapproved`, exit/error codes, and clean post-trial removal, and link it in `docs/README.md` and `docs/core/architecture.md`.
- **FR-010**: System MUST keep `query` strictly deterministic (guarded by `tests/test_summary_native_no_llm.py`), completely decoupled from `promotion/`, `review/`, and `delta/`, and CLI-only under the GM's recorded Constitution Principle XI 1-week trial exemption (`#824`: `#825`–`#827`).

### Key Entities

- **Verified Knowledge Entry**: A proven record that a canonical actor knows a tracked secret, carrying acquisition chapter/scene, acquisition method (`initial`, `direct`, `revealedBy`, `speakWithDead`), and current life status (`alive` / `dead`).
- **Classified Deception Entry**: A recorded cover-story lie (`speaker`, `listener`, `secret`, `chapter`, `scene`, verbatim `claim`) classified as either **active** (listener still does not know `secret`) or **superseded** (listener also holds a knowledge entry for `secret`).
- **Faction Knowledge Rollup**: Per-faction aggregation across a secret capturing member count, knowing members, unaware members, actively deceived members, and an explicit internal-asymmetry indicator.
- **Ledger Verification Envelope**: Metadata attached to every query result recording `verified` (`true`/`false`), `approved_chapters`, `evaluated_chapters`, `unapproved_chapters`, `drift_warnings`, and `violations`.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: On a verified campaign ledger with up to 30 approved chapters, 600 registered actors/factions, and 30 tracked secrets, every `epistemic query` mode (`--secret`, `--actor`, `--faction`, `--matrix`) returns complete results in under 3 seconds with zero network or model calls.
- **SC-002**: 100% of default `epistemic query` invocations refuse to return canon answers when any locked file is modified, missing, or accompanied by an unapproved `docs/epistemic/chapters/ch*.json` draft, eliminating silent stale or unapproved query output.
- **SC-003**: 100% of `epistemic query` invocations (both default and `--allow-unapproved`) leave every file under `<campaign-dir>` byte-identical on disk (strictly read-only).
- **SC-004**: An end-to-end multi-chapter *Phandalin* temporary-copy smoke test (`init` → multi-chapter `approve` with discoveries, revelations, cover-story deceptions, faction asymmetries, death, and `speakWithDead` → `check` → `query` across all four modes) passes 100% without touching any live campaign directory.

## Assumptions

- Faction memberships are resolved from `docs/epistemic/vocab.json` (or rebuilt in-memory from `docs/entity_registry.yaml`, `config/party.yaml`, `config/planning.yaml`, and `docs/epistemic/secrets.yaml` `faction_members` during `--allow-unapproved`), where `"The Party"` automatically groups the active PCs from `config/party.yaml`.
- Because `Rules.lean` records the first valid acquisition of `(actor, secret)` via `addKnowRecord` while appending all `deceptions` chronologically, a deception on `(listener, secret)` is classified as **superseded** whenever `listener` knows `secret` in the evaluated state, and **active** whenever `listener` still does not know `secret`.
