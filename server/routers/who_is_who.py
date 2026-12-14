"""Thin FastAPI SSE router for who_is_who (Constitution Principles V, VI, X, XI).

Every stage shells out to ``console_script("who_is_who")`` via
``server.subprocess_runner.stream_subprocess``; backend/model/batch/effort/thinking
flags route exclusively through ``server.platform_config_service.resolve_selection``
and ``selection_cli_args``.
"""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path
from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from pipelines.who_is_who.status import inspect_run_status
from server.platform_config_service import resolve_selection, selection_cli_args
from server.subprocess_runner import console_script, stream_subprocess

router = APIRouter()

PathInput = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=4096)]
ArmLiteral = Literal["context", "question_only", "cross_chapter"]


def _clean_path(raw: str, *, field_name: str) -> str:
    if "\x00" in raw:
        raise HTTPException(422, detail=f"{field_name} contains an invalid path character")
    try:
        return str(Path(raw).expanduser().absolute())
    except (OSError, RuntimeError) as exc:
        raise HTTPException(422, detail=f"{field_name} is not a usable path") from exc


def _sse(cmd: list[str]) -> StreamingResponse:
    return StreamingResponse(
        stream_subprocess(cmd, save_run_log=False),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


class _StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class PrepareRequest(_StrictModel):
    campaign_dir: PathInput
    questions: PathInput
    run_dir: PathInput
    source: Literal["summaries", "chapters"] = "summaries"
    summaries_dir: PathInput | None = None
    known_additions: PathInput | None = None
    max_cross_hits: int = Field(default=5, ge=0)
    palace: str | None = None
    no_index: bool = False
    force: bool = False


class RunRequest(_StrictModel):
    run_dir: PathInput
    arms: list[ArmLiteral] = Field(..., min_length=1)
    chapters: list[int] = Field(..., min_length=1)
    workers: int = Field(default=4, ge=1)
    max_tokens: int = Field(default=16384, ge=1)
    backend: str | None = None
    model: str | None = None
    endpoint: str | None = None
    batch: bool = False
    claude_code_effort: str | None = None
    claude_code_thinking: bool | None = None
    codex_reasoning_effort: str | None = None
    agy_effort: str | None = None
    force: bool = False


class EvaluateRequest(_StrictModel):
    run_dir: PathInput


class CardsRequest(_StrictModel):
    run_dir: PathInput
    out_dir: PathInput | None = None
    arm: Literal["cross_chapter", "context"] | None = None
    review_id: str | None = None
    include_distinct: bool = False
    include_ambiguous: bool = False
    build_bundle: bool = False
    review_pages_dir: PathInput | None = None
    force: bool = False


class RecordRequest(_StrictModel):
    campaign_dir: PathInput
    decisions: PathInput
    map_path: PathInput
    dry_run: bool = False
    force: bool = False


@router.get("/status")
def get_who_is_who_status(
    run_dir: str = Query(..., min_length=1),
    campaign_dir: str | None = Query(default=None),
):
    safe_run = _clean_path(run_dir, field_name="run_dir")
    safe_camp = _clean_path(campaign_dir, field_name="campaign_dir") if campaign_dir else None
    return inspect_run_status(run_dir=safe_run, campaign_dir=safe_camp)


def _build_prepare_cmd(body: PrepareRequest) -> list[str]:
    cmd = [
        console_script("who_is_who"),
        "prepare",
        "--campaign-dir",
        _clean_path(body.campaign_dir, field_name="campaign_dir"),
        "--questions",
        _clean_path(body.questions, field_name="questions"),
        "--run",
        _clean_path(body.run_dir, field_name="run_dir"),
        "--source",
        body.source,
        "--max-cross-hits",
        str(body.max_cross_hits),
    ]
    if body.summaries_dir:
        cmd += ["--summaries-dir", _clean_path(body.summaries_dir, field_name="summaries_dir")]
    if body.known_additions:
        cmd += ["--known-additions", _clean_path(body.known_additions, field_name="known_additions")]
    if body.palace:
        cmd += ["--palace", body.palace]
    if body.no_index:
        cmd.append("--no-index")
    if body.force:
        cmd.append("--force")
    cmd.append("--json")
    return cmd


def _build_run_cmd(request: Request, body: RunRequest) -> list[str]:
    if any(ch < 1 for ch in body.chapters):
        raise HTTPException(422, detail="chapters must contain positive integers")
    resolved = resolve_selection(
        request,
        request_model=body.model,
        request_backend=body.backend,
        request_batch=True if body.batch else None,
        request_codex_reasoning_effort=body.codex_reasoning_effort,
        request_claude_code_effort=body.claude_code_effort,
        request_claude_code_thinking=body.claude_code_thinking,
        request_agy_effort=body.agy_effort,
        service_name="who_is_who",
    )
    if body.endpoint:
        resolved = replace(resolved, endpoint=body.endpoint)

    cmd = [
        console_script("who_is_who"),
        "run",
        "--run",
        _clean_path(body.run_dir, field_name="run_dir"),
    ]
    for arm in body.arms:
        cmd += ["--arm", arm]
    cmd += ["--chapters", *(str(ch) for ch in body.chapters)]
    cmd += ["--workers", str(body.workers), "--max-tokens", str(body.max_tokens)]
    cmd += selection_cli_args(resolved)
    if body.force:
        cmd.append("--force")
    cmd.append("--json")
    return cmd


def _build_evaluate_cmd(body: EvaluateRequest) -> list[str]:
    return [
        console_script("who_is_who"),
        "evaluate",
        "--run",
        _clean_path(body.run_dir, field_name="run_dir"),
        "--json",
    ]


def _build_cards_cmd(body: CardsRequest) -> list[str]:
    cmd = [
        console_script("who_is_who"),
        "cards",
        "--run",
        _clean_path(body.run_dir, field_name="run_dir"),
    ]
    if body.out_dir:
        cmd += ["--out", _clean_path(body.out_dir, field_name="out_dir")]
    if body.arm:
        cmd += ["--arm", body.arm]
    if body.review_id:
        cmd += ["--review-id", body.review_id]
    if body.include_distinct:
        cmd.append("--include-distinct")
    if body.include_ambiguous:
        cmd.append("--include-ambiguous")
    if body.build_bundle:
        cmd.append("--build-bundle")
    if body.review_pages_dir:
        cmd += [
            "--review-pages-dir",
            _clean_path(body.review_pages_dir, field_name="review_pages_dir"),
        ]
    if body.force:
        cmd.append("--force")
    cmd.append("--json")
    return cmd


def _build_record_cmd(body: RecordRequest) -> list[str]:
    cmd = [
        console_script("who_is_who"),
        "record",
        "--campaign-dir",
        _clean_path(body.campaign_dir, field_name="campaign_dir"),
        "--decisions",
        _clean_path(body.decisions, field_name="decisions"),
        "--map",
        _clean_path(body.map_path, field_name="map_path"),
    ]
    if body.dry_run:
        cmd.append("--dry-run")
    if body.force:
        cmd.append("--force")
    cmd.append("--json")
    return cmd


@router.post("/prepare")
async def run_prepare_route(body: PrepareRequest):
    return _sse(_build_prepare_cmd(body))


@router.post("/run")
async def run_arms_route(request: Request, body: RunRequest):
    return _sse(_build_run_cmd(request, body))


@router.post("/evaluate")
async def run_evaluate_route(body: EvaluateRequest):
    return _sse(_build_evaluate_cmd(body))


@router.post("/cards")
async def run_cards_route(body: CardsRequest):
    return _sse(_build_cards_cmd(body))


@router.post("/record")
async def run_record_route(body: RecordRequest):
    return _sse(_build_record_cmd(body))
