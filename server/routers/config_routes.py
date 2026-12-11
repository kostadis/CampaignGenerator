"""Config API routes — runtime/local updates, path helpers, model registry.

All persistence flows through ``PlatformConfigService`` (``app.state.
platform``). There is no fallback to a raw ``ui_config.yaml`` — when the
service is not initialized the routes return ``503``.

``PUT /section/{name}`` used to live here: the generic write door into
``ui_state.yaml``'s ``ui.<section>`` blobs. It is gone with the rest of that
tier (``docs/config/ui-state-retirement.md``) — it had no client. Every
service that once wrote through it owns its own document now
(``session_doc.yaml``, ``ensemble.yaml``, ``grounding.yaml``, ``party.yaml``,
``planning.yaml``, ``platform.yaml``), each with its own typed route.
"""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel

from campaignlib.wiring import selected_wiring_path
from server.config import DEFAULT_MODEL, MODELS, path_exists
from server.platform_config_shared import (
    AGY_EFFORTS, BACKENDS, CLAUDE_CODE_EFFORTS, CODEX_REASONING_EFFORTS,
)
from server.platform_config_service import PlatformConfigService, require_platform
from server.subprocess_runner import python_exe, run_command_capture

router = APIRouter()

# require_platform (server/platform_config_service.py) is the one shared
# "fetch app.state.platform or 503" accessor — see its docstring for the
# duplicate copies it replaced. Kept as a local alias here so the four
# in-file call sites below don't need touching; new routers should import
# require_platform directly instead of adding a fifth copy of this alias.
_require_service = require_platform


class WiringMigrationRequest(BaseModel):
    source_checkout: str
    target: str | None = None
    force: bool = False


@router.get("/wiring/default")
def get_wiring_default():
    """Publish the path this process will read after migration."""
    return {"path": str(selected_wiring_path()[0])}


@router.post("/wiring/migrate")
async def migrate_wiring_route(update: WiringMigrationRequest):
    """Invoke the same deliberate CLI exposed to installed operators."""
    source = update.source_checkout.strip()
    if not source:
        raise HTTPException(status_code=400, detail="source checkout is required")
    cmd = [python_exe(), "-m", "server.migrate_wiring", "--source-checkout", source]
    if update.target and update.target.strip():
        cmd.extend(["--target", update.target.strip()])
    if update.force:
        cmd.append("--force")
    return await run_command_capture(cmd)


# ── GET / — typed/resolved view + metadata ─────────────────────────────────


@router.get("/")
def get_config(request: Request):
    """Return current configuration: the typed/resolved view plus metadata."""
    service = _require_service(request)
    resolved = service.resolved()
    return {
        "campaign_dir": str(service.campaign_dir),
        "config_path": str(service.config_path),
        "local_config_path": str(service.local_config_path),
        "resolved": resolved,
        "tracked": service.tracked,
        "local": service.local.model_dump(mode="json"),
        "migration_warnings": list(service.load_warnings),
    }


# ``ui_state_path`` and ``schema_version`` left this body with
# ``ui_state.yaml`` itself. The former was rendered by Settings.vue; the
# latter versioned a document that no longer exists.


# ── Runtime updates (session_dir, default_model, default_backend) ─────────
# ``default_backend`` joined the runtime slice with feature 003. It is the
# app-wide backend the sidebar toggle sets; before 003 that toggle wrote
# ``session_doc.yaml``'s ``backends.active`` — the Session Doc Editor's own
# config — which is how ``grounding.py`` ended up reading another service's
# selection. This is now the ONLY write path for the app-wide backend.
#
# An unknown backend value is rejected by ``PlatformRuntime``'s Literal and
# surfaces as the 400 this handler already returns for every invalid value.


class RuntimeUpdate(BaseModel):
    values: dict


@router.put("/runtime")
def put_config_runtime(update: RuntimeUpdate, request: Request):
    """Merge ``update.values`` into ``runtime`` and persist."""
    service = _require_service(request)
    try:
        service.update_runtime(update.values)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"ok": True}


# ── Local (machine-only) updates ───────────────────────────────────────────


class LocalUpdate(BaseModel):
    values: dict


@router.put("/local")
def put_config_local(update: LocalUpdate, request: Request):
    """Merge ``update.values`` into ``.campaigngenerator.local.yaml``.

    Top-level keys are ``server`` (host/port) and ``nav`` (transient
    browser state). Anything else is rejected by the typed model.
    """
    service = _require_service(request)
    try:
        service.update_local(update.values)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"ok": True}


# ── Path discovery (narrowed, O2) ───────────────────────────────────────────


@router.get("/campaign-paths")
def get_campaign_paths(campaign_dir: str, session_dir: str):
    """Filesystem discovery for the Session Config screen — see
    ``PlatformConfigService.discover_campaign_paths`` (O2, docs/config/
    platform-isolation.md) for what this does and does not return.

    Note this is a bare ``@staticmethod`` call, not ``_require_service`` —
    this endpoint is how ``SessionConfig.vue`` discovers paths for a
    campaign BEFORE it becomes ``app.state.platform`` (there may be no live
    service for this ``campaign_dir`` yet).

    ``GET /api/config/session-paths`` (a one-line wrapper with no frontend
    caller — verified by grepping ``apiFetch`` call sites) was deleted
    alongside this narrowing.
    """
    return PlatformConfigService.discover_campaign_paths(campaign_dir, session_dir)


@router.get("/path-status")
def get_path_status(path: str):
    """Check if a file or directory exists."""
    return {"exists": path_exists(path)}


# GET/PUT /party-yaml lived here until Phase 5 of docs/config/
# grounding-isolation.md. They took the target file as a browser-supplied
# `path` parameter, re-implemented the three-state arc_score encoding in raw
# YAML, validated nothing beyond "name and sheet are non-empty", and wrote via
# a bare write_text. The roster is now owned by PartyConfigService and served
# at /api/party/characters — one implementation, a declared path, atomic
# writes.



@router.get("/models")
def get_models(request: Request):
    """Return the model registry plus the backend dimension (feature 003).

    ``models`` stays Anthropic-specific on purpose: DGX and OpenRouter ids are
    free-form and not enumerable from this repo, so the UI must accept a typed
    id for those backends rather than constrain to this list. Without that,
    picking a local backend would leave the platform pair permanently
    incompatible — every listed model is a ``claude-*`` id.
    """
    try:
        runtime = require_platform(request).runtime
        default_backend = runtime.default_backend
    except HTTPException:
        default_backend = "anthropic"
    return {
        "models": MODELS,
        "default": DEFAULT_MODEL,
        "backends": list(BACKENDS),
        "codex_reasoning_efforts": list(CODEX_REASONING_EFFORTS),
        "claude_code_efforts": list(CLAUDE_CODE_EFFORTS),
        "agy_efforts": list(AGY_EFFORTS),
        "default_backend": default_backend,
    }


@router.get("/status")
def get_status():
    """Return the server's working directory.

    #342 removed ``api_key_present`` from this payload. It reported one global
    boolean — is ANTHROPIC_API_KEY set — which three of the four supported
    backends never read, which a placeholder value satisfied, and which the
    claude-code backend actively wants *absent* (``backends.py`` strips it from
    the child env so billing lands on the subscription). Credentials are checked
    by the backend that needs them, at call time, where the code knows which one
    that is.
    """
    import os
    return {"cwd": os.getcwd()}
