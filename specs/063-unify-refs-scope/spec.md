# Feature Specification: Unify Campaign Reference Scope Across Retrieval, Catalog, and Ingest

**Feature Branch**: `063-unify-refs-scope`

**Created**: 2026-12-14

**Status**: Draft

**Input**: User description: "Finish GitHub issue #114 (Unify refs.yaml scope and fivetools_catalog index into a single access path) — close the remaining CLI, catalog, non-canonical reference, and ingest scope gaps left open after PR #325."

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Campaign-Scoped CLI Retrieval Matches MCP Retrieval (Priority: P1)

A Game Master running reference search or dossier proposal generation from the command line inside a campaign workspace receives only 5etools candidates permitted by that campaign's reference scope file—matching the exact results an AI assistant receives through the campaign MCP server—while still being able to explicitly opt into searching the full reference library on demand.

**Why this priority**: Currently, the MCP tools honor a campaign's reference scope by default while the equivalent command-line tools silently ignore it and search the entire reference corpus. Having two different answers to "what 5etools content is in scope for this campaign" depending on whether the operator uses chat or the CLI violates single-authority scope and causes out-of-scope books to leak into dossier proposals.

**Independent Test**: Configure a campaign workspace whose reference scope whitelists only two canonical source books, then run both the command-line search tool and the command-line dossier proposal tool against that campaign workspace for a query that matches entities both inside and outside the whitelist. Verify that only whitelisted canonical entities appear by default, and that passing the explicit full-library opt-out flag surfaces out-of-scope entities.

**Acceptance Scenarios**:

1. **Given** a campaign workspace with a valid reference scope whitelisting specific canonical sources, **When** the operator runs command-line reference retrieval or dossier proposal generation for that campaign, **Then** only in-scope canonical 5etools candidates are returned.
2. **Given** a campaign workspace with a valid reference scope excluding specific canonical sources, **When** the operator runs command-line reference retrieval or dossier proposal generation for that campaign, **Then** excluded canonical sources do not appear in the returned candidates.
3. **Given** a campaign workspace with a restrictive reference scope, **When** the operator explicitly requests full-library search on the command line, **Then** candidates from across the entire canonical 5etools corpus are returned.
4. **Given** a campaign workspace with a valid reference scope, **When** the operator runs the same query through the MCP tools and through the command-line retrieval and dossier-proposal tools, **Then** both surfaces return the exact same set of in-scope candidates.

---

### User Story 2 - Unified Campaign-Scoped Catalog Over Canonical and Non-Canonical References (Priority: P2)

A Game Master building or querying the 5etools name catalog for a campaign workspace sees every 5etools source declared in that campaign's reference scope—both in-scope canonical source books and declared non-canonical 5etools reference files (purchased library sidecars, private homebrew files, and explicit file paths)—without contaminating other campaigns' scoped catalogs or the unrestricted catalog.

**Why this priority**: Operators use the catalog command and retrieval search to discover candidate entities before ingesting them into campaign memory. Today the 5etools MCP server sees both in-scope canonical books and declared non-canonical references, while the catalog ignores both campaign scope on the CLI and non-canonical references entirely—leaving two divergent views of what 5etools content exists for a campaign.

**Independent Test**: Configure a campaign workspace with a canonical whitelist plus at least one non-canonical 5etools reference file (e.g., a homebrew or converted library JSON). Run catalog build, catalog search, and retrieval targeting that campaign; verify that entities from both the whitelisted canonical books and the declared non-canonical reference files appear in search results, excluded canonical books do not appear, modifying a declared non-canonical file invalidates that campaign's cached index, and another campaign with a different scope remains unaffected.

**Acceptance Scenarios**:

1. **Given** a campaign workspace with a whitelisted canonical scope, **When** the operator runs catalog build or catalog search targeting that campaign, **Then** only entities from in-scope canonical sources (plus any declared non-canonical references) are indexed and returned.
2. **Given** a campaign workspace that declares non-canonical 5etools reference files (purchased library sidecars, private homebrew files, or explicit file paths), **When** the operator builds or searches the campaign-scoped catalog or runs campaign-scoped retrieval, **Then** entities from those declared non-canonical reference files are discoverable alongside in-scope canonical entities.
3. **Given** two campaign workspaces with different canonical scopes or different declared non-canonical reference files sharing the same underlying canonical 5etools data tree, **When** the operator builds or queries the catalog for each campaign, **Then** each campaign's scoped catalog reflects only its own declared scope without invalidating or contaminating the other.
4. **Given** a previously built campaign-scoped catalog whose declared non-canonical reference file is updated on disk, **When** the campaign-scoped catalog is loaded again, **Then** the change is detected and the index is refreshed so new or edited entities appear.

