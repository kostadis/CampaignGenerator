"""Ensemble grounding-doc workflow API routes.

The UI mechanizes the ensemble pipeline (extract → bundle → synthesize → review);
this router shells out to the CLI scripts via subprocess_runner and exposes
disk-derived stage status. It contains NO pipeline logic and issues NO
retrieval/render calls — the CLI is the engine (Constitution Principle VI), files
on disk are the truth (Principle I), and OpenRouter is selected via env that the
single campaignlib seam honors (Principle V).
"""

import difflib
import glob
from collections import Counter
from dataclasses import replace
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import JSONResponse, StreamingResponse

from campaignlib.registry import find_registry, load_registry
from campaignlib.npc import DossierLayoutError
from entity_registry.registry import collect_check_findings
from server.backend_forwarding import backend_cli_args
from server.ensemble_config_service import EnsembleConfigService
from server.ensemble_config_shared import EnsembleConfig
from campaignlib.constants import config_path
from campaignlib.party_config import (
    PARTY_CONFIG_FILENAME,
    load_party_config,
    resolve_party_config,
)
from campaignlib.planning_config import (
    PLANNING_CONFIG_FILENAME,
    load_planning_config,
    resolve_entries,
)
from campaignlib.selection import ModelSelection
from server.platform_config_service import resolve_selection, selection_cli_args
from server.subprocess_runner import console_script, stream_subprocess, sse_error_stream

router = APIRouter()


def get_ensemble_service(request: Request) -> EnsembleConfigService:
    """Per-request DI for the ensemble config service (Planning's shipped
    shape — not an ``app.state`` singleton).

    Uses the platform's config dir when the server booted with a campaign, and
    otherwise falls back to ``<cwd>/config`` — the same convention
    ``_default_party_config``/``_default_planning_config`` below already use
    for this router's two sibling config files. Deliberately NOT
    ``require_platform``: that would make read-only routes like ``/chapters``
    and ``/status`` 503 without a platform, which they never did before, and
    the service needs a directory rather than a platform anyway (see
    ``server/ensemble_config_service.py``'s module docstring). In a booted
    server the two paths are identical — ``main`` chdirs to ``campaign_dir``.
    """
    platform = getattr(request.app.state, "platform", None)
    base = platform.config_path_base if platform is not None else Path.cwd() / "config"
    return EnsembleConfigService(base)

# The four grounding docs the workflow targets — drafts are diffed against
# these. Nothing here writes them: per-document /promote is retired in favour
# of the whole-bundle gate (#548 FR-003). Live paths only: the draft
# counterpart is no longer a stored literal — EnsemblePaths.drafts_dir is
# resolved per-request and composed by _draft_path() at the route edge
# (research D13), so it can be redirected via config without a code change.
GROUNDING_DOCS = {
    "world_state": "docs/world_state.md",
    "campaign_state": "docs/campaign_state.md",
    "party": "docs/party.md",
    "planning": "docs/planning.md",
}


def _draft_path(doc: str, drafts_dir: str) -> str:
    """The draft counterpart of a promote-target doc, composed from the
    resolved config rather than a router literal — see
    tests/test_ensemble_config_defaults.py's ``TestNoDrift`` no-drift
    guard, a plain substring scan this file must never trip."""
    return f"{drafts_dir}/{doc}_draft.md"


# Is a model capable enough for synthesis (FR-014 / R6)? Anything else selected
# for the synthesize stage triggers a non-fatal warning.
#
# This was a set — first a frozen literal, then one derived from ``MODELS`` —
# and both spellings had the same defect in different amounts. A membership test
# answers "have I heard of this id", and then reports the answer as though it
# were "is this id strong enough". Those are different claims, and they come
# apart on exactly the day they matter: a model ships, it is not yet in the
# hand-maintained registry, and the GM picking the strongest thing available is
# told it may be too weak. The derived set narrowed the window (a registry
# refresh fixed it) without closing it (the release that follows reopens it).
#
# Feature 024 replaced membership with a predicate over the id's *shape*. That
# is not a new idea here — ``campaignlib.selection.compatible`` already refuses
# to test against ``MODELS`` for the same reason, and says so:
#
#     testing against it would silently reject a legitimate Claude id that
#     simply hadn't been added yet — quietly refusing a model the caller is
#     entitled to run.
#
# What survives is the judgment that was genuinely ours: the stated bar is "at
# least as capable as Sonnet", which rules out the Haiku tier and nothing else.
# Matched as a substring so a future Haiku id is excluded on arrival rather than
# silently promoted — and checked BEFORE the prefix rules, which it must be,
# since a future ``claude-haiku-*`` id satisfies both.
_SUB_SONNET_TIER = "haiku"

# Frontier NON-ANTHROPIC ids. Not derivable from anything in this repo — MODELS
# is the Anthropic registry — so these stay an explicit, hand-maintained set.
#
# The two ``anthropic/claude-*`` entries this used to carry are gone: the
# vendor-prefixed rule in ``synthesis_capable`` covers them and every future
# sibling, so they were unreachable. Keeping them was worse than cosmetic —
# ``test_frontier_third_party_ids_survive_the_derivation`` parametrised over
# all four, and two of the four passed via the prefix rule, so the test read as
# twice the coverage it had. What is left is exactly the set no rule can infer.
_THIRD_PARTY_SYNTHESIS_CAPABLE = {
    "openai/gpt-5", "google/gemini-2.5-pro",
}


def synthesis_capable(model: str | None) -> bool:
    """Is ``model`` at least as capable as Sonnet for the synthesize stage?

    Pure function of one string — no I/O, no clock, no registry lookup. The
    rules are ordered, and the order is load-bearing:

    1. Nothing chosen is not a weak choice. Resolution falls back; it does not
       warn about a model the GM never named.
    2. The sub-Sonnet tier is excluded. **Before** rules 3–4, because a future
       ``claude-haiku-*`` id satisfies those too and would otherwise be
       promoted — silently, since no test over *known* ids can catch it.
    3. Any Anthropic API id qualifies, listed or not.
    4. So does the OpenRouter spelling of one. ``_THIRD_PARTY_SYNTHESIS_CAPABLE``
       names ``anthropic/claude-*`` ids by hand and goes stale on the same
       schedule the bare registry did.
    5. Otherwise, the hand-maintained frontier set.
    6. Otherwise no — a local or unrecognised model genuinely may underperform
       here, and that warning is doing its job.

    Note what this does *not* claim: that the id exists. A typo'd Claude id is
    capable-shaped and will fail at the provider, which is the right place to
    learn it. Answering "this model may be weak" to "this model is not real"
    sends the GM to change a knob that is not the problem.

    **Case.** Every shape test here folds case, and that is a deliberate
    divergence from ``campaignlib.selection.compatible``, which keeps its
    Anthropic checks case-*sensitive* on purpose. The two functions can differ
    because their consequences differ: ``compatible`` decides whether a run is
    refused, so being strict costs the GM an error message they can act on;
    this decides whether to *warn*, so being strict costs them a false alarm
    about the strongest model they own. Folding case only where the tier
    exclusion looked was the actual bug — ``Anthropic/Claude-Opus-5`` on
    OpenRouter is a legal pair that fell through to the hand-maintained set and
    earned the exact warning this feature exists to remove.
    """
    if not model or not model.strip():
        return True
    folded = model.strip().lower()
    if _SUB_SONNET_TIER in folded:
        return False
    if folded.startswith("claude-") or folded.startswith("anthropic/claude-"):
        return True
    return folded in {m.lower() for m in _THIRD_PARTY_SYNTHESIS_CAPABLE}


