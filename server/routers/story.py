"""Web invocation of the story migration and decision CLIs."""
from pathlib import Path
from typing import Annotated, Literal

from fastapi import APIRouter, Body, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, ConfigDict, StringConstraints

from server.subprocess_runner import console_script, stream_subprocess

router = APIRouter()
PathInput = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=4096)]


class OperationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")


class PreviewRequest(OperationRequest):
    operation: Literal["preview"]
    campaign_dir: PathInput
    selection: PathInput
    output: PathInput


class PrepareRequest(OperationRequest):
    operation: Literal["prepare"]
    campaign_dir: PathInput
    preview: PathInput
    output: PathInput
    dispositions: PathInput | None = None


class RebuildRequest(OperationRequest):
    operation: Literal["rebuild"]
    snapshot: PathInput
    output: PathInput


class RehearseRequest(OperationRequest):
    operation: Literal["rehearse"]
    sandbox_dir: PathInput
    snapshot: PathInput


class DecisionRequest(OperationRequest):
    campaign_dir: PathInput


class InitializeDecisionRequest(DecisionRequest):
    operation: Literal["init"]
    snapshot: PathInput
    reviewed_bundle: PathInput | None = None


class PreviewDecisionRequest(DecisionRequest):
    operation: Literal["preview"]
    proposal: PathInput
    output: PathInput


class VerdictDecisionRequest(DecisionRequest):
    operation: Literal["verdict"]
    preview: PathInput
    verdict: PathInput | None = None


class ApplyDecisionRequest(DecisionRequest):
    operation: Literal["apply"]
    preview: PathInput
    verdict: PathInput


class DecisionViewRequest(DecisionRequest):
    operation: Literal["rebuild", "status"]
    output: PathInput


class AnsweredDecisionRequest(DecisionRequest):
    operation: Literal["answered"]
    move_id: Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9][A-Za-z0-9_.-]*$", max_length=128)]
    prep_date: Annotated[str, StringConstraints(pattern=r"^\d{4}-\d{2}-\d{2}$")]


def _run_story_command(
    script: str, operation: str, fields: dict[str, str], *, literal_fields: tuple[str, ...] = ()
) -> StreamingResponse:
    command = [console_script(script), operation]
    for flag, value in fields.items():
        if "\x00" in value:
            raise HTTPException(422, detail=f"{flag} contains an invalid path character")
        if flag not in literal_fields:
            try:
                value = str(Path(value).expanduser().absolute())
            except (OSError, RuntimeError) as exc:
                raise HTTPException(422, detail=f"{flag} is not a usable path") from exc
        command += [f"--{flag.replace('_', '-')}", value]
    command.append("--json")
    return StreamingResponse(
        stream_subprocess(command, save_run_log=False),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@router.post("/run")
async def run_story_migration(
    request: Annotated[
        PreviewRequest | PrepareRequest | RebuildRequest | RehearseRequest,
        Body(discriminator="operation"),
    ],
):
    return _run_story_command(
        "story_migration",
        request.operation,
        request.model_dump(exclude={"operation"}, exclude_none=True),
    )


@router.post("/decisions/run")
async def run_story_decision(
    request: Annotated[
        InitializeDecisionRequest
        | PreviewDecisionRequest
        | VerdictDecisionRequest
        | ApplyDecisionRequest
        | DecisionViewRequest
        | AnsweredDecisionRequest,
        Body(discriminator="operation"),
    ],
):
    return _run_story_command(
        "story_decision",
        request.operation,
        request.model_dump(exclude={"operation"}, exclude_none=True),
        literal_fields=("move_id", "prep_date"),
    )
