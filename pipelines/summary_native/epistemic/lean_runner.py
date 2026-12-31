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
from pipelines.summary_native.epistemic.lean_assets import (
    LAKEFILE_TOML,
    LEAN_TOOLCHAIN,
    RULES_LEAN,
)
from pipelines.summary_native.epistemic.models import (
    ChapterRecord,
    DeceptionSnapshot,
    KnowEntry,
    PreChapterState,
    ViolationReport,
    VocabManifest,
)
from pipelines.summary_native.epistemic.transpile import render_chapter_lean
from pipelines.summary_native.epistemic.vocab import render_schema_lean

LAKE_ENV_VAR = "EPISTEMIC_LAKE_BIN"
VIOLATIONS_SENTINEL = "EPISTEMIC_VIOLATIONS_JSON:"
STATE_SENTINEL = "EPISTEMIC_STATE_JSON:"
SNAPSHOT_SENTINEL = "EPISTEMIC_SNAPSHOT_JSON:"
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


_SAFE_LEAN_JSON_HELPERS = r"""
namespace EpistemicEvalJson
open Epistemic

def hexDigit (n : Nat) : Char :=
  if n < 10 then Char.ofNat ('0'.toNat + n)
  else Char.ofNat ('a'.toNat + (n - 10))

def uEscape4 (code : Nat) : String :=
  let d3 := hexDigit ((code / 4096) % 16)
  let d2 := hexDigit ((code / 256) % 16)
  let d1 := hexDigit ((code / 16) % 16)
  let d0 := hexDigit (code % 16)
  (((("\\u".push d3).push d2).push d1).push d0)

def safeEscapeStr (s : String) : String :=
  s.foldl (fun acc c =>
    let code := c.toNat
    if c == '"' then acc ++ "\\\""
    else if c == '\\' then acc ++ "\\\\"
    else if c == '\n' then acc ++ "\\n"
    else if c == '\r' then acc ++ "\\r"
    else if c == '\t' then acc ++ "\\t"
    else if code < 0x20 || code == 0x85 || code == 0x2028 || code == 0x2029 then
      acc ++ uEscape4 code
    else acc.push c
  ) ""

def safeQ (s : String) : String := "\"" ++ safeEscapeStr s ++ "\""

def safeViolationToJson (v : Violation) : String :=
  match v with
  | .deadCannotAct who ch sc =>
      "{\"kind\":\"deadCannotAct\",\"chapter\":" ++ toString ch ++ ",\"scene\":" ++ safeQ sc ++ ",\"actor\":" ++ safeQ (reprStr who) ++ "}"
  | .alreadyDead target ch sc =>
      "{\"kind\":\"alreadyDead\",\"chapter\":" ++ toString ch ++ ",\"scene\":" ++ safeQ sc ++ ",\"target\":" ++ safeQ (reprStr target) ++ "}"
  | .notDeadForSpeakWithDead corpse ch sc =>
      "{\"kind\":\"notDeadForSpeakWithDead\",\"chapter\":" ++ toString ch ++ ",\"scene\":" ++ safeQ sc ++ ",\"corpse\":" ++ safeQ (reprStr corpse) ++ "}"
  | .directDiscoveryForbidden who secret ch sc =>
      "{\"kind\":\"directDiscoveryForbidden\",\"chapter\":" ++ toString ch ++ ",\"scene\":" ++ safeQ sc ++ ",\"actor\":" ++ safeQ (reprStr who) ++ ",\"secret\":" ++ safeQ (reprStr secret) ++ "}"
  | .speakerDoesNotKnow speaker secret ch sc =>
      "{\"kind\":\"speakerDoesNotKnow\",\"chapter\":" ++ toString ch ++ ",\"scene\":" ++ safeQ sc ++ ",\"speaker\":" ++ safeQ (reprStr speaker) ++ ",\"secret\":" ++ safeQ (reprStr secret) ++ "}"

def safeViolationsToJson (vs : List Violation) : String :=
  "[" ++ String.intercalate "," (vs.map safeViolationToJson) ++ "]"

def knowViaToJson (v : KnowVia) : String :=
  match v with
  | .initial => "{\"kind\":\"initial\"}"
  | .direct => "{\"kind\":\"direct\"}"
  | .revealedBy speaker => "{\"kind\":\"revealedBy\",\"speaker\":" ++ safeQ (reprStr speaker) ++ "}"
  | .speakWithDead corpse => "{\"kind\":\"speakWithDead\",\"corpse\":" ++ safeQ (reprStr corpse) ++ "}"

def knowRecordToJson (r : KnowRecord) : String :=
  "{\"actor\":" ++ safeQ (reprStr r.actor) ++ ",\"secret\":" ++ safeQ (reprStr r.secret) ++ ",\"chapter\":" ++ toString r.chapter ++ ",\"scene\":" ++ safeQ r.scene ++ ",\"via\":" ++ knowViaToJson r.via ++ "}"

def deceptionToJson (d : DeceptionRecord) : String :=
  "{\"listener\":" ++ safeQ (reprStr d.listener) ++ ",\"secret\":" ++ safeQ (reprStr d.secret) ++ ",\"speaker\":" ++ safeQ (reprStr d.speaker) ++ ",\"chapter\":" ++ toString d.chapter ++ ",\"scene\":" ++ safeQ d.scene ++ ",\"claim\":" ++ safeQ d.claim ++ "}"

def stateToJson (st : EpistemicState) : String :=
  let deadActors := (st.lifeMap.filter (fun p => isDead (st.life p.1))).map (fun p => safeQ (reprStr p.1))
  let deadJson := "[" ++ String.intercalate "," deadActors ++ "]"
  let knowsJson := "[" ++ String.intercalate "," (st.knowsList.reverse.map knowRecordToJson) ++ "]"
  let decJson := "[" ++ String.intercalate "," (st.deceptions.map deceptionToJson) ++ "]"
  "{\"dead_actors\":" ++ deadJson ++ ",\"knows\":" ++ knowsJson ++ ",\"deceptions\":" ++ decJson ++ "}"

end EpistemicEvalJson
"""