# ── Command-building helpers (mirror grounding.py) ──────────────────────────

def _cmd_opt(cmd: list[str], flag: str, value) -> None:
    if value:
        cmd += [flag, str(value)]


def _cmd_multi(cmd: list[str], flag: str, values: list[str]) -> None:
    for v in values or []:
        if v and v.strip():
            cmd += [flag, v.strip()]


def _cmd_flag(cmd: list[str], flag: str, condition: bool) -> None:
    if condition:
        cmd.append(flag)


def _backend_args(backend: str, model: str, request: Request, *,
                  endpoint: str | None = None,
                  endpoints: list[str] | None = None,
                  batch: bool | None = None,
                  codex_reasoning_effort: str | None = None,
                  claude_code_effort: str | None = None,
                  claude_code_thinking: bool | None = None,
                  agy_effort: str | None = None) -> list[str]:
    """Resolve this stage's selection and render it as CLI flags.

    Feature 003 replaced this function's body with a call to the one seam,
    ``server.platform_config_service.resolve_selection``. Callers already
    fold the per-stage ``ensemble.yaml`` value into ``backend``/``model``
    before calling (``backend = backend or cfg.extract.backend``), so what
    arrives here is "request-or-service" already collapsed; the seam sees it
    as the explicit tier and falls back to the platform when it is empty.
    ``batch`` (feature 005-ui-batch-selection) is folded the same way —
    callers pass ``batch if batch is not None else cfg.<stage>.batch`` (the
    null-vs-false distinction matters: ``False`` is a sticky per-stage "off",
    unlike the unset ``None`` that defers — see ``data-model.md``).

    Resolution order, unchanged in effect:

    1. an explicit ``model``/``backend``/``batch`` on the request
    2. ``ensemble.yaml``'s per-stage value (folded in by the caller)
    3. ``platform.runtime.default_model`` / ``default_backend`` / ``default_batch``
    4. ``campaignlib.constants.DEFAULT_MODEL`` (batch has no literal fallback —
       ``PlatformRuntime.default_batch`` defaults to ``False``)

    **What changed: the stale-model guard no longer substitutes.** This used
    to read

        anthropic_model = model if (model or "").startswith("claude-") else None
        args += ["--model", resolve_default_model(anthropic_model, request)]

    — i.e. a model id that could not belong to the Anthropic backend was
    silently discarded and the platform's model swapped in. The Setup page
    keeps a per-stage model across a backend switch, so selecting dgx, typing
    a Qwen id, then switching back to Anthropic left a foreign id in
    ``model``; the old code quietly ran something the operator had not
    chosen. Under 003 that pair raises ``IncompatibleSelection`` (HTTP 409)
    and the operator clears or corrects it. The *rule* survives in
    ``platform_config_shared.compatible``; only the substitution is gone. A
    batch selection that resolves incompatible (batch true + a non-anthropic
    backend) raises the same way, naming batch as the cause (005's FR-006) —
    before this function builds any args, so no subprocess ever sees it.

    ``endpoint``/``endpoints`` still come from the caller — extract fans out
    across several DGX hosts (plural), synthesize targets one (singular) —
    and are rendered via ``backend_cli_args`` directly, NOT via
    ``selection_cli_args``: ``ModelSelection`` (the service tier below) has no
    endpoint field, so ``resolved.endpoint``/``resolved.endpoints`` never
    carry these values — only the platform's dgx-wiring fallback would, which
    is the wrong shape for a plural fan-out. The ``--model`` flag and the
    batch flag DO come from ``selection_cli_args`` (Constitution V; a
    guardrail test greps ``server/routers/`` for the batch flag's literal
    spelling built anywhere outside that one function), via a throwaway copy
    of ``resolved`` with ``backend`` forced to ``"anthropic"`` so that
    delegate call contributes only the model and batch flags — not a
    duplicate or wrongly-shaped ``--backend``/``--endpoint``.
    """
    # Passed as the SERVICE tier, not the request tier. The callers fold the
    # per-stage ensemble.yaml value into these arguments, and that value's
    # schema default for `backend` is the literal "anthropic" — so treating it
    # as an explicit request would pin every unconfigured stage to Anthropic
    # and the platform's backend would never reach the ensemble at all
    # (FR-008). As a service tier, resolve_selection's "backend is the schema
    # default and no model is set" rule recognises it as deferring, while a
    # stage that genuinely names dgx/openrouter still wins.
    resolved = resolve_selection(
        request,
        service=ModelSelection(
            backend=backend or None,
            model=model or None,
            batch=batch,
            codex_reasoning_effort=codex_reasoning_effort,
            claude_code_effort=claude_code_effort,
            claude_code_thinking=claude_code_thinking,
            agy_effort=agy_effort,
        ),
        service_name="ensemble",
    )
    args = backend_cli_args(resolved.backend, endpoint=endpoint, endpoints=endpoints)
    args += selection_cli_args(replace(resolved, backend="anthropic"))
    return args


def _resolve_ensemble_path(path: str) -> Path:
    """Resolve a path and confine it to the campaign workspace (CWD).

    Rejects traversal outside the workspace — the UI must not read/write
    arbitrary disk locations.
    """
    if not path:
        raise HTTPException(status_code=400, detail="path is required")
    cwd = Path.cwd().resolve()
    p = Path(path).expanduser()
    if not p.is_absolute():
        p = (cwd / p)
    p = p.resolve()
    if cwd != p and cwd not in p.parents:
        raise HTTPException(status_code=400, detail="path escapes the campaign workspace")
    return p


def _is_live_doc(path: Path) -> bool:
    cwd = Path.cwd().resolve()
    from campaignlib.grounding_bundle import classify_managed_path
    from pipelines.summary_native.promotion.errors import PromotionMigrationRequired

    try:
        # allow_unpublished: on an absent baseline the alias and current
        # spellings are still managed (nothing published there yet), so a
        # write to them must be refused, not fall through to the loose list.
        return classify_managed_path(path, cwd, allow_unpublished=True) is not None
    except PromotionMigrationRequired:
        live = {(cwd / live_rel).resolve() for live_rel in GROUNDING_DOCS.values()}
        return path.resolve() in live


def _default_party_config() -> Path | None:
    """The campaign's ``config/party.yaml``, or None if it doesn't exist.

    Used when the caller doesn't specify one. This used to probe ``config/``
    then the campaign root; there is one declared location now (Track 0 of
    docs/config/grounding-isolation.md) — ``./migrate_config.sh`` moves a
    stray copy into it.
    """
    p = config_path(Path.cwd(), PARTY_CONFIG_FILENAME)
    return p if p.exists() else None


