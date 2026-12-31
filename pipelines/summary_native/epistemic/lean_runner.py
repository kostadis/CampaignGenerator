"""Single seam for Lean 4 / `lake` toolchain resolution, kernel builds, and diagnostics."""

from __future__ import annotations

from collections.abc import Sequence
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile

from pipelines.summary_native.epistemic.errors import (
    EPISTEMIC_KERNEL_FAILED,
    EPISTEMIC_TOOLCHAIN_MISSING,
    EXIT_USAGE,
    EXIT_VIOLATION,
    EpistemicError,
)
from pipelines.summary_native.epistemic.models import ViolationReport, VocabManifest

LAKE_ENV_VAR = "EPISTEMIC_LAKE_BIN"
VIOLATIONS_SENTINEL = "EPISTEMIC_VIOLATIONS_JSON:"
_FORBIDDEN_LEAN_TOKEN_RE = re.compile(
    r"\b(?:sorry|admit|axiom|unsafe|implemented_by|extern)\b"
)


def _is_executable(path: Path) -> bool:
    return path.is_file() and os.access(path, os.X_OK)


def resolve_lake_binary() -> Path:
    """Resolve the `lake` executable via `EPISTEMIC_LAKE_BIN` -> `PATH` -> `~/.elan/bin/lake`."""
    override = os.environ.get(LAKE_ENV_VAR)
    if override is not None and override.strip() != "":
        candidate = Path(override.strip()).expanduser()
        if "/" not in override and "\\" not in override:
            found = shutil.which(override.strip())
            if found:
                return Path(found).resolve()
        elif _is_executable(candidate):
            return candidate.resolve()
        raise EpistemicError(
            EPISTEMIC_TOOLCHAIN_MISSING,
            f"Lean 4 'lake' binary configured via {LAKE_ENV_VAR}={override!r} was not found or is not executable. "
            "Install Lean 4 (leanprover/lean4:v4.37.1) via elan: "
            "curl https://elan.lean-lang.org/elan-init.sh -sSf | sh",
            exit_code=EXIT_USAGE,
            details={"env_var": LAKE_ENV_VAR, "configured_path": override},
        )

    which_lake = shutil.which("lake")
    if which_lake:
        return Path(which_lake).resolve()

    elan_lake = Path.home() / ".elan" / "bin" / "lake"
    if _is_executable(elan_lake):
        return elan_lake.resolve()

    raise EpistemicError(
        EPISTEMIC_TOOLCHAIN_MISSING,
        "Lean 4 'lake' toolchain not found on PATH or ~/.elan/bin/lake. "
        "Install Lean 4 (leanprover/lean4:v4.37.1) via elan: "
        "curl https://elan.lean-lang.org/elan-init.sh -sSf | sh",
        exit_code=EXIT_USAGE,
        details={"checked": ["PATH", str(elan_lake)]},
    )


def _lake_env(lake_bin: Path) -> dict[str, str]:
    env = dict(os.environ)
    bin_dir = str(lake_bin.parent)
    existing_path = env.get("PATH", "")
    env["PATH"] = f"{bin_dir}{os.pathsep}{existing_path}" if existing_path else bin_dir
    return env


def _is_ident_start(ch: str) -> bool:
    return ch.isalpha() or ch == "_"


def _is_ident_continue(ch: str) -> bool:
    return ch.isalnum() or ch == "_" or ch == "'"


