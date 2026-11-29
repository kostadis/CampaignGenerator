"""Read-only legacy preview, candidate rebuild and disposable migration checks."""

from __future__ import annotations

from collections import Counter
from pathlib import Path
import re

from campaignlib.story.records import (
    RecordKind,
    StoryMigrationError,
    StoryRecord,
    digest,
    fingerprint,
    mapping,
    stable_id,
    validate_records,
)
from campaignlib.story.snapshots import (
    VERSION,
    load_snapshot,
    save_snapshot,
    stage_output,
    yaml_bytes,
)

_SELECTION_KEYS = {
    "path",
    "kind",
    "selector",
    "id",
    "source_revision",
    "source_locator",
    "dependencies",
    "approval",
    "approved_against",
}
_PAYLOAD_KEYS = {"status", "date", "precision", "attribution", "visibility", "text"}


def _source(root: Path, name: str) -> Path:
    relative = Path(name)
    if (
        not name
        or relative.is_absolute()
        or ".." in relative.parts
        or relative == Path(".")
    ):
        raise StoryMigrationError(f"Expected a campaign-relative source: {name!r}")
    try:
        path = (root / relative).resolve()
    except RuntimeError as exc:
        raise StoryMigrationError(f"Invalid source path: {name}") from exc
    if not path.is_relative_to(root):
        raise StoryMigrationError(f"Source outside campaign: {name}")
    return path


def _outside(output: Path, source: Path) -> None:
    if output.resolve().is_relative_to(source.resolve()):
        raise StoryMigrationError(
            f"Output must be outside the read-only source: {source}"
        )


def _cells(line: str) -> list[str]:
    return [cell.strip() for cell in line.strip().strip("|").split("|")]


def _payload(
    kind: RecordKind, entry: dict, raw: bytes, text: str, excerpt: str
) -> dict:
    if kind == RecordKind.PASSAGE:
        approval = entry.get("approval")
        if (
            not isinstance(approval, dict)
            or not isinstance(approval.get("reference"), str)
            or not approval["reference"].strip()
            or approval.get("sha256") != digest(raw)
        ):
            raise StoryMigrationError(
                "Exact passage approval is missing or does not match its bytes"
            )
        against = entry.get("approved_against", {})
        if (
            not isinstance(against, dict)
            or set(against) != set(entry.get("dependencies", []))
            or any(
                value not in ("retreat", "undying_temple") for value in against.values()
            )
        ):
            raise StoryMigrationError(
                "Approval needs an explicit basis for each ruling dependency"
            )
        return {
            "approval": approval["reference"],
            "sha256": digest(raw),
            "approved_against": against,
            "visibility": "gm",
        }
    if kind == RecordKind.MOVE:
        headers = [
            line for line in text.splitlines() if line.startswith("| id | actor |")
        ]
        if len(headers) != 1:
            raise StoryMigrationError("Expected one actor-moves header")
        try:
            values = dict(zip(_cells(headers[0]), _cells(excerpt), strict=True))
            if values["id"] != entry.get("id", values["id"]):
                raise StoryMigrationError(
                    "Authored move ID disagrees with the proposed mapping"
                )
            state = values["state"]
            if state != "pending" and not state.startswith(("held ", "fired ")):
                raise StoryMigrationError(f"Unrecognized move state: {state}")
            stamps = re.findall(r"\[GM (\d{4}-\d{2}-\d{2})\]", values["elsewhere"])
            if len(stamps) > 1:
                raise StoryMigrationError("Conflicting elsewhere ruling dates")
            return {
                "actor": values["actor"],
                "trigger": values["trigger"],
                "state": state,
                "commitment": values["commit"],
                "prep_answer": None
                if values["elsewhere"] == "—"
                else {
                    "date": stamps[0] if stamps else None,
                    "consequence": values["elsewhere"],
                },
                "firing_evidence": state if state.startswith("fired ") else None,
                "visibility": "gm",
            }
        except (KeyError, ValueError) as exc:
            raise StoryMigrationError(f"Invalid move row: {exc}") from exc
    if kind == RecordKind.RULING:
        # Only the selected heist-closing conditions are understood in this slice.
        current = re.sub(r"~~.*?~~", "", excerpt)
        # A current deadline can mention a pause after retreat. Recognize the
        # new closing condition and distinguish the historical closure phrasing.
        temple = bool(
            re.search(
                r"\b(?:closes? (?:on entry to|when .*?enters) (?:the )?Undying Temple|deadline is at the Undying Temple)\b",
                current,
                re.I,
            )
        )
        retreat = bool(
            re.search(
                r"\b(?:closes? at the retreat|deadline is at the retreat)\b",
                current,
                re.I,
            )
        )
        if temple == retreat:
            raise StoryMigrationError(
                "Closing condition is ambiguous or outside the supported heist format"
            )
        return {"value": "undying_temple" if temple else "retreat", "visibility": "gm"}
    if kind == RecordKind.VIEW:
        return {"label": entry.get("source_locator", entry["path"]), "visibility": "gm"}
    values = mapping(excerpt)
    if set(values) - _PAYLOAD_KEYS or not isinstance(values.get("status"), str):
        raise StoryMigrationError("Unsupported typed legacy observation")
    if any(
        value is not None and not isinstance(value, str) for value in values.values()
    ):
        raise StoryMigrationError(
            "Typed legacy values must be text or explicitly unknown"
        )
    if values.get("visibility", "unknown") not in {"gm", "player", "unknown"}:
        raise StoryMigrationError("Unrecognized disclosure policy")
    return values