def _default_planning_config() -> Path | None:
    """The campaign's ``config/planning.yaml``, or None (mirrors
    :func:`_default_party_config`)."""
    p = config_path(Path.cwd(), PLANNING_CONFIG_FILENAME)
    return p if p.exists() else None


def _default_threads_file(threads_out: str) -> Path | None:
    """The ensemble threads track's output location (see the /run/threads
    route) — used when the caller doesn't specify --threads explicitly, for
    both world_state and planning synthesis.

    ``threads_out`` comes from ``EnsemblePaths.threads_out`` so this and the
    /run/threads route that writes the file cannot disagree about where it is.
    """
    p = Path.cwd() / threads_out
    return p if p.exists() else None


def _all_planning_npc_files(npc_glob: str, exclude: set[Path] = frozenset()) -> list[str]:
    """Every merged NPC dossier — the "flat" planning mode's auto-detect
    fallback when no explicit --npc list is given and no planning.yaml is in
    play (no config to bind against, unlike _planning_npc_passthrough, so
    `exclude` — PC dossiers, see _party_pc_dossier_files — is the only
    filter)."""
    cwd = Path.cwd()
    return [str(p) for p in sorted(cwd.glob(npc_glob))
            if p.resolve() not in exclude]


def _planning_npc_passthrough(
    config_path: Path, npc_glob: str, exclude: set[Path] = frozenset()
) -> list[str]:
    """Merged NPC dossiers not already bound in planning.yaml and not in
    `exclude` (PC dossiers, see _party_pc_dossier_files).

    planning.py's own docstring frames --planning-config entries as the
    arc-scored minority and --npc pass-through dossiers as "the majority" —
    without this, every NPC not manually added to planning.yaml is silently
    absent from planning.md. Dossiers already bound in the config are
    excluded so planning.py's own overlap guard (each NPC in exactly one
    place) doesn't trip."""
    cwd = Path.cwd()
    npc_files = sorted(cwd.glob(npc_glob))
    if not npc_files:
        return []
    config = load_planning_config(config_path)
    # Resolve against the campaign root (this router is cwd-rooted throughout —
    # see _resolve_ensemble_path and _default_planning_config), NOT against
    # planning.yaml's own directory. Track A′ of docs/config/
    # grounding-isolation.md; issues #145/#146.
    npcs = resolve_entries(config.npcs, cwd)
    bound = {e.dossier.resolve() for e in npcs if e.dossier is not None}
    return [str(p) for p in npc_files if p.resolve() not in bound and p.resolve() not in exclude]


def _party_pc_dossier_files(party_config_path: Path | None) -> tuple[set[Path], str | None]:
    """Resolved dossier paths explicitly bound to a PC in party.yaml, so
    planning's NPC auto-detect can exclude them — ensemble extraction
    doesn't distinguish PCs from NPCs, so a PC gets a merged npc_*.md
    dossier just like anyone else.

    Only dossiers with an explicit `dossier:` entry in party.yaml are
    excluded (see load_party_config's docstring: attribution is always an
    explicit, human-authored mapping, never inferred by name-matching) — a
    PC with no such binding still shows up in the NPC list, same as before
    this existed.

    Returns (exclude_set, warning). party.yaml is optional here (it's a
    filter, not a required input), so a load failure doesn't block
    planning — but it's surfaced as a warning instead of silently doing
    nothing."""
    if party_config_path is None:
        return set(), None
    try:
        config = resolve_party_config(
            load_party_config(party_config_path), Path.cwd()
        )
    except ValueError as e:
        return set(), f"could not read {party_config_path} for PC exclusion: {e}"
    return {pc.dossier.resolve() for pc in config.characters if pc.dossier is not None}, None


def _default_party_context(drafts_dir: str) -> list[str]:
    """Auto-include world_state/campaign_state as --context for party
    synthesis — otherwise party.py's characters-only path has no source for
    current location/active quests/reputation and correctly reports them as
    absent. Prefers each doc's draft (this workflow's own freshest output)
    over its live counterpart when both exist."""
    cwd = Path.cwd()
    from campaignlib.grounding_bundle import layout_state

    # layout_state: a pending/unreconciled layout still refuses; a valid
    # absent baseline has nothing published, so only drafts are offered.
    layout = layout_state(cwd) if (cwd / "docs/grounding").exists() else None
    found = []
    for key in ("world_state", "campaign_state"):
        draft, live = cwd / _draft_path(key, drafts_dir), cwd / GROUNDING_DOCS[key]
        if draft.exists():
            found.append(str(draft))
        elif layout is not None or live.exists():
            found.append(str(live))
    return found


# ── Per-stage in-flight lock (M4) ───────────────────────────────────────────
# Single-operator, local-first: an in-process guard is enough to stop a
# double-click or a second tab from launching two writers on the same workdir
# (the orphaned-worker cache-corruption trap in ensemble_workflow.md).

_RUNNING: set[str] = set()


def _lock_key(stage: str) -> str:
    return f"{Path.cwd().resolve()}::{stage}"