def _split_lf_lines(text: str) -> list[str]:
    """Split stdout strictly on `\\n` (preserving `U+0085`, `U+2028`, `U+2029` inside lines)."""
    return [raw.rstrip("\r") for raw in text.split("\n")]


def eval_violations(
    lean_dir: Path,
    *,
    imports: Sequence[str] = ("Epistemic.Rules",),
    events_expr: str = "[]",
    extra_lean_code: str = "",
    vocab: VocabManifest | None = None,
    timeout: float = 60.0,
) -> list[ViolationReport]:
    """Run non-short-circuiting `collectViolations` via `lake env lean` and parse all violations."""
    lake_bin = resolve_lake_binary()
    if extra_lean_code.strip():
        cleaned_extra = strip_lean_comments_and_strings(extra_lean_code, source_label="<candidate>")
        forbidden = sorted(set(_FORBIDDEN_LEAN_TOKEN_RE.findall(cleaned_extra)))
        if forbidden:
            raise EpistemicError(
                EPISTEMIC_KERNEL_FAILED,
                f"Candidate Lean block contains forbidden token(s): {'/'.join(forbidden)}",
                exit_code=EXIT_VIOLATION,
                details={"forbidden_tokens": forbidden},
            )

    import_block = "\n".join(f"import {mod}" for mod in dict.fromkeys(["Epistemic.Rules", *imports]))
    extra_section = f"\n{extra_lean_code.strip()}\n" if extra_lean_code.strip() else ""
    eval_script = (
        f"{import_block}\n"
        f"{extra_section}"
        f"{_SAFE_LEAN_JSON_HELPERS}\n"
        "set_option maxRecDepth 50000\n"
        f'#eval IO.println ("{VIOLATIONS_SENTINEL}" ++ EpistemicEvalJson.safeViolationsToJson '
        f"(Epistemic.collectViolations Epistemic.initialState ({events_expr})).1)\n"
    )
    with tempfile.TemporaryDirectory(prefix="epistemic_eval_") as tmp_dir:
        eval_file = Path(tmp_dir) / "EvalViolations.lean"
        try:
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
        finally:
            eval_file.unlink(missing_ok=True)

    if proc.returncode != 0:
        raise EpistemicError(
            EPISTEMIC_KERNEL_FAILED,
            f"Lean diagnostic evaluation failed:\n{(proc.stdout + proc.stderr).strip()}",
            exit_code=EXIT_VIOLATION,
            details={"returncode": proc.returncode, "stdout": proc.stdout, "stderr": proc.stderr},
        )

    sentinel_lines = [
        line[len(VIOLATIONS_SENTINEL):].strip()
        for line in _split_lf_lines(proc.stdout)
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


def _format_know_provenance(rec: dict[str, object], actor_name: str, vocab: VocabManifest) -> str:
    via = rec.get("via")
    via_dict = via if isinstance(via, dict) else {}
    via_kind = str(via_dict.get("kind", "initial"))
    chapter = int(rec.get("chapter", 0))
    scene = str(rec.get("scene", ""))
    if via_kind == "initial":
        return f"{actor_name} (initial)"
    if via_kind == "direct":
        return f"{actor_name} (ch{chapter:03d} {scene}, direct discovery)"
    if via_kind == "revealedBy":
        speaker = vocab.actor_by_ctor(str(via_dict.get("speaker", "")))
        return f"{actor_name} (ch{chapter:03d} {scene}, revealed by {speaker})"
    if via_kind == "speakWithDead":
        corpse = vocab.actor_by_ctor(str(via_dict.get("corpse", "")))
        return f"{actor_name} (ch{chapter:03d} {scene}, speakWithDead on {corpse})"
    return f"{actor_name} (ch{chapter:03d} {scene})"


def eval_pre_chapter_state(
    lean_dir: Path,
    *,
    prior_chapters: Sequence[int] = (),
    vocab: VocabManifest,
    timeout: float = 60.0,
) -> PreChapterState:
    """Evaluate `runHistory initialState` over locked `prior_chapters` via Lean `#eval`."""
    lake_bin = resolve_lake_binary()
    ordered_prior = tuple(sorted(set(int(ch) for ch in prior_chapters)))
    imports = ["Epistemic.Rules", *(f"Epistemic.Chapters.Ch{ch:03d}" for ch in ordered_prior)]
    # Unconditionally run `lake build` so updated on-disk `.lean` modules always recompile over stale `.olean`s.
    run_lake_build(lean_dir, imports, timeout=timeout)

    events_expr = (
        " ++ ".join(f"Epistemic.ch{ch:03d}Events" for ch in ordered_prior)
        if ordered_prior
        else "[]"
    )
    import_block = "\n".join(f"import {mod}" for mod in dict.fromkeys(imports))
    eval_script = (
        f"{import_block}\n"
        f"{_SAFE_LEAN_JSON_HELPERS}\n"
        "set_option maxRecDepth 50000\n"
        f"#eval match Epistemic.runHistory Epistemic.initialState ({events_expr}) with\n"
        f'  | .ok st => IO.println ("{STATE_SENTINEL}" ++ EpistemicEvalJson.stateToJson st)\n'
        '  | .error v => IO.eprintln ("EPISTEMIC_STATE_ERROR:" ++ EpistemicEvalJson.safeViolationToJson v)\n'
    )

    with tempfile.TemporaryDirectory(prefix="epistemic_state_") as tmp_dir:
        eval_file = Path(tmp_dir) / "EvalPreChapterState.lean"
        try:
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
                    f"Lean pre-chapter state evaluation timed out after {timeout:.1f}s",
                    exit_code=EXIT_VIOLATION,
                    details={"timeout_seconds": timeout},
                ) from exc
        finally:
            eval_file.unlink(missing_ok=True)

    if proc.returncode != 0:
        raise EpistemicError(
            EPISTEMIC_KERNEL_FAILED,
            f"Lean pre-chapter state evaluation failed:\n{(proc.stdout + proc.stderr).strip()}",
            exit_code=EXIT_VIOLATION,
            details={"returncode": proc.returncode, "stdout": proc.stdout, "stderr": proc.stderr},
        )

    sentinel_lines = [
        line[len(STATE_SENTINEL):].strip()
        for line in _split_lf_lines(proc.stdout)
        if line.startswith(STATE_SENTINEL)
    ]
    if len(sentinel_lines) != 1:
        raise EpistemicError(
            EPISTEMIC_KERNEL_FAILED,
            f"Expected sentinel-prefixed state payload from Lean, got: {(proc.stdout + proc.stderr)!r}",
            exit_code=EXIT_VIOLATION,
            details={"stdout": proc.stdout, "stderr": proc.stderr},
        )

    raw_json = sentinel_lines[0]
    try:
        parsed = json.loads(raw_json)
    except ValueError as exc:
        raise EpistemicError(
            EPISTEMIC_KERNEL_FAILED,
            f"Could not parse Lean pre-chapter state output: {raw_json!r}",
            exit_code=EXIT_VIOLATION,
            details={"stdout": proc.stdout},
        ) from exc
    if not isinstance(parsed, dict):
        raise EpistemicError(
            EPISTEMIC_KERNEL_FAILED,
            f"Expected JSON object for pre-chapter state from Lean, got {type(parsed).__name__}",
            exit_code=EXIT_VIOLATION,
        )

    raw_dead = parsed.get("dead_actors")
    raw_knows = parsed.get("knows")
    raw_deceptions = parsed.get("deceptions")
    if not isinstance(raw_dead, list) or not isinstance(raw_knows, list) or not isinstance(raw_deceptions, list):
        raise EpistemicError(
            EPISTEMIC_KERNEL_FAILED,
            "Malformed pre-chapter state payload returned by Lean",
            exit_code=EXIT_VIOLATION,
            details={"payload": parsed},
        )

    dead_actors = tuple(sorted({vocab.actor_by_ctor(str(a)) for a in raw_dead}))
    knowers_by_secret: dict[str, set[str]] = {spec.id: set() for spec in vocab.secrets}
    provenance_by_secret: dict[str, list[str]] = {spec.id: [] for spec in vocab.secrets}

    for rec in raw_knows:
        if not isinstance(rec, dict):
            continue
        actor_name = vocab.actor_by_ctor(str(rec.get("actor", "")))
        secret_id = vocab.secret_by_ctor(str(rec.get("secret", "")))
        knowers_by_secret.setdefault(secret_id, set()).add(actor_name)
        provenance_by_secret.setdefault(secret_id, []).append(
            _format_know_provenance(rec, actor_name, vocab)
        )

    deceptions: list[DeceptionSnapshot] = []
    for item in raw_deceptions:
        if not isinstance(item, dict):
            continue
        deceptions.append(
            DeceptionSnapshot(
                listener=vocab.actor_by_ctor(str(item.get("listener", ""))),
                secret=vocab.secret_by_ctor(str(item.get("secret", ""))),
                speaker=vocab.actor_by_ctor(str(item.get("speaker", ""))),
                chapter=int(item.get("chapter", 0)),
                scene=str(item.get("scene", "")),
                claim=str(item.get("claim", "")),
            )
        )

    through_chapter = ordered_prior[-1] if ordered_prior else 0
    return PreChapterState(
        through_chapter=through_chapter,
        approved_prior_chapters=ordered_prior,
        dead_actors=dead_actors,
        secret_knowers={
            sec_id: tuple(sorted(actors))
            for sec_id, actors in knowers_by_secret.items()
        },
        deceptions=tuple(deceptions),
        know_provenance={
            sec_id: tuple(items)
            for sec_id, items in provenance_by_secret.items()
        },
    )


