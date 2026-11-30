"""Config loading, file I/O, document assembly, and agent-prompt templating."""

from __future__ import annotations

import os
import sys
from importlib.resources import files
from pathlib import Path

from .constants import CONFIG_DIR_NAME, config_path


class ConfigLocationError(RuntimeError):
    """A campaign's config.yaml is missing or outside ``<campaign>/<config dir>/``."""


def _reject_stray_root_config(campaign_dir: Path) -> None:
    stray = campaign_dir / "config.yaml"
    if stray.is_file() and stray.resolve() != config_path(campaign_dir, "config.yaml").resolve():
        raise ConfigLocationError(
            f"misplaced config {stray}: the only valid location is "
            f"{config_path(campaign_dir, 'config.yaml')} "
            f"(./migrate_config.sh <campaign> moves it)"
        )


def find_default_config(optional: bool = False) -> str | None:
    """Return ``<cwd>/<config dir>/config.yaml`` — the one declared location.

    No fallback. This used to fall back to CampaignGenerator's *own*
    ``config/config.yaml`` when CWD had none, so a run from the wrong directory
    silently checked a campaign against the toolkit's config instead of failing.

    Raises ConfigLocationError when a stray ``<cwd>/config.yaml`` exists, and
    when the declared config is missing unless ``optional`` (then returns None).
    """
    cwd = Path.cwd()
    _reject_stray_root_config(cwd)
    declared = config_path(cwd, "config.yaml")
    if declared.is_file():
        return str(declared)
    if optional:
        return None
    raise ConfigLocationError(
        f"no config at {declared}: run from the campaign root or pass --config "
        f"<campaign>/{CONFIG_DIR_NAME}/config.yaml"
    )


def campaign_root_for_config(config_file: str | Path) -> Path:
    """Return the campaign root that owns ``<campaign>/<config dir>/config.yaml``.

    Campaign data (``docs/entity_registry.yaml`` above all) lives under the
    root, not beside the config file, so callers must not use the config's own
    directory as the campaign directory. Raises ConfigLocationError when the
    file is not inside a ``<config dir>/`` folder, or when a stray root
    ``config.yaml`` sits beside that folder.
    """
    p = Path(config_file).expanduser().resolve()
    if p.parent.name != CONFIG_DIR_NAME:
        raise ConfigLocationError(
            f"misplaced config {p}: the only valid location is "
            f"<campaign>/{CONFIG_DIR_NAME}/config.yaml"
        )
    root = p.parent.parent
    _reject_stray_root_config(root)
    return root


