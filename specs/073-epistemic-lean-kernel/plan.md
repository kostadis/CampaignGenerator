# Implementation Plan: Epistemic Continuity Ledger Foundation & Tamper-Evident Verification

**Branch**: `073-epistemic-lean-kernel` | **Date**: 2026-12-27 | **Spec**: [spec.md](spec.md)

**Input**: Feature specification from `/specs/073-epistemic-lean-kernel/spec.md` (GitHub Sub-Issue `#825`, Parent `#824`)

## Summary

Deliver Slice 1 (`#825`) of the advisory `summary_native epistemic` "Who Knows What?" ledger: deterministic closed-vocabulary generation from `docs/entity_registry.yaml` + `config/party.yaml` + `docs/epistemic/secrets.yaml`, bundled pure-epistemic Lean 4 transition kernel (`Rules.lean`) and universally quantified safety proofs (`Metatheory.lean`, 0 `sorry`s), deterministic JSON-to-Lean chapter transpilation, non-short-circuiting violation diagnostics, SHA-256 tamper-evident lock lifecycle, and CLI subcommands `summary_native epistemic {init,approve,check}` reachable via `cg`. No LLM calls or promotion coupling are introduced in Slice 1.

## Technical Context

**Language/Version**: Python 3.12+ (host runtime) + Lean `v4.37.1` / Lake `5.0.0` (external formal verification kernel)

**Primary Dependencies**: Standard library (`argparse`, `hashlib`, `json`, `shutil`, `subprocess`, `dataclasses`, `pathlib`), `PyYAML`, `campaignlib` (`config`, `registry`, `party_config`, `util`), Lean 4 (`lean` / `lake` binary on `PATH` or `~/.elan/bin`)

**Storage**: Plain YAML, JSON, and Lean 4 `.lean` files on disk under `<campaign-dir>/docs/epistemic/` (plus Lean build cache `<campaign-dir>/docs/epistemic/lean/.lake/`)

**Testing**: `pytest` (`tests/test_summary_native_epistemic.py`, plus existing `tests/test_cg_cli.py` and `tests/test_architecture_doc.py`)

**Target Platform**: Linux developer workstation with `elan` / Lean 4 installed

**Project Type**: CLI subsystem under `pipelines/summary_native/epistemic/`

**Performance Goals**: `init` < 15 s on 600-entity registry + 30 secrets (`SC-001`); `check` < 5 s across 20 approved chapters / 300 events (`SC-002`)

**Constraints**: Zero open-string identifiers in Lean transition rules; zero `sorry`s in `Metatheory.lean`; zero coupling to `promotion/`, `review/`, or `delta/`; CLI-only per explicit GM Principle XI exemption

**Scale/Scope**: Single-user campaign workspaces (~50–1,000 entities, ~10–50 curated secrets, ~50–100 chapters at ~5–15 epistemic events/chapter)

## Constitution Check

*GATE: Evaluated before Phase 0 research and re-verified after Phase 1 design — PASS across all 16 principles.*