def _parse_know_entries(
    raw_knows: list[object],
    *,
    dead_set: set[str],
    vocab: VocabManifest,
) -> tuple[KnowEntry, ...]:
    initial_entries: list[KnowEntry] = []
    chapter_entries: list[KnowEntry] = []
    for rec in raw_knows:
        if not isinstance(rec, dict):
            continue
        actor_name = vocab.actor_by_ctor(str(rec.get("actor", "")))
        secret_id = vocab.secret_by_ctor(str(rec.get("secret", "")))
        chapter = int(rec.get("chapter", 0))
        scene = str(rec.get("scene", ""))
        via_raw = rec.get("via")
        via_dict = via_raw if isinstance(via_raw, dict) else {}
        via_kind = str(via_dict.get("kind", "initial"))
        via_actor: str | None = None
        if via_kind == "revealedBy" and via_dict.get("speaker") is not None:
            via_actor = vocab.actor_by_ctor(str(via_dict["speaker"]))
        elif via_kind == "speakWithDead" and via_dict.get("corpse") is not None:
            via_actor = vocab.actor_by_ctor(str(via_dict["corpse"]))
        entry = KnowEntry(
            actor=actor_name,
            secret=secret_id,
            chapter=chapter,
            scene=scene,
            via_kind=via_kind,
            via_actor=via_actor,
            actor_dead=(actor_name in dead_set),
        )
        if via_kind == "initial" and not chapter_entries:
            initial_entries.append(entry)
        else:
            chapter_entries.append(entry)
    # `initialState.knowsList` preserves `initialKnowers` forward while `step` prepends new
    # `KnowRecord`s; `stateToJson` reverses `knowsList` so chapter acquisitions are chronological
    # and reversing the leading `initial` slice restores `secrets.yaml` authoring order.
    return (*reversed(initial_entries), *chapter_entries)