def _inventory(root: Path, selection: dict) -> dict:
    if set(selection) != {"campaign", "sources"}:
        raise StoryMigrationError("Selection requires campaign and sources fields")
    campaign = stable_id(selection["campaign"])
    sources = selection["sources"]
    if not isinstance(sources, list) or not sources:
        raise StoryMigrationError("Select at least one legacy observation")
    observations = []
    input_bytes = {}
    selectors = set()
    selected_lines = set()
    for entry in sources:
        if not isinstance(entry, dict) or set(entry) - _SELECTION_KEYS:
            raise StoryMigrationError("Invalid source selector fields")
        name = entry.get("path")
        selector = entry.get("selector")
        if not isinstance(name, str) or (
            selector is not None and (not isinstance(selector, str) or not selector)
        ):
            raise StoryMigrationError(
                "Provide a source path and a nonempty prefix or null selector"
            )
        path = _source(root, name)
        slot = (path, selector)
        if slot in selectors:
            raise StoryMigrationError(f"Duplicate selection: {name} {selector!r}")
        selectors.add(slot)
        if path not in input_bytes:
            try:
                if not path.is_file():
                    raise OSError("Expected a regular legacy source file")
                input_bytes[path] = path.read_bytes()
            except OSError as exc:
                input_bytes[path] = str(exc)
        raw = input_bytes[path]
        observation = {
            "observation_id": fingerprint(
                {"campaign": campaign, "path": name, "selector": selector}
            ),
            "path": name,
            "selector": selector,
            "disposition": "unresolved",
            "matches": [],
        }
        observations.append(observation)
        if isinstance(raw, str):
            observation["reason"] = f"Source unavailable: {raw}"
            continue
        observation["source_sha256"] = digest(raw)
        try:
            text = raw.decode("utf-8")
        except UnicodeError:
            observation.update(disposition="unsupported", reason="Source is not UTF-8")
            continue
        matches = [
            {"line": index, "text": line}
            for index, line in enumerate(text.splitlines(keepends=True), 1)
            if selector is not None and line.startswith(selector)
        ]
        if selector is None:
            matches = [{"line": None, "text": text}]
        observation["matches"] = matches
        if len(matches) != 1:
            observation["reason"] = f"Expected one exact match, found {len(matches)}"
            continue
        line = matches[0]["line"]
        if (
            (path, line) in selected_lines
            or (path, None) in selected_lines
            or (
                line is None and any(previous == path for previous, _ in selected_lines)
            )
        ):
            raise StoryMigrationError(f"Overlapping source selections: {name}")
        selected_lines.add((path, line))
        try:
            kind = RecordKind(entry.get("kind"))
        except ValueError:
            observation.update(
                disposition="unsupported", reason="Unsupported record kind"
            )
            continue
        try:
            if kind == RecordKind.PASSAGE and selector is not None:
                raise StoryMigrationError("Passage selection must name the whole file")
            excerpt = matches[0]["text"]
            dependencies = entry.get("dependencies", [])
            if not isinstance(dependencies, list):
                raise StoryMigrationError("Dependencies must be a list")
            for dependency in dependencies:
                stable_id(dependency)
            payload = _payload(kind, entry, raw, text, excerpt)
            identity = entry.get("id")
            if identity is None and kind == RecordKind.MOVE:
                identity = _cells(excerpt)[0]
            source = {
                "path": name,
                "locator": line,
                "sha256": digest(raw),
                "source_revision": entry.get("source_revision") or digest(raw),
                "source_locator": entry.get("source_locator"),
                "excerpt": excerpt,
            }
            observation["record"] = StoryRecord(
                campaign,
                stable_id(identity)
                if identity is not None
                else "candidate-" + observation["observation_id"],
                kind,
                source,
                payload,
                tuple(dependencies),
            ).encode()
            if identity is None:
                observation.update(
                    reason="Durable identity requires an explicit mapping",
                    identity_review=True,
                )
            else:
                observation["disposition"] = "mapped"
        except (StoryMigrationError, TypeError) as exc:
            disposition = (
                "unresolved"
                if kind in {RecordKind.PASSAGE, RecordKind.RULING, RecordKind.MOVE}
                else "unsupported"
            )
            observation.update(disposition=disposition, reason=str(exc))
    identities = Counter(
        item["record"]["id"] for item in observations if item["disposition"] == "mapped"
    )
    available = {
        item["record"]["id"]: item["record"]
        for item in observations
        if item["disposition"] == "mapped" and identities[item["record"]["id"]] == 1
    }
    for item in observations:
        if item["disposition"] != "mapped":
            continue
        record = item["record"]
        if identities[record["id"]] > 1:
            item.update(
                disposition="unresolved", reason=f"Duplicate record ID: {record['id']}"
            )
        else:
            for target in record["dependencies"]:
                related = available.get(target)
                if (
                    related is None
                    or target == record["id"]
                    or (
                        record["kind"] in {"view", "passage"}
                        and related["kind"] != "ruling"
                    )
                ):
                    item.update(
                        disposition="unresolved",
                        dependency_review=True,
                        reason=f"Missing or incompatible dependency: {target}",
                    )
                    break
    report = {
        "version": VERSION,
        "campaign": campaign,
        "source_root": str(root),
        "selection": selection,
        "observations": observations,
    }
    return {**report, "preview_id": fingerprint(report)}