---

### User Story 3 - Scope-Guarded Single-File and Campaign-Scoped Batch Ingestion (Priority: P3)

A Game Master ingesting 5etools content into a campaign's memory store is protected against accidentally ingesting out-of-scope canonical books when ingesting a single file for a campaign, and can also run a deliberate, previewable campaign-scoped batch ingest over the references declared in the campaign's scope file.

**Why this priority**: Issue #114 explicitly identified ingestion as part of the disconnected path operating without consulting the campaign's scope file. Guarding single-file ingestion prevents out-of-scope canonical lore from leaking into campaign memory by mistake, while an explicit, previewable campaign batch mode lets operators synchronize declared campaign references without hand-running ingestion file by file.

**Independent Test**:
1. Against a campaign workspace whose reference scope excludes a canonical book, attempt single-file ingestion of that excluded book targeting the campaign; verify it is refused by default with a clear message naming the out-of-scope source and the explicit override option, and succeeds when the override is explicitly passed.
2. Against a campaign workspace with declared non-canonical reference files (and/or explicitly selected canonical sources), run campaign-scoped batch ingestion in preview mode first and then apply mode; verify preview writes nothing and reports every in-scope file/entity to be ingested, and apply ingests only the declared in-scope items idempotently without touching out-of-scope sources.

**Acceptance Scenarios**:

1. **Given** a campaign workspace with a reference scope excluding a canonical source, **When** the operator runs single-file ingestion targeting that campaign on a file whose entities are all out of scope, **Then** ingestion is refused with a clear diagnostic explaining which source is out of scope and how to explicitly override the guard, and zero records are written.
2. **Given** a campaign workspace with a reference scope and a multi-source canonical file containing both in-scope and out-of-scope entities, **When** the operator runs single-file ingestion targeting that campaign without an override, **Then** only in-scope entities are ingested (and out-of-scope entities are skipped and reported) rather than leaking excluded sources into campaign memory.
3. **Given** a campaign workspace with a restrictive reference scope, **When** the operator runs single-file ingestion with the explicit full-library override flag, **Then** the scope guard is bypassed and the explicitly requested file is ingested as instructed.
4. **Given** a campaign workspace with declared references in its reference scope file, **When** the operator invokes campaign-scoped batch ingestion in preview (dry-run) mode, **Then** the command lists the exact in-scope declared reference files (and any explicitly selected canonical sources) that would be ingested without writing any records to campaign memory.
5. **Given** a campaign workspace with declared non-canonical references in its reference scope file, **When** the operator invokes campaign-scoped batch ingestion, **Then** it ingests the declared non-canonical references idempotently into the specified campaign memory store without silently expanding to ingest the entire canonical 5etools corpus (canonical books are bulk-ingested only when explicitly selected by the operator).

---

### User Story 4 - Reliable Scope Diagnostics and Live Reload Behavior (Priority: P4)

A Game Master who edits a campaign's reference scope file—or accidentally introduces a syntax or source-code error into it—sees immediate, truthful behavior rather than stale cached scope or silent fallback to unrestricted "all sources."

**Why this priority**: Silently treating a broken scope file as "unrestricted all" violates explicit-selection guarantees and hides configuration errors until out-of-scope lore leaks into prep. Likewise, stale scope after editing the scope file forces confusing restarts.

**Independent Test**: Introduce a syntax error or unknown source code into a campaign's reference scope file and run retrieval; verify an explicit error is reported rather than silently returning out-of-scope content. Fix the scope file and modify the whitelist; verify subsequent queries reflect the updated scope without restarting the running MCP server.

**Acceptance Scenarios**:

1. **Given** a campaign workspace whose reference scope file exists but is malformed or references an unknown source code or missing reference file, **When** retrieval, catalog, ingest, or MCP search runs against that campaign, **Then** the operation fails or returns an explicit diagnostic error rather than silently expanding to all canonical sources.
2. **Given** a running campaign MCP server whose campaign reference scope file (or local roots file) is modified on disk, **When** a subsequent retrieval or dossier-proposal query runs, **Then** the updated scope takes effect automatically without requiring a server restart.
3. **Given** a campaign workspace with no reference scope file at all, **When** the general campaign MCP server starts, **Then** non-5etools campaign features remain available while 5etools retrieval reports clearly that no campaign scope file is present.

