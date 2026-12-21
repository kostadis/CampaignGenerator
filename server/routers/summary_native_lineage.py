"""``/api/summary-native/npc-lineage`` — thin subprocess routes over ``summary_native npc-lineage``
and ``summary_native npc-publish --lineage-plan`` (spec 050 follow-up, #697).

Principle VI: this module imports nothing from ``pipelines`` and holds no pipeline logic. Every
route builds deterministic argv via ``console_script("summary_native")`` and runs through
``server/subprocess_runner.py:run_bounded_json``.
Principle XII: exact CLI option spellings in ``_LINEAGE_FLAG_ORDER`` / ``_REMOTE_FLAG_ORDER``;
``None`` and ``False`` sentinels are omitted so the CLI owns all defaults.
"""

from __future__ import annotations

from collections.abc import Iterable
from pathlib import Path
from typing import Any

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from server.routers.summary_native import _authority_campaign_dir
from server.subprocess_runner import BoundedJSONError, console_script, run_bounded_json

router = APIRouter()

_LINEAGE_FLAG_ORDER: tuple[str, ...] = (
    "campaign_dir", "plan", "old", "name", "since", "until", "npc_root",
    "reason", "reviewer", "slug", "json",
)
_REMOTE_FLAG_ORDER: tuple[str, ...] = (
    "config", "lineage_plan", "preview_sha", "json",
)
_BOOL_FLAGS = frozenset({"json"})

_JSON_TIMEOUT = 120.0
_REMOTE_CONFIRM_TIMEOUT = 900.0


def _cli_prefix() -> list[str]:
    return [console_script("summary_native")]


def _emit_flags(order: tuple[str, ...], flags: dict[str, Any], *, label: str) -> list[str]:
    unknown = set(flags) - set(order)
    if unknown:
        raise ValueError(f"unknown {label} flag(s): {', '.join(sorted(unknown))}")
    out: list[str] = []
    for name in order:
        value = flags.get(name)
        if value is None or value is False:
            continue
        flag = "--" + name.replace("_", "-")
        if name in _BOOL_FLAGS:
            out.append(flag)
        else:
            out += [flag, str(value)]
    return out


def build_lineage_argv(command: list[str], **flags: Any) -> list[str]:
    """``[summary_native, "npc-lineage", *command, *flags]`` in deterministic flag order."""
    return [*_cli_prefix(), "npc-lineage", *command, *_emit_flags(_LINEAGE_FLAG_ORDER, flags, label="npc-lineage")]


def build_remote_publish_argv(**flags: Any) -> list[str]:
    """``[summary_native, "npc-publish", *flags]`` for remote ``--lineage-plan`` preview/confirm.

    Uses ``--config`` (never ``--campaign-dir``) to match ``pipelines/summary_native/cli.py``'s
    ``npc-publish`` parser (Principle XII).
    """
    return [*_cli_prefix(), "npc-publish", *_emit_flags(_REMOTE_FLAG_ORDER, flags, label="npc-publish")]


def _status_for(returncode: int) -> int:
    """Exit-code mapping matching ``summary_native_delta.py``."""
    return {1: 422, 2: 400, 3: 409, 4: 207, 5: 409}.get(returncode, 500)


def _root(request: Request) -> str:
    return str(_authority_campaign_dir(request))


def _config_yaml(request: Request) -> str | None:
    platform = getattr(request.app.state, "platform", None)
    cfg = getattr(platform, "config_path", None) if platform is not None else None
    if cfg is not None and Path(cfg).is_file():
        return str(cfg)
    return None


async def _run_json(argv: list[str], *, cwd: str | None = None, timeout_seconds: float = _JSON_TIMEOUT):
    try:
        return await run_bounded_json(argv, cwd=cwd, timeout_seconds=timeout_seconds)
    except BoundedJSONError as exc:
        body = exc.payload
        if not isinstance(body, dict):
            body = {"error": str(exc) or "NPC lineage command failed.", "exit_code": exc.returncode}
        return JSONResponse(status_code=_status_for(exc.returncode), content=body)


class RenamePlanBody(BaseModel):
    old: str
    name: str
    since: int
    until: int
    npc_root: str | None = None
    reason: str | None = None


class RetirePlanBody(BaseModel):
    old: str
    reason: str | None = None


class SignPlanBody(BaseModel):
    reviewer: str | None = None


class RemoteConfirmBody(BaseModel):
    preview_sha: str | None = None


@router.get("/status")
async def lineage_status(request: Request, slug: str | None = None):
    root = _root(request)
    clean_slug = slug.strip() if slug and slug.strip() else None
    argv = build_lineage_argv(["status"], campaign_dir=root, slug=clean_slug, json=True)
    return await _run_json(argv, cwd=root)


@router.post("/plans/rename")
async def create_rename_plan(request: Request, body: RenamePlanBody):
    root = _root(request)
    argv = build_lineage_argv(
        ["plan", "rename"],
        campaign_dir=root,
        old=body.old.strip(),
        name=body.name.strip(),
        since=body.since,
        until=body.until,
        npc_root=(body.npc_root.strip() or None) if body.npc_root else None,
        reason=(body.reason.strip() or None) if body.reason else None,
        json=True,
    )
    return await _run_json(argv, cwd=root)


