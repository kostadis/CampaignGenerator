"""Setup API routes for command discovery, D&D sheets and tracking lists.

An *inheriting* service (feature 003): Setup owns no config document — there
is no ``SetupConfigService`` and no ``setup.yaml`` — so it always runs on the
platform selection and has no override of its own. This is deliberate; the
scope decision in ``specs/003-model-selection-resolution/spec.md`` keeps
config away from services that were purposely left stateless (D1).

Like ``prep.py`` and ``connections.py``, these two emitted no ``--backend``
before 003 and so ignored the sidebar toggle entirely.
"""

from collections.abc import AsyncIterable
from pathlib import Path

from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.responses import StreamingResponse

from campaignlib.players_config import PLAYERS_CONFIG_FILENAME
from server.platform_config_service import resolve_selection, selection_cli_args, require_platform
from server.subprocess_runner import console_script, stream_subprocess

router = APIRouter()


def _cmd_opt(cmd: list[str], flag: str, value: str | int | None) -> None:
    if value:
        cmd += [flag, str(value)]


def _sse_response(events: AsyncIterable[str]) -> StreamingResponse:
    return StreamingResponse(
        events,
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@router.get("/command-index")
async def get_command_index(request: Request):
    if request.query_params or await request.body():
        raise HTTPException(status_code=400, detail="The command index takes no arguments.")
    cmd = [console_script("cg"), "--help"]
    return _sse_response(stream_subprocess(cmd, cwd=str(Path.cwd()), save_run_log=False))


# ── D&D Sheet → Markdown ───────────────────────────────────────────────────

@router.get("/run/dnd-sheet")
async def run_dnd_sheet(
    request: Request,
    pdfs: list[str] = Query(default=[]),
    party_config: str = "",
    output: str = "",
    output_dir: str = "",
    model: str | None = None,
):
    # Same defect class as the twelve request-body defaults Phase 5a fixed,
    # just wearing a constant instead of a bareword literal — so a
    # "claude-sonnet-4-6" grep never surfaced it. Defaulting to
    # DEFAULT_MODEL here meant an omitted `model` silently took the module
    # constant rather than the operator's persisted runtime.default_model.
    selection = resolve_selection(request, request_model=model)
    cmd = [console_script("dnd_sheet")]

    for pdf in pdfs:
        if pdf.strip():
            cmd.append(pdf.strip())

    # Feature 008: the roster names the sheet and archives the one it
    # displaces. Feature 009: who plays the character comes from the player
    # entity, so that is a second flag rather than a second field in the
    # roster. The router only forwards them — attribution, naming, level
    # reading and archival all live in the CLI (Constitution VI).
    _cmd_opt(cmd, "--party-config", party_config.strip())
    # Derived, not taken from the browser: players.yaml has ONE declared
    # location. Omitted when it is not there — the CLI then empties the
    # sheet's Player line rather than carrying the downloader's name forward,
    # and says so.
    players_config = require_platform(request).config_path_base / PLAYERS_CONFIG_FILENAME
    if players_config.is_file():
        cmd += ["--players-config", str(players_config)]

    # --output for single PDF, --output-dir for multiple. Both are forwarded
    # ONLY when the operator actually set one: an explicit output location
    # suppresses roster naming and archival (FR-017), so synthesising a default
    # here would make roster mode unreachable from the browser. The CLI's own
    # --output-dir default (doc/) covers the legacy case.
    if len(pdfs) == 1 and output.strip():
        cmd += ["--output", output.strip()]
    elif output_dir.strip():
        cmd += ["--output-dir", output_dir.strip()]

    cmd += selection_cli_args(selection)

    return _sse_response(stream_subprocess(cmd, cwd=str(Path.cwd())))


# ── Make Tracking List ──────────────────────────────────────────────────────

@router.get("/run/make-tracking")
async def run_make_tracking(
    request: Request,
    input: str = "",
    output: str = "",
    model: str | None = None,
):
    # See run_dnd_sheet above — same constant-shaped instance of the
    # omitted-model defect.
    selection = resolve_selection(request, request_model=model)
    cmd = [console_script("make_tracking")]

    if input.strip():
        cmd.append(input.strip())

    _cmd_opt(cmd, "--output", output)
    cmd += selection_cli_args(selection)

    return _sse_response(stream_subprocess(cmd, cwd=str(Path.cwd())))


# ── Resolved-selection preview (feature 003, FR-012) ───────────────────────
# Read-only: what a run here would actually use, and where each half came
# from. This service owns no configuration, so the answer is always the
# platform's — which is exactly what the operator needs to see, and precisely
# what was invisible before 003 (these endpoints forwarded no backend at all,
# so a DGX selection silently billed the metered API).
#
# Providing the preview is NOT a config surface: it stores nothing and has no
# PUT. FR-004 forbids giving an inheriting service somewhere to SET a
# selection, not somewhere to read the one it inherits.


@router.get("/selection/resolved")
def get_setup_resolved_selection(request: Request):
    return resolve_selection(
        request, service_name="setup", raise_on_incompatible=False,
    ).as_dict()