def eval_epistemic_snapshot(
    lean_dir: Path,
    *,
    chapters: Sequence[int] = (),
    vocab: VocabManifest,
    timeout: float = 60.0,
    build: bool = True,
) -> tuple[
    tuple[str, ...],
    tuple[KnowEntry, ...],
    tuple[DeceptionSnapshot, ...],
    tuple[ViolationReport, ...],
]:
    """Evaluate `collectViolations initialState` over `chapters` via Lean `#eval` without mutating `lean_dir`."""
    lake_bin = resolve_lake_binary()
    ordered_chapters = tuple(sorted(set(int(ch) for ch in chapters)))
    imports = ["Epistemic.Rules", *(f"Epistemic.Chapters.Ch{ch:03d}" for ch in ordered_chapters)]
    if build:
        run_lake_build(lean_dir, imports, timeout=timeout)
    else:
        verify_no_sorrys(lean_dir)

    events_expr = (
        " ++ ".join(f"Epistemic.ch{ch:03d}Events" for ch in ordered_chapters)
        if ordered_chapters
        else "[]"
    )
    import_block = "\n".join(f"import {mod}" for mod in dict.fromkeys(imports))
    eval_script = (
        f"{import_block}\n"
        f"{_SAFE_LEAN_JSON_HELPERS}\n"
        "set_option maxRecDepth 50000\n"
        "#eval\n"
        f"  let res := Epistemic.collectViolations Epistemic.initialState ({events_expr})\n"
        f'  IO.println ("{SNAPSHOT_SENTINEL}" ++ "{{\\"violations\\":" '
        '++ EpistemicEvalJson.safeViolationsToJson res.1 ++ ",\\"state\\":" '
        '++ EpistemicEvalJson.stateToJson res.2 ++ "}")\n'
    )

    with tempfile.TemporaryDirectory(prefix="epistemic_query_") as tmp_dir:
        eval_file = Path(tmp_dir) / "EvalSnapshot.lean"
        try:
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
                    f"Lean epistemic snapshot evaluation timed out after {timeout:.1f}s",
                    exit_code=EXIT_VIOLATION,
                    details={"timeout_seconds": timeout},
                ) from exc
        finally:
            eval_file.unlink(missing_ok=True)

    if proc.returncode != 0:
        raise EpistemicError(
            EPISTEMIC_KERNEL_FAILED,
            f"Lean epistemic snapshot evaluation failed:\n{(proc.stdout + proc.stderr).strip()}",
            exit_code=EXIT_VIOLATION,
            details={"returncode": proc.returncode, "stdout": proc.stdout, "stderr": proc.stderr},
        )

    sentinel_lines = [
        line[len(SNAPSHOT_SENTINEL):].strip()
        for line in _split_lf_lines(proc.stdout)
        if line.startswith(SNAPSHOT_SENTINEL)
    ]
    if len(sentinel_lines) != 1:
        raise EpistemicError(
            EPISTEMIC_KERNEL_FAILED,
            f"Expected sentinel-prefixed snapshot payload from Lean, got: {(proc.stdout + proc.stderr)!r}",
            exit_code=EXIT_VIOLATION,
            details={"stdout": proc.stdout, "stderr": proc.stderr},
        )

    raw_json = sentinel_lines[0]
    try:
        parsed = json.loads(raw_json)
    except ValueError as exc:
        raise EpistemicError(
            EPISTEMIC_KERNEL_FAILED,
            f"Could not parse Lean epistemic snapshot output: {raw_json!r}",
            exit_code=EXIT_VIOLATION,
            details={"stdout": proc.stdout},
        ) from exc
    if not isinstance(parsed, dict):
        raise EpistemicError(
            EPISTEMIC_KERNEL_FAILED,
            f"Expected JSON object for epistemic snapshot from Lean, got {type(parsed).__name__}",
            exit_code=EXIT_VIOLATION,
        )

    raw_violations = parsed.get("violations")
    state_obj = parsed.get("state")
    if not isinstance(raw_violations, list) or not isinstance(state_obj, dict):
        raise EpistemicError(
            EPISTEMIC_KERNEL_FAILED,
            "Malformed epistemic snapshot envelope returned by Lean",
            exit_code=EXIT_VIOLATION,
            details={"payload": parsed},
        )

    raw_dead = state_obj.get("dead_actors")
    raw_knows = state_obj.get("knows")
    raw_deceptions = state_obj.get("deceptions")
    if not isinstance(raw_dead, list) or not isinstance(raw_knows, list) or not isinstance(raw_deceptions, list):
        raise EpistemicError(
            EPISTEMIC_KERNEL_FAILED,
            "Malformed epistemic state payload returned by Lean",
            exit_code=EXIT_VIOLATION,
            details={"payload": parsed},
        )

    dead_set = {vocab.actor_by_ctor(str(a)) for a in raw_dead}
    dead_actors = tuple(sorted(dead_set))
    know_entries = _parse_know_entries(raw_knows, dead_set=dead_set, vocab=vocab)
    deceptions = tuple(
        DeceptionSnapshot(
            listener=vocab.actor_by_ctor(str(item.get("listener", ""))),
            secret=vocab.secret_by_ctor(str(item.get("secret", ""))),
            speaker=vocab.actor_by_ctor(str(item.get("speaker", ""))),
            chapter=int(item.get("chapter", 0)),
            scene=str(item.get("scene", "")),
            claim=str(item.get("claim", "")),
        )
        for item in raw_deceptions
        if isinstance(item, dict)
    )
    violations = tuple(
        _format_violation(item, vocab)
        for item in raw_violations
        if isinstance(item, dict)
    )
    return dead_actors, know_entries, deceptions, violations


