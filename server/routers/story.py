"""Web invocation of the story migration CLI."""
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


@router.post("/run")
async def run_story_migration(
    request: Annotated[
        PreviewRequest | PrepareRequest | RebuildRequest | RehearseRequest,
        Body(discriminator="operation"),
    ],
):
    command = [console_script("story_migration"), request.operation]
    for flag, path in request.model_dump(exclude={"operation"}, exclude_none=True).items():
        if "\x00" in path:
            raise HTTPException(422, detail=f"{flag} contains an invalid path character")
        try:
            absolute = Path(path).expanduser().absolute()
        except (OSError, RuntimeError) as exc:
            raise HTTPException(422, detail=f"{flag} is not a usable path") from exc
        command += [f"--{flag.replace('_', '-')}", str(absolute)]
    command.append("--json")
    return StreamingResponse(
        stream_subprocess(command, save_run_log=False),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )
