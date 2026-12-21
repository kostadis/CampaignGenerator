"""Offline checks for the reviewed #769 snapshot, independent of installed scripts."""
import json
import re
from pathlib import Path

import pytest

FILE = Path(__file__).resolve().parents[1] / "docs/cli/capability-inventory.json"
COLLECTIONS = "registrations entries operations choices observations decisions".split()


def unique(pairs):
    result = dict(pairs)
    assert len(result) == len(pairs), "duplicate key"
    return result


def read(raw):
    data = json.loads(raw, object_pairs_hook=unique)
    assert data["version"] == 1
    assert re.fullmatch("[0-9a-f]{40}", data["revision"])
    for key in COLLECTIONS:
        assert isinstance(data.get(key), list)
        field = "name" if key in ("entries", "registrations") else "id"
        ids = [row[field] for row in data[key]]
        assert all(isinstance(i, str) and i.strip() for i in ids)
        assert len(set(ids)) == len(ids)
    return data


def test_reader():
    minimal = dict.fromkeys(COLLECTIONS, [])
    minimal.update(version=1, revision="a" * 40)
    assert read(json.dumps(minimal)) == minimal
    for patch in ({"version": 2}, {"revision": "bad"}, {"entries": [{"name": "a"}] * 2}):
        with pytest.raises(AssertionError):
            read(json.dumps(minimal | patch))
    with pytest.raises(AssertionError):
        read('{"version":1,' + json.dumps(minimal)[1:])
    del minimal["entries"]
    with pytest.raises(AssertionError):
        read(json.dumps(minimal))


SURVEY = set("""
new_workspace configure_mcp configure_openclaw_mcp players migrate_wiring library
provenance rpg_retriever dossier_proposer query_rpg_lib apply_ingest_manifest
suggest_conversion fivetools_catalog fivetools_ingest convert_book sheet_frontmatter
registry spell_canon npc_agent sd_agent sd_compose sd_corrections sd_review
summary_pronouns voice_lint arc_triggers event_spine normalize_bible_headings
ensemble ensemble_extract ensemble_merge extract_facts calibrate_embed
split_chapters summary_map synthesise_facts kanka_push kanka_sync
""".split())


def check_mapping(entry, names):
    name = entry["name"]
    assert entry["source"]
    if entry["registration"] is None:
        assert entry["prefix"] is None
        finding = entry["finding"]
        assert finding["reason"]
        if finding["status"] == "retired":
            assert finding["source"]
        else:
            assert finding["status"] == "pending" and finding["issue"] > 0
        return
    assert entry["registration"] in names
    assert entry["prefix"][0] == entry["registration"]
    assert entry["prefix"] == (["migrate", "wiring"] if name == "migrate_wiring" else [name])


def test_mapping_boundaries():
    entry = dict(name="migrate_wiring", source="dispatch", registration="migrate",
                 prefix=["migrate", "players_config"])
    with pytest.raises(AssertionError):
        check_mapping(entry, {"migrate"})
    entry.update(registration=None, prefix=None, finding={"reason": "missing", "status": "pending", "issue": 769})
    check_mapping(entry, set())
    entry["finding"]["issue"] = 0
    with pytest.raises(AssertionError):
        check_mapping(entry, set())


def test_reconciliation():
    data = read(FILE.read_text())
    assert data["revision"] == "8f8b3643c20a23c5826f8d581ba9238143bb8916"
    assert data["survey"] == "https://github.com/kostadis/CampaignGenerator/issues/769"
    assert {row["name"] for row in data["entries"]} == SURVEY
    registrations = {r["name"]: r for r in data["registrations"]}
    assert len(registrations) == 81
    assert len({r["target"] for r in registrations.values()}) == 81
    for name, row in registrations.items():
        assert row["role"] in {"workflow", "hub", "service", "launcher", "utility"}
        assert row["scope"] == ("partial" if name == "migrate" else
                                "survey" if name in SURVEY else "outside")
    for entry in data["entries"]:
        check_mapping(entry, registrations)


def fields(row, keys):
    for key in keys.split():
        assert row.get(key), (row.get("id"), key)


def check_choices(data):
    operations = {op["id"] for op in data["operations"]}
    seen, cases, invocations = {}, {}, set()
    evidence = {e["id"]: e for e in data["observations"]}
    for c in data["choices"]:
        op = c["operation"]
        assert op in operations
        fields(c, "name kind domain case finding")
        assert isinstance(c["required"], bool) and isinstance(c["repeatable"], bool)
        assert "default" in c and "ui_constraint" in c
        assert c["kind"] in {"invoke", "positional", "option"}
        if c["kind"] == "invoke":
            invocations.add(op)
        names = [c["name"], *c["aliases"]]
        assert len(set(names)) == len(names)
        for name in names:
            assert seen.setdefault((op, name), c["name"]) == c["name"]
        group = cases.setdefault((op, c["name"]), set())
        assert c["case"] not in group
        group.add(c["case"])
        f = c["finding"]
        if f["status"] in ("direct", "parent"):
            assert f.get("observation") in evidence
            proof = evidence[f["observation"]]
            fields(proof, "screen control prerequisites input execution result references")
            assert c["id"] in proof["input"]
            assert not c["ui_constraint"]
            if c["kind"] != "invoke":
                assert any(v != c["default"] for v in proof["input"][c["id"]])
    assert invocations == operations
    for group in cases.values():
        assert group in ({"all"}, {"explicit", "omitted"})


def test_choices():
    check_choices(read(FILE.read_text()))


@pytest.mark.parametrize("problem", ["missing", "overlap", "alias", "forced", "unsubmitted", "default"])
def test_incomplete_choice(problem):
    data = read(FILE.read_text())
    target = next(c for c in data["choices"] if c["id"] == "migrate wiring:--force")
    if problem == "missing":
        data["choices"] = [c for c in data["choices"] if c["kind"] != "invoke"]
    elif problem == "overlap":
        data["choices"].append(dict(target, id="another", case="explicit"))
    elif problem == "alias":
        target["aliases"].append("--target")
    elif problem == "forced":
        target["ui_constraint"] = "always on"
    elif problem == "unsubmitted":
        data["observations"].clear()
    else:
        data["observations"][0]["input"][target["id"]] = [False]
    with pytest.raises(AssertionError):
        check_choices(data)


APPROVED = set("""configure_mcp configure_openclaw_mcp apply_ingest_manifest
normalize_bible_headings calibrate_embed kanka_push kanka_sync library""".split())
NATIVE = {"Summary Native", "Grounding Native"}


def issue(row):
    assert type(row.get("issue")) is int and row["issue"] > 0


def check_lifecycle(life):
    fields(life, "state source remaining_use")
    assert "successor" in life
    assert life["state"] in {"current", "review", "deprecated", "retired"}
    if life["state"] in {"review", "deprecated"}:
        issue(life)
        fields(life, "decision")
    for use in life.get("uses", []):
        fields(use, "workflow")
        check_lifecycle(use)
        if use["workflow"] == "Legacy Ensemble":
            assert use["state"] == "deprecated"
        if use["workflow"] in NATIVE:
            assert use["state"] == "current"


def check_findings(data):
    ops = {op["id"]: op for op in data["operations"]}
    entries = {row["name"]: row for row in data["entries"]}
    registered = {row["name"] for row in data["registrations"]}
    assert {op["entry"] for op in ops.values()} == SURVEY
    for op in ops.values():
        fields(op, "definition lifecycle")
        prefix = entries[op["entry"]]["prefix"]
        assert op["path"][:len(prefix)] == prefix
        assert op["id"] == " ".join(op["path"])
        check_lifecycle(op["lifecycle"])

    decisions = {d["id"]: d for d in data["decisions"]}
    assert set(decisions) == APPROVED
    grants = {}
    for key, d in decisions.items():
        fields(d, "human reason source date choices")
        assert d["date"] == ("2026-11-20" if key == "library" else "2026-12-21")
        assert d["source"].startswith("specs/044-" if key == "library" else "specs/070-")
        for choice_id in d["choices"]:
            assert choice_id not in grants
            grants[choice_id] = key
    edges = {}
    for c in data["choices"]:
        op = ops[c["operation"]]
        finding = c["finding"]
        status = finding["status"]
        life = c.get("lifecycle", op["lifecycle"])
        check_lifecycle(life)
        if status == "exempt":
            assert grants.pop(c["id"]) == finding["decision"] == op["entry"]
        elif status == "pending":
            fields(finding, "reason")
            issue(finding)
        elif status == "retired":
            fields(finding, "source reason")
            assert life["state"] == "retired"
        elif status == "parent":
            fields(finding, "parent comparison observation")
            fields(finding["comparison"], "input standalone effects result")
            parent = finding["parent"]
            assert parent.split()[0] in registered
            edges.setdefault(op["id"], set()).add(parent)
        else:
            assert status == "direct"
    assert not grants

    def visit(path, ancestors):
        assert path not in ancestors
        for parent in edges.get(path, ()):
            visit(parent, ancestors | {path})

    for path in edges:
        visit(path, set())


