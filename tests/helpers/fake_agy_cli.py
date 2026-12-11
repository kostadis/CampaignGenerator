"""Process-backed fake ``agy`` executable for adapter contract tests.

Mocking ``subprocess.run`` cannot prove the child receives the isolated cwd,
sanitized environment, session-only deny-all ``--settings`` file, JSON schema
file, stdin transcript, and exact command line.  ``FakeAgyCli`` installs a
tiny Python executable in a temporary directory and records those values as
JSON lines (including the live contents of ephemeral ``--settings`` and
``--json-schema`` files before the parent removes its temp directory) while
emitting a realistic ``agy --output-format json`` envelope.
"""

from __future__ import annotations

import json
import stat
import tempfile
import textwrap
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, Iterable, List, Mapping, Optional, Sequence, Union


_SCRIPT = textwrap.dedent(
    r"""
    #!/usr/bin/env python3
    import json
    import os
    from pathlib import Path
    import sys
    import time

    config_path = Path(
        os.environ.get("CG_FAKE_AGY_CONFIG", __CG_FAKE_CONFIG_PATH__)
    )
    config = json.loads(config_path.read_text(encoding="utf-8"))
    record_path = Path(config["record_path"])
    index_path = Path(config["index_path"])
    try:
        index = int(index_path.read_text(encoding="utf-8"))
    except (FileNotFoundError, ValueError):
        index = 0
    index_path.write_text(str(index + 1), encoding="utf-8")

    args = sys.argv[1:]
    stdin = sys.stdin.read()

    def _flag_value(flag: str):
        if flag in args:
            pos = args.index(flag) + 1
            if pos < len(args):
                return args[pos]
        return None

    settings_path = _flag_value("--settings")
    settings_content = None
    if settings_path is not None:
        try:
            settings_content = json.loads(Path(settings_path).read_text(encoding="utf-8"))
        except Exception as exc:
            settings_content = {"_read_error": str(exc)}

    schema_path = _flag_value("--json-schema")
    schema_content = None
    if schema_path is not None:
        try:
            schema_content = json.loads(Path(schema_path).read_text(encoding="utf-8"))
        except Exception as exc:
            schema_content = {"_read_error": str(exc)}

    responses = config.get("responses") or [{}]
    response = responses[min(index, len(responses) - 1)]
    if not isinstance(response, dict):
        response = {"text": str(response)}

    record = {
        "argv": args,
        "cwd": os.getcwd(),
        "stdin": stdin,
        "env": dict(os.environ),
        "settings_path": settings_path,
        "settings": settings_content,
        "schema_path": schema_path,
        "schema": schema_content,
        "structured": "--json-schema" in args,
        "response_index": index,
    }
    with record_path.open("a", encoding="utf-8") as stream:
        stream.write(json.dumps(record, ensure_ascii=False) + "\n")

    delay = response.get("delay_seconds", config.get("delay_seconds", 0))
    if delay:
        time.sleep(float(delay))

    if "raw_stdout" in response:
        stdout = str(response["raw_stdout"])
    elif "envelope" in response:
        stdout = json.dumps(response["envelope"], ensure_ascii=False)
    else:
        envelope = {
            "conversation_id": response.get("conversation_id", f"fake-conv-{index}"),
            "status": response.get("status", "SUCCESS"),
            "duration_seconds": response.get("duration_seconds", 0.25),
            "num_turns": response.get("num_turns", 1),
        }
        if "usage" in response:
            envelope["usage"] = response["usage"]
        else:
            envelope["usage"] = {
                "input_tokens": 120,
                "output_tokens": 45,
                "thinking_tokens": 0,
                "cache_read_tokens": 0,
                "total_tokens": 165,
            }
        if "error" in response:
            envelope["error"] = response["error"]
        if "finished_reason" in response:
            envelope["finished_reason"] = response["finished_reason"]
        if "structured_output" in response:
            envelope["structured_output"] = response["structured_output"]
            if response.get("include_response_json", True):
                envelope["response"] = json.dumps(
                    response["structured_output"], ensure_ascii=False
                )
        elif "tool_calls" in response or "payload" in response:
            payload = response.get("payload")
            if payload is None:
                payload = {
                    "text": response.get("text", ""),
                    "tool_calls": response.get("tool_calls", []),
                }
            if response.get("emit_structured_output", True):
                envelope["structured_output"] = payload
            envelope["response"] = json.dumps(payload, ensure_ascii=False)
        else:
            envelope["response"] = str(response.get("text", ""))
        stdout = json.dumps(envelope, ensure_ascii=False)

    stderr = response.get("stderr", config.get("stderr", ""))
    if stdout:
        sys.stdout.write(stdout)
    if stderr:
        sys.stderr.write(str(stderr))
    sys.exit(int(response.get("returncode", config.get("returncode", 0))))
    """
).lstrip()