def strip_lean_comments_and_strings(source: str, *, source_label: str = "<lean>") -> str:
    """Character-level Lean 4 lexical stripper removing comments and string/char literal contents.

    - Consumes double-quoted string literals `"..."` (honoring `\\.` escapes) and replaces
      string interiors with `""` so `"I'm sorry"`, `"--"`, or `"/-"` inside strings never
      triggers false keyword hits or corrupts comment stripping.
    - Consumes identifiers (including trailing primes like `st'` or `k'`) and character
      literals like `'"'` or `'\\\\'` so quotes inside character literals do not open strings.
    - Tracks nested `/- ... -/` block-comment depth, raising `EPISTEMIC_KERNEL_FAILED` if unclosed.
    - Strips `-- ... \\n` line comments outside string literals.
    """
    n = len(source)
    i = 0
    block_depth = 0
    out: list[str] = []

    while i < n:
        ch = source[i]

        if block_depth > 0:
            if ch == "/" and i + 1 < n and source[i + 1] == "-":
                block_depth += 1
                out.append("  ")
                i += 2
            elif ch == "-" and i + 1 < n and source[i + 1] == "/":
                block_depth -= 1
                out.append("  ")
                i += 2
            else:
                out.append("\n" if ch == "\n" else " ")
                i += 1
            continue

        # Normal code context (block_depth == 0)
        if ch == "/" and i + 1 < n and source[i + 1] == "-":
            block_depth = 1
            out.append("  ")
            i += 2
            continue

        if ch == "-" and i + 1 < n and source[i + 1] == "-":
            out.append("  ")
            i += 2
            while i < n and source[i] != "\n":
                i += 1
            continue

        if ch == '"':
            out.append('"')
            i += 1
            closed = False
            while i < n:
                sc = source[i]
                if sc == "\\":
                    if i + 1 >= n:
                        break
                    i += 2
                elif sc == '"':
                    out.append('"')
                    i += 1
                    closed = True
                    break
                else:
                    if sc == "\n":
                        out.append("\n")
                    i += 1
            if not closed:
                raise EpistemicError(
                    EPISTEMIC_KERNEL_FAILED,
                    f"Unterminated string literal in Lean module {source_label}",
                    exit_code=EXIT_VIOLATION,
                    details={"file": source_label},
                )
            continue

        if _is_ident_start(ch):
            start = i
            i += 1
            while i < n and _is_ident_continue(source[i]):
                i += 1
            out.append(source[start:i])
            continue

        if ch == "'":
            # Lean 4 character literal at token start (e.g., '"', '\\', '\n', '\x20', '\u0020').
            if i + 1 < n and source[i + 1] == "\\":
                j = i + 2
                while j < n and source[j] not in {"'", "\n"}:
                    j += 1
                if j < n and source[j] == "'":
                    out.append("''")
                    i = j + 1
                    continue
            elif i + 2 < n and source[i + 1] != "\n" and source[i + 2] == "'":
                out.append("''")
                i += 3
                continue

        out.append(ch)
        i += 1

    if block_depth != 0:
        raise EpistemicError(
            EPISTEMIC_KERNEL_FAILED,
            f"Unclosed '/-' block comment in Lean module {source_label}",
            exit_code=EXIT_VIOLATION,
            details={"file": source_label, "unclosed_depth": block_depth},
        )

    return "".join(out)


# Backwards-compatible alias used by tests.
strip_lean_comments = strip_lean_comments_and_strings


def verify_no_sorrys(lean_dir: Path) -> None:
    """Reject any `.lean` module under `lean_dir` containing forbidden bypass keywords."""
    lean_files = sorted(
        p for p in Path(lean_dir).rglob("*.lean")
        if ".lake" not in p.parts
    )
    offenders: list[dict[str, object]] = []
    for path in lean_files:
        rel = path.relative_to(lean_dir).as_posix()
        try:
            raw_source = path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError) as exc:
            raise EpistemicError(
                EPISTEMIC_KERNEL_FAILED,
                f"Unreadable Lean module {rel}: {exc}",
                exit_code=EXIT_VIOLATION,
                details={"file": rel},
            ) from exc
        cleaned = strip_lean_comments_and_strings(raw_source, source_label=rel)
        found = sorted(set(_FORBIDDEN_LEAN_TOKEN_RE.findall(cleaned)))
        if found:
            offenders.append({"file": rel, "tokens": found})
    if offenders:
        desc = ", ".join(f"{item['file']} ({'/'.join(item['tokens'])})" for item in offenders)
        raise EpistemicError(
            EPISTEMIC_KERNEL_FAILED,
            f"Lean module(s) contain forbidden proof/escape token(s): {desc}",
            exit_code=EXIT_VIOLATION,
            details={
                "files_with_sorry": [item["file"] for item in offenders],
                "forbidden_tokens": offenders,
            },
        )


def run_lake_build(
    lean_dir: Path,
    target: str | Sequence[str] = "Epistemic",
    *,
    timeout: float = 120.0,
) -> subprocess.CompletedProcess[str]:
    """Compile and kernel-check `target` (or multiple targets) inside `lean_dir` via `lake build`."""
    lake_bin = resolve_lake_binary()
    verify_no_sorrys(lean_dir)
    targets = [target] if isinstance(target, str) else list(target)
    target_label = " ".join(targets)
    try:
        proc = subprocess.run(
            [str(lake_bin), "build", *targets],
            cwd=lean_dir,
            env=_lake_env(lake_bin),
            capture_output=True,
            text=True,
            check=False,
            timeout=timeout,
        )
    except subprocess.TimeoutExpired as exc:
        raise EpistemicError(
            EPISTEMIC_KERNEL_FAILED,
            f"`lake build {target_label}` timed out after {timeout:.1f}s",
            exit_code=EXIT_VIOLATION,
            details={"target": target_label, "timeout_seconds": timeout},
        ) from exc

    combined = f"{proc.stdout}\n{proc.stderr}"
    if proc.returncode != 0 or "declaration uses 'sorry'" in combined:
        raise EpistemicError(
            EPISTEMIC_KERNEL_FAILED,
            f"Lean 4 kernel verification failed during `lake build {target_label}`:\n{combined.strip()}",
            exit_code=EXIT_VIOLATION,
            details={
                "target": target_label,
                "returncode": proc.returncode,
                "stdout": proc.stdout,
                "stderr": proc.stderr,
            },
        )
    return proc