def test_snapshot_findings():
    check_findings(read(FILE.read_text()))


@pytest.mark.parametrize("problem", ["scope", "cycle", "missing", "comparison", "retired",
                                     "issue", "legacy"])
def test_reject_bad_findings(problem):
    data = read(FILE.read_text())
    c = next(c for c in data["choices"] if c["id"] == "players check:@run")
    if problem == "scope":
        data["decisions"][0]["choices"].append(c["id"])
    elif problem == "retired":
        c["finding"] = dict(status="retired", source="legacy label", reason="old")
    elif problem == "issue":
        del c["finding"]["issue"]
    elif problem == "legacy":
        op = next(o for o in data["operations"] if o["id"] == "ensemble")
        op["lifecycle"]["uses"][0]["state"] = "current"
    else:
        c["finding"] = dict(status="parent", observation="example",
                            parent="players check" if problem == "cycle" else "cg",
                            comparison=dict.fromkeys(("input", "standalone", "effects", "result"), "checked"))
        if problem == "missing":
            c["finding"]["parent"] = "unknown"
        if problem == "comparison":
            del c["finding"]["comparison"]["effects"]
    with pytest.raises(AssertionError):
        check_findings(data)


def test_reviewed_coverage_and_cases():
    data = read(FILE.read_text())
    choices = {c["id"]: c for c in data["choices"]}
    # Protect this historical snapshot from accidental truncation. #810 owns live drift.
    assert len(data["operations"]) == 81 and len(choices) == 683
    for proof in data["observations"]:
        for key, values in proof["input"].items():
            assert values and choices[key]["finding"]["observation"] == proof["id"]
    assert choices["migrate wiring:--target#omitted"]["finding"]["status"] == "pending"
    assert choices["migrate wiring:--target#explicit"]["finding"]["status"] == "direct"
    assert choices["players check:--style-dir"]["repeatable"]
    assert choices["sd_corrections apply:@run"]["finding"]["status"] == "direct"
    for op in ("sd_corrections import", "sd_corrections check", "fivetools_ingest"):
        assert choices[op + ":@run"]["finding"]["status"] == "pending"
    assert choices["kanka_push:@run"]["finding"]["decision"] == "kanka_push"
    assert choices["library search:@run"]["finding"]["decision"] == "library"
    assert choices["synthesise_facts:--aliases"]["lifecycle"]["successor"] == "--registry"
    assert choices["ensemble_merge:@run"]["finding"]["issue"] == 809
    uses = choices["registry triage-candidates:--source"]["lifecycle"]["uses"]
    assert {u["workflow"] for u in uses if u["state"] == "current"} == {"Summary Native"}


def test_workflow_boundaries():
    data = read(FILE.read_text())
    for op in data["operations"]:
        if op["entry"] in {"ensemble", "ensemble_extract", "ensemble_merge", "extract_facts",
                            "synthesise_facts", "summary_map"}:
            life = op["lifecycle"]
            assert life["state"] == "deprecated" and life["issue"] == 809
            assert life["uses"] and all(u["state"] != "current" for u in life["uses"])


def test_parent_path_requires_a_terminal_workflow():
    data = read(FILE.read_text())
    c = next(c for c in data["choices"] if c["id"] == "ensemble_merge:@run")
    # Synthetic positive example only. The real snapshot has no verified parent.
    c["finding"] = dict(status="parent", parent="ensemble_batch", observation="fixture",
                        comparison=dict(input="saved", standalone="yes",
                                        effects="merge only", result="updated"))
    check_findings(data)
