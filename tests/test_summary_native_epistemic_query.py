"""Unit, real Lean 4 integration, performance, and Phandalin temp-copy smoke tests for `epistemic query` (#827)."""

from __future__ import annotations

import ast
import hashlib
import json
from pathlib import Path
import re
import shutil
import time
from typing import Any

import pytest
import yaml

from pipelines.summary_native import cli as summary_native_cli
from pipelines.summary_native.epistemic import (
    ChapterRecord,
    EPISTEMIC_CONFIG_ERROR,
    EPISTEMIC_LOCK_MISSING,
    EPISTEMIC_LOCK_TAMPERED,
    EPISTEMIC_NOT_INITIALIZED,
    EPISTEMIC_SCHEMA_INVALID,
    EPISTEMIC_SYMLINK_FORBIDDEN,
    EPISTEMIC_UNAPPROVED_CHAPTERS,
    EPISTEMIC_VOCAB_UNKNOWN,
    EXIT_OK,
    EXIT_USAGE,
    EXIT_VIOLATION,
    EpistemicEvent,
    VocabManifest,
    query as epistemic_query_mod,
    query_epistemic_ledger,
)
from pipelines.summary_native.epistemic.locks import build_lock_manifest, write_locks
from pipelines.summary_native.epistemic.transpile import write_chapter_and_history_lean
from test_retrieve_render_isolation import (
    RENDER_NAMES,
    RETRIEVAL_NAMES,
    _collect_call_names,
    _function_bodies,
)

REPO_ROOT = Path(__file__).resolve().parent.parent
PHANDALIN_DIR = Path.home() / "phandalin" / "Phandalin"
_UNESCAPED_PIPE_RE = re.compile(r"(?<!\\)(?:\\\\)*\|")


def _run_cli(
    capsys: pytest.CaptureFixture[str],
    argv: list[str],
) -> tuple[int, str, str]:
    capsys.readouterr()
    rc = summary_native_cli.main(argv)
    captured = capsys.readouterr()
    return rc, captured.out, captured.err


def _run_json(
    capsys: pytest.CaptureFixture[str],
    argv: list[str],
) -> tuple[int, dict[str, Any]]:
    rc, out, _ = _run_cli(capsys, argv)
    return rc, json.loads(out)


def _snapshot_tree(root: Path) -> dict[str, str]:
    """Return `{rel_posix_path: sha256}` across every file under `root`."""
    snap: dict[str, str] = {}
    for path in sorted(root.rglob("*")):
        rel = path.relative_to(root).as_posix()
        if path.is_symlink():
            snap[rel] = f"symlink->{path.readlink()}"
        elif path.is_file():
            snap[rel] = hashlib.sha256(path.read_bytes()).hexdigest()
        elif path.is_dir():
            snap[rel] = "dir"
    return snap


def _write_intrigue_campaign(campaign_dir: Path) -> None:
    """Create a multi-faction intrigue fixture covering multi-faction, unaffiliated, and empty-faction cases."""
    (campaign_dir / "docs").mkdir(parents=True, exist_ok=True)
    (campaign_dir / "config").mkdir(parents=True, exist_ok=True)
    (campaign_dir / "config" / "config.yaml").write_text("documents: []\n", encoding="utf-8")

    registry_data = {
        "version": 1,
        "campaign": "phandalin-query-test",
        "entities": [
            {"name": "Sister Kaella", "type": "npc", "aliases": ["Kaella"]},
            {"name": "The Carver", "type": "npc", "aliases": ["Carver"]},
            {"name": "Borg the Hammer", "type": "npc", "aliases": ["Borg"]},
            {"name": "Skippy", "type": "npc"},
            {"name": 'Alfonse "Big Al" Kalazorn', "type": "npc", "aliases": ["Big Al"]},
            {"name": "Lathander", "type": "deity", "aliases": ["Morninglord"]},
            {"name": "Carver's Gang", "type": "faction", "aliases": ["Carvers"]},
            {"name": "Harpers", "type": "faction"},
            {"name": "Lord's Alliance", "type": "faction"},
        ],
    }
    (campaign_dir / "docs" / "entity_registry.yaml").write_text(
        yaml.safe_dump(registry_data, sort_keys=False),
        encoding="utf-8",
    )

    party_data = {
        "characters": [
            {"name": "Brewbarry", "sheet": "docs/sheets/brewbarry.md"},
            {"name": "Vukradin", "sheet": "docs/sheets/vukradin.md", "aliases": ["Vucravinios"]},
            {"name": "Valphine Sotorra", "sheet": "docs/sheets/valphine.md", "aliases": ["Valphine"]},
            {"name": "Soma", "sheet": "docs/sheets/soma.md"},
        ]
    }
    (campaign_dir / "config" / "party.yaml").write_text(
        yaml.safe_dump(party_data, sort_keys=False),
        encoding="utf-8",
    )