def _format_violation(raw: dict[str, object], vocab: VocabManifest | None) -> ViolationReport:
    kind = str(raw.get("kind", "unknown"))
    chapter = int(raw.get("chapter", 0))
    scene = str(raw.get("scene", ""))

    def resolve_actor(val: object) -> str | None:
        if val is None:
            return None
        s = str(val)
        return vocab.actor_by_ctor(s) if vocab is not None else s.rsplit(".", 1)[-1]

    def resolve_secret(val: object) -> str | None:
        if val is None:
            return None
        s = str(val)
        return vocab.secret_by_ctor(s) if vocab is not None else s.rsplit(".", 1)[-1]

    actor = resolve_actor(raw.get("actor"))
    target = resolve_actor(raw.get("target"))
    speaker = resolve_actor(raw.get("speaker"))
    corpse = resolve_actor(raw.get("corpse"))
    secret = resolve_secret(raw.get("secret"))

    if kind == "deadCannotAct":
        msg = f"[ch{chapter:03d} {scene}] {actor} cannot act while dead."
    elif kind == "alreadyDead":
        msg = f"[ch{chapter:03d} {scene}] {target} is already dead."
    elif kind == "notDeadForSpeakWithDead":
        msg = f"[ch{chapter:03d} {scene}] speakWithDead target {corpse} is not dead."
    elif kind == "directDiscoveryForbidden":
        msg = f"[ch{chapter:03d} {scene}] {actor} cannot directly discover secret '{secret}' (allow_direct_discovery is false)."
    elif kind == "speakerDoesNotKnow":
        msg = f"[ch{chapter:03d} {scene}] {speaker} does not know secret '{secret}'."
    else:
        msg = f"[ch{chapter:03d} {scene}] Epistemic rule violation: {kind}."

    return ViolationReport(
        kind=kind,
        chapter=chapter,
        scene=scene,
        message=msg,
        actor=actor,
        target=target,
        speaker=speaker,
        corpse=corpse,
        secret=secret,
    )


def eval_violations(
    lean_dir: Path,
    *,
    imports: Sequence[str] = ("Epistemic.Rules",),
    events_expr: str = "[]",
    vocab: VocabManifest | None = None,
    timeout: float = 60.0,
) -> list[ViolationReport]:
    """Run non-short-circuiting `collectViolations` via `lake env lean` and parse all violations."""
    lake_bin = resolve_lake_binary()
    import_block = "\n".join(f"import {mod}" for mod in dict.fromkeys(["Epistemic.Rules", *imports]))
    eval_script = (
        f"{import_block}\n"
        f'#eval IO.println ("{VIOLATIONS_SENTINEL}" ++ Epistemic.violationsToJson '
        f"(Epistemic.collectViolations Epistemic.initialState ({events_expr})).1)\n"
    )
    with tempfile.TemporaryDirectory(prefix="epistemic_eval_") as tmp_dir:
        eval_file = Path(tmp_dir) / "EvalViolations.lean"
        eval_file.write_text(eval_script, encoding="utf-8")
        try:
            proc = subprocess.run(
                [str(lake_bin), "env", "lean", str(eval_file)],
                cwd=lean_dir,
                env=_lake_env(lake_bin),
                capture_output=True,
                text=True,
                check=False,
                timeout=timeout,
            )
        except subprocess.TimeoutExpired as exc:
            raise EpistemicError(
                EPISTEMIC_KERNEL_FAILED,
                f"Lean diagnostic evaluation timed out after {timeout:.1f}s",
                exit_code=EXIT_VIOLATION,
                details={"timeout_seconds": timeout},
            ) from exc

    if proc.returncode != 0:
        raise EpistemicError(
            EPISTEMIC_KERNEL_FAILED,
            f"Lean diagnostic evaluation failed:\n{(proc.stdout + proc.stderr).strip()}",
            exit_code=EXIT_VIOLATION,
            details={"returncode": proc.returncode, "stdout": proc.stdout, "stderr": proc.stderr},
        )

    sentinel_lines = [
        line[len(VIOLATIONS_SENTINEL):].strip()
        for line in proc.stdout.splitlines()
        if line.startswith(VIOLATIONS_SENTINEL)
    ]
    if len(sentinel_lines) != 1:
        raise EpistemicError(
            EPISTEMIC_KERNEL_FAILED,
            f"Expected sentinel-prefixed violation payload from Lean, got: {proc.stdout!r}",
            exit_code=EXIT_VIOLATION,
            details={"stdout": proc.stdout},
        )

    raw_json = sentinel_lines[0]
    try:
        parsed = json.loads(raw_json)
    except ValueError as exc:
        raise EpistemicError(
            EPISTEMIC_KERNEL_FAILED,
            f"Could not parse Lean violation output: {raw_json!r}",
            exit_code=EXIT_VIOLATION,
            details={"stdout": proc.stdout},
        ) from exc
    if not isinstance(parsed, list):
        raise EpistemicError(
            EPISTEMIC_KERNEL_FAILED,
            f"Expected JSON list of violations from Lean, got {type(parsed).__name__}",
            exit_code=EXIT_VIOLATION,
        )
    return [_format_violation(item, vocab) for item in parsed if isinstance(item, dict)]