- **I. Disk is Truth, the Model is a Draft**: PASS — `docs/epistemic/secrets.yaml` and `docs/epistemic/chapters/chNNN.json` on disk are the single source of truth; `.lean` modules and `.lake/` build artifacts are deterministic projections/verifications over disk truth. Slice 1 makes zero LLM calls.
- **II. The Human Checkpoint is Non-Negotiable**: PASS — Candidate chapter files remain unlocked until the GM explicitly runs `summary_native epistemic approve --chapter N`; previously locked chapters cannot be silently overwritten.
- **III. Retrieval and Render are Separated**: PASS — Slice 1 performs deterministic file loading, transpilation, and subprocess `lake` invocation only (no retrieval + render mixing; `test_retrieve_render_isolation.py` unaffected).
- **IV. Verbatim is Sacred**: PASS — Scene citations and deception cover-story claims in `chNNN.json` are preserved verbatim without silent normalization; actor/secret names resolve strictly through `entity_registry.yaml`, `party.yaml`, and `secrets.yaml` without re-attribution.
- **V. One Seam per Boundary**: PASS — Entity registry reads go exclusively through `campaignlib.registry.load_registry`; workspace config resolution goes through `campaignlib.config`; Lean 4 process invocation is encapsulated in a single module (`pipelines/summary_native/epistemic/lean_runner.py`).
- **VI. CLI is the Engine, UI is a Face**: PASS — Implemented purely as a CLI engine under `pipelines/summary_native/epistemic/`.
- **VII. Extract Once, Synthesize Deliberately**: PASS — N/A in Slice 1 (extraction lands in Slice 2 `#826`, caching `chapters/chNNN.json` per chapter).
- **VIII. State is Discoverable**: PASS — All state lives transparently in `<campaign-dir>/docs/epistemic/` (`secrets.yaml`, `vocab.json`, `chapters/chNNN.json`, `locks.json`), inspectable directly on disk and via `epistemic check --json`.
- **IX. The UI Mechanizes; Claude Converses**: PASS — File-based handoff (`secrets.yaml`, `chNNN.json`, `locks.json`) allows full CLI and chat inspection at every step.
- **X. Selection is Explicit; There is No Silent "All"**: PASS — `approve` requires an explicit `--chapter N` integer; no implicit wildcard approval exists.
- **XI. Parity is Bidirectional; Every CLI Capability Has a Face**: PASS (Explicit GM Exemption Recorded) — On **2026-12-27**, during `/speckit-specify` Question 1 (`FR-011`), the GM (**kostadis**) explicitly selected **Option A: CLI-only for the 1-week live trial** across `#824` (`#825`–`#827`) so the advisory epistemic ledger can be evaluated on *Phandalin* without adding FastAPI/Vue surface before its table value is proven.
- **XII. One Spelling per Option; No Configuration Drift Across CLIs**: PASS — Reuses standard `--campaign-dir`, `--config` (via `find_default_config()`), and `--json` flags matching `summary_native authority` and `review`.
- **XIII. Breaking State Changes Migrate Out of Band and Ship a Migration Document**: PASS — Brand-new opt-in `docs/epistemic/` directory; zero changes to existing `entity_registry.yaml`, `grounding.yaml`, `promotion/`, or `review/` file schemas.
- **XIV. Every CLI Command Is Discoverable Through `cg`**: PASS — Exposed under `summary_native epistemic` (already registered as `cg summary_native` in `pyproject.toml` and `pipelines/cli.py`), verified by `tests/test_cg_cli.py`.
- **XV. The Architecture Map Moves With the Code**: PASS — Updates `docs/core/architecture.md` to document `pipelines/summary_native/epistemic/` and `docs/epistemic/`, verified by `tests/test_architecture_doc.py`.
- **XVI. Consistent UI and Reachable Controls**: PASS — N/A (no UI surface per recorded Principle XI GM exemption above).

## Project Structure

### Documentation (this feature)

```text
specs/073-epistemic-lean-kernel/
├── spec.md              # Feature specification (#825)
├── plan.md              # This implementation plan
├── research.md          # Phase 0 design decisions
├── data-model.md        # On-disk schemas & transition rules
├── quickstart.md        # Runnable validation scenarios
├── contracts/
│   └── cli.md           # CLI subcommand, flag, envelope & exit-code contract
└── tasks.md             # Phase 2 dependency-ordered task list ($speckit-tasks)
```

### Source Code (repository root)

```text
pipelines/summary_native/
├── cli.py                           # Register & dispatch `epistemic` subparser
└── epistemic/
    ├── __init__.py                  # Public package exports
    ├── errors.py                    # EpistemicError(code, message, exit_code, details)
    ├── models.py                    # Typed dataclasses for secrets, vocab, events, locks, violations
    ├── vocab.py                     # Load entity_registry.yaml + party.yaml + secrets.yaml -> Vocab & Schema.lean
    ├── lean_assets.py               # Bundled Lean 4 templates (lakefile.toml, lean-toolchain, Rules.lean, Metatheory.lean)
    ├── transpile.py                 # Validate chNNN.json & deterministically emit ChNNN.lean + History.lean
    ├── locks.py                     # SHA-256 locks.json read, verify, and atomic update
    ├── lean_runner.py               # Single seam for `lake`/`lean` discovery, `lake build`, and `collectViolations` eval
    ├── service.py                   # Orchestration for `init` (and `--sync`), `approve`, and `check`
    └── cli.py                       # Argparse registration, workspace resolution, human/JSON formatting

docs/core/
└── architecture.md                  # Document `pipelines/summary_native/epistemic/` & `docs/epistemic/`

tests/
└── test_summary_native_epistemic.py # Unit + real Lean 4 integration tests covering US1, US2, US3 & edge cases
```

**Structure Decision**: Self-contained subpackage `pipelines/summary_native/epistemic/` mirroring `pipelines/summary_native/promotion/` and `pipelines/summary_native/review/`, keeping all Lean 4 templates, transpilation, lock management, and subprocess execution isolated behind clean module boundaries with zero edits to `promotion/`, `review/`, or `delta/`.

## Complexity Tracking

No Constitution violations; table omitted.