@router.post("/plans/retire")
async def create_retire_plan(request: Request, body: RetirePlanBody):
    root = _root(request)
    argv = build_lineage_argv(
        ["plan", "retire"],
        campaign_dir=root,
        old=body.old.strip(),
        reason=(body.reason.strip() or None) if body.reason else None,
        json=True,
    )
    return await _run_json(argv, cwd=root)


@router.get("/plans/{plan_id}")
async def show_plan(request: Request, plan_id: str):
    root = _root(request)
    argv = build_lineage_argv(["show"], campaign_dir=root, plan=plan_id, json=True)
    return await _run_json(argv, cwd=root)


@router.post("/plans/{plan_id}/review")
async def review_plan(request: Request, plan_id: str):
    root = _root(request)
    argv = build_lineage_argv(["review"], campaign_dir=root, plan=plan_id, json=True)
    return await _run_json(argv, cwd=root)


@router.post("/plans/{plan_id}/sign")
async def sign_plan(request: Request, plan_id: str, body: SignPlanBody):
    if not body.reviewer or not body.reviewer.strip():
        raise HTTPException(
            status_code=400,
            detail="reviewer is required; a sign-off is recorded against a named reviewer and is never defaulted.",
        )
    root = _root(request)
    argv = build_lineage_argv(
        ["sign"], campaign_dir=root, plan=plan_id, reviewer=body.reviewer.strip(), json=True
    )
    return await _run_json(argv, cwd=root)


@router.post("/plans/{plan_id}/publish")
async def publish_local(request: Request, plan_id: str):
    root = _root(request)
    argv = build_lineage_argv(["publish"], campaign_dir=root, plan=plan_id, json=True)
    return await _run_json(argv, cwd=root)


@router.post("/plans/{plan_id}/remote/preview")
async def remote_preview(request: Request, plan_id: str):
    root = _root(request)
    argv = build_remote_publish_argv(
        config=_config_yaml(request), lineage_plan=plan_id, json=True
    )
    return await _run_json(argv, cwd=root, timeout_seconds=_JSON_TIMEOUT)


@router.post("/plans/{plan_id}/remote/confirm")
async def remote_confirm(request: Request, plan_id: str, body: RemoteConfirmBody):
    if not body.preview_sha or not body.preview_sha.strip():
        raise HTTPException(
            status_code=400,
            detail="preview_sha is required; preview the remote publication first and confirm its digest.",
        )
    root = _root(request)
    argv = build_remote_publish_argv(
        config=_config_yaml(request),
        lineage_plan=plan_id,
        preview_sha=body.preview_sha.strip(),
        json=True,
    )
    return await _run_json(argv, cwd=root, timeout_seconds=_REMOTE_CONFIRM_TIMEOUT)


class CorrectionMember(BaseModel):
    slug: str
    draft: str


class CorrectionSelection(BaseModel):
    members: list[CorrectionMember]


class CorrectionReview(CorrectionSelection):
    cause_kind: str
    cause_ref: str


def build_correction_argv(command: str, root: str, *, members: Iterable[CorrectionMember] = (),
                          **flags: Any) -> list[str]:
    order = ("cause_kind", "cause_ref", "preview_sha")
    argv = [*_cli_prefix(), "npc-correction", command, "--campaign-dir", root]
    # Use --flag=value so a typed value remains one value at the CLI boundary.
    argv.extend(f"--member={member.slug}={member.draft}" for member in members)
    unknown = set(flags) - set(order)
    if unknown:
        raise ValueError(f"unknown NPC correction flags: {sorted(unknown)}")
    argv.extend(f"--{key.replace('_', '-')}={flags[key]}" for key in order if key in flags)
    argv.append("--json")
    return argv


@router.post("/corrections/custody")
async def correction_prepare(request: Request, body: CorrectionSelection):
    root = _root(request)
    return await _run_json(build_correction_argv("custody-prepare", root, members=body.members), cwd=root)


async def _correction_review(request: Request, body: CorrectionReview, command: str):
    root = _root(request)
    return await _run_json(build_correction_argv(command, root, members=body.members,
                                                cause_kind=body.cause_kind, cause_ref=body.cause_ref), cwd=root)


@router.post("/corrections/preflight")
async def correction_preflight(request: Request, body: CorrectionReview):
    return await _correction_review(request, body, "preflight")


@router.post("/corrections/preview")
async def correction_preview(request: Request, body: CorrectionReview):
    return await _correction_review(request, body, "preview")


@router.get("/corrections/preview/{digest}")
async def correction_show(request: Request, digest: str):
    root = _root(request)
    return await _run_json(build_correction_argv("show", root, preview_sha=digest), cwd=root)


@router.post("/corrections/confirm")
async def correction_confirm(request: Request, body: RemoteConfirmBody):
    root = _root(request)
    if not body.preview_sha:
        raise HTTPException(status_code=400, detail="A correction preview digest is required.")
    return await _run_json(build_correction_argv("confirm", root, preview_sha=body.preview_sha),
                           cwd=root, timeout_seconds=_REMOTE_CONFIRM_TIMEOUT)