def _sse_error_response(message: str) -> StreamingResponse:
    """Wrap a precondition failure as a real SSE stream (see sse_error_stream's
    docstring) — a plain error response is invisible to the browser's
    EventSource and reads as a dropped connection, not a reported error."""
    return StreamingResponse(
        sse_error_stream(message),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


# The entity registry (docs/entity_registry.yaml) is now mandatory for every
# route that used to accept legacy --aliases/--known-names query params
# (/run/bundle, /run/threads, world_state synthesis). Migrate-and-delete
# (per feedback_single_user_no_backcompat): the legacy flags were removed
# from the web UI outright rather than kept as a silent CWD-not-migrated
# fallback — a campaign without a registry yet must run `registry init .`
# (+ import-*) before these routes will run from the UI. The CLIs themselves
# are untouched and still support their own --aliases/legacy flags directly.
_NO_REGISTRY_MESSAGE = (
    "No entity registry found (docs/entity_registry.yaml). This workflow "
    "requires one — create it with `registry init .` and populate it "
    "(registry import-inventory / import-dedup / import-aliases), then "
    "re-run."
)


def _require_registry() -> Path | None:
    """The campaign's docs/entity_registry.yaml, or None if it doesn't exist.

    Callers check for None and return
    ``_sse_error_response(_NO_REGISTRY_MESSAGE)`` themselves — run routes are
    consumed by EventSource, so the failure must be a real SSE stream, never
    a plain 4xx (see ``_sse_error_response``'s docstring and the "No chapters
    selected" precedent in ``run_extract``).
    """
    return find_registry(Path.cwd())


def _run_locked(stage: str, cmd: list[str], env_extra: dict[str, str] | None = None,
                prelude: str = "") -> StreamingResponse:
    key = _lock_key(stage)
    if key in _RUNNING:
        return _sse_error_response(
            f"stage '{stage}' is already running for this campaign — "
            f"wait for it to finish (avoids corrupting the workdir).")
    _RUNNING.add(key)

    def _release(_rc):
        # T023: stream_subprocess calls on_complete from its finally block on
        # every exit path (normal, explicit abort, or disconnect). The lock is
        # therefore always released — no run can get stuck "running" after abort.
        _RUNNING.discard(key)

    async def _gen():
        if prelude:
            import json
            yield f"data: {json.dumps(prelude)}\n\n"
        async for chunk in stream_subprocess(cmd, cwd=str(Path.cwd()),
                                             env_extra=env_extra or None,
                                             on_complete=_release):
            yield chunk

    return StreamingResponse(
        _gen(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


# ── Config (owned document, docs/config/ensemble-isolation.md) ──────────────
#
# Ensemble config is one grouped document, not a collection, so this takes the
# Session Doc Editor's document shape (GET/PUT of the whole thing) rather than
# Planning's per-resource CRUD.
#
# NOTE: the "/api/ensemble" prefix is supplied by main.py's include_router,
# matching every sibling router. Do not set prefix= on the APIRouter above or
# these mount at /api/ensemble/api/ensemble/* — the bug planning-isolation.md
# shipped and had to fix.

@router.get("/config", response_model=EnsembleConfig)
def get_ensemble_config(
    service: EnsembleConfigService = Depends(get_ensemble_service),
):
    """The stored ensemble.yaml, all-defaults if the file does not exist yet."""
    return service.get_config()


@router.put("/config", response_model=EnsembleConfig)
async def put_ensemble_config(
    request: Request,
    service: EnsembleConfigService = Depends(get_ensemble_service),
):
    """Merge a partial into ensemble.yaml and return the validated result.

    Body is the grouped partial itself (e.g. ``{"tuning": {"chapter_parallel":
    6}}``), not a ``{"values": …}`` envelope — the envelope belongs to the
    generic ``PUT /api/config/section/{name}`` this endpoint replaces.
    400 on validation failure, including an unknown key (the schema is strict).
    """
    partial = await request.json()
    if not isinstance(partial, dict):
        raise HTTPException(status_code=400, detail="body must be a JSON object")
    return service.update_config(partial)


# ── Status (disk-derived, FR-002) ───────────────────────────────────────────

@router.get("/status")
def status(service: EnsembleConfigService = Depends(get_ensemble_service)):
    """Pipeline state computed entirely from artifacts on disk — no caching.

    Phase 3 dropped a dead ``chapters`` query parameter: it carried its own
    copy of the chapter glob and the body never referenced it. The frontend
    (``EnsembleWorkflow.vue``) has always called this with no params.
    """
    cfg = service.resolved()
    cwd = Path.cwd()
    per_chapter = sorted(glob.glob(str(cwd / cfg.paths.corpus_glob)))
    dossiers = sorted(glob.glob(str(cwd / cfg.paths.state_dossiers_dir / "*.md")))
    draft_rels = {name: _draft_path(name, cfg.paths.drafts_dir) for name in GROUNDING_DOCS}
    drafts = [name for name, draft_rel in draft_rels.items()
              if (cwd / draft_rel).exists()]
    promoted = [name for name, live_rel in GROUNDING_DOCS.items()
                if (cwd / live_rel).exists() and (cwd / draft_rels[name]).exists()
                and (cwd / live_rel).stat().st_mtime >= (cwd / draft_rels[name]).stat().st_mtime]

    def st(done: bool) -> str:
        return "complete" if done else "not_started"

    stages = [
        {"id": "extract", "status": st(bool(per_chapter)), "artifacts": len(per_chapter)},
        {"id": "bundle", "status": st(bool(dossiers)), "artifacts": len(dossiers)},
        {"id": "synthesize", "status": st(bool(drafts)), "drafts": drafts},
        {"id": "review", "status": st(bool(promoted)), "promoted": promoted},
    ]
    current = next((s["id"] for s in stages if s["status"] != "complete"), "review")
    return {"campaign_dir": str(cwd.resolve()), "stages": stages, "current_stage": current}


@router.get("/registry")
def ensemble_registry_status():
    """Entity-registry status probe for the ensemble UI — always 200, like
    ``/status`` above, never a 4xx: "no registry yet" and "registry is
    invalid" are both states the Setup page needs to *render*, not errors
    a caller needs to catch.

    Reuses ``registry check``'s own finding-collection
    (``collect_check_findings``, extracted from ``entity_registry.registry
    .cmd_check`` for exactly this reuse) so the UI shows the identical
    grouping-drift/fuzzy-near-dup findings the CLI would report, without
    shelling out to it or duplicating its detectors.
    """
    cwd = Path.cwd()
    registry_path = find_registry(cwd)
    if registry_path is None:
        return {
            "found": False,
            "path": None,
            "error": "no entity registry at docs/entity_registry.yaml — run `registry init .`",
        }

    rel_path = str(registry_path.relative_to(cwd))
    try:
        reg = load_registry(registry_path)
    except ValueError as exc:
        # Loads but fails validation (e.g. an identity collision) — surfaced,
        # but deliberately with no counts/check: they'd be computed off a
        # Registry object that was never actually returned.
        return {"found": True, "path": rel_path, "error": str(exc)}

    alias_count = sum(len(e.aliases) for e in reg.entities)
    types = Counter(e.type for e in reg.entities)
    try:
        findings = collect_check_findings(cwd, reg)
    except DossierLayoutError as exc:
        # An unmigrated docs/npcs/ (spec 032 FR-022c): surfaced with the migration
        # command, and no counts computed off a check that never ran.
        return {"found": True, "path": rel_path, "error": str(exc)}
    clean = not findings["grouping"] and not findings["fuzzy"]
    return {
        "found": True,
        "path": rel_path,
        "error": None,
        "entity_count": len(reg.entities),
        "alias_count": alias_count,
        "types": dict(types),
        "check": {**findings, "clean": clean},
    }


# ── File listing / read / write (FR-004, FR-012, FR-017) ────────────────────

@router.get("/files")
def list_files(dir: str, pattern: str = "*.md"):
    d = _resolve_ensemble_path(dir)
    if not d.exists():
        return {"dir": str(d), "exists": False, "files": []}
    files = sorted(f.name for f in d.glob(pattern) if f.is_file())
    return {"dir": str(d), "exists": True,
            "files": [{"name": n, "size": (d / n).stat().st_size} for n in files]}


@router.get("/corpus")
def list_corpus(service: EnsembleConfigService = Depends(get_ensemble_service)):
    """List existing merged chapter artifacts for explicit corpus selection."""
    root = Path.cwd().resolve()
    pattern = service.resolved().paths.corpus_glob
    paths = [Path(path) for path in glob.glob(str(root / pattern))]
    return {"files": sorted({
        path.resolve().relative_to(root).as_posix() for path in paths
        if path.is_file() and path.resolve().is_relative_to(root)
    })}


@router.get("/chapters")
def list_chapters(
    glob: list[str] = Query(default=[]),
    per_chapter_dir: str = "",
    service: EnsembleConfigService = Depends(get_ensemble_service),
):
    """Resolve one or more chapter globs/paths to the concrete file list the
    extraction stage would run over (FR: chapter selection). Each entry is
    flagged `extracted` when its per-chapter merged.json already exists on disk
    (Principle I — the picker reflects truth, not a cached selection).

    Omitted parameters fall back to ``ensemble.yaml`` rather than to literals
    declared here — see docs/config/ensemble-isolation.md Phase 3.
    """
    cfg = service.resolved()
    glob = glob or [cfg.paths.chapters_glob]
    per_chapter_dir = per_chapter_dir or cfg.paths.per_chapter_dir
    cwd = Path.cwd().resolve()
    pc_dir = (cwd / per_chapter_dir).resolve()
    matched: dict[str, Path] = {}
    for pattern in glob or []:
        if not pattern or not pattern.strip():
            continue
        for hit in cwd.glob(pattern.strip()):
            r = hit.resolve()
            if cwd not in r.parents:
                continue  # confine to the workspace (escaping hits stay silently empty)
            if r.is_dir():
                rel = r.relative_to(cwd)
                raise HTTPException(
                    status_code=400,
                    detail=f"'{pattern.strip()}' matched a directory ({rel}), not chapter files. Did you mean '{rel}/*.md'?",
                )
            if not r.is_file():
                continue
            matched[str(r.relative_to(cwd))] = r
    out = []
    for rel in sorted(matched):
        p = matched[rel]
        merged = pc_dir / p.stem / "merged.json"
        out.append({"path": rel, "stem": p.stem, "size": p.stat().st_size,
                    "extracted": merged.exists()})
    return {"chapters": out, "count": len(out)}


@router.get("/file")
def read_file(path: str):
    p = _resolve_ensemble_path(path)
    if not p.exists() or not p.is_file():
        return JSONResponse({"exists": False, "content": ""}, status_code=404)
    return {"exists": True, "content": p.read_text(encoding="utf-8")}


@router.put("/file")
async def write_file(path: str, request: Request):
    """Write an interchange file (e.g. aliases.json). Live grounding docs are
    rejected — promotion is the only path to a live doc (FR-013)."""
    p = _resolve_ensemble_path(path)
    if _is_live_doc(p):
        raise HTTPException(status_code=403,
                            detail="refusing to write a live grounding doc; live grounding is "
                                   "published only by `summary_native promote` (whole bundle)")
    p.parent.mkdir(parents=True, exist_ok=True)
    data = await request.json()
    p.write_text(data.get("content", ""), encoding="utf-8")
    return {"ok": True, "size": p.stat().st_size}


# ── Diff + promote (US3 gate, FR-013, SC-005) ───────────────────────────────

@router.get("/diff")
def diff(draft: str, live: str):
    """Unified diff draft vs live for the diff-before-promote gate. Read-only."""
    dp = _resolve_ensemble_path(draft)
    lp = _resolve_ensemble_path(live)
    draft_text = dp.read_text(encoding="utf-8").splitlines(keepends=True) if dp.exists() else []
    live_text = lp.read_text(encoding="utf-8").splitlines(keepends=True) if lp.exists() else []
    ud = "".join(difflib.unified_diff(live_text, draft_text,
                                      fromfile=str(lp), tofile=str(dp)))
    return {"draft": str(dp), "live": str(lp), "diff": ud,
            "draft_exists": dp.exists(), "live_exists": lp.exists()}


WHOLE_BUNDLE_REQUIRED_CODE = "PROMOTION_WHOLE_BUNDLE_REQUIRED"
WHOLE_BUNDLE_REQUIRED_MESSAGE = (
    "Per-document promotion is retired: live grounding is published only as a "
    "whole reviewed bundle. Preview and publish it with `summary_native promote "
    "--since N --until N --review REVIEW --check-report REPORT --dry-run`, then "
    "commit the exact preview, or use Grounding → Summary-native → Promotion. "
    "A campaign still on the loose layout migrates first with "
    "`cg migrate grounding_bundle --campaign-dir <campaign> --dry-run --json`."
)


@router.post("/promote")
async def promote(request: Request):
    """Retired per-document publication entry point (#548 US1 #6, FR-003).

    This used to copy one draft over one live grounding document. Once the
    bundle is managed that bypassed the reviewed whole-bundle gate entirely —
    and the managed boundary also admits the timeline and any
    ``docs/reference/*`` member, so it could plant an unreviewed file in the
    active generation. An older individual-document entry point must invoke the
    whole-bundle gate or refuse with its instructions; it refuses, without
    reading or writing anything. ``/diff`` stays as a read-only review aid.
    """
    return JSONResponse(
        {
            "ok": False,
            "code": WHOLE_BUNDLE_REQUIRED_CODE,
            "message": WHOLE_BUNDLE_REQUIRED_MESSAGE,
            "detail": WHOLE_BUNDLE_REQUIRED_MESSAGE,
            "artifacts": [],
            "data": {
                "promotion_path": "/api/grounding/summary-native/promotion/preview",
                "command": "summary_native promote",
            },
        },
        status_code=409,
    )


# ── Stage runners (SSE) ─────────────────────────────────────────────────────

@router.get("/run/extract")
def run_extract(
    request: Request,
    chapters: list[str] = Query(default=[]),
    per_chapter_dir: str = "",
    out: str = "",
    plan: str = "",
    endpoints: list[str] = Query(default=[]),
    model: str = "",
    backend: str = "",
    batch: bool | None = None,
    chapter_parallel: int | None = None,
    chunk_parallel: int | None = None,
    no_speculative: bool = False,
    service: EnsembleConfigService = Depends(get_ensemble_service),
):
    cfg = service.resolved()
    per_chapter_dir = per_chapter_dir or cfg.paths.per_chapter_dir
    out = out or cfg.paths.merged_out
    backend = backend or cfg.extract.backend
    model = model or cfg.extract.model or ""
    endpoints = endpoints or cfg.extract.endpoints
    # `is None`, not `or`: False is a genuine, sticky per-stage "batch off"
    # (005-ui-batch-selection) and must not be clobbered by cfg.extract.batch
    # the way an `or` fold would — same reasoning as chapter/chunk_parallel
    # below, applied to a bool instead of an int.
    if batch is None:
        batch = cfg.extract.batch
    # `is None`, not `or`: 0 is a legitimate value for these, so a falsy-test
    # would silently substitute the config value for an explicit 0.
    if chapter_parallel is None:
        chapter_parallel = cfg.tuning.chapter_parallel
    if chunk_parallel is None:
        chunk_parallel = cfg.tuning.chunk_parallel

    # Principle X: no silent "all". An empty selection is refused, never
    # expanded to the full glob — "Select all" must be an explicit choice the
    # caller makes (the UI sends every resolved path; a CLI user types a glob).
    # Deliberately NOT defaulted from cfg.chapters_selected: the request is the
    # authority on what this run covers, and a persisted selection quietly
    # standing in for an omitted one is exactly the silent "all" this forbids.
    picked = [c.strip() for c in (chapters or []) if c and c.strip()]
    if not picked:
        return StreamingResponse(
            sse_error_stream("No chapters selected — pick chapters (or click "
                             "'Select all') before running extraction."),
            media_type="text/event-stream",
            headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
        )
    cmd = [console_script("ensemble_batch"),
           "--chapters", *picked,
           "--per-chapter-dir", per_chapter_dir,
           "--out", out]
    _cmd_opt(cmd, "--plan", plan)
    cmd += _backend_args(
        backend,
        model,
        request,
        endpoints=endpoints,
        batch=batch,
        codex_reasoning_effort=cfg.extract.codex_reasoning_effort,
        claude_code_effort=cfg.extract.claude_code_effort,
        claude_code_thinking=cfg.extract.claude_code_thinking,
        agy_effort=cfg.extract.agy_effort,
    )
    _cmd_opt(cmd, "--chapter-parallel", chapter_parallel)
    _cmd_opt(cmd, "--chunk-parallel", chunk_parallel)
    _cmd_flag(cmd, "--no-speculative", no_speculative)
    # Merge settings (issue #197). ensemble_batch has always forwarded these
    # down to ensemble_merge; this route emitted none of them, so the embed
    # merge was unreachable from the UI and every web-driven run silently got
    # the weaker subject merge. _cmd_opt skips empty/None, so an unconfigured
    # merge group leaves the command exactly as it was.
    _cmd_opt(cmd, "--embed-endpoint", cfg.merge.embed_endpoint)
    _cmd_opt(cmd, "--embed-model", cfg.merge.embed_model)
    _cmd_opt(cmd, "--embed-threshold", cfg.merge.embed_threshold)
    _cmd_opt(cmd, "--similarity", cfg.merge.similarity)
    _cmd_opt(cmd, "--method", cfg.merge.method)
    return _run_locked("extract", cmd)


@router.get("/run/synthesise-polish")
def run_synthesise_polish(
    request: Request,
    merged: str = "",
    output: str = "",
    backend: str = "",
    endpoint: str = "",
    model: str = "",
    batch: bool | None = None,
    service: EnsembleConfigService = Depends(get_ensemble_service),
):
    """Render the reviewed merged checkpoint into a polish artifact.

    This is intentionally separate from ``run_synthesize``: the merged facts
    are the input checkpoint, and this action only writes the requested output
    artifact. It never promotes a draft or starts another stage.
    """
    cfg = service.resolved()
    merged_path = _resolve_ensemble_path(merged or cfg.paths.merged_out)
    output_path = _resolve_ensemble_path(output or cfg.paths.polished_out)
    backend = backend or cfg.synthesize.backend
    model = model or cfg.synthesize.model or ""
    endpoint = endpoint or (
        cfg.synthesize.endpoints[0] if cfg.synthesize.endpoints else ""
    )
    if batch is None:
        batch = cfg.synthesize.batch

    cmd = [console_script("synthesise_polish"), str(merged_path),
           "--output", str(output_path)]
    cmd += _backend_args(
        backend,
        model,
        request,
        endpoint=endpoint,
        batch=batch,
        codex_reasoning_effort=cfg.synthesize.codex_reasoning_effort,
        claude_code_effort=cfg.synthesize.claude_code_effort,
        claude_code_thinking=cfg.synthesize.claude_code_thinking,
        agy_effort=cfg.synthesize.agy_effort,
    )
    return _run_locked("synthesise-polish", cmd)


@router.get("/run/narrate-chapter")
def run_narrate_chapter(
    request: Request,
    chapter: str,
    output: str = "",
    backend: str = "",
    endpoint: str = "",
    model: str = "",
    batch: bool | None = None,
    force: bool = False,
    service: EnsembleConfigService = Depends(get_ensemble_service),
):
    """Narrate one explicitly selected chapter for human review.

    ``narrate_chapter`` always writes ``approved: false``. The route forwards
    only this chapter and never approves it or advances to synthesis.
    """
    cfg = service.resolved()
    chapter_path = _resolve_ensemble_path(chapter)
    if output:
        output_path = _resolve_ensemble_path(output)
    else:
        output_path = (
            Path.cwd() / cfg.paths.per_chapter_dir / chapter_path.stem / "narrative.md"
        ).resolve()
    backend = backend or cfg.extract.backend
    model = model or cfg.extract.model or ""
    endpoint = endpoint or (cfg.extract.endpoints[0] if cfg.extract.endpoints else "")
    if batch is None:
        batch = cfg.extract.batch

    cmd = [console_script("narrate_chapter"), str(chapter_path),
           "--output", str(output_path)]
    _cmd_opt(cmd, "--force", force)
    cmd += _backend_args(
        backend,
        model,
        request,
        endpoint=endpoint,
        batch=batch,
        codex_reasoning_effort=cfg.extract.codex_reasoning_effort,
        claude_code_effort=cfg.extract.claude_code_effort,
        claude_code_thinking=cfg.extract.claude_code_thinking,
        agy_effort=cfg.extract.agy_effort,
    )
    return _run_locked("narrate-chapter", cmd)


@router.get("/run/bundle")
def run_bundle(
    request: Request,
    corpus: str = "",
    min_facts: int | None = None,
    known_only: bool = False,
    out_dir: str = "",
    list: bool = False,
    endpoints: list[str] = Query(default=[]),
    model: str = "",
    backend: str = "",
    batch: bool | None = None,
    entity_parallel: int | None = None,
    service: EnsembleConfigService = Depends(get_ensemble_service),
):
    cfg = service.resolved()
    corpus = corpus or cfg.paths.corpus_glob
    out_dir = out_dir or cfg.paths.state_dossiers_dir
    backend = backend or cfg.extract.backend
    model = model or cfg.extract.model or ""
    endpoints = endpoints or cfg.extract.endpoints
    # `is None`, not `or` — bundle reuses the extract stage's selection
    # (there is no separate "bundle" tier in ensemble.yaml), and `False` is a
    # sticky per-stage "batch off" that an `or` fold would clobber.
    if batch is None:
        batch = cfg.extract.batch
    if min_facts is None:
        min_facts = cfg.tuning.bundle_min_facts
    if entity_parallel is None:
        entity_parallel = cfg.tuning.entity_parallel

    # The entity registry is mandatory now — legacy --aliases/--known-names
    # were removed from the web UI entirely (migrate-and-delete, see
    # _NO_REGISTRY_MESSAGE above), not kept as a dual-location fallback.
    # Checked before any lock/backend-selection work below.
    registry_path = _require_registry()
    if registry_path is None:
        return _sse_error_response(_NO_REGISTRY_MESSAGE)

    cmd = [console_script("facts_to_state"), "--corpus", corpus]
    _cmd_opt(cmd, "--registry", str(registry_path))
    _cmd_opt(cmd, "--min-facts", min_facts)
    if list:
        cmd.append("--list")
    else:
        _cmd_opt(cmd, "--out-dir", out_dir)
        _cmd_flag(cmd, "--known-only", known_only)
        cmd += _backend_args(
            backend,
            model,
            request,
            endpoints=endpoints,
            batch=batch,
            codex_reasoning_effort=cfg.extract.codex_reasoning_effort,
            claude_code_effort=cfg.extract.claude_code_effort,
            claude_code_thinking=cfg.extract.claude_code_thinking,
            agy_effort=cfg.extract.agy_effort,
        )
        _cmd_opt(cmd, "--entity-parallel", entity_parallel)
    # --list does no model work, so it never needs the lock or backend env.
    if list:
        return _run_locked("bundle-list", cmd)
    return _run_locked("bundle", cmd)


# /run/recent-events moved to State Projection (006-state-projection-service,
# research D15): build_recent_events wraps event_spine, and event_spine's
# --store now resolves from projections.yaml, not ensemble.yaml. Leaving the
# route here would make a Dossier Synthesis route read another service's
# config document — exactly what FR-003 forbids. CLI-only
# (`build_recent_events`) until a `/api/projections/run/recent-events` route
# lands; a deliberate, single-user gap (tasks.md T031/T039).


@router.get("/run/threads")
def run_threads(
    corpus: str = "",
    output: str = "",
    min_facts: int | None = None,
    service: EnsembleConfigService = Depends(get_ensemble_service),
):
    """(M1) Deterministic threads-track render — the chronological-spine input
    fed to synthesis. No model call."""
    cfg = service.resolved()
    corpus = corpus or cfg.paths.corpus_glob
    output = output or cfg.paths.threads_out
    if min_facts is None:
        min_facts = cfg.tuning.threads_min_facts

    # Mandatory registry — same migrate-and-delete rationale as /run/bundle;
    # the legacy --aliases flag is gone.
    registry_path = _require_registry()
    if registry_path is None:
        return _sse_error_response(_NO_REGISTRY_MESSAGE)

    cmd = [console_script("facts_to_state"),
           "--corpus", corpus, "--types", "thread",
           "--min-facts", str(min_facts), "--render-only", output]
    _cmd_opt(cmd, "--registry", str(registry_path))
    return _run_locked("threads", cmd)


@router.get("/run/synthesize")
def run_synthesize(
    request: Request,
    doc: str,
    output: str = "",
    backend: str = "",
    endpoint: str = "",
    model: str = "",
    batch: bool | None = None,
    # world_state
    dossiers: str = "",
    background_min_facts: int | None = None,
    recent_window: int | None = None,
    inventory: str = "",
    # party.yaml — anchors the Party section for world_state, and is the
    # preferred (human-authored) source for the party doc's own synthesis.
    # Falls back to the conventional config/party.yaml / party.yaml path
    # when left blank.
    party: str = "",
    threads: str = "",
    backstories: list[str] = Query(default=[]),
    # campaign_state / party (staging)
    extract_dir: str = "",
    synthesize_only: bool = True,
    # planning
    planning_config: str = "",
    planning_mode: str = "",
    npc: list[str] = Query(default=[]),
    arc_scores: list[str] = Query(default=[]),
    context: list[str] = Query(default=[]),
    depth: str = "",
    force_include: list[str] = Query(default=[]),
    service: EnsembleConfigService = Depends(get_ensemble_service),
):
    if doc not in GROUNDING_DOCS:
        raise HTTPException(status_code=400, detail=f"unknown doc '{doc}'")

    cfg = service.resolved()
    dossiers = dossiers or cfg.paths.dossiers_glob
    backend = backend or cfg.synthesize.backend
    model = model or cfg.synthesize.model or ""
    endpoint = endpoint or (cfg.synthesize.endpoints[0] if cfg.synthesize.endpoints else "")
    # `is None`, not `or` — `False` is a sticky per-stage "batch off" that an
    # `or` fold would clobber with cfg.synthesize.batch (005-ui-batch-selection).
    if batch is None:
        batch = cfg.synthesize.batch
    if background_min_facts is None:
        background_min_facts = cfg.tuning.background_min_facts
    if recent_window is None:
        recent_window = cfg.tuning.dossier_recent_window
    inventory = inventory or cfg.paths.inventory
    planning_mode = planning_mode or cfg.planning.synth_mode
    depth = depth or cfg.planning.depth
    npc = npc or cfg.planning.npc
    arc_scores = arc_scores or cfg.planning.arc_scores
    context = context or cfg.planning.context
    force_include = force_include or cfg.planning.force_include
    out = output or _draft_path(doc, cfg.paths.drafts_dir)  # default to the draft path
    # FR-013: never let synthesis target a live grounding doc.
    if _is_live_doc(_resolve_ensemble_path(out)):
        raise HTTPException(status_code=400,
                            detail="synthesis output must be a draft, not a live doc")

    if doc == "world_state":
        # synthesise_world_state would auto-discover docs/entity_registry.yaml
        # from the CWD anyway when --registry is omitted (resolve_registry_arg)
        # — but passing it explicitly here makes the copyable reproducible
        # command (spec-002 US1) honest about what it depends on, and turns a
        # campaign that hasn't migrated yet into a caught error instead of a
        # script that silently ran without one.
        registry_path = _require_registry()
        if registry_path is None:
            return _sse_error_response(_NO_REGISTRY_MESSAGE)
        cmd = [console_script("synthesise_world_state"),
               "--dossiers", dossiers,
               "--background-min-facts", str(background_min_facts),
               "--recent-window", str(recent_window),
               "--output", out]
        _cmd_opt(cmd, "--registry", str(registry_path))
        if inventory:
            _cmd_opt(cmd, "--inventory", str(_resolve_ensemble_path(inventory)))
        _cmd_opt(cmd, "--party", party)
        # Auto-detect the threads track the same way planning_config /
        # party_config auto-detect — an explicit --threads override still wins.
        threads_path = _resolve_ensemble_path(threads) if threads else _default_threads_file(cfg.paths.threads_out)
        _cmd_opt(cmd, "--threads", threads_path)
        _cmd_multi(cmd, "--backstories", backstories)
    elif doc == "campaign_state":
        # No --registry: campaign_state.py has no such argument. Don't add one.
        cmd = [console_script("campaign_state"), "--output", out]
        _cmd_flag(cmd, "--synthesize-only", synthesize_only)
        _cmd_opt(cmd, "--extract-dir", extract_dir)
    elif doc == "party":
        # No --registry: party.py has no such argument. Don't add one.
        cmd = [console_script("party"), "--output", out]
        # Which dossiers/sheets belong to which PC is campaign-specific and
        # already a human decision once party.yaml exists — reuse it instead
        # of guessing. party.py's own "characters-only" path (no --summaries,
        # no --synthesize-only) then needs neither --extract-dir nor staged
        # extract_*.md files.
        party_config_path = (
            _resolve_ensemble_path(party) if party else _default_party_config()
        )
        if party_config_path:
            _cmd_opt(cmd, "--party-config", str(party_config_path))
            # Characters-only mode has no session extracts, so without context
            # docs it correctly reports current location/quests/reputation as
            # absent — feed it world_state/campaign_state so it doesn't have to.
            party_context = context or _default_party_context(cfg.paths.drafts_dir)
            _cmd_multi(cmd, "--context", party_context)
        else:
            _cmd_flag(cmd, "--synthesize-only", synthesize_only)
            _cmd_opt(cmd, "--extract-dir", extract_dir)
    else:  # planning
        # No --registry: planning.py has no such argument. Don't add one.
        cmd = [console_script("planning"), "--output", out]
        # The tracked (arc-scored) NPC/faction subset is a human-curated
        # decision (docs/cli/ensemble_workflow.md §3e) — reuse the
        # already-curated planning.yaml the same way the party branch reuses
        # party.yaml, instead of guessing at it. "flat" is an explicit UI
        # override ("Explicit dossier list") to skip planning.yaml outright —
        # e.g. no config exists yet, or the one on disk is a stale/unfilled
        # template (empty npcs:/factions: raises in load_planning_config).
        # Honor that choice rather than auto-detecting underneath it.
        planning_config_path = (
            None if planning_mode == "flat" else
            _resolve_ensemble_path(planning_config) if planning_config
            else _default_planning_config()
        )
        # Ensemble extraction captures every named entity, PCs included, so
        # the merged_dossiers/ glob below has an npc_<pc>.md right next to
        # every real NPC. Excluding those is opt-in and explicit — only
        # dossiers bound via party.yaml's `dossier:` field are excluded, and
        # only when the caller didn't pass an explicit --npc list of their
        # own (see _party_pc_dossier_files).
        party_config_path = (
            _resolve_ensemble_path(party) if party else _default_party_config()
        )
        pc_dossiers, pc_warning = _party_pc_dossier_files(party_config_path)
        if planning_config_path:
            _cmd_opt(cmd, "--planning-config", str(planning_config_path))
            # planning.py rejects --planning-config + --arc-scores; --npc
            # extras are allowed (pass-through dossiers for trackless NPCs).
            # planning.yaml's own npcs: list is only the arc-scored minority
            # (planning.py's docstring calls --npc pass-through "the
            # majority") — without this, every NPC not in planning.yaml is
            # silently absent from planning.md.
            try:
                npc_passthrough = npc or _planning_npc_passthrough(planning_config_path, cfg.paths.npc_dossiers_glob, exclude=pc_dossiers)
            except ValueError as e:
                # load_planning_config raises on a missing/invalid dossier
                # reference — surface it as a real SSE error (below) instead
                # of an unhandled 500, which the frontend's EventSource can't
                # distinguish from a dropped connection.
                return _sse_error_response(f"planning config error: {e}")
            _cmd_multi(cmd, "--npc", npc_passthrough)
        else:
            _cmd_multi(cmd, "--npc", npc or _all_planning_npc_files(cfg.paths.npc_dossiers_glob, exclude=pc_dossiers))
            _cmd_multi(cmd, "--arc-scores", arc_scores)
        _cmd_multi(cmd, "--context", context)
        # Same auto-detect as the world_state branch: without this, Active
        # Plots has nothing but scattered NPC-dossier snapshots to infer
        # threads from, and the model has to guess chapter ordering.
        threads_path = _resolve_ensemble_path(threads) if threads else _default_threads_file(cfg.paths.threads_out)
        _cmd_opt(cmd, "--threads", threads_path)
        # "scene" is planning.py --depth's own default — only pass it through
        # when overridden so the reproducible command stays minimal.
        if depth and depth != "scene":
            _cmd_opt(cmd, "--depth", depth)
        _cmd_multi(cmd, "--force-include", force_include)

    cmd += _backend_args(
        backend,
        model,
        request,
        endpoint=endpoint,
        batch=batch,
        codex_reasoning_effort=cfg.synthesize.codex_reasoning_effort,
        claude_code_effort=cfg.synthesize.claude_code_effort,
        claude_code_thinking=cfg.synthesize.claude_code_thinking,
        agy_effort=cfg.synthesize.agy_effort,
    )

    prelude_parts = []
    # Surface auto-detected party.yaml / context so picking them up isn't
    # silent — the caller didn't ask for them explicitly.
    if doc == "party" and party_config_path:
        detected = []
        if not party:
            detected.append(f"party config: {party_config_path}")
        if not context and party_context:
            detected.append(f"context: {', '.join(party_context)}")
        if detected:
            prelude_parts.append(f"Auto-detected — {'; '.join(detected)}\n\n")
    if doc == "planning" and planning_config_path:
        detected = []
        if not planning_config:
            detected.append(f"planning config: {planning_config_path}")
        if not npc and npc_passthrough:
            detected.append(f"{len(npc_passthrough)} pass-through NPC dossier(s)")
        if detected:
            prelude_parts.append(f"Auto-detected — {'; '.join(detected)}\n\n")
    if doc == "planning" and not npc and pc_dossiers:
        prelude_parts.append(
            f"Auto-detected — {len(pc_dossiers)} PC dossier(s) excluded "
            f"(bound in {party_config_path.name})\n\n")
    if doc == "planning" and pc_warning:
        prelude_parts.append(f"⚠️  {pc_warning}\n\n")
    if doc in ("world_state", "planning") and not threads and threads_path:
        prelude_parts.append(f"Auto-detected — threads track: {threads_path}\n\n")
    # FR-014 / R6: warn (don't block) on a sub-Sonnet synthesis model. The
    # ``backend != "anthropic"`` guard is why this never misfired on the metered
    # API — and why it only ever misfired on claude-code, the subscription path,
    # which is exactly where a GM reaches for a model that shipped this morning.
    if backend != "anthropic" and model and not synthesis_capable(model):
        prelude_parts.append(
            f"⚠️  '{model}' is not on the synthesis-capable list — synthesis "
            f"assumes a model at least as capable as Sonnet; output quality may "
            f"degrade. Proceeding anyway.\n\n")
    prelude = "".join(prelude_parts)
    return _run_locked(f"synthesize-{doc}", cmd, prelude=prelude)


# ── Resolved-selection preview (feature 003, FR-012) ───────────────────────


@router.get("/selection/resolved")
def get_ensemble_resolved_selection(
    request: Request,
    stage: str = "extract",
    service: EnsembleConfigService = Depends(get_ensemble_service),
):
    """What a run of ``stage`` would use, and where each half came from.

    Per-stage because ensemble's selection is: the canonical workflow runs
    extract on DGX and synthesize on Anthropic within one campaign, so a
    single answer for "the ensemble" would be wrong for one of them.

    ``stage_cfg.batch`` (005-ui-batch-selection) rides along here the same
    way ``backend``/``model`` already do — omitting it would blind this
    preview to a stored per-stage batch choice even though the run itself
    (``_backend_args``) already honours it.
    """
    cfg = service.resolved()
    stage_cfg = getattr(cfg, stage, None) or cfg.extract
    return resolve_selection(
        request,
        service=ModelSelection(backend=stage_cfg.backend or None,
                               model=stage_cfg.model or None,
                               batch=stage_cfg.batch,
                               codex_reasoning_effort=stage_cfg.codex_reasoning_effort,
                               claude_code_effort=stage_cfg.claude_code_effort,
                               claude_code_thinking=stage_cfg.claude_code_thinking,
                               agy_effort=stage_cfg.agy_effort),
        service_name="ensemble",
        raise_on_incompatible=False,
    ).as_dict()