def preview(campaign_dir: Path, selection: Path, output: Path) -> dict:
    root = campaign_dir.resolve(strict=True)
    if not root.is_dir():
        raise StoryMigrationError("Campaign root must be a directory")
    _outside(output, root)
    report = _inventory(root, mapping(selection.read_bytes()))
    with stage_output(output) as staging:
        (staging / "preview.yaml").write_bytes(yaml_bytes(report))
    return report


def _resolve_identities(report: dict, dispositions: Path | None) -> list[dict]:
    decisions = {}
    if dispositions is not None:
        supplied = mapping(dispositions.read_bytes())
        if supplied.get("preview_id") != report["preview_id"]:
            raise StoryMigrationError("GM disposition references a stale preview")
        rows = supplied.get("decisions")
        if not isinstance(rows, list):
            raise StoryMigrationError("GM dispositions must contain a decisions list")
        for row in rows:
            if not isinstance(row, dict) or not isinstance(
                row.get("observation_id"), str
            ):
                raise StoryMigrationError("Invalid GM disposition")
            if row["observation_id"] in decisions:
                raise StoryMigrationError("Duplicate GM disposition")
            decisions[row["observation_id"]] = row
    records, blocked = [], []
    for observation in report["observations"]:
        record = observation.get("record")
        decision = decisions.pop(observation["observation_id"], None)
        if decision is not None:
            if (
                not observation.get("identity_review")
                or decision.get("source_sha256") != observation.get("source_sha256")
                or not isinstance(decision.get("approval"), str)
                or not decision["approval"].strip()
            ):
                raise StoryMigrationError(
                    "Disposition must approve an unresolved identity and match its source"
                )
            record = StoryRecord(
                record["campaign"],
                stable_id(decision.get("record_id")),
                RecordKind(record["kind"]),
                {**record["source"], "identity_approval": decision["approval"]},
                record["payload"],
                tuple(record["dependencies"]),
            ).encode()
        elif observation["disposition"] != "mapped" and not observation.get(
            "dependency_review"
        ):
            blocked.append(
                f"{observation['path']}: {observation['disposition']} ({observation['reason']})"
            )
            continue
        records.append(record)
    if decisions:
        raise StoryMigrationError("Disposition refers to an unselected observation")
    if blocked:
        raise StoryMigrationError(
            "Re-preview unresolved or unsupported observations: " + "; ".join(blocked)
        )
    validate_records(records, report["campaign"])
    return records


def prepare(
    campaign_dir: Path,
    preview_file: Path,
    output: Path,
    dispositions: Path | None = None,
) -> dict:
    root = campaign_dir.resolve(strict=True)
    _outside(output, root)
    saved = mapping(preview_file.read_bytes())
    if (
        saved.get("version") != VERSION
        or saved.get("source_root") != str(root)
        or not isinstance(saved.get("selection"), dict)
    ):
        raise StoryMigrationError(
            "Preview version or campaign mismatch. Create a new preview"
        )
    current = _inventory(root, saved["selection"])
    if current != saved:
        raise StoryMigrationError("Preview is stale or altered. Create a new preview")
    records = _resolve_identities(current, dispositions)
    passages = {}
    for record in records:
        if record["kind"] == "passage":
            content = _source(root, record["source"]["path"]).read_bytes()
            if digest(content) != record["payload"]["sha256"]:
                raise StoryMigrationError(
                    "Approved passage became stale during preparation"
                )
            passages[record["id"]] = content
    if _inventory(root, saved["selection"]) != current:
        raise StoryMigrationError("Legacy sources became stale during preparation")
    return save_snapshot(output, current, records, passages)


def rebuild(snapshot: Path, output: Path) -> dict:
    _outside(output, snapshot)
    manifest, records, passages = load_snapshot(snapshot)
    by_id = {record["id"]: record for record in records}
    views, reviews = {}, []
    for record in records:
        identity, kind = record["id"], record["kind"]
        if kind == "view":
            target = by_id[record["dependencies"][0]]
            views[identity] = {
                "ruling": target["id"],
                "value": target["payload"]["value"],
            }
        if kind == "passage":
            changed = [
                target
                for target, value in record["payload"]["approved_against"].items()
                if by_id[target]["payload"]["value"] != value
            ]
            if changed:
                revisions = {target: by_id[target]["revision"] for target in changed}
                reviews.append(
                    {
                        "id": fingerprint(
                            {"passage": record["revision"], "rulings": revisions}
                        ),
                        "passage": identity,
                        "depends_on": changed,
                        "status": "revision_requires_review",
                        "replacement": None,
                    }
                )
    result = {
        "audience": "gm",
        "campaign": manifest["campaign"],
        "snapshot_id": manifest["snapshot_id"],
        "moves": {r["id"]: r["payload"] for r in records if r["kind"] == "move"},
        "rulings": {
            r["id"]: r["payload"]["value"] for r in records if r["kind"] == "ruling"
        },
        "views": views,
        "reviews": reviews,
        "approved_passages": {
            key: digest(content) for key, content in passages.items()
        },
    }
    headings = {
        "retreat": "the retreat",
        "undying_temple": "entry into the Undying Temple",
    }
    lines = ["# Story migration preview (GM only)", "", "## Rulings", ""]
    lines.extend(
        f"- {key}: closes at {headings[value]}"
        for key, value in result["rulings"].items()
    )
    lines.extend(
        f"- {key}: closes at {headings[view['value']]}" for key, view in views.items()
    )
    lines.extend(f"- {key}: {move['state']}" for key, move in result["moves"].items())
    lines.extend(f"- Review required for {item['passage']}" for item in reviews)
    content = "\n".join(lines).encode("utf-8") + b"\n"
    for key, passage in passages.items():
        content += f"\n## {key}\n\n".encode("utf-8") + passage + b"\n"
    with stage_output(output) as staging:
        (staging / "observations.yaml").write_bytes(yaml_bytes(result))
        (staging / "prep.md").write_bytes(content)
    return result


def rehearse(sandbox_dir: Path, snapshot: Path) -> dict:
    """Exercise the real selector switch against a fresh synthetic authority."""
    from .rehearsal import run_rehearsal

    return run_rehearsal(sandbox_dir, snapshot)