def _expand_env(value):
    """Recursively expand ``$VAR``/``${VAR}`` in all strings of a parsed config.

    Lets a single committed ``config.yaml`` resolve to different paths per
    worktree, e.g. ``path: ${CAMPAIGN_DOCS}/world_state.md``. Undefined
    variables are left verbatim (``os.path.expandvars`` semantics), so the
    downstream "file not found" error names the unexpanded path instead of
    silently pointing somewhere wrong.
    """
    if isinstance(value, str):
        return os.path.expandvars(value)
    if isinstance(value, dict):
        return {k: _expand_env(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_expand_env(v) for v in value]
    return value


def _workspace_path(value: str, root: Path, config_dir: Path, *, document: bool = False) -> str:
    relative = Path(value).expanduser()
    if relative.is_absolute():
        return value
    if document and relative.parts[:1] == ("..",):
        return os.path.relpath(config_dir / relative, root)
    if ".." in relative.parts:
        return value
    canonical = root / relative
    legacy = config_dir / relative
    if canonical.exists() or canonical.is_symlink() or not legacy.is_file():
        return value
    if document and (root / "docs/grounding").exists():
        from campaignlib.grounding_bundle import classify_managed_path

        if classify_managed_path(canonical, root, allow_unpublished=True) is not None:
            return value
    return legacy.relative_to(root).as_posix()


def load_config(config_path: str) -> tuple[dict, Path]:
    """Load a YAML config file. Returns (config_dict, campaign_root).

    Environment variables (``$VAR`` / ``${VAR}``) in string values are
    expanded after parsing — see :func:`_expand_env`.
    """
    try:
        import yaml
    except ImportError:
        print("Error: pyyaml not installed. Run: pip install pyyaml", file=sys.stderr)
        sys.exit(1)
    p = Path(config_path).expanduser().resolve()
    with open(p) as f:
        config = _expand_env(yaml.safe_load(f))
    root = p.parent
    if p.parent.name == CONFIG_DIR_NAME:
        root = p.parent.parent
        if isinstance(config, dict):
            # Keep prior config-directory references working. New paths use
            # the campaign root, which takes priority over a local file.
            for document in (config.get("documents") or []):
                value = document.get("path")
                if value:
                    document["path"] = _workspace_path(value, root, p.parent, document=True)
            if config.get("system_prompt"):
                config["system_prompt"] = _workspace_path(config["system_prompt"], root, p.parent)
            for label, value in (config.get("agents") or {}).items():
                if value:
                    config["agents"][label] = _workspace_path(value, root, p.parent)
    if isinstance(config, dict):
        log_dir = os.path.expandvars(config.get("log_dir", "logs/"))
        config["log_dir"] = str(root / Path(log_dir).expanduser())
    return config, root


# ── File I/O ──────────────────────────────────────────────────────────────────

def load_file(path: str, base_dir: Path | None = None) -> str:
    """Read a file. Relative paths are resolved against base_dir if given."""
    p = Path(os.path.expandvars(path)).expanduser()
    if not p.is_absolute() and base_dir:
        p = base_dir / p
    # Session tools take ``../../docs/party.md`` from a session directory, so
    # classify and read the same lexically normalized spelling, as
    # ``assemble_docs`` and ``load_files_snapshot`` do. Reading the normalized
    # path keeps the bytes read identical to the path that was classified.
    p = Path(os.path.normpath(p.absolute()))
    candidate = p
    roots = []
    if base_dir is not None:
        base = Path(base_dir).resolve()
        roots.append(base if (base / "docs").is_dir() else base.parent)
    roots.extend(parent.parent for parent in candidate.parents if parent.name == "docs")
    for root in roots:
        if not (root / "docs/grounding").exists():
            continue
        from campaignlib.grounding_bundle import classify_managed_path, open_grounding_snapshot

        member = classify_managed_path(candidate, root)
        if member is not None:
            with open_grounding_snapshot(root, [member]) as snapshot:
                return snapshot.read(member).decode("utf-8")
    if not p.exists():
        print(f"Error: file not found: {p}", file=sys.stderr)
        sys.exit(1)
    return p.read_text(encoding="utf-8")


def load_files_snapshot(paths: list[str | Path], campaign_dir: Path) -> list[str]:
    """Read managed selections from one generation and ordinary files normally."""
    from campaignlib.grounding_bundle import classify_managed_path, inspect_layout, open_grounding_snapshot
    from pipelines.summary_native.promotion.errors import PromotionPathError

    default_root = Path(campaign_dir).absolute()
    normalized = [Path(os.path.abspath(Path(os.path.expandvars(str(value))).expanduser())) for value in paths]
    selected: dict[int, tuple[Path, str]] = {}
    layouts = {}
    for index, path in enumerate(normalized):
        inferred = [parent.parent for parent in path.parents if parent.name == "docs"]
        roots = [root for root in inferred if (root / "docs/grounding").exists()]
        if not roots and (default_root / "docs/grounding").exists():
            roots = [default_root]
        for root in roots[:1]:
            layout = layouts.get(root)
            member = classify_managed_path(path, root, layout)
            if member is not None:
                if layout is None:
                    layouts[root] = inspect_layout(root)
                selected[index] = (root, member)
            break
    managed_roots = {root for root, _member in selected.values()}
    if len(managed_roots) > 1:
        raise PromotionPathError("one operation cannot mix managed grounding from multiple campaigns")
    captured: dict[int, str] = {}
    if selected:
        root = next(iter(managed_roots))
        members = [member for selected_root, member in selected.values() if selected_root == root]
        with open_grounding_snapshot(root, list(dict.fromkeys(members))) as snapshot:
            captured = {
                index: snapshot.read(member).decode("utf-8")
                for index, (selected_root, member) in selected.items()
                if selected_root == root
            }
    return [captured[index] if index in captured else path.read_text(encoding="utf-8") for index, path in enumerate(normalized)]


def load_file_optional(path: str | Path, label: str = "file") -> str | None:
    """Read a file, returning None (with a stderr warning) if it does not exist."""
    p = Path(os.path.expandvars(str(path))).expanduser()
    if not p.exists():
        print(f"  Warning: {label} not found: {p}", file=sys.stderr)
        return None
    return p.read_text(encoding="utf-8")


def load_repo_file(path: str | Path, base_dir: Path | None = None) -> str:
    """Read a campaign override or an exact logical packaged resource."""
    raw = os.path.expandvars(str(path))
    p = Path(raw).expanduser()
    if p.is_absolute():
        if not p.is_file():
            print(f"Error: explicitly selected file not found: {p}", file=sys.stderr)
            sys.exit(1)
        return p.read_text(encoding="utf-8")

    if ".." in p.parts:
        raise ValueError(f"resource path may not traverse directories: {raw}")
    root = Path(base_dir) if base_dir is not None else Path.cwd()
    if p.parts and p.parts[0] == CONFIG_DIR_NAME and root.name == CONFIG_DIR_NAME:
        root = root.parent
    candidate = root / p
    if candidate.is_file():
        return candidate.read_text(encoding="utf-8")

    if p.parts and p.parts[0] == CONFIG_DIR_NAME:
        logical = p.parts[1:]
        if logical and (logical[0] == "agents" or logical == ("system_prompt.md",)):
            shipped = files("campaignlib.resources").joinpath(*logical)
            if shipped.is_file():
                return shipped.read_text(encoding="utf-8")

    print(
        f"Error: resource not found: {raw}\nLooked in:\n  {candidate}"
        "\n  campaignlib.resources (exact logical name)",
        file=sys.stderr,
    )
    sys.exit(1)


# ── Agent prompt loader ───────────────────────────────────────────────────────

_PROMPT_CACHE: dict[str, str] = {}


def _clear_prompt_cache() -> None:
    """Wipe the in-process prompt cache. Test-only helper."""
    _PROMPT_CACHE.clear()


def load_agent_prompt(
    name: str,
    base_dir: Path | None = None,
    placeholders: dict[str, str] | None = None,
) -> str:
    """Load a campaign override, or its shipped package default.

    Placeholder substitution is opt-in (``placeholders=None`` returns the
    template verbatim) and strict on both sides: every ``{key}`` in the
    template must appear in ``placeholders``, and every key in
    ``placeholders`` must appear in the template. Either mismatch raises
    ``ValueError`` so prompt drift surfaces loudly instead of silently
    producing a malformed prompt.

    File contents are cached by selected origin for the life of the process.
    """
    logical = Path(name)
    if logical.is_absolute() or ".." in logical.parts or not logical.parts:
        raise ValueError(f"invalid agent prompt name: {name}")
    rel = Path("config/agents") / f"{name}.md"
    override_root = Path(base_dir) if base_dir is not None else Path.cwd()
    override = override_root / rel
    shipped = files("campaignlib.resources").joinpath("agents", *logical.parts[:-1], f"{logical.name}.md")
    if override.is_file():
        key = f"campaign:{override.resolve()}"
        read = lambda: override.read_text(encoding="utf-8")
    elif shipped.is_file():
        key = f"shipped:{name}"
        read = lambda: shipped.read_text(encoding="utf-8")
    else:
        raise FileNotFoundError(
            f"Agent prompt '{name}' not found. Looked in:\n  {override}"
            f"\n  campaignlib.resources/agents/{name}.md"
        )

    if key not in _PROMPT_CACHE:
        _PROMPT_CACHE[key] = read()
    template = _PROMPT_CACHE[key]

    if placeholders is None:
        return template

    from string import Formatter
    template_keys: set[str] = set()
    for _literal, field, _spec, _conv in Formatter().parse(template):
        if field:
            template_keys.add(field)
    provided_keys = set(placeholders)

    missing = template_keys - provided_keys
    if missing:
        raise ValueError(
            f"Agent prompt '{name}' has unfilled placeholder(s): "
            f"{sorted(missing)}"
        )
    extra = provided_keys - template_keys
    if extra:
        raise ValueError(
            f"Agent prompt '{name}' was passed unused placeholder(s): "
            f"{sorted(extra)}"
        )

    return template.format(**placeholders)


def assemble_docs(config: dict, doc_labels: list[str], base_dir: Path | None = None) -> str:
    """Load the requested document labels from config and join them with separators.

    Documents with no path set are skipped with a warning.
    Raises SystemExit if a requested label is not in the config at all,
    or if no documents with a path could be loaded.
    """
    available = {d["label"]: d.get("path") for d in config.get("documents", [])}
    parts = []
    resolved: list[tuple[str, Path]] = []
    for label in doc_labels:
        if label not in available:
            print(
                f"Error: document '{label}' not found in config. "
                f"Available: {[k for k, v in available.items() if v]}",
                file=sys.stderr,
            )
            sys.exit(1)
        if not available[label]:
            print(f"Skipping '{label}': no path set in config.", file=sys.stderr)
            continue
        path = Path(os.path.expandvars(str(available[label]))).expanduser()
        if not path.is_absolute() and base_dir is not None:
            path = Path(base_dir) / path
        # Normalize the workspace-relative join before
        # the managed-path boundary rejects lexical traversal from callers.
        resolved.append((label, Path(os.path.normpath(str(path.absolute())))))
    managed: dict[str, str] = {}
    base = Path(base_dir).resolve() if base_dir is not None else None
    root = (base if base is not None and (base / "docs").is_dir() else base.parent) if base is not None else None
    if root is not None and (root / "docs/grounding").exists():
        from campaignlib.grounding_bundle import classify_managed_path, layout_state, open_grounding_snapshot

        # Pending/unreconciled state still refuses every read here; a valid
        # absent baseline does not, so unrelated documents (mechanics, notes)
        # keep loading and only a selected managed member refuses.
        layout = layout_state(root)
        selected = {
            label: member
            for label, path in resolved
            if (member := classify_managed_path(path, root, layout)) is not None
        }
        if selected:
            with open_grounding_snapshot(root, list(dict.fromkeys(selected.values()))) as snapshot:
                managed = {label: snapshot.read(member).decode("utf-8") for label, member in selected.items()}
    for label, path in resolved:
        content = managed.get(label)
        if content is None:
            content = load_file(str(path))
        parts.append(f"## {label}\n\n{content.strip()}")
    if not parts:
        print("Error: no documents with a path to load.", file=sys.stderr)
        sys.exit(1)
    return "\n\n---\n\n".join(parts)
