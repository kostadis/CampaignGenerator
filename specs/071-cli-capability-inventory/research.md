# Phase 0 — Evidence and scope decisions

Reviewed revision `8f8b3643c20a23c5826f8d581ba9238143bb8916`. These are planning observations. Actual verdicts require the evidence in the contract.

## 1. Which list defines the audit?

**Decision.** Freeze the original #769 names independently of current registrations. Read `[project.scripts]` in `pyproject.toml` at the reviewed revision. Classify each entry by its function, including discovery, service and launcher roles.

**Rationale.** All 81 names and targets are distinct. 37 match directly. The fifth entry in `server/migrate_cli.py`'s MIGRATIONS mapping identifies the remaining survey operation as `migrate wiring`. Four sibling migrations remain outside the detailed review. The remaining 43 registrations include the hub. `pipelines/cli.py::_inventory` reads installed metadata and omits the hub itself, so a matching installation lists 80 children. Its four server help entries differ from the separate 5etools launcher. Matching names containing “mcp” would also misclassify configuration tools.

**Alternatives considered.** Installed metadata can lag a checkout. Bulk invocation of help can load external integrations. Reuse the static inspection approach in `tests/test_cg_cli.py` and review shared argument definitions, nested dispatch and defaults at their source.

## 2. What counts as a working control?

**Decision.** Require a reproducible chain from a reachable control to an observed result, including a non-default selection where possible. Complement a browser demonstration with isolated forwarding and engine evidence. Use synthetic inputs.

**Rationale.** `frontend/src/views/setup/Players.vue` mentions the check. `frontend/src/components/shared/PlayersEditor.vue` edits a roster. Neither establishes invocation. The check in `server/routers/players_routes.py` passes the active campaign alone to the shared finder. Compare with the three choices in `pipelines/workspace/players.py`. Treat missing proof as pending under #769 unless a more specific issue applies.

In contrast, `frontend/src/views/Settings.vue` binds source, target and overwrite. `server/routers/config_routes.py` builds the migration command. `tests/test_wiring_migration_route.py` tests forwarding, while `frontend/e2e/ui-audit-workflows.spec.ts` checks reachability. Verify submission and response separately. A successful real migration removes the original file, so use a stubbed browser response and isolated engine tests.

**Alternatives considered.** Searching for subprocess calls misses shared services. Counting a reference page, route or form alone misses controls that never submit or always force defaults.

## 3. How should reviewers preserve scope?

**Decision.** Store one versioned JSON snapshot with explicit choice records and references to shared observations and decisions. Publish a short lookup guide beside it. Use standard-library parsing and focused offline tests.

**Rationale.** Reviewers can filter records without installing the product. A snapshot permits stable historical citations and comparison with a later audit. Shared evidence reduces repetition without propagating verdicts. Plans 070 and 044 record separate human decisions.

**Alternatives considered.** A prose table makes joins and mixed outcomes ambiguous. A live scanner cannot infer human rulings, side effects or input equivalence. #810 owns ongoing drift checks. No new runtime, package or service is needed.

## 4. How should indirect operations be evaluated?

**Decision.** Compare each proposed parent against the exact standalone intent, including saved inputs, independent execution, side effects and results. Record unsupported choices under #809 and reconcile Event Spine with #434.

**Rationale.** `pipelines/ensemble/ensemble_batch.py` invokes ensemble generation. That alone cannot prove a GM can merge existing extractions without paying for extraction again. Likewise the wrapper described in `server/routers/ensemble.py` does not prove every Event Spine operation.

**Alternatives considered.** An inherited verdict would hide independent actions. Repeating a live generation to test the wrapper would incur unnecessary cost. Use saved fixtures and captured calls.

All design questions above have a bounded resolution. No additional exemption or campaign access is required.

## 5. Which workflows still need investment?

**Decision.** Triage lifecycle before recommending UI work. Apply the [GM workflow ruling](spec.md#gm-workflow-ruling) first. Summary Native and Grounding Native supersede the other summary and grounding workflows. Legacy Ensemble is deprecated for these purposes. Record the evidence, affected scope, proposed successor and any remaining standalone use. Put uncertain cases in a GM decision list alongside their actual parity findings.

**Rationale.** [Architecture](../../docs/core/architecture.md) calls Ensemble legacy, while the [summary-native guide](../../docs/cli/summary_native_howto.md) describes coexistence. These historical descriptions predate the ruling and cannot establish current support. Trace individual utilities separately. The ruling names workflows, so do not infer a command named grounding_native or assume every standalone use was replaced. Conversely, `pipelines/ensemble/synthesise_facts.py` explicitly deprecates `--aliases` in favor of `--registry` (see #768). That applies to the option alone. The same guide documents a refused `--parts` option, a separate example of retirement.

**Alternatives considered.** Treating every installed command as a candidate for new UI risks rebuilding obsolete workflows. Treating every legacy label as retirement hides runnable choices. Separate lifecycle and parity so the GM can decide whether to retain, replace or remove a flow without losing evidence.