@dataclass(frozen=True)
class AgyInvocation:
    """One invocation captured from the fake ``agy`` child process."""

    argv: List[str]
    cwd: Path
    stdin: str
    env: Dict[str, str]
    settings_path: Optional[Path]
    settings: Optional[Dict[str, Any]]
    schema_path: Optional[Path]
    schema: Optional[Dict[str, Any]]
    structured: bool
    response_index: int

    @property
    def command(self) -> List[str]:
        return self.argv

    def flag_value(self, flag: str) -> Optional[str]:
        if flag in self.argv:
            pos = self.argv.index(flag) + 1
            if pos < len(self.argv):
                return self.argv[pos]
        return None


Response = Union[str, Mapping[str, Any]]


class FakeAgyCli:
    """Create and manage an executable fake ``agy`` command."""

    def __init__(
        self,
        root: Optional[Path] = None,
        *,
        response: Optional[Response] = None,
        responses: Optional[Iterable[Response]] = None,
        returncode: int = 0,
        stderr: str = "",
        delay_seconds: float = 0.0,
    ) -> None:
        self._owns_root = root is None
        self.root = (
            Path(tempfile.mkdtemp(prefix="cg_fake_agy_"))
            if root is None
            else Path(root)
        )
        self.bin_dir = self.root / "fake_agy_bin"
        self.bin_dir.mkdir(parents=True, exist_ok=True)
        self.executable = self.bin_dir / "agy"
        self.config_path = self.root / "fake_agy_config.json"
        self.record_path = self.root / "fake_agy_records.jsonl"
        self.index_path = self.root / "fake_agy_index.txt"
        self._returncode = returncode
        self._stderr = stderr
        self._delay_seconds = delay_seconds
        self._write_executable()
        if responses is not None:
            initial = list(responses)
        elif response is not None:
            initial = [response]
        else:
            initial = [self.direct("fake agy response")]
        self.set_responses(initial)

    def _write_executable(self) -> None:
        script = _SCRIPT.replace(
            "__CG_FAKE_CONFIG_PATH__", json.dumps(str(self.config_path))
        )
        self.executable.write_text(script, encoding="utf-8")
        self.executable.chmod(
            self.executable.stat().st_mode
            | stat.S_IXUSR
            | stat.S_IXGRP
            | stat.S_IXOTH
        )

    @staticmethod
    def direct(
        text: str,
        *,
        status: str = "SUCCESS",
        returncode: int = 0,
        stderr: str = "",
        usage: Optional[Dict[str, Any]] = None,
        error: Optional[str] = None,
        finished_reason: Optional[str] = None,
        delay_seconds: float = 0.0,
    ) -> Dict[str, Any]:
        item: Dict[str, Any] = {
            "text": text,
            "status": status,
            "returncode": returncode,
            "stderr": stderr,
            "delay_seconds": delay_seconds,
        }
        if usage is not None:
            item["usage"] = usage
        if error is not None:
            item["error"] = error
        if finished_reason is not None:
            item["finished_reason"] = finished_reason
        return item

    @staticmethod
    def structured(
        text: str = "",
        *,
        tool_calls: Sequence[Mapping[str, Any]] = (),
        payload: Optional[Mapping[str, Any]] = None,
        emit_structured_output: bool = True,
        returncode: int = 0,
        stderr: str = "",
        usage: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        item: Dict[str, Any] = {
            "text": text,
            "tool_calls": [dict(c) for c in tool_calls],
            "emit_structured_output": emit_structured_output,
            "returncode": returncode,
            "stderr": stderr,
        }
        if payload is not None:
            item["payload"] = dict(payload)
        if usage is not None:
            item["usage"] = usage
        return item

    def set_responses(self, responses: Iterable[Response]) -> None:
        normalized: List[Dict[str, Any]] = []
        for r in responses:
            if isinstance(r, str):
                normalized.append({"text": r})
            else:
                normalized.append(dict(r))
        config = {
            "record_path": str(self.record_path),
            "index_path": str(self.index_path),
            "responses": normalized,
            "returncode": self._returncode,
            "stderr": self._stderr,
            "delay_seconds": self._delay_seconds,
        }
        self.config_path.write_text(
            json.dumps(config, ensure_ascii=False), encoding="utf-8"
        )

    def install(self, monkeypatch) -> "FakeAgyCli":
        monkeypatch.setenv("CG_AGY_BIN", str(self.executable))
        return self

    @property
    def calls(self) -> List[AgyInvocation]:
        if not self.record_path.exists():
            return []
        result: List[AgyInvocation] = []
        for line in self.record_path.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            raw = json.loads(line)
            result.append(
                AgyInvocation(
                    argv=list(raw["argv"]),
                    cwd=Path(raw["cwd"]),
                    stdin=raw["stdin"],
                    env=dict(raw["env"]),
                    settings_path=(
                        Path(raw["settings_path"])
                        if raw["settings_path"] is not None
                        else None
                    ),
                    settings=raw["settings"],
                    schema_path=(
                        Path(raw["schema_path"])
                        if raw["schema_path"] is not None
                        else None
                    ),
                    schema=raw["schema"],
                    structured=bool(raw["structured"]),
                    response_index=int(raw["response_index"]),
                )
            )
        return result

    @property
    def last_call(self) -> Optional[AgyInvocation]:
        recorded = self.calls
        return recorded[-1] if recorded else None

    @property
    def call_count(self) -> int:
        return len(self.calls)