---

### Edge Cases

- **Empty canonical scope with declared non-canonical references**: When a campaign excludes all canonical sources (or declares an empty canonical whitelist) while declaring non-canonical reference files, canonical entities MUST be zero (never "unrestricted all") while the declared non-canonical reference files remain searchable and ingestible.
- **Completely empty scope**: When a campaign declares zero canonical sources and zero non-canonical reference files, catalog search and retrieval return zero 5etools candidates (never silently falling back to "all").
- **Multi-source canonical files**: Shared files containing entities from multiple books (e.g., combined items, races, feats, or variant rules) MUST be filtered at the entity level during both catalog indexing and campaign-scoped ingestion so in-scope books are kept and out-of-scope books in the same file are excluded.
- **Explicit single-source filter combined with campaign scope**: When an operator passes an explicit single-source filter alongside a campaign scope, the intersection applies—filtering to an out-of-scope source yields zero results unless the full-library override is explicitly passed.
- **Workspace detection consistency**: Running a retrieval or catalog command from inside a campaign workspace vs. passing the workspace path explicitly MUST resolve the same campaign scope file and respect consistent flag spelling across the command family.
- **Non-canonical file outside canonical tree during single-file ingestion**: When an operator passes a declared non-canonical reference file (listed under `refs:` in the campaign's scope file) to campaign-scoped single-file ingestion, it MUST be recognized as in-scope and allowed, not rejected as an unknown canonical source.
- **Unconfigured external 5etools data root**: When neither the campaign's local roots file, environment, nor external wiring configures a 5etools data root, commands that require it fail with a clear remediation message.
- **Missing scope file on explicit campaign-scoped command**: If an operator explicitly passes a campaign workspace to a campaign-scoped batch ingest command and the workspace has no reference scope file, the command MUST fail with a clear error rather than silently ingesting nothing or everything.
- **Web UI scope boundary (explicit Principle XI ruling)**: Per the operator's explicit ruling on 2026-12-14, this feature is **CLI + MCP-only**; web UI management of MCP servers and reference scope is deliberately deferred to `mneme` and `hypostasis` rather than added to CampaignGenerator's web UI.

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001**: The campaign reference scope file MUST be the single authority for which 5etools content is in scope across the 5etools MCP launcher, the campaign MCP retrieval tools, the command-line retrieval tool, the command-line dossier proposal tool, the command-line catalog tool, and campaign-scoped content ingestion.
- **FR-002**: Command-line reference retrieval and command-line dossier proposal generation MUST resolve and enforce the target campaign's reference scope by default whenever a campaign workspace is targeted (explicitly or from the current working directory).
- **FR-003**: Command-line reference retrieval, dossier proposal generation, catalog, and ingestion commands MUST share one consistent option spelling for specifying the campaign workspace and one consistent option spelling for explicitly bypassing campaign scope to operate on the full canonical library.
- **FR-004**: The command-line catalog build and search commands MUST support campaign-scoped operation so operators can build, inspect, and search the exact catalog a campaign uses without colliding with other campaigns or the unscoped catalog.
- **FR-005**: Campaign-scoped catalog building and search MUST index both in-scope canonical 5etools sources and all declared non-canonical 5etools reference files (purchased library sidecars, private homebrew files, and explicit file paths) listed in the campaign's reference scope, tracking freshness across both canonical and declared non-canonical files so edits invalidate the campaign's scoped index automatically.
- **FR-006**: Single-file 5etools content ingestion MUST enforce campaign reference scope whenever a campaign workspace is specified (unless explicitly overridden with the full-library opt-out): declared non-canonical reference files in scope are permitted, in-scope canonical entities are permitted, multi-source canonical files filter out out-of-scope entities while reporting skipped counts, and wholly out-of-scope files are refused with a clear diagnostic and zero writes.
- **FR-007**: 5etools content ingestion MUST provide a campaign-scoped batch ingest mode that reads the campaign's reference scope file, supports a zero-write preview (dry-run) mode, ingests declared non-canonical reference files idempotently, and NEVER silently bulk-ingests the entire canonical 5etools corpus unless canonical sources are explicitly selected by the operator.
- **FR-008**: An empty canonical scope MUST match zero canonical entities and MUST NEVER silently expand to all canonical sources.
- **FR-009**: A present but invalid or unresolvable campaign reference scope file (syntax error, invalid schema, unknown canonical source code, or broken reference path) MUST produce an explicit error and MUST NEVER silently degrade to unrestricted full-library retrieval or ingestion.
- **FR-010**: When a campaign's reference scope file or local roots file is modified on disk during a running MCP session, subsequent scoped queries MUST reflect the updated scope without requiring a server restart.
- **FR-011**: Every new or modified command option MUST follow existing repository option conventions (Constitution Principle XII), and every user-facing CLI command in this family MUST remain registered and discoverable through the top-level `cg` command hub (Constitution Principle XIV).
- **FR-012**: This feature MUST remain strictly CLI + MCP-only (no new web UI routes or views), per the operator's explicit Constitution Principle XI ruling deferring MCP and scope UI management to `mneme` and `hypostasis`.

### Key Entities

- **Campaign Reference Scope**: The campaign's declarative scope definition specifying which canonical 5etools sources are included or excluded, plus any non-canonical reference files (purchased library entries, private homebrew, explicit file paths) and module playbooks in scope.
- **Scoped Catalog Index**: A campaign-scope-isolated, rebuildable name index over both in-scope canonical 5etools entities and declared non-canonical 5etools reference files, derived strictly from disk files and uniquely keyed so distinct campaign scopes never collide.
- **Retrieval Candidate**: A discoverable 5etools entity (monster, spell, item, rule, adventure chapter/section, etc.) surfaced by search with its source identifier and location so a human can decide whether to include or ingest it.
- **Scope Override**: An explicit, per-invocation operator opt-out that intentionally widens a query or single-file ingestion beyond the campaign's declared scope to the full canonical library.
- **Campaign Ingest Plan**: The previewable set of declared in-scope reference files (and any explicitly selected canonical sources) produced by campaign-scoped batch ingestion prior to writing into campaign memory.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: For any campaign with a valid reference scope (including both canonical sources and declared non-canonical reference files), running the same query via the campaign MCP search tool, the command-line retrieval tool, the command-line dossier proposal tool, and the command-line catalog search tool returns 100% identical sets of in-scope 5etools candidates by default, with 0 out-of-scope canonical entities leaking through.
- **SC-002**: 100% of declared non-canonical 5etools reference files in a campaign's reference scope are discoverable in campaign-scoped catalog search and retrieval prior to memory ingestion, and editing any declared non-canonical file is reflected on the next catalog load without manual cache deletion.
- **SC-003**: 100% of out-of-scope single-file ingestion attempts targeting a campaign workspace are refused (or have out-of-scope entities filtered on multi-source files) with 0 out-of-scope entities written unless the explicit override flag is supplied; campaign-scoped batch ingest preview writes 0 records and reports the exact set of files applied on execution.
- **SC-004**: 100% of malformed or invalid campaign reference scope files fail loudly with a clear diagnostic message across all scoped entry points, with 0 silent fallbacks to unrestricted retrieval or ingestion.
- **SC-005**: Editing a campaign's reference scope file on disk is reflected on the very next scoped MCP query without restarting the MCP server.
- **SC-006**: All commands in the retrieval, catalog, and ingest family remain 100% discoverable under `cg --help` with consistent option naming and zero regressions in existing scope, retrieval, isolation, and CLI discovery test suites.

## Assumptions

- PR #325's core entity-level canonical scope predicate and scope-keyed catalog caching remain the foundation; this feature extends them to cover declared non-canonical reference files, remaining CLIs, scope-aware ingestion, live scope reload, and fail-loudly diagnostics.
- Campaign workspaces without a reference scope file continue to allow the general campaign MCP server to start for non-5etools workflows (world state, notes, MemPalace), while explicitly flagging that 5etools scope is undeclared; explicit campaign-scoped batch ingest requires a reference scope file.
- Batch ingestion defaults to declared non-canonical `refs:` entries (plus any canonical sources explicitly selected by the operator) so running campaign batch ingest never silently floods MemPalace with every canonical core rulebook (`PHB`, `MM`, etc.) under Constitution Principle X.
- Disk files remain the single source of truth (Constitution Principle I); any scoped catalog cache can be deleted and rebuilt deterministically from disk.
- No LLM calls are added by this feature; all scope resolution, filtering, catalog indexing, and ingestion gating are deterministic.
- MCP lifecycle and scope UI management belong to `mneme` and `hypostasis`, so keeping this feature CLI + MCP-only is an intentional architectural boundary ratified by the user on 2026-12-14 (Constitution Principle XI).
