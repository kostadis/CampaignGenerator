"""Private-runtime git safety guard (FR-009 / SC-006).

Campaign prose, frozen payloads, prompts, raw model responses, and review card
items must never be written into a git-tracked directory unless that path is
explicitly git-ignored.
"""

from __future__ import annotations

import subprocess
from pathlib import Path

from .schema import PolicyRefusal


def _nearest_existing_dir(path: Path) -> Path:
    cur = path
    while not cur.exists():
        parent = cur.parent
        if parent == cur:
            break
        cur = parent
    return cur if cur.is_dir() else cur.parent


def _git_toplevel(directory: Path) -> Path | None:
    try:
        proc = subprocess.run(
            ["git", "-C", str(directory), "rev-parse", "--show-toplevel"],
            capture_output=True,
            text=True,
            check=False,
        )
    except OSError:
        return None
    if proc.returncode != 0:
        return None
    out = proc.stdout.strip()
    return Path(out).resolve() if out else None


def _is_git_ignored(repo_root: Path, target: Path) -> bool:
    """Return True iff git ignores ``target`` (or a probe file inside it)."""
    try:
        rel = target.relative_to(repo_root)
    except ValueError:
        return True
    if not rel.parts:
        # Target IS the repo root itself — never ignored.
        return False
    # Probe both the directory path itself and a synthetic child file, because
    # gitignore rules like `dir/` or `dir/*` behave differently on directories
    # vs. files inside them.
    probes = [str(rel), str(rel / "__who_is_who_probe__.json")]
    for probe in probes:
        try:
            proc = subprocess.run(
                ["git", "-C", str(repo_root), "check-ignore", "-q", probe],
                capture_output=True,
                text=True,
                check=False,
            )
        except OSError:
            return False
        if proc.returncode == 0:
            return True
    return False


def require_safe_run_dir(path: Path | str, *, label: str = "--run") -> Path:
    """Resolve ``path`` and refuse if it would write private text into git.

    Returns the resolved absolute ``Path`` when ``path`` is either outside any
    git working tree or covered by ``.gitignore``. Raises :class:`PolicyRefusal`
    (exit 2) otherwise.
    """
    resolved = Path(path).expanduser().resolve()
    probe_dir = _nearest_existing_dir(resolved)
    repo_root = _git_toplevel(probe_dir)
    if repo_root is None:
        return resolved

    if _is_git_ignored(repo_root, resolved):
        return resolved

    raise PolicyRefusal(
        f"Refusing {label} path {resolved}: it is inside git repository "
        f"{repo_root} and is not git-ignored. Campaign text, prompts, raw "
        "model responses, and review card passages must stay out of git. "
        "Choose a path outside git or inside a git-ignored directory (e.g. "
        "private-runtime/ or a scratch directory)."
    )