def eval_ephemeral_preview_snapshot(
    *,
    vocab: VocabManifest,
    chapter_records: Sequence[ChapterRecord],
    timeout: float = 60.0,
) -> tuple[
    tuple[str, ...],
    tuple[KnowEntry, ...],
    tuple[DeceptionSnapshot, ...],
    tuple[ViolationReport, ...],
]:
    """Evaluate `collectViolations initialState` in an ephemeral temporary Lean package (zero workspace writes)."""
    resolve_lake_binary()
    by_chapter: dict[int, ChapterRecord] = {}
    for rec in chapter_records:
        by_chapter[int(rec.chapter)] = rec
    ordered_records = [by_chapter[ch] for ch in sorted(by_chapter)]

    with tempfile.TemporaryDirectory(prefix="epistemic_query_preview_") as tmp_dir:
        pkg_dir = Path(tmp_dir) / "lean"
        ep_mod_dir = pkg_dir / "Epistemic"
        ch_mod_dir = ep_mod_dir / "Chapters"
        ch_mod_dir.mkdir(parents=True, exist_ok=True)

        (pkg_dir / "lean-toolchain").write_text(LEAN_TOOLCHAIN, encoding="utf-8")
        (pkg_dir / "lakefile.toml").write_text(LAKEFILE_TOML, encoding="utf-8")
        (ep_mod_dir / "Schema.lean").write_text(render_schema_lean(vocab), encoding="utf-8")
        (ep_mod_dir / "Rules.lean").write_text(RULES_LEAN, encoding="utf-8")

        for rec in ordered_records:
            rendered_ch = render_chapter_lean(rec, vocab)
            cleaned_ch = strip_lean_comments_and_strings(
                rendered_ch,
                source_label=f"Ch{rec.chapter:03d}.lean",
            )
            forbidden = sorted(set(_FORBIDDEN_LEAN_TOKEN_RE.findall(cleaned_ch)))
            if forbidden:
                raise EpistemicError(
                    EPISTEMIC_KERNEL_FAILED,
                    f"Candidate chapter {rec.chapter} Lean block contains forbidden token(s): {'/'.join(forbidden)}",
                    exit_code=EXIT_VIOLATION,
                    details={"chapter": rec.chapter, "forbidden_tokens": forbidden},
                )
            (ch_mod_dir / f"Ch{rec.chapter:03d}.lean").write_text(rendered_ch, encoding="utf-8")

        return eval_epistemic_snapshot(
            pkg_dir,
            chapters=[rec.chapter for rec in ordered_records],
            vocab=vocab,
            timeout=timeout,
        )