def _seed_verified_multi_chapter_ledger(
    campaign_dir: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Initialize and approve Chapters 16, 17, and 19 covering every provenance & deception state."""
    _write_intrigue_campaign(campaign_dir)
    (campaign_dir / "docs" / "epistemic").mkdir(parents=True, exist_ok=True)

    secrets_data = {
        "version": 1,
        "secrets": [
            {
                "id": "temple_funded_by_kaella_blood_money",
                "summary": "Sister Kaella financed the shrine rebuild using the Carver's extortion silver.",
                "allow_direct_discovery": True,
                "initial_knowers": ["Sister Kaella", "The Carver"],
                "tags": ["shrine", "intrigue"],
            },
            {
                "id": "carver_true_identity",
                "summary": "The Carver's true civilian identity behind the iron mask.",
                "allow_direct_discovery": False,
                "initial_knowers": ["The Carver", "Sister Kaella"],
            },
            {
                "id": "forgotten_vault_cipher",
                "summary": "The passphrase opening Tresendar's sealed lower vault.",
                "allow_direct_discovery": True,
                "initial_knowers": [],
            },
        ],
        "faction_members": {
            "Carver's Gang": ["The Carver", "Borg the Hammer", "Skippy"],
            # Valphine belongs to BOTH "The Party" (from party.yaml) and "Harpers":
            "Harpers": ["Valphine Sotorra"],
            # "Lord's Alliance" intentionally left with 0 members to test 0/0 empty rollup!
        },
    }
    (campaign_dir / "docs" / "epistemic" / "secrets.yaml").write_text(
        yaml.safe_dump(secrets_data, sort_keys=False),
        encoding="utf-8",
    )

    rc_init, _ = _run_json(
        capsys,
        ["epistemic", "init", "--campaign-dir", str(campaign_dir), "--json"],
    )
    assert rc_init == EXIT_OK

    # Chapter 16: direct discovery, two active cover stories on Brewbarry (with pipe | and Unicode
    # line separator U+2028), one cover story on Vukradin (superseded in Ch 17), and a cover story
    # on Borg for `forgotten_vault_cipher` (0/3 truth knowers + 1 active lie -> LIE 0/3).
    ch16 = {
        "version": 1,
        "chapter": 16,
        "events": [
            {
                "scene": "016.02",
                "kind": "discovered",
                "actor": "Soma",
                "secret": "temple_funded_by_kaella_blood_money",
            },
            {
                "scene": "016.03",
                "kind": "deceived",
                "speaker": "Sister Kaella",
                "listener": "Brewbarry",
                "secret": "temple_funded_by_kaella_blood_money",
                "claim": r"Every coin came from Neverwinter tithes | audited\|signed" + "\u2028by the abbey.",
            },
            {
                "scene": "016.04",
                "kind": "deceived",
                "speaker": "The Carver",
                "listener": "Vukradin",
                "secret": "temple_funded_by_kaella_blood_money",
                "claim": "Kaella refused my silver and cursed my name.",
            },
            {
                "scene": "016.05",
                "kind": "deceived",
                "speaker": "The Carver",
                "listener": "Brewbarry",
                "secret": "temple_funded_by_kaella_blood_money",
                "claim": "Lord's Alliance envoys paid for the shrine timbers.",
            },
            {
                "scene": r"016.07\|vault",
                "kind": "deceived",
                "speaker": "Sister Kaella",
                "listener": "Borg the Hammer",
                "secret": "forgotten_vault_cipher",
                "claim": "The vault opens when you speak 'Dawnfire' thrice.",
            },
        ],
    }
    (campaign_dir / "docs/epistemic/chapters/ch016.json").write_text(
        json.dumps(ch16, ensure_ascii=False),
        encoding="utf-8",
    )
    assert (
        _run_json(
            capsys,
            ["epistemic", "approve", "--chapter", "16", "--campaign-dir", str(campaign_dir), "--json"],
        )[0]
        == EXIT_OK
    )

    # Chapter 17: Soma reveals truth to Vukradin (superseding Ch 16 lie!), Kaella reveals Carver's
    # identity to Skippy, and Skippy dies.
    ch17 = {
        "version": 1,
        "chapter": 17,
        "events": [
            {
                "scene": "017.01",
                "kind": "revealed",
                "speaker": "Soma",
                "listener": "Vukradin",
                "secret": "temple_funded_by_kaella_blood_money",
            },
            {
                "scene": "017.02",
                "kind": "revealed",
                "speaker": "Kaella",
                "listener": "Skippy",
                "secret": "carver_true_identity",
            },
            {
                "scene": "017.03",
                "kind": "died",
                "actor": "Skippy",
            },
        ],
    }
    (campaign_dir / "docs/epistemic/chapters/ch017.json").write_text(
        json.dumps(ch17),
        encoding="utf-8",
    )
    assert (
        _run_json(
            capsys,
            ["epistemic", "approve", "--chapter", "17", "--campaign-dir", str(campaign_dir), "--json"],
        )[0]
        == EXIT_OK
    )

    # Chapter 19: Soma uses speakWithDead on Skippy's corpse to learn `carver_true_identity`, then
    # reveals it to Valphine (multi-faction: The Party + Harpers) and Big Al (unaffiliated).
    ch19 = {
        "version": 1,
        "chapter": 19,
        "events": [
            {
                "scene": "019.01",
                "kind": "speakWithDead",
                "caster": "Soma",
                "corpse": "Skippy",
                "secret": "carver_true_identity",
            },
            {
                "scene": "019.02",
                "kind": "revealed",
                "speaker": "Soma",
                "listener": "Valphine",
                "secret": "carver_true_identity",
            },
            {
                "scene": "019.03",
                "kind": "revealed",
                "speaker": "Soma",
                "listener": "Big Al",
                "secret": "carver_true_identity",
            },
        ],
    }
    (campaign_dir / "docs/epistemic/chapters/ch019.json").write_text(
        json.dumps(ch19),
        encoding="utf-8",
    )
    assert (
        _run_json(
            capsys,
            ["epistemic", "approve", "--chapter", "19", "--campaign-dir", str(campaign_dir), "--json"],
        )[0]
        == EXIT_OK
    )


def test_worktree_module_not_shadowed_by_editable_pth() -> None:
    """Guard against `.pth` shadowing and verify untracked `query.py` obeys all AST seam rules."""
    assert Path(epistemic_query_mod.__file__).resolve().is_relative_to(REPO_ROOT)

    for rel in (
        "pipelines/summary_native/epistemic/query.py",
        "pipelines/summary_native/epistemic/lean_runner.py",
        "pipelines/summary_native/epistemic/cli.py",
    ):
        path = REPO_ROOT / rel
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        all_calls = _collect_call_names(tree)
        assert "make_client" not in all_calls, f"{rel} must not call make_client directly"
        assert not (all_calls & RETRIEVAL_NAMES), f"{rel} must not invoke RLM retrieval calls"
        if rel.endswith("query.py"):
            assert not (all_calls & RENDER_NAMES), f"{rel} must not invoke render/LLM APIs"
        for fn_name, fn_node in _function_bodies(tree):
            fn_calls = _collect_call_names(fn_node)
            assert not (fn_calls & RETRIEVAL_NAMES and fn_calls & RENDER_NAMES), (
                f"{rel}::{fn_name} mixes retrieval and render"
            )


def test_us1_secret_and_actor_provenance_deceptions_and_dead_markers(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """US1: `--secret` and `--actor` report all 4 provenance kinds, `[DEAD]`, and active vs. superseded lies."""
    campaign_dir = tmp_path / "us1_campaign"
    _seed_verified_multi_chapter_ledger(campaign_dir, capsys)
    before_snap = _snapshot_tree(campaign_dir)

    # 1. `--secret temple_funded_by_kaella_blood_money` (JSON + human)
    rc_s1, env_s1 = _run_json(
        capsys,
        [
            "epistemic",
            "query",
            "--campaign-dir",
            str(campaign_dir),
            "--secret",
            "temple_funded_by_kaella_blood_money",
            "--json",
        ],
    )
    assert rc_s1 == EXIT_OK
    assert env_s1["ok"] is True
    data_s1 = env_s1["data"]
    assert data_s1["verified"] is True
    assert data_s1["allow_unapproved"] is False
    assert data_s1["approved_chapters"] == [16, 17, 19]
    assert data_s1["evaluated_chapters"] == [16, 17, 19]
    assert data_s1["unapproved_chapters"] == []

    # Exact chronological order: initial knowers first (in secrets.yaml order), then Ch 16 Soma, Ch 17 Vukradin.
    assert [k["actor"] for k in data_s1["knowers"]] == [
        "Sister Kaella",
        "The Carver",
        "Soma",
        "Vukradin",
    ]
    assert [k["provenance"] for k in data_s1["knowers"]] == [
        "initial",
        "initial",
        "ch016 016.02, direct discovery",
        "ch017 017.01, revealed by Soma",
    ]
    # Active deceptions: both lies fed to Brewbarry preserved in chronological order; Vukradin's lie superseded!
    assert [(d["listener"], d["scene"], d["status"]) for d in data_s1["active_deceptions"]] == [
        ("Brewbarry", "016.03", "active"),
        ("Brewbarry", "016.05", "active"),
    ]
    assert [(d["listener"], d["scene"], d["status"]) for d in data_s1["superseded_deceptions"]] == [
        ("Vukradin", "016.04", "superseded"),
    ]

    rc_s1_h, out_s1_h, err_s1_h = _run_cli(
        capsys,
        [
            "epistemic",
            "query",
            "--campaign-dir",
            str(campaign_dir),
            "--secret",
            "temple_funded_by_kaella_blood_money",
        ],
    )
    assert rc_s1_h == EXIT_OK
    assert err_s1_h == ""
    assert "Ledger Status: VERIFIED (approved chapters: [16, 17, 19])" in out_s1_h
    assert "Soma (ch016 016.02, direct discovery)" in out_s1_h
    assert "Vukradin (ch017 017.01, revealed by Soma)" in out_s1_h
    assert "superseded: learned truth via ch017 017.01, revealed by Soma" in out_s1_h

    # 2. `--secret carver_true_identity`: multi-faction Valphine is NOT double-counted in unique knowers,
    # Skippy is marked `[DEAD]`, Soma has `speakWithDead on Skippy`, and Big Al is in unaffiliated knowers.
    rc_s2, env_s2 = _run_json(
        capsys,
        [
            "epistemic",
            "query",
            "--campaign-dir",
            str(campaign_dir),
            "--secret",
            "carver_true_identity",
            "--json",
        ],
    )
    assert rc_s2 == EXIT_OK
    data_s2 = env_s2["data"]
    assert data_s2["knowers_count"] == 6
    assert [k["actor"] for k in data_s2["knowers"]] == [
        "The Carver",
        "Sister Kaella",
        "Skippy",
        "Soma",
        "Valphine Sotorra",
        'Alfonse "Big Al" Kalazorn',
    ]
    by_actor = {k["actor"]: k for k in data_s2["knowers"]}
    assert by_actor["Skippy"]["actor_dead"] is True
    assert by_actor["Skippy"]["provenance"] == "ch017 017.02, revealed by Sister Kaella"
    assert by_actor["Soma"]["provenance"] == "ch019 019.01, speakWithDead on Skippy"
    assert [k["actor"] for k in data_s2["unaffiliated_knowers"]] == [
        "Sister Kaella",
        'Alfonse "Big Al" Kalazorn',
    ]
    assert "Skippy [DEAD]" in data_s2["rendered"]
    assert "speakWithDead on Skippy" in data_s2["rendered"]

    # 3. `--actor` case-insensitive alias lookup ("vucravinios" -> "Vukradin", "skippy" -> dead, "big al" -> unaffiliated)
    rc_vuk, env_vuk = _run_json(
        capsys,
        [
            "epistemic",
            "query",
            "--campaign-dir",
            str(campaign_dir),
            "--actor",
            "vucravinios",
            "--json",
        ],
    )
    assert rc_vuk == EXIT_OK
    d_vuk = env_vuk["data"]
    assert d_vuk["target"] == "Vukradin"
    assert d_vuk["life_status"] == "alive"
    assert d_vuk["factions"] == ["The Party"]
    assert [k["secret"] for k in d_vuk["known_secrets"]] == ["temple_funded_by_kaella_blood_money"]
    assert d_vuk["active_deceptions"] == []
    assert len(d_vuk["superseded_deceptions"]) == 1
    assert [u["id"] for u in d_vuk["unknown_secrets"]] == [
        "carver_true_identity",
        "forgotten_vault_cipher",
    ]

    rc_skip, env_skip = _run_json(
        capsys,
        ["epistemic", "query", "--campaign-dir", str(campaign_dir), "--actor", "skippy", "--json"],
    )
    assert rc_skip == EXIT_OK
    assert env_skip["data"]["dead"] is True
    assert env_skip["data"]["life_status"] == "dead"
    assert "DEAD [DEAD]" in env_skip["data"]["rendered"]

    rc_val, env_val = _run_json(
        capsys,
        ["epistemic", "query", "--campaign-dir", str(campaign_dir), "--actor", "Valphine", "--json"],
    )
    assert rc_val == EXIT_OK
    assert env_val["data"]["factions"] == ["Harpers", "The Party"]

    rc_al, env_al = _run_json(
        capsys,
        ["epistemic", "query", "--campaign-dir", str(campaign_dir), "--actor", "big al", "--json"],
    )
    assert rc_al == EXIT_OK
    assert env_al["data"]["target"] == 'Alfonse "Big Al" Kalazorn'
    assert env_al["data"]["factions"] == []
    assert "Factions: (unaffiliated)" in env_al["data"]["rendered"]

    # SC-003: Strictly read-only — zero byte changes anywhere under `campaign_dir`.
    assert _snapshot_tree(campaign_dir) == before_snap


def test_us1_usage_oov_and_default_unapproved_or_tampered_refusals(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """US1 & SC-002: mode errors/OOV exit 2 (with `--json` parity); unapproved drafts & tampering exit 1."""
    # Uninitialized directory -> exit 2 (`EPISTEMIC_NOT_INITIALIZED`)
    uninit_dir = tmp_path / "uninit_campaign"
    _write_intrigue_campaign(uninit_dir)
    rc_uninit, env_uninit = _run_json(
        capsys,
        ["epistemic", "query", "--campaign-dir", str(uninit_dir), "--matrix", "--json"],
    )
    assert rc_uninit == EXIT_USAGE
    assert env_uninit["ok"] is False
    assert env_uninit["code"] == EPISTEMIC_NOT_INITIALIZED

    campaign_dir = tmp_path / "refusal_campaign"
    _seed_verified_multi_chapter_ledger(campaign_dir, capsys)

    # Zero or multiple mode flags or blank strings -> exit 2 (`EPISTEMIC_CONFIG_ERROR`), preserving `--json`.
    for bad_flags in (
        [],
        ["--secret", "carver_true_identity", "--actor", "Soma"],
        ["--faction", "The Party", "--matrix"],
        ["--secret", "   "],
        ["--actor", ""],
        ["--faction", "\t"],
    ):
        rc_j, env_j = _run_json(
            capsys,
            ["epistemic", "query", "--campaign-dir", str(campaign_dir), *bad_flags, "--json"],
        )
        assert rc_j == EXIT_USAGE
        assert env_j["ok"] is False
        assert env_j["code"] == EPISTEMIC_CONFIG_ERROR

        rc_h, out_h, err_h = _run_cli(
            capsys,
            ["epistemic", "query", "--campaign-dir", str(campaign_dir), *bad_flags],
        )
        assert rc_h == EXIT_USAGE
        assert out_h == ""
        assert f"Error [{EPISTEMIC_CONFIG_ERROR}]:" in err_h

    # Out-of-vocabulary target on `--secret`, `--actor`, `--faction` -> exit 2 (`EPISTEMIC_VOCAB_UNKNOWN`),
    # failing fast BEFORE spawning Lean `#eval` in both default and `--allow-unapproved` modes.
    def _forbidden_snapshot(*_a: Any, **_kw: Any) -> Any:
        raise AssertionError("OOV query target must fail fast before Lean snapshot evaluation")

    monkeypatch.setattr(epistemic_query_mod, "eval_epistemic_snapshot", _forbidden_snapshot)
    monkeypatch.setattr(epistemic_query_mod, "eval_ephemeral_preview_snapshot", _forbidden_snapshot)
    for oov_flags in (
        ["--secret", "nonexistent_secret_id"],
        ["--actor", "Lord Neverember"],
        ["--faction", "Zhentarim"],
    ):
        for extra in ([], ["--allow-unapproved"]):
            rc_oov, env_oov = _run_json(
                capsys,
                ["epistemic", "query", "--campaign-dir", str(campaign_dir), *oov_flags, *extra, "--json"],
            )
            assert rc_oov == EXIT_USAGE
            assert env_oov["code"] == EPISTEMIC_VOCAB_UNKNOWN
    monkeypatch.undo()

    # Default refusal when an unapproved candidate `ch020.json` exists -> exit 1 (`EPISTEMIC_UNAPPROVED_CHAPTERS`).
    ch20_path = campaign_dir / "docs/epistemic/chapters/ch020.json"
    ch20_path.write_text(
        json.dumps({"version": 1, "chapter": 20, "events": []}),
        encoding="utf-8",
    )
    rc_unapp, env_unapp = _run_json(
        capsys,
        ["epistemic", "query", "--campaign-dir", str(campaign_dir), "--matrix", "--json"],
    )
    assert rc_unapp == EXIT_VIOLATION
    assert env_unapp["code"] == EPISTEMIC_UNAPPROVED_CHAPTERS
    assert env_unapp["data"]["unapproved_chapters"] == [20]
    assert "approve --chapter 20" in env_unapp["message"]
    assert "--allow-unapproved" in env_unapp["message"]
    ch20_path.unlink()

    # Stray non-chapter file under `docs/epistemic/chapters/` -> exit 1 (`EPISTEMIC_UNAPPROVED_CHAPTERS`).
    stray = campaign_dir / "docs/epistemic/chapters/draft_notes.txt"
    stray.write_text("scratch\n", encoding="utf-8")
    rc_stray, env_stray = _run_json(
        capsys,
        ["epistemic", "query", "--campaign-dir", str(campaign_dir), "--matrix", "--json"],
    )
    assert rc_stray == EXIT_VIOLATION
    assert env_stray["code"] == EPISTEMIC_UNAPPROVED_CHAPTERS
    assert "docs/epistemic/chapters/draft_notes.txt" in env_stray["data"]["unexpected_files"]
    stray.unlink()

    # Tampered locked file (`secrets.yaml`) -> exit 1 (`EPISTEMIC_LOCK_TAMPERED`), even when target is OOV.
    secrets_path = campaign_dir / "docs/epistemic/secrets.yaml"
    orig_secrets = secrets_path.read_bytes()
    secrets_path.write_bytes(orig_secrets + b"# unsynced comment\n")
    for target_flags in (["--matrix"], ["--secret", "nonexistent_secret_id"]):
        rc_tamp, env_tamp = _run_json(
            capsys,
            ["epistemic", "query", "--campaign-dir", str(campaign_dir), *target_flags, "--json"],
        )
        assert rc_tamp == EXIT_VIOLATION
        assert env_tamp["code"] == EPISTEMIC_LOCK_TAMPERED
    secrets_path.write_bytes(orig_secrets)

    # Missing locked file (`Ch017.lean`) -> exit 1 (`EPISTEMIC_LOCK_MISSING`).
    ch17_lean = campaign_dir / "docs/epistemic/lean/Epistemic/Chapters/Ch017.lean"
    orig_ch17_lean = ch17_lean.read_bytes()
    ch17_lean.unlink()
    rc_miss, env_miss = _run_json(
        capsys,
        ["epistemic", "query", "--campaign-dir", str(campaign_dir), "--matrix", "--json"],
    )
    assert rc_miss == EXIT_VIOLATION
    assert env_miss["code"] == EPISTEMIC_LOCK_MISSING
    ch17_lean.write_bytes(orig_ch17_lean)


def test_us2_faction_asymmetries_empty_factions_and_markdown_matrix(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """US2: `--faction` and `--matrix` handle asymmetries, `LIE 0/M`, `ALL (M/M)`, `0/0`, and pipe escaping."""
    campaign_dir = tmp_path / "us2_campaign"
    _seed_verified_multi_chapter_ledger(campaign_dir, capsys)

    # 1. `--faction "the party"` (2/4 asymmetric on two secrets, 0/4 unknown on `forgotten_vault_cipher`)
    rc_party, env_party = _run_json(
        capsys,
        ["epistemic", "query", "--campaign-dir", str(campaign_dir), "--faction", "the party", "--json"],
    )
    assert rc_party == EXIT_OK
    d_party = env_party["data"]
    assert d_party["target"] == "The Party"
    assert d_party["total_members"] == 4
    assert [r["secret"] for r in d_party["asymmetries"]] == [
        "temple_funded_by_kaella_blood_money",
        "carver_true_identity",
    ]
    assert [r["secret"] for r in d_party["unknown_secrets"]] == ["forgotten_vault_cipher"]
    assert d_party["uniformly_known"] == []
    assert "Active Deception: Brewbarry <- lied to by Sister Kaella" in d_party["rendered"]

    # 2. `--faction "carvers"` (alias -> "Carver's Gang"):
    # - `carver_true_identity` has 2/3 knowers (The Carver, Skippy [DEAD]) -> asymmetric
    # - `temple_funded_by_kaella_blood_money` has 1/3 knower (The Carver) -> asymmetric
    # - `forgotten_vault_cipher` has 0/3 knowers + 1 active lie on Borg -> `deceived_only` (`asymmetric: True`!)
    rc_gang, env_gang = _run_json(
        capsys,
        ["epistemic", "query", "--campaign-dir", str(campaign_dir), "--faction", "carvers", "--json"],
    )
    assert rc_gang == EXIT_OK
    d_gang = env_gang["data"]
    assert d_gang["target"] == "Carver's Gang"
    by_sec = {r["secret"]: r for r in d_gang["asymmetries"]}
    assert set(by_sec) == {
        "temple_funded_by_kaella_blood_money",
        "carver_true_identity",
        "forgotten_vault_cipher",
    }
    assert by_sec["forgotten_vault_cipher"]["cell_status"] == "deceived_only"
    assert by_sec["forgotten_vault_cipher"]["knowers_count"] == 0
    assert len(by_sec["forgotten_vault_cipher"]["actively_deceived"]) == 1
    assert "Skippy [DEAD]" in d_gang["rendered"]

    # 3. `--faction "Harpers"` (1 member: Valphine knows `carver_true_identity` -> `ALL (1/1)` uniformly known!)
    rc_harp, env_harp = _run_json(
        capsys,
        ["epistemic", "query", "--campaign-dir", str(campaign_dir), "--faction", "Harpers", "--json"],
    )
    assert rc_harp == EXIT_OK
    assert [r["secret"] for r in env_harp["data"]["uniformly_known"]] == ["carver_true_identity"]
    assert [r["secret"] for r in env_harp["data"]["unknown_secrets"]] == [
        "temple_funded_by_kaella_blood_money",
        "forgotten_vault_cipher",
    ]

    # 4. `--faction "Lord's Alliance"` (0 declared members -> explicit `0/0` empty state, zero crash)
    rc_empty_fac, env_empty_fac = _run_json(
        capsys,
        [
            "epistemic",
            "query",
            "--campaign-dir",
            str(campaign_dir),
            "--faction",
            "Lord's Alliance",
            "--json",
        ],
    )
    assert rc_empty_fac == EXIT_OK
    assert env_empty_fac["data"]["total_members"] == 0
    assert all(r["cell_status"] == "empty" for r in env_empty_fac["data"]["rollups"])
    assert "0/0" in env_empty_fac["data"]["rendered"]

    # 5. `--matrix` Markdown table structure + pipe/newline escaping
    rc_mat, env_mat = _run_json(
        capsys,
        ["epistemic", "query", "--campaign-dir", str(campaign_dir), "--matrix", "--json"],
    )
    assert rc_mat == EXIT_OK
    rendered_mat = env_mat["data"]["rendered"]
    assert "ALL (1/1)" in rendered_mat
    assert "LIE 0/3 (!Borg the Hammer)" in rendered_mat
    assert "0/0" in rendered_mat
    assert 'Alfonse "Big Al" Kalazorn [unaffiliated]' in rendered_mat

    # Verify every Markdown table row has the exact same unescaped `|` count as its table header
    # even though Brewbarry's cover story contained a raw `|` and U+2028!
    sections = rendered_mat.split("## ")
    assert len(sections) == 3
    for tbl_sec in sections[1:]:
        table_lines = [ln for ln in tbl_sec.splitlines() if ln.startswith("|")]
        assert len(table_lines) == 5  # header + separator + 3 secrets
        expected_pipes = len(_UNESCAPED_PIPE_RE.findall(table_lines[0]))
        for row_line in table_lines[1:]:
            assert len(_UNESCAPED_PIPE_RE.findall(row_line)) == expected_pipes, row_line

    # 6. Empty `secrets: []` and zero approved chapters edge case
    empty_campaign = tmp_path / "empty_secrets_campaign"
    _write_intrigue_campaign(empty_campaign)
    assert (
        _run_json(capsys, ["epistemic", "init", "--campaign-dir", str(empty_campaign), "--json"])[0]
        == EXIT_OK
    )
    for mode_args in (
        ["--actor", "Soma"],
        ["--faction", "The Party"],
        ["--matrix"],
    ):
        rc_e, env_e = _run_json(
            capsys,
            ["epistemic", "query", "--campaign-dir", str(empty_campaign), *mode_args, "--json"],
        )
        assert rc_e == EXIT_OK
        assert env_e["data"]["approved_chapters"] == []
        assert "no tracked secrets" in env_e["data"]["rendered"].lower()


def test_us3_allow_unapproved_previews_violations_drift_and_zero_mutation(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """US3 & SC-003: `--allow-unapproved` previews unapproved drafts, unsynced secrets, and violations read-only."""
    campaign_dir = tmp_path / "us3_preview_campaign"
    _seed_verified_multi_chapter_ledger(campaign_dir, capsys)

    # Uninitialized campaign without `secrets.yaml` still refuses `--allow-unapproved` with exit 2 and zero writes.
    bare_dir = tmp_path / "bare_campaign"
    _write_intrigue_campaign(bare_dir)
    bare_before = _snapshot_tree(bare_dir)
    rc_bare, env_bare = _run_json(
        capsys,
        [
            "epistemic",
            "query",
            "--campaign-dir",
            str(bare_dir),
            "--matrix",
            "--allow-unapproved",
            "--json",
        ],
    )
    assert rc_bare == EXIT_USAGE
    assert env_bare["code"] == EPISTEMIC_NOT_INITIALIZED
    assert _snapshot_tree(bare_dir) == bare_before

    # Case 1: Add an unsynced new secret to `secrets.yaml` AND an unapproved `ch020.json` candidate
    # that also contains two continuity violations (`deadCannotAct` on Skippy + `directDiscoveryForbidden`).
    secrets_path = campaign_dir / "docs/epistemic/secrets.yaml"
    live_secrets = yaml.safe_load(secrets_path.read_text(encoding="utf-8"))
    live_secrets["secrets"].append(
        {
            "id": "harper_envoy_in_phandalin",
            "summary": "Valphine's Harper contact has arrived in Phandalin.",
            "allow_direct_discovery": False,
            "initial_knowers": ["Valphine Sotorra"],
        }
    )
    secrets_path.write_text(yaml.safe_dump(live_secrets, sort_keys=False), encoding="utf-8")

    ch20_path = campaign_dir / "docs/epistemic/chapters/ch020.json"
    ch20_path.write_text(
        json.dumps(
            {
                "version": 1,
                "chapter": 20,
                "events": [
                    {
                        "scene": "020.01",
                        "kind": "revealed",
                        "speaker": "Valphine",
                        "listener": "Brewbarry",
                        "secret": "harper_envoy_in_phandalin",
                    },
                    {
                        "scene": "020.02",
                        "kind": "revealed",
                        "speaker": "Soma",
                        "listener": "Brewbarry",
                        "secret": "temple_funded_by_kaella_blood_money",
                    },
                    {
                        "scene": "020.03",
                        "kind": "died",
                        "actor": "Skippy",
                    },
                    {
                        "scene": "020.04",
                        "kind": "discovered",
                        "actor": "Vukradin",
                        "secret": "carver_true_identity",
                    },
                ],
            }
        ),
        encoding="utf-8",
    )

    dirty_snap = _snapshot_tree(campaign_dir)

    rc_prev, env_prev = _run_json(
        capsys,
        [
            "epistemic",
            "query",
            "--campaign-dir",
            str(campaign_dir),
            "--actor",
            "Brewbarry",
            "--allow-unapproved",
            "--json",
        ],
    )
    assert rc_prev == EXIT_OK
    d_prev = env_prev["data"]
    assert d_prev["verified"] is False
    assert d_prev["allow_unapproved"] is True
    assert d_prev["approved_chapters"] == [16, 17, 19]
    assert d_prev["evaluated_chapters"] == [16, 17, 19, 20]
    assert d_prev["unapproved_chapters"] == [20]
    assert any("EPISTEMIC_LOCK_TAMPERED" in w for w in d_prev["drift_warnings"])
    assert [v["kind"] for v in d_prev["violations"]] == [
        "alreadyDead",
        "directDiscoveryForbidden",
    ]
    # Brewbarry learned both `temple_funded_by_kaella_blood_money` (superseding his two Ch 16 lies!)
    # and the unsynced `harper_envoy_in_phandalin` in the Chapter 20 preview:
    assert [k["secret"] for k in d_prev["known_secrets"]] == [
        "harper_envoy_in_phandalin",
        "temple_funded_by_kaella_blood_money",
    ]
    assert d_prev["active_deceptions"] == []
    assert len(d_prev["superseded_deceptions"]) == 2
    assert "WARNING: UNAPPROVED / UNVERIFIED PREVIEW (--allow-unapproved)" in d_prev["rendered"]
    assert "[VIOLATION]" in d_prev["rendered"]

    # SC-003: `--allow-unapproved` mutated zero bytes and zero files in `<campaign-dir>`!
    assert _snapshot_tree(campaign_dir) == dirty_snap

    # Case 2: OOV actor, malformed JSON, and symlinks are STILL refused with exit 2 under `--allow-unapproved`.
    ch20_path.write_text("{malformed json", encoding="utf-8")
    rc_bad_json, env_bad_json = _run_json(
        capsys,
        [
            "epistemic",
            "query",
            "--campaign-dir",
            str(campaign_dir),
            "--matrix",
            "--allow-unapproved",
            "--json",
        ],
    )
    assert rc_bad_json == EXIT_USAGE
    assert env_bad_json["code"] == EPISTEMIC_SCHEMA_INVALID

    ch20_path.write_text(
        json.dumps(
            {
                "version": 1,
                "chapter": 20,
                "events": [{"scene": "020.01", "kind": "died", "actor": "Unknown Stranger"}],
            }
        ),
        encoding="utf-8",
    )
    rc_oov_ch, env_oov_ch = _run_json(
        capsys,
        [
            "epistemic",
            "query",
            "--campaign-dir",
            str(campaign_dir),
            "--matrix",
            "--allow-unapproved",
            "--json",
        ],
    )
    assert rc_oov_ch == EXIT_USAGE
    assert env_oov_ch["code"] == EPISTEMIC_VOCAB_UNKNOWN

    sym_path = campaign_dir / "docs/epistemic/evil_link.txt"
    sym_path.symlink_to(campaign_dir / "config/config.yaml")
    rc_sym, env_sym = _run_json(
        capsys,
        [
            "epistemic",
            "query",
            "--campaign-dir",
            str(campaign_dir),
            "--matrix",
            "--allow-unapproved",
            "--json",
        ],
    )
    assert rc_sym == EXIT_USAGE
    assert env_sym["code"] == EPISTEMIC_SYMLINK_FORBIDDEN


def test_sc001_query_latency_under_3_seconds_on_30_chapters_600_entities_30_secrets(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """SC-001: Every query mode finishes in < 3.0s on 30 approved chapters, 600 entities, and 30 secrets."""
    campaign_dir = tmp_path / "scale_query_campaign"
    (campaign_dir / "docs/epistemic").mkdir(parents=True, exist_ok=True)
    (campaign_dir / "config").mkdir(parents=True, exist_ok=True)

    entities = [
        {"name": f"Chronicled Actor {i:03d}", "type": "npc"}
        for i in range(560)
    ] + [
        {"name": f"Chronicled Faction {i:02d}", "type": "faction"}
        for i in range(40)
    ]
    (campaign_dir / "docs/entity_registry.yaml").write_text(
        yaml.safe_dump({"version": 1, "campaign": "scale-query", "entities": entities}, sort_keys=False),
        encoding="utf-8",
    )
    secrets = [
        {
            "id": f"arc_secret_{i:02d}",
            "summary": f"Curated plot secret #{i}",
            "allow_direct_discovery": (i % 2 == 0),
            "initial_knowers": [f"Chronicled Actor {i:03d}"],
        }
        for i in range(30)
    ]
    faction_members = {
        f"Chronicled Faction {f:02d}": [
            f"Chronicled Actor {(f * 10 + m) % 560:03d}" for m in range(8)
        ]
        for f in range(40)
    }
    (campaign_dir / "docs/epistemic/secrets.yaml").write_text(
        yaml.safe_dump(
            {"version": 1, "secrets": secrets, "faction_members": faction_members},
            sort_keys=False,
        ),
        encoding="utf-8",
    )

    assert (
        _run_json(capsys, ["epistemic", "init", "--campaign-dir", str(campaign_dir), "--json"])[0]
        == EXIT_OK
    )

    vocab = VocabManifest.from_dict(
        json.loads((campaign_dir / "docs/epistemic/vocab.json").read_text(encoding="utf-8"))
    )
    for ch in range(1, 31):
        events = [
            {
                "scene": f"{ch:03d}.{idx + 1:02d}",
                "kind": "revealed",
                "speaker": f"Chronicled Actor {(ch + idx) % 30:03d}",
                "listener": f"Chronicled Actor {40 + ch * 12 + idx:03d}",
                "secret": f"arc_secret_{(ch + idx) % 30:02d}",
            }
            for idx in range(12)
        ]
        ch_payload = {"version": 1, "chapter": ch, "events": events, "proposed_secrets": []}
        (campaign_dir / f"docs/epistemic/chapters/ch{ch:03d}.json").write_text(
            json.dumps(ch_payload, indent=2, ensure_ascii=False) + "\n",
            encoding="utf-8",
        )
        if ch < 30:
            rec = ChapterRecord(
                version=1,
                chapter=ch,
                events=tuple(
                    EpistemicEvent(
                        scene=ev["scene"],
                        kind=ev["kind"],
                        speaker=ev["speaker"],
                        listener=ev["listener"],
                        secret=ev["secret"],
                    )
                    for ev in events
                ),
            )
            write_chapter_and_history_lean(campaign_dir, rec, vocab, list(range(1, ch + 1)))

    # Lock chapters 1..29, then run full CLI `approve --chapter 30` to compile and kernel-prove all 30 chapters!
    write_locks(campaign_dir, build_lock_manifest(campaign_dir, list(range(1, 30))))
    assert (
        _run_json(
            capsys,
            ["epistemic", "approve", "--chapter", "30", "--campaign-dir", str(campaign_dir), "--json"],
        )[0]
        == EXIT_OK
    )

    for label, kwargs in (
        ("--secret", {"secret": "arc_secret_05"}),
        ("--actor", {"actor": "Chronicled Actor 005"}),
        ("--faction", {"faction": "Chronicled Faction 01"}),
        ("--matrix", {"matrix": True}),
    ):
        t0 = time.monotonic()
        res = query_epistemic_ledger(campaign_dir, **kwargs)
        elapsed = time.monotonic() - t0
        assert res.verified is True
        assert len(res.approved_chapters) == 30
        assert elapsed < 3.0, f"SC-001 exceeded on {label}: {elapsed:.2f}s (limit 3.0s)"


def test_sc004_phandalin_temp_copy_multi_chapter_end_to_end_smoke(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """SC-004: Full `init -> init --sync -> extract --dump-only -> approve -> check -> query` on Phandalin temp copy."""
    sandbox = tmp_path / "phandalin_trial_sandbox"
    (sandbox / "docs/summaries").mkdir(parents=True, exist_ok=True)
    (sandbox / "config").mkdir(parents=True, exist_ok=True)
    (sandbox / "config/config.yaml").write_text("documents: []\n", encoding="utf-8")

    used_live_phandalin = (PHANDALIN_DIR / "docs/entity_registry.yaml").is_file()
    if used_live_phandalin:
        assert not (PHANDALIN_DIR / "docs/epistemic").exists()
        shutil.copy2(PHANDALIN_DIR / "docs/entity_registry.yaml", sandbox / "docs/entity_registry.yaml")
        for cfg_name in ("party.yaml", "planning.yaml"):
            src_cfg = PHANDALIN_DIR / "config" / cfg_name
            if src_cfg.is_file():
                shutil.copy2(src_cfg, sandbox / "config" / cfg_name)
    else:
        _write_intrigue_campaign(sandbox)

    # 1. `epistemic init` scaffolds `secrets.yaml` and locks baseline metatheorems.
    rc_init, init_env = _run_json(
        capsys,
        ["epistemic", "init", "--campaign-dir", str(sandbox), "--json"],
    )
    assert rc_init == EXIT_OK
    assert init_env["data"]["scaffolded_secrets"] is True
    if used_live_phandalin:
        assert init_env["data"]["actors_count"] >= 300

    # Pick real registered actors & a non-party faction from the initialized `vocab.json` so the smoke test
    # works identically against both real `~/phandalin/Phandalin` and the self-contained Phandalin fallback!
    vocab_raw = json.loads((sandbox / "docs/epistemic/vocab.json").read_text(encoding="utf-8"))
    party_members = list(vocab_raw["faction_members"].get("The Party", []))
    assert len(party_members) >= 3
    pc_discoverer, pc_listener, pc_deceived = party_members[0], party_members[1], party_members[2]

    party_set = set(party_members)
    npc_actors = [a["canonical"] for a in vocab_raw["actors"] if a["canonical"] not in party_set]
    assert len(npc_actors) >= 4
    npc_mastermind, npc_lieutenant, npc_corpse, npc_unaffiliated = (
        npc_actors[0],
        npc_actors[1],
        npc_actors[2],
        npc_actors[3],
    )
    other_factions = [f["canonical"] for f in vocab_raw["factions"] if f["canonical"] != "The Party"]
    assert other_factions
    rival_faction = other_factions[0]

    # 2. Curate `secrets.yaml` + `faction_members` and run `epistemic init --sync`.
    (sandbox / "docs/epistemic/secrets.yaml").write_text(
        yaml.safe_dump(
            {
                "version": 1,
                "secrets": [
                    {
                        "id": "shrine_extortion_ledger",
                        "summary": "Hidden ledger proving extortion coin paid for the shrine timbers.",
                        "allow_direct_discovery": True,
                        "initial_knowers": [npc_mastermind],
                    },
                    {
                        "id": "masked_patron_true_name",
                        "summary": "True identity of the masked patron pulling strings in Neverwinter.",
                        "allow_direct_discovery": False,
                        "initial_knowers": [npc_mastermind, npc_corpse],
                    },
                ],
                "faction_members": {
                    rival_faction: [npc_mastermind, npc_lieutenant, npc_corpse],
                },
            },
            sort_keys=False,
        ),
        encoding="utf-8",
    )
    rc_sync, sync_env = _run_json(
        capsys,
        ["epistemic", "init", "--sync", "--campaign-dir", str(sandbox), "--json"],
    )
    assert rc_sync == EXIT_OK
    assert sync_env["data"]["secrets_count"] == 2

    # 3. Approve 3 chapters exercising discovery, cover-story lies (one active, one superseded), death, & speakWithDead.
    ch55 = {
        "version": 1,
        "chapter": 55,
        "events": [
            {
                "scene": "055.01",
                "kind": "discovered",
                "actor": pc_discoverer,
                "secret": "shrine_extortion_ledger",
            },
            {
                "scene": "055.02",
                "kind": "deceived",
                "speaker": npc_mastermind,
                "listener": pc_deceived,
                "secret": "shrine_extortion_ledger",
                "claim": "Merchant guild donations funded every beam.",
            },
            {
                "scene": "055.03",
                "kind": "deceived",
                "speaker": npc_mastermind,
                "listener": pc_listener,
                "secret": "shrine_extortion_ledger",
                "claim": "Neverwinter's treasury covered the masonry.",
            },
        ],
    }
    ch56 = {
        "version": 1,
        "chapter": 56,
        "events": [
            {
                "scene": "056.01",
                "kind": "revealed",
                "speaker": pc_discoverer,
                "listener": pc_listener,
                "secret": "shrine_extortion_ledger",
            },
            {
                "scene": "056.04",
                "kind": "died",
                "actor": npc_corpse,
            },
        ],
    }
    ch57 = {
        "version": 1,
        "chapter": 57,
        "events": [
            {
                "scene": "057.02",
                "kind": "speakWithDead",
                "caster": pc_discoverer,
                "corpse": npc_corpse,
                "secret": "masked_patron_true_name",
            },
            {
                "scene": "057.03",
                "kind": "revealed",
                "speaker": pc_discoverer,
                "listener": npc_unaffiliated,
                "secret": "masked_patron_true_name",
            },
        ],
    }
    for ch_num, payload in ((55, ch55), (56, ch56), (57, ch57)):
        (sandbox / f"docs/epistemic/chapters/ch{ch_num:03d}.json").write_text(
            json.dumps(payload),
            encoding="utf-8",
        )
        rc_app, _ = _run_json(
            capsys,
            ["epistemic", "approve", "--chapter", str(ch_num), "--campaign-dir", str(sandbox), "--json"],
        )
        assert rc_app == EXIT_OK

    # 4. Run `extract --chapter 58 --dump-only` against a summary in `docs/summaries/` (verifies pre-chapter state).
    (sandbox / "docs/summaries/058-smoke.md").write_text(
        "# Chapter 58\n\n## Scene 058.01\nQuiet council at Stonehill Inn.\n",
        encoding="utf-8",
    )
    rc_dump, dump_env = _run_json(
        capsys,
        [
            "epistemic",
            "extract",
            "--chapter",
            "58",
            "--dump-only",
            "--campaign-dir",
            str(sandbox),
            "--json",
        ],
    )
    assert rc_dump == EXIT_OK
    assert dump_env["data"]["pre_chapter_state"]["approved_prior_chapters"] == [55, 56, 57]

    # 5. Run `check` and all 4 verified `query` modes.
    rc_chk, chk_env = _run_json(
        capsys,
        ["epistemic", "check", "--campaign-dir", str(sandbox), "--json"],
    )
    assert rc_chk == EXIT_OK
    assert chk_env["data"]["approved_chapters"] == [55, 56, 57]

    snap_before_queries = _snapshot_tree(sandbox)

    rc_qs, qs_env = _run_json(
        capsys,
        [
            "epistemic",
            "query",
            "--campaign-dir",
            str(sandbox),
            "--secret",
            "shrine_extortion_ledger",
            "--json",
        ],
    )
    assert rc_qs == EXIT_OK
    assert [d["listener"] for d in qs_env["data"]["active_deceptions"]] == [pc_deceived]
    assert [d["listener"] for d in qs_env["data"]["superseded_deceptions"]] == [pc_listener]

    rc_qa, qa_env = _run_json(
        capsys,
        ["epistemic", "query", "--campaign-dir", str(sandbox), "--actor", npc_corpse, "--json"],
    )
    assert rc_qa == EXIT_OK
    assert qa_env["data"]["dead"] is True

    rc_qf, qf_env = _run_json(
        capsys,
        ["epistemic", "query", "--campaign-dir", str(sandbox), "--faction", "The Party", "--json"],
    )
    assert rc_qf == EXIT_OK
    assert len(qf_env["data"]["asymmetries"]) == 2

    rc_qm, qm_env = _run_json(
        capsys,
        ["epistemic", "query", "--campaign-dir", str(sandbox), "--matrix", "--json"],
    )
    assert rc_qm == EXIT_OK
    assert len(qm_env["data"]["secret_rollups"]) == 2

    assert _snapshot_tree(sandbox) == snap_before_queries

    # 6. Drop an unapproved `ch058.json` draft: default `query` refuses (exit 1), `--allow-unapproved` previews cleanly.
    (sandbox / "docs/epistemic/chapters/ch058.json").write_text(
        json.dumps(
            {
                "version": 1,
                "chapter": 58,
                "events": [
                    {
                        "scene": "058.01",
                        "kind": "revealed",
                        "speaker": pc_discoverer,
                        "listener": pc_deceived,
                        "secret": "shrine_extortion_ledger",
                    }
                ],
            }
        ),
        encoding="utf-8",
    )
    rc_refuse, refuse_env = _run_json(
        capsys,
        ["epistemic", "query", "--campaign-dir", str(sandbox), "--matrix", "--json"],
    )
    assert rc_refuse == EXIT_VIOLATION
    assert refuse_env["code"] == EPISTEMIC_UNAPPROVED_CHAPTERS

    rc_preview, preview_env = _run_json(
        capsys,
        [
            "epistemic",
            "query",
            "--campaign-dir",
            str(sandbox),
            "--secret",
            "shrine_extortion_ledger",
            "--allow-unapproved",
            "--json",
        ],
    )
    assert rc_preview == EXIT_OK
    assert preview_env["data"]["verified"] is False
    assert preview_env["data"]["unapproved_chapters"] == [58]
    assert preview_env["data"]["active_deceptions"] == []

    if used_live_phandalin:
        assert not (PHANDALIN_DIR / "docs/epistemic").exists()
