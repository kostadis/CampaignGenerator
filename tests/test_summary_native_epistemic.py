"""Unit and real Lean 4 integration tests for `summary_native epistemic` (US1, US2, US3 & SC-001/002)."""

from __future__ import annotations

import json
from pathlib import Path
import shutil
import time

import pytest
import yaml

from pipelines import cli as cg_cli
import pipelines.summary_native
from pipelines.summary_native import cli as summary_native_cli
import pipelines.summary_native.epistemic
from pipelines.summary_native.epistemic.errors import (
    EPISTEMIC_ALREADY_INITIALIZED,
    EPISTEMIC_CHAPTER_ALREADY_LOCKED,
    EPISTEMIC_CONFIG_ERROR,
    EPISTEMIC_KERNEL_FAILED,
    EPISTEMIC_LOCK_MISSING,
    EPISTEMIC_LOCK_TAMPERED,
    EPISTEMIC_NOT_INITIALIZED,
    EPISTEMIC_SCHEMA_INVALID,
    EPISTEMIC_TOOLCHAIN_MISSING,
    EPISTEMIC_VIOLATION,
    EPISTEMIC_VOCAB_COLLISION,
    EPISTEMIC_VOCAB_UNKNOWN,
    EXIT_OK,
    EXIT_USAGE,
    EXIT_VIOLATION,
    EpistemicError,
)
from pipelines.summary_native.epistemic.lean_runner import (
    eval_violations,
    strip_lean_comments,
    verify_no_sorrys,
)
from pipelines.summary_native.epistemic.locks import (
    BASE_LOCKED_FILES,
    build_lock_manifest,
    verify_locks,
    write_locks,
)
from pipelines.summary_native.epistemic.models import ViolationReport, VocabManifest

REPO_ROOT = Path(__file__).resolve().parent.parent
PHANDALIN_DIR = Path.home() / "phandalin" / "Phandalin"


def _write_sample_campaign(campaign_dir: Path, *, with_party: bool = True, with_planning: bool = True) -> None:
    (campaign_dir / "docs").mkdir(parents=True, exist_ok=True)
    (campaign_dir / "config").mkdir(parents=True, exist_ok=True)
    (campaign_dir / "config" / "config.yaml").write_text("documents: []\n", encoding="utf-8")

    registry_data = {
        "version": 1,
        "campaign": "phandalin-test",
        "entities": [
            {
                "name": "Sister Kaella",
                "type": "npc",
                "aliases": ["Kaella"],
            },
            {
                "name": "The Carver",
                "type": "npc",
                "aliases": ["Carver"],
            },
            {
                "name": "Borg the Hammer",
                "type": "npc",
                "aliases": ["Borg"],
            },
            {
                "name": "Skippy",
                "type": "npc",
            },
            {
                "name": 'Alfonse "Big Al" Kalazorn',
                "type": "npc",
                "aliases": ["Big Al"],
            },
            {
                "name": "Lathander",
                "type": "deity",
                "aliases": ["Morninglord"],
            },
            {
                "name": "Carver's Gang",
                "type": "faction",
                "aliases": ["Carvers"],
            },
            {
                "name": "Tresendar Manor",
                "type": "location",
            },
            {
                "name": "Harper Pin",
                "type": "item",
            },
        ],
    }
    (campaign_dir / "docs" / "entity_registry.yaml").write_text(
        yaml.safe_dump(registry_data, sort_keys=False),
        encoding="utf-8",
    )

    if with_party:
        party_data = {
            "characters": [
                {"name": "Brewbarry", "sheet": "docs/sheets/brewbarry.md"},
                {
                    "name": "Vukradin",
                    "sheet": "docs/sheets/vukradin.md",
                    "aliases": ["Vucravinios"],
                },
                {"name": "Valphine Sotorra", "sheet": "docs/sheets/valphine.md"},
                {"name": "Soma", "sheet": "docs/sheets/soma.md"},
            ]
        }
        (campaign_dir / "config" / "party.yaml").write_text(
            yaml.safe_dump(party_data, sort_keys=False),
            encoding="utf-8",
        )

    if with_planning:
        planning_data = {
            "factions": [
                {"name": "Harpers"},
            ]
        }
        (campaign_dir / "config" / "planning.yaml").write_text(
            yaml.safe_dump(planning_data, sort_keys=False),
            encoding="utf-8",
        )


def _write_default_secrets(campaign_dir: Path) -> None:
    secrets_dir = campaign_dir / "docs/epistemic"
    secrets_dir.mkdir(parents=True, exist_ok=True)
    (secrets_dir / "secrets.yaml").write_text(
        yaml.safe_dump(
            {
                "version": 1,
                "secrets": [
                    {
                        "id": "kaella_is_carver_spymaster",
                        "summary": "Sister Kaella runs the Carver's spy network inside Phandalin.",
                        "allow_direct_discovery": False,
                        "initial_knowers": ["Kaella", "The Carver", "Borg", "Skippy"],
                        "tags": ["carver", "phandalin"],
                    },
                    {
                        "id": "temple_funded_by_kaella_blood_money",
                        "summary": "Temple transfer paid with Sister Kaella's blood money.",
                        "allow_direct_discovery": True,
                        "initial_knowers": ["Big Al"],
                    },
                ],
                "faction_members": {
                    "Carvers": ["The Carver", "Kaella", "Borg", "Skippy"],
                    "Harpers": ["Valphine Sotorra"],
                },
            },
            sort_keys=False,
        ),
        encoding="utf-8",
    )


def _run_json(capsys: pytest.CaptureFixture[str], argv: list[str]) -> tuple[int, dict]:
    rc = summary_native_cli.main(argv)
    out = capsys.readouterr().out
    return rc, json.loads(out)


def test_imports_resolve_inside_073_worktree() -> None:
    """Guard against `~/.venv` editable install shadowing the 073 worktree."""
    sn_path = Path(pipelines.summary_native.__file__).resolve()
    ep_path = Path(pipelines.summary_native.epistemic.__file__).resolve()
    assert sn_path.is_relative_to(REPO_ROOT), f"summary_native resolved outside worktree: {sn_path}"
    assert ep_path.is_relative_to(REPO_ROOT), f"epistemic resolved outside worktree: {ep_path}"


def test_epistemic_error_validates_exit_codes() -> None:
    err = EpistemicError(EPISTEMIC_VOCAB_UNKNOWN, "unknown actor", details={"actor": "Nobody"})
    assert err.exit_code == EXIT_USAGE
    assert err.details == {"actor": "Nobody"}
    with pytest.raises(ValueError, match="Invalid EpistemicError exit_code"):
        EpistemicError(EPISTEMIC_VOCAB_UNKNOWN, "bad exit", exit_code=3)


# ── User Story 1 (init) ───────────────────────────────────────────────────────


def test_init_scaffolds_secrets_and_verifies_zero_sorry_baseline(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """US1 Scenario 2: missing secrets.yaml is scaffolded and passes real `lake build` with 0 sorrys."""
    campaign_dir = tmp_path / "campaign"
    _write_sample_campaign(campaign_dir, with_party=False, with_planning=False)

    rc, payload = _run_json(capsys, ["epistemic", "init", "--campaign-dir", str(campaign_dir), "--json"])
    assert rc == EXIT_OK
    assert payload["ok"] is True
    assert payload["code"] == "OK"
    assert payload["data"]["scaffolded_secrets"] is True
    # 5 NPCs + 1 deity (locations and items excluded)
    assert payload["data"]["actors_count"] == 6
    # Carver's Gang + built-in The Party
    assert payload["data"]["factions_count"] == 2
    assert payload["data"]["secrets_count"] == 0

    secrets_file = campaign_dir / "docs/epistemic/secrets.yaml"
    assert secrets_file.is_file()
    parsed_secrets = yaml.safe_load(secrets_file.read_text(encoding="utf-8"))
    assert parsed_secrets == {"version": 1, "secrets": [], "faction_members": {}}

    metatheory_path = campaign_dir / "docs/epistemic/lean/Epistemic/Metatheory.lean"
    metatheory_code = strip_lean_comments(metatheory_path.read_text(encoding="utf-8"))
    assert "sorry" not in metatheory_code
    for theorem_name in (
        "dead_is_irreversible_step",
        "dead_is_irreversible_history",
        "reveal_requires_speaker_knowledge",
        "speakWithDead_requires_dead_knower",
        "undiscoverable_secret_requires_causal_chain",
    ):
        assert f"theorem {theorem_name}" in metatheory_code

    assert (campaign_dir / "docs/epistemic/lean/.gitignore").read_text(encoding="utf-8") == ".lake/\n"
    assert (campaign_dir / "docs/epistemic/lean/.lake/build/lib/lean/Epistemic/Metatheory.olean").is_file()
    assert (campaign_dir / "docs/epistemic/lean/.lake/build/lib/lean/Epistemic/History.olean").is_file()

    manifest = verify_locks(campaign_dir)
    assert manifest.approved_chapters == ()
    assert tuple(sorted(manifest.files.keys())) == tuple(sorted(BASE_LOCKED_FILES))

    # Advisory isolation: zero promotion, review, or grounding directories touched.
    assert not (campaign_dir / "docs/grounding").exists()
    assert not (campaign_dir / "docs/reviews").exists()
    assert not (campaign_dir / "docs/authority").exists()


def test_init_with_populated_secrets_party_planning_and_aliases(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """US1 Scenario 1: curated secrets + PCs + NPCs + deities + factions build closed Schema.lean and pass lake build."""
    campaign_dir = tmp_path / "phandalin_like"
    _write_sample_campaign(campaign_dir, with_party=True, with_planning=True)
    _write_default_secrets(campaign_dir)

    rc, payload = _run_json(
        capsys,
        ["epistemic", "init", "--config", str(campaign_dir / "config/config.yaml"), "--json"],
    )
    assert rc == EXIT_OK
    assert payload["ok"] is True
    assert payload["data"]["scaffolded_secrets"] is False
    # 6 registry actors (5 NPC + 1 deity) + 4 party PCs = 10 actors
    assert payload["data"]["actors_count"] == 10
    # Carver's Gang + Harpers + The Party = 3 factions
    assert payload["data"]["factions_count"] == 3
    assert payload["data"]["secrets_count"] == 2

    vocab = VocabManifest.from_dict(
        json.loads((campaign_dir / "docs/epistemic/vocab.json").read_text(encoding="utf-8"))
    )
    assert vocab.resolve_actor("Vucravinios").canonical == "Vukradin"
    assert vocab.resolve_actor("Big Al").lean_ctor == "a_alfonse_big_al_kalazorn"
    assert set(vocab.faction_members["The Party"]) == {
        "Brewbarry",
        "Vukradin",
        "Valphine Sotorra",
        "Soma",
    }
    assert set(vocab.faction_members["Carver's Gang"]) == {
        "The Carver",
        "Sister Kaella",
        "Borg the Hammer",
        "Skippy",
    }

    schema_lean = (campaign_dir / "docs/epistemic/lean/Epistemic/Schema.lean").read_text(encoding="utf-8")
    assert "| a_alfonse_big_al_kalazorn" in schema_lean
    assert "| a_valphine_sotorra" in schema_lean
    assert "| f_carvers_gang" in schema_lean
    assert "| f_the_party" in schema_lean
    assert "| .s_kaella_is_carver_spymaster => false" in schema_lean
    assert "| .s_temple_funded_by_kaella_blood_money => true" in schema_lean

    lean_dir = campaign_dir / "docs/epistemic/lean"
    events_expr = (
        "["
        '{ chapter := 17, scene := "017.01", event := .discovered .a_brewbarry .s_kaella_is_carver_spymaster }, '
        '{ chapter := 17, scene := "017.02", event := .speakWithDead .a_brewbarry .a_borg_the_hammer .s_kaella_is_carver_spymaster }, '
        '{ chapter := 17, scene := "017.03", event := .revealed .a_brewbarry .a_soma .s_kaella_is_carver_spymaster }, '
        '{ chapter := 17, scene := "017.04", event := .died .a_borg_the_hammer }, '
        '{ chapter := 17, scene := "017.05", event := .died .a_borg_the_hammer }, '
        '{ chapter := 17, scene := "017.06", event := .deceived .a_borg_the_hammer .a_soma .s_kaella_is_carver_spymaster "cover story" }'
        "]"
    )
    violations = eval_violations(lean_dir, events_expr=events_expr, vocab=vocab)
    assert [v.kind for v in violations] == [
        "directDiscoveryForbidden",
        "notDeadForSpeakWithDead",
        "speakerDoesNotKnow",
        "alreadyDead",
        "deadCannotAct",
    ]


def test_init_refuses_unknown_initial_knowers_and_invalid_secrets(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """US1 Scenario 3: unknown initial_knowers refused with exit 2 without inventing actors or writing locks."""
    campaign_dir = tmp_path / "unknown_knower_campaign"
    _write_sample_campaign(campaign_dir)
    ep_dir = campaign_dir / "docs/epistemic"
    ep_dir.mkdir(parents=True, exist_ok=True)
    (ep_dir / "secrets.yaml").write_text(
        yaml.safe_dump(
            {
                "version": 1,
                "secrets": [
                    {
                        "id": "mystery_plot",
                        "summary": "A secret known to an unregistered stranger.",
                        "allow_direct_discovery": True,
                        "initial_knowers": ["Sister Kaella", "Ghostly Stranger"],
                    }
                ],
            },
            sort_keys=False,
        ),
        encoding="utf-8",
    )

    rc, payload = _run_json(capsys, ["epistemic", "init", "--campaign-dir", str(campaign_dir), "--json"])
    assert rc == EXIT_USAGE
    assert payload["ok"] is False
    assert payload["code"] == EPISTEMIC_VOCAB_UNKNOWN
    assert "Ghostly Stranger" in payload["message"]
    assert payload["data"]["unknown_initial_knowers"] == [{"actor": "Ghostly Stranger", "secret": "mystery_plot"}]
    assert not (ep_dir / "locks.json").exists()
    assert not (ep_dir / "vocab.json").exists()

    # Duplicate secret IDs -> EPISTEMIC_SCHEMA_INVALID (exit 2).
    (ep_dir / "secrets.yaml").write_text(
        yaml.safe_dump(
            {
                "version": 1,
                "secrets": [
                    {
                        "id": "dup_secret",
                        "summary": "First",
                        "allow_direct_discovery": True,
                        "initial_knowers": [],
                    },
                    {
                        "id": "dup_secret",
                        "summary": "Second",
                        "allow_direct_discovery": False,
                        "initial_knowers": [],
                    },
                ],
            },
            sort_keys=False,
        ),
        encoding="utf-8",
    )
    rc_dup, dup_payload = _run_json(capsys, ["epistemic", "init", "--campaign-dir", str(campaign_dir), "--json"])
    assert rc_dup == EXIT_USAGE
    assert dup_payload["code"] == EPISTEMIC_SCHEMA_INVALID


def test_init_refuses_actor_slug_collision(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """Two distinct canonical entities colliding on the same `a_<slug>` constructor are refused cleanly."""
    campaign_dir = tmp_path / "collision_campaign"
    _write_sample_campaign(campaign_dir, with_party=False, with_planning=False)
    (campaign_dir / "docs/entity_registry.yaml").write_text(
        yaml.safe_dump(
            {
                "version": 1,
                "campaign": "collision",
                "entities": [
                    {"name": "Élara", "type": "npc"},
                    {"name": "Elara", "type": "npc"},
                ],
            },
            sort_keys=False,
        ),
        encoding="utf-8",
    )
    rc, payload = _run_json(capsys, ["epistemic", "init", "--campaign-dir", str(campaign_dir), "--json"])
    assert rc == EXIT_USAGE
    assert payload["ok"] is False
    assert payload["code"] == EPISTEMIC_VOCAB_COLLISION
    assert payload["data"]["lean_ctor"] == "a_elara"


def test_init_refuses_when_toolchain_missing(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Missing Lean toolchain (`EPISTEMIC_LAKE_BIN=/nonexistent`) fails fast with exit 2."""
    campaign_dir = tmp_path / "no_toolchain"
    _write_sample_campaign(campaign_dir)
    monkeypatch.setenv("EPISTEMIC_LAKE_BIN", "/nonexistent/lake")

    rc, payload = _run_json(capsys, ["epistemic", "init", "--campaign-dir", str(campaign_dir), "--json"])
    assert rc == EXIT_USAGE
    assert payload["ok"] is False
    assert payload["code"] == EPISTEMIC_TOOLCHAIN_MISSING
    assert "elan" in payload["message"]
    assert not (campaign_dir / "docs/epistemic/locks.json").exists()


def test_init_refuses_when_already_initialized(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Running `epistemic init` twice refuses with EPISTEMIC_ALREADY_INITIALIZED (exit 2)."""
    campaign_dir = tmp_path / "already_init"
    _write_sample_campaign(campaign_dir, with_party=False, with_planning=False)

    rc1, _ = _run_json(capsys, ["epistemic", "init", "--campaign-dir", str(campaign_dir), "--json"])
    assert rc1 == EXIT_OK

    rc2, payload2 = _run_json(capsys, ["epistemic", "init", "--campaign-dir", str(campaign_dir), "--json"])
    assert rc2 == EXIT_USAGE
    assert payload2["ok"] is False
    assert payload2["code"] == EPISTEMIC_ALREADY_INITIALIZED
    assert "--sync" in payload2["message"]

    assert cg_cli.main(["--help"]) == 0
    _ = capsys.readouterr()


# ── User Story 2 (approve) ────────────────────────────────────────────────────


def test_approve_all_five_event_kinds_deception_semantics_and_multi_violations(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """US2 Scenarios 1–3: all 5 events, deception not granting `knows`, multi-violation report, and OOV refusal."""
    campaign_dir = tmp_path / "us2_campaign"
    _write_sample_campaign(campaign_dir)
    _write_default_secrets(campaign_dir)

    rc_init, _ = _run_json(capsys, ["epistemic", "init", "--campaign-dir", str(campaign_dir), "--json"])
    assert rc_init == EXIT_OK

    # Out-of-vocabulary chapter candidate: multiple invalid references reported in one pass (exit 2).
    oov_candidate = tmp_path / "oov_ch017.json"
    oov_candidate.write_text(
        json.dumps(
            {
                "version": 1,
                "chapter": 17,
                "events": [
                    {
                        "scene": "017.01",
                        "kind": "teleported",
                        "actor": "Brewbarry",
                    },
                    {
                        "scene": "017.02",
                        "kind": "revealed",
                        "speaker": "Unknown Goblin",
                        "listener": "Vukradin",
                        "secret": "nonexistent_secret",
                    },
                ],
            }
        ),
        encoding="utf-8",
    )
    rc_oov, oov_payload = _run_json(
        capsys,
        [
            "epistemic",
            "approve",
            "--chapter",
            "17",
            "--file",
            str(oov_candidate),
            "--campaign-dir",
            str(campaign_dir),
            "--json",
        ],
    )
    assert rc_oov == EXIT_USAGE
    assert oov_payload["code"] == EPISTEMIC_VOCAB_UNKNOWN
    assert len(oov_payload["data"]["vocab_errors"]) == 3
    assert not (campaign_dir / "docs/epistemic/chapters/ch017.json").exists()

    # Valid Chapter 17 exercising `discovered`, `deceived`, `died`, `speakWithDead`, and `revealed` (with aliases).
    valid_ch17_src = tmp_path / "candidate_ch017.json"
    valid_ch17_src.write_text(
        json.dumps(
            {
                "version": 1,
                "chapter": 17,
                "events": [
                    {
                        "scene": "017.01",
                        "kind": "discovered",
                        "actor": "Valphine Sotorra",
                        "secret": "temple_funded_by_kaella_blood_money",
                    },
                    {
                        "scene": "017.02",
                        "kind": "deceived",
                        "speaker": "Kaella",
                        "listener": "Brewbarry",
                        "secret": "kaella_is_carver_spymaster",
                        "claim": 'She swears "The Carver" forced her at knifepoint.',
                    },
                    {
                        "scene": "017.03",
                        "kind": "died",
                        "actor": "Borg",
                    },
                    {
                        "scene": "017.04",
                        "kind": "speakWithDead",
                        "caster": "Soma",
                        "corpse": "Borg the Hammer",
                        "secret": "kaella_is_carver_spymaster",
                    },
                    {
                        "scene": "017.05",
                        "kind": "revealed",
                        "speaker": "Soma",
                        "listener": "Vucravinios",
                        "secret": "kaella_is_carver_spymaster",
                    },
                ],
                "proposed_secrets": [],
            }
        ),
        encoding="utf-8",
    )
    rc_ch17, ch17_payload = _run_json(
        capsys,
        [
            "epistemic",
            "approve",
            "--chapter",
            "17",
            "--file",
            str(valid_ch17_src),
            "--campaign-dir",
            str(campaign_dir),
            "--json",
        ],
    )
    assert rc_ch17 == EXIT_OK
    assert ch17_payload["ok"] is True
    assert ch17_payload["data"]["approved_chapters"] == [17]
    assert ch17_payload["data"]["events_count"] == 5

    # Normalized canonical names + verbatim claim preserved in `docs/epistemic/chapters/ch017.json`.
    stored_ch17 = json.loads((campaign_dir / "docs/epistemic/chapters/ch017.json").read_text(encoding="utf-8"))
    assert stored_ch17["events"][1]["speaker"] == "Sister Kaella"
    assert stored_ch17["events"][1]["claim"] == 'She swears "The Carver" forced her at knifepoint.'
    assert stored_ch17["events"][4]["listener"] == "Vukradin"

    # Re-approving an already-locked chapter returns exit 2 (EPISTEMIC_CHAPTER_ALREADY_LOCKED).
    rc_reapprove, reapprove_payload = _run_json(
        capsys,
        ["epistemic", "approve", "--chapter", "17", "--campaign-dir", str(campaign_dir), "--json"],
    )
    assert rc_reapprove == EXIT_USAGE
    assert reapprove_payload["code"] == EPISTEMIC_CHAPTER_ALREADY_LOCKED

    # Multi-violation Chapter 19 (notice gap skipping Chapter 18!):
    # 1. Brewbarry was DECEIVED about `kaella_is_carver_spymaster` in Ch 17, so he still does NOT `knows` it -> speakerDoesNotKnow!
    # 2. Brewbarry attempts direct `discovered` on `allow_direct_discovery: false` secret -> directDiscoveryForbidden!
    # 3. Borg died in Ch 17, so Borg cannot act -> deadCannotAct!
    # 4. SpeakWithDead on living Skippy -> notDeadForSpeakWithDead!
    ch19_path = campaign_dir / "docs/epistemic/chapters/ch019.json"
    ch19_path.write_text(
        json.dumps(
            {
                "version": 1,
                "chapter": 19,
                "events": [
                    {
                        "scene": "019.01",
                        "kind": "revealed",
                        "speaker": "Brewbarry",
                        "listener": "Valphine Sotorra",
                        "secret": "kaella_is_carver_spymaster",
                    },
                    {
                        "scene": "019.02",
                        "kind": "discovered",
                        "actor": "Brewbarry",
                        "secret": "kaella_is_carver_spymaster",
                    },
                    {
                        "scene": "019.03",
                        "kind": "revealed",
                        "speaker": "Borg the Hammer",
                        "listener": "Valphine Sotorra",
                        "secret": "kaella_is_carver_spymaster",
                    },
                    {
                        "scene": "019.04",
                        "kind": "speakWithDead",
                        "caster": "Soma",
                        "corpse": "Skippy",
                        "secret": "kaella_is_carver_spymaster",
                    },
                ],
            }
        ),
        encoding="utf-8",
    )
    locks_before = (campaign_dir / "docs/epistemic/locks.json").read_text(encoding="utf-8")
    history_before = (campaign_dir / "docs/epistemic/lean/Epistemic/History.lean").read_text(encoding="utf-8")

    rc_bad19, bad19_payload = _run_json(
        capsys,
        ["epistemic", "approve", "--chapter", "19", "--campaign-dir", str(campaign_dir), "--json"],
    )
    assert rc_bad19 == EXIT_VIOLATION
    assert bad19_payload["ok"] is False
    assert bad19_payload["code"] == EPISTEMIC_VIOLATION
    assert bad19_payload["data"]["violation_count"] == 4
    assert [v["kind"] for v in bad19_payload["data"]["violations"]] == [
        "speakerDoesNotKnow",
        "directDiscoveryForbidden",
        "deadCannotAct",
        "notDeadForSpeakWithDead",
    ]
    assert [v["scene"] for v in bad19_payload["data"]["violations"]] == [
        "019.01",
        "019.02",
        "019.03",
        "019.04",
    ]
    # Failed approval leaves locks.json and History.lean untouched and removes unlocked Ch019.lean.
    assert (campaign_dir / "docs/epistemic/locks.json").read_text(encoding="utf-8") == locks_before
    assert (campaign_dir / "docs/epistemic/lean/Epistemic/History.lean").read_text(encoding="utf-8") == history_before
    assert not (campaign_dir / "docs/epistemic/lean/Epistemic/Chapters/Ch019.lean").exists()
    verify_locks(campaign_dir)

    # Gap chapter approval: valid Chapter 19 after Chapter 17 (with Chapter 18 absent) succeeds!
    ch19_path.write_text(
        json.dumps(
            {
                "version": 1,
                "chapter": 19,
                "events": [
                    {
                        "scene": "019.01",
                        "kind": "revealed",
                        "speaker": "Vukradin",
                        "listener": "Brewbarry",
                        "secret": "kaella_is_carver_spymaster",
                    }
                ],
            }
        ),
        encoding="utf-8",
    )
    rc_ok19, ok19_payload = _run_json(
        capsys,
        ["epistemic", "approve", "--chapter", "19", "--campaign-dir", str(campaign_dir), "--json"],
    )
    assert rc_ok19 == EXIT_OK
    assert ok19_payload["data"]["approved_chapters"] == [17, 19]

    # Out-of-order earlier chapter insertion (Chapter 16 before locked Chapter 17):
    # 1) Invalidating later locked Chapter 17 (killing Soma in Ch 16 so Soma cannot cast speakWithDead in Ch 17) MUST fail!
    ch16_path = campaign_dir / "docs/epistemic/chapters/ch016.json"
    ch16_path.write_text(
        json.dumps(
            {
                "version": 1,
                "chapter": 16,
                "events": [{"scene": "016.05", "kind": "died", "actor": "Soma"}],
            }
        ),
        encoding="utf-8",
    )
    rc_bad16, bad16_payload = _run_json(
        capsys,
        ["epistemic", "approve", "--chapter", "16", "--campaign-dir", str(campaign_dir), "--json"],
    )
    assert rc_bad16 == EXIT_VIOLATION
    assert bad16_payload["code"] == EPISTEMIC_VIOLATION
    assert any(v["chapter"] == 17 and v["kind"] == "deadCannotAct" for v in bad16_payload["data"]["violations"])

    # 2) Valid earlier chapter insertion (Chapter 16 compatible with Chapters 17 and 19) succeeds and orders [16, 17, 19]!
    ch16_path.write_text(
        json.dumps(
            {
                "version": 1,
                "chapter": 16,
                "events": [
                    {
                        "scene": "016.02",
                        "kind": "revealed",
                        "speaker": "Big Al",
                        "listener": "Soma",
                        "secret": "temple_funded_by_kaella_blood_money",
                    }
                ],
            }
        ),
        encoding="utf-8",
    )
    rc_ok16, ok16_payload = _run_json(
        capsys,
        ["epistemic", "approve", "--chapter", "16", "--campaign-dir", str(campaign_dir), "--json"],
    )
    assert rc_ok16 == EXIT_OK
    assert ok16_payload["data"]["approved_chapters"] == [16, 17, 19]


# ── User Story 3 (check & init --sync) ────────────────────────────────────────


def test_check_tamper_detection_and_init_sync_vocab_growth(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """US3 Scenarios 1–3: clean `check`, 1-byte tamper/deletion detection, and `init --sync` vocabulary refresh."""
    campaign_dir = tmp_path / "us3_campaign"
    _write_sample_campaign(campaign_dir)
    _write_default_secrets(campaign_dir)

    # `check` before `init` -> EPISTEMIC_NOT_INITIALIZED (exit 2).
    rc_pre, pre_payload = _run_json(capsys, ["epistemic", "check", "--campaign-dir", str(campaign_dir), "--json"])
    assert rc_pre == EXIT_USAGE
    assert pre_payload["code"] == EPISTEMIC_NOT_INITIALIZED

    assert _run_json(capsys, ["epistemic", "init", "--campaign-dir", str(campaign_dir), "--json"])[0] == EXIT_OK

    ch17_path = campaign_dir / "docs/epistemic/chapters/ch017.json"
    ch17_path.write_text(
        json.dumps(
            {
                "version": 1,
                "chapter": 17,
                "events": [
                    {
                        "scene": "017.01",
                        "kind": "revealed",
                        "speaker": "Skippy",
                        "listener": "Vukradin",
                        "secret": "kaella_is_carver_spymaster",
                    }
                ],
            }
        ),
        encoding="utf-8",
    )
    assert (
        _run_json(capsys, ["epistemic", "approve", "--chapter", "17", "--campaign-dir", str(campaign_dir), "--json"])[0]
        == EXIT_OK
    )

    # Clean `check` -> exit 0.
    rc_chk, chk_payload = _run_json(capsys, ["epistemic", "check", "--campaign-dir", str(campaign_dir), "--json"])
    assert rc_chk == EXIT_OK
    assert chk_payload["ok"] is True
    assert chk_payload["data"]["approved_chapters"] == [17]
    assert chk_payload["data"]["verified_events_count"] == 1

    # Tamper 1 byte in each of `Rules.lean`, `Ch017.lean`, and `ch017.json` -> exit 1 (EPISTEMIC_LOCK_TAMPERED).
    for rel_target in (
        "docs/epistemic/lean/Epistemic/Rules.lean",
        "docs/epistemic/lean/Epistemic/Chapters/Ch017.lean",
        "docs/epistemic/chapters/ch017.json",
    ):
        target_path = campaign_dir / rel_target
        orig = target_path.read_bytes()
        target_path.write_bytes(orig + b"\n")
        rc_t, payload_t = _run_json(capsys, ["epistemic", "check", "--campaign-dir", str(campaign_dir), "--json"])
        assert rc_t == EXIT_VIOLATION
        assert payload_t["code"] == EPISTEMIC_LOCK_TAMPERED
        assert rel_target in payload_t["message"]
        target_path.write_bytes(orig)

    # Delete a locked file -> exit 1 (EPISTEMIC_LOCK_MISSING).
    ch17_lean = campaign_dir / "docs/epistemic/lean/Epistemic/Chapters/Ch017.lean"
    orig_ch17_lean = ch17_lean.read_bytes()
    ch17_lean.unlink()
    rc_m, payload_m = _run_json(capsys, ["epistemic", "check", "--campaign-dir", str(campaign_dir), "--json"])
    assert rc_m == EXIT_VIOLATION
    assert payload_m["code"] == EPISTEMIC_LOCK_MISSING
    ch17_lean.write_bytes(orig_ch17_lean)

    # Deleting a secret still referenced by locked Chapter 17 during `init --sync` is refused (exit 2) without breaking locks!
    secrets_path = campaign_dir / "docs/epistemic/secrets.yaml"
    orig_secrets = secrets_path.read_text(encoding="utf-8")
    secrets_path.write_text(
        yaml.safe_dump({"version": 1, "secrets": []}, sort_keys=False),
        encoding="utf-8",
    )
    rc_del_sync, del_sync_payload = _run_json(
        capsys,
        ["epistemic", "init", "--sync", "--campaign-dir", str(campaign_dir), "--json"],
    )
    assert rc_del_sync == EXIT_USAGE
    assert del_sync_payload["code"] == EPISTEMIC_VOCAB_UNKNOWN

    # Intentionally add a new secret to `secrets.yaml` and run `init --sync` -> exit 0, preserving Ch 17!
    expanded_secrets = yaml.safe_load(orig_secrets)
    expanded_secrets["secrets"].append(
        {
            "id": "harper_safehouse_in_neverwinter",
            "summary": "Valphine maintains a covert Harper safehouse in Neverwinter.",
            "allow_direct_discovery": False,
            "initial_knowers": ["Valphine Sotorra"],
        }
    )
    secrets_path.write_text(yaml.safe_dump(expanded_secrets, sort_keys=False), encoding="utf-8")

    rc_sync, sync_payload = _run_json(
        capsys,
        ["epistemic", "init", "--sync", "--campaign-dir", str(campaign_dir), "--json"],
    )
    assert rc_sync == EXIT_OK
    assert sync_payload["ok"] is True
    assert sync_payload["data"]["secrets_count"] == 3
    assert sync_payload["data"]["approved_chapters"] == [17]

    # Approve Chapter 18 using the newly synced secret, then verify full `check` passes!
    (campaign_dir / "docs/epistemic/chapters/ch018.json").write_text(
        json.dumps(
            {
                "version": 1,
                "chapter": 18,
                "events": [
                    {
                        "scene": "018.04",
                        "kind": "revealed",
                        "speaker": "Valphine Sotorra",
                        "listener": "Soma",
                        "secret": "harper_safehouse_in_neverwinter",
                    }
                ],
            }
        ),
        encoding="utf-8",
    )
    rc_ch18, _ = _run_json(
        capsys,
        ["epistemic", "approve", "--chapter", "18", "--campaign-dir", str(campaign_dir), "--json"],
    )
    assert rc_ch18 == EXIT_OK

    rc_final_chk, final_chk_payload = _run_json(
        capsys,
        ["epistemic", "check", "--campaign-dir", str(campaign_dir), "--json"],
    )
    assert rc_final_chk == EXIT_OK
    assert final_chk_payload["data"]["approved_chapters"] == [17, 18]
    assert final_chk_payload["data"]["verified_events_count"] == 2


# ── Measurable Performance Outcomes (SC-001 & SC-002) & Phandalin Smoke ───────


def test_performance_bounds_600_entities_and_20_chapters(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """SC-001 (`init` < 15s on 600 entities + 30 secrets) and SC-002 (`check` < 5s on 20 chapters / 240 events)."""
    campaign_dir = tmp_path / "perf_campaign"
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
        yaml.safe_dump({"version": 1, "campaign": "perf", "entities": entities}, sort_keys=False),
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
    (campaign_dir / "docs/epistemic/secrets.yaml").write_text(
        yaml.safe_dump({"version": 1, "secrets": secrets}, sort_keys=False),
        encoding="utf-8",
    )

    t0 = time.monotonic()
    rc_init, init_payload = _run_json(capsys, ["epistemic", "init", "--campaign-dir", str(campaign_dir), "--json"])
    init_elapsed = time.monotonic() - t0
    assert rc_init == EXIT_OK
    assert init_payload["data"]["actors_count"] == 560
    assert init_payload["data"]["secrets_count"] == 30
    assert init_elapsed < 15.0, f"SC-001 exceeded: 600-entity init took {init_elapsed:.2f}s (limit 15.0s)"

    # Approve 20 chapters (12 events/chapter = 240 cumulative epistemic events).
    for ch in range(1, 21):
        events = []
        for idx in range(12):
            sec_i = (ch + idx) % 30
            speaker = f"Chronicled Actor {sec_i:03d}"
            listener = f"Chronicled Actor {40 + ch * 12 + idx:03d}"
            events.append(
                {
                    "scene": f"{ch:03d}.{idx + 1:02d}",
                    "kind": "revealed",
                    "speaker": speaker,
                    "listener": listener,
                    "secret": f"arc_secret_{sec_i:02d}",
                }
            )
        (campaign_dir / f"docs/epistemic/chapters/ch{ch:03d}.json").write_text(
            json.dumps({"version": 1, "chapter": ch, "events": events}),
            encoding="utf-8",
        )
        rc_app, _ = _run_json(
            capsys,
            ["epistemic", "approve", "--chapter", str(ch), "--campaign-dir", str(campaign_dir), "--json"],
        )
        assert rc_app == EXIT_OK

    t1 = time.monotonic()
    rc_chk, chk_payload = _run_json(capsys, ["epistemic", "check", "--campaign-dir", str(campaign_dir), "--json"])
    check_elapsed = time.monotonic() - t1
    assert rc_chk == EXIT_OK
    assert chk_payload["data"]["approved_chapters_count"] == 20
    assert chk_payload["data"]["verified_events_count"] == 240
    assert check_elapsed < 5.0, f"SC-002 exceeded: 20-chapter check took {check_elapsed:.2f}s (limit 5.0s)"


@pytest.mark.skipif(
    not (PHANDALIN_DIR / "docs/entity_registry.yaml").is_file(),
    reason="Real Phandalin workspace not available on this host",
)
def test_readonly_phandalin_registry_temp_copy_end_to_end(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Read-only Phandalin smoke test: copies canon files into tmp_path and runs init -> approve -> check."""
    sandbox = tmp_path / "phandalin_sandbox"
    (sandbox / "docs/epistemic").mkdir(parents=True, exist_ok=True)
    (sandbox / "config").mkdir(parents=True, exist_ok=True)

    shutil.copy2(PHANDALIN_DIR / "docs/entity_registry.yaml", sandbox / "docs/entity_registry.yaml")
    for cfg_name in ("party.yaml", "planning.yaml"):
        src_cfg = PHANDALIN_DIR / "config" / cfg_name
        if src_cfg.is_file():
            shutil.copy2(src_cfg, sandbox / "config" / cfg_name)

    (sandbox / "docs/epistemic/secrets.yaml").write_text(
        yaml.safe_dump(
            {
                "version": 1,
                "secrets": [
                    {
                        "id": "neverwinter_trial_secret",
                        "summary": "Smoke-test secret anchored to real Phandalin party aliases.",
                        "allow_direct_discovery": False,
                        "initial_knowers": ["Valphine Sotorra"],
                    }
                ],
            },
            sort_keys=False,
        ),
        encoding="utf-8",
    )

    rc_init, init_payload = _run_json(capsys, ["epistemic", "init", "--campaign-dir", str(sandbox), "--json"])
    assert rc_init == EXIT_OK
    assert init_payload["data"]["actors_count"] >= 300

    (sandbox / "docs/epistemic/chapters/ch058.json").write_text(
        json.dumps(
            {
                "version": 1,
                "chapter": 58,
                "events": [
                    {
                        "scene": "058.02",
                        "kind": "revealed",
                        "speaker": "Valphine",
                        "listener": "Vukradin",
                        "secret": "neverwinter_trial_secret",
                    }
                ],
            }
        ),
        encoding="utf-8",
    )
    rc_app, _ = _run_json(
        capsys,
        ["epistemic", "approve", "--chapter", "58", "--campaign-dir", str(sandbox), "--json"],
    )
    assert rc_app == EXIT_OK

    rc_chk, chk_payload = _run_json(capsys, ["epistemic", "check", "--campaign-dir", str(sandbox), "--json"])
    assert rc_chk == EXIT_OK
    assert chk_payload["data"]["approved_chapters"] == [58]
    assert not (PHANDALIN_DIR / "docs/epistemic").exists()


# ── Adversarial Code-Review Regression Tests (C1–C3, I1–I4, M1–M3) ────────────


def test_c1_i3_string_lexer_ignores_sorry_and_comment_markers_in_strings_and_catches_bypasses(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """C1 & I3: 'sorry', '--', '/-', and control chars inside strings pass; axiom/admit/unclosed comment fail."""
    campaign_dir = tmp_path / "lexer_campaign"
    _write_sample_campaign(campaign_dir)
    _write_default_secrets(campaign_dir)
    assert _run_json(capsys, ["epistemic", "init", "--campaign-dir", str(campaign_dir), "--json"])[0] == EXIT_OK

    # Deception claim & scene containing "sorry", "--", "/-", escaped quotes, and ASCII bell/ESC control chars!
    ch17_path = campaign_dir / "docs/epistemic/chapters/ch017.json"
    tricky_claim = 'I am sorry -- truly sorry /- not a comment -/ "axiom admit" \x07\x1b!'
    tricky_scene = "017.01 -- sorry /- scene -/ \x07"
    ch17_path.write_text(
        json.dumps(
            {
                "version": 1,
                "chapter": 17,
                "events": [
                    {
                        "scene": tricky_scene,
                        "kind": "deceived",
                        "speaker": "Sister Kaella",
                        "listener": "Brewbarry",
                        "secret": "kaella_is_carver_spymaster",
                        "claim": tricky_claim,
                    }
                ],
            }
        ),
        encoding="utf-8",
    )
    rc_ok, _ = _run_json(
        capsys,
        ["epistemic", "approve", "--chapter", "17", "--campaign-dir", str(campaign_dir), "--json"],
    )
    assert rc_ok == EXIT_OK
    stored = json.loads(ch17_path.read_text(encoding="utf-8"))
    assert stored["events"][0]["claim"] == tricky_claim
    assert stored["events"][0]["scene"] == tricky_scene

    # Control char in a VIOLATING scene is properly escaped as \u0007 by Rules.lean JsonFmt and parsed via sentinel.
    ch18_path = campaign_dir / "docs/epistemic/chapters/ch018.json"
    ch18_path.write_text(
        json.dumps(
            {
                "version": 1,
                "chapter": 18,
                "events": [
                    {
                        "scene": "018.01\x07bell",
                        "kind": "discovered",
                        "actor": "Brewbarry",
                        "secret": "kaella_is_carver_spymaster",
                    }
                ],
            }
        ),
        encoding="utf-8",
    )
    rc_viol, viol_payload = _run_json(
        capsys,
        ["epistemic", "approve", "--chapter", "18", "--campaign-dir", str(campaign_dir), "--json"],
    )
    assert rc_viol == EXIT_VIOLATION
    assert viol_payload["code"] == EPISTEMIC_VIOLATION
    assert viol_payload["data"]["violations"][0]["scene"] == "018.01\x07bell"

    # Reject NUL bytes and lone UTF-16 surrogates in chapter JSON with EPISTEMIC_SCHEMA_INVALID (exit 2).
    ch18_path.write_text(
        '{"version": 1, "chapter": 18, "events": [{"scene": "018.01\\u0000", "kind": "died", "actor": "Skippy"}]}',
        encoding="utf-8",
    )
    rc_nul, nul_payload = _run_json(
        capsys,
        ["epistemic", "approve", "--chapter", "18", "--campaign-dir", str(campaign_dir), "--json"],
    )
    assert rc_nul == EXIT_USAGE
    assert nul_payload["code"] == EPISTEMIC_SCHEMA_INVALID

    ch18_path.write_text(
        '{"version": 1, "chapter": 18, "events": [{"scene": "018.01\\ud800", "kind": "died", "actor": "Skippy"}]}',
        encoding="utf-8",
    )
    rc_sur, sur_payload = _run_json(
        capsys,
        ["epistemic", "approve", "--chapter", "18", "--campaign-dir", str(campaign_dir), "--json"],
    )
    assert rc_sur == EXIT_USAGE
    assert sur_payload["code"] == EPISTEMIC_SCHEMA_INVALID

    # Verify `verify_no_sorrys` catches `axiom`, `admit`, `unsafe`, `extern`, `implemented_by`, and unclosed `/-`.
    scratch_lean = tmp_path / "scratch_lean"
    scratch_lean.mkdir()
    for bad_snippet in (
        "axiom cheat : False",
        "theorem t : True := by admit",
        "unsafe def u : Nat := 0",
        "@extern \"c_fn\" opaque extFn : Nat",
        "/- outer /- nested unclosed -/",
    ):
        (scratch_lean / "Bad.lean").write_text(bad_snippet + "\n", encoding="utf-8")
        with pytest.raises(EpistemicError) as exc_info:
            verify_no_sorrys(scratch_lean)
        assert exc_info.value.code == EPISTEMIC_KERNEL_FAILED


def test_c2_prevents_cross_entity_alias_merge_and_party_faction_collision(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """C2: distinct people sharing a nickname ('Al') or colliding with 'The Party' are refused."""
    campaign_dir = tmp_path / "c2_alias_collision"
    _write_sample_campaign(campaign_dir, with_party=False, with_planning=False)

    # Registry has `Alfonse "Big Al" Kalazorn` with alias `Al`; party.yaml has distinct PC `Alaric` with alias `Al`.
    (campaign_dir / "docs/entity_registry.yaml").write_text(
        yaml.safe_dump(
            {
                "version": 1,
                "campaign": "c2",
                "entities": [
                    {"name": 'Alfonse "Big Al" Kalazorn', "type": "npc", "aliases": ["Big Al", "Al"]},
                ],
            },
            sort_keys=False,
        ),
        encoding="utf-8",
    )
    (campaign_dir / "config/party.yaml").write_text(
        yaml.safe_dump(
            {
                "characters": [
                    {"name": "Alaric", "sheet": "docs/sheets/alaric.md", "aliases": ["Al"]},
                ]
            },
            sort_keys=False,
        ),
        encoding="utf-8",
    )
    rc_al, al_payload = _run_json(capsys, ["epistemic", "init", "--campaign-dir", str(campaign_dir), "--json"])
    assert rc_al == EXIT_USAGE
    assert al_payload["code"] == EPISTEMIC_VOCAB_COLLISION
    assert "Alaric" in al_payload["message"]

    # Registry faction colliding with reserved built-in `"The Party"` is refused.
    (campaign_dir / "config/party.yaml").unlink()
    (campaign_dir / "docs/entity_registry.yaml").write_text(
        yaml.safe_dump(
            {
                "version": 1,
                "campaign": "c2",
                "entities": [
                    {"name": "Adventurers", "type": "faction", "aliases": ["The Party"]},
                ],
            },
            sort_keys=False,
        ),
        encoding="utf-8",
    )
    rc_pf, pf_payload = _run_json(capsys, ["epistemic", "init", "--campaign-dir", str(campaign_dir), "--json"])
    assert rc_pf == EXIT_USAGE
    assert pf_payload["code"] == EPISTEMIC_VOCAB_COLLISION
    assert "The Party" in pf_payload["message"]


def test_c3_i1_detects_unlocked_lean_files_projection_mismatch_and_symlinks(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """C3 & I1: unlocked lakefile.lean / Ch999.lean, forged History.lean lock, and symlinks all fail."""
    campaign_dir = tmp_path / "c3_tamper"
    _write_sample_campaign(campaign_dir)
    _write_default_secrets(campaign_dir)
    assert _run_json(capsys, ["epistemic", "init", "--campaign-dir", str(campaign_dir), "--json"])[0] == EXIT_OK

    (campaign_dir / "docs/epistemic/chapters/ch017.json").write_text(
        json.dumps(
            {
                "version": 1,
                "chapter": 17,
                "events": [
                    {
                        "scene": "017.01",
                        "kind": "revealed",
                        "speaker": "Skippy",
                        "listener": "Vukradin",
                        "secret": "kaella_is_carver_spymaster",
                    }
                ],
            }
        ),
        encoding="utf-8",
    )
    assert (
        _run_json(capsys, ["epistemic", "approve", "--chapter", "17", "--campaign-dir", str(campaign_dir), "--json"])[0]
        == EXIT_OK
    )

    lean_dir = campaign_dir / "docs/epistemic/lean"

    # 1. Unlocked `lakefile.lean` next to `lakefile.toml` -> EPISTEMIC_LOCK_TAMPERED (exit 1).
    stray_lakefile = lean_dir / "lakefile.lean"
    stray_lakefile.write_text("-- stray\n", encoding="utf-8")
    rc_lf, lf_payload = _run_json(capsys, ["epistemic", "check", "--campaign-dir", str(campaign_dir), "--json"])
    assert rc_lf == EXIT_VIOLATION
    assert lf_payload["code"] == EPISTEMIC_LOCK_TAMPERED
    assert "docs/epistemic/lean/lakefile.lean" in lf_payload["data"]["unlocked_files"]
    stray_lakefile.unlink()

    # 2. Unlocked `Epistemic/Chapters/Ch999.lean` -> EPISTEMIC_LOCK_TAMPERED (exit 1).
    stray_ch = lean_dir / "Epistemic/Chapters/Ch999.lean"
    stray_ch.write_text("namespace Epistemic\nend Epistemic\n", encoding="utf-8")
    rc_ch, ch_payload = _run_json(capsys, ["epistemic", "check", "--campaign-dir", str(campaign_dir), "--json"])
    assert rc_ch == EXIT_VIOLATION
    assert ch_payload["code"] == EPISTEMIC_LOCK_TAMPERED
    assert "docs/epistemic/lean/Epistemic/Chapters/Ch999.lean" in ch_payload["data"]["unlocked_files"]
    stray_ch.unlink()

    # 3. Projection mismatch with forged `locks.json` (e.g., replacing History.lean with `[]` AND re-hashing locks.json)
    #    is STILL caught by `verify_ledger_projections`!
    history_path = lean_dir / "Epistemic/History.lean"
    orig_history = history_path.read_text(encoding="utf-8")
    history_path.write_text(orig_history.replace("ch017Events", "[]"), encoding="utf-8")
    forged_manifest = build_lock_manifest(campaign_dir, approved_chapters=[17])
    write_locks(campaign_dir, forged_manifest)

    rc_forged, forged_payload = _run_json(
        capsys, ["epistemic", "check", "--campaign-dir", str(campaign_dir), "--json"]
    )
    assert rc_forged == EXIT_VIOLATION
    assert forged_payload["code"] == EPISTEMIC_LOCK_TAMPERED
    assert "docs/epistemic/lean/Epistemic/History.lean" in forged_payload["data"]["mismatched_projections"]

    # Restore valid History.lean + locks.
    history_path.write_text(orig_history, encoding="utf-8")
    write_locks(campaign_dir, build_lock_manifest(campaign_dir, approved_chapters=[17]))
    assert _run_json(capsys, ["epistemic", "check", "--campaign-dir", str(campaign_dir), "--json"])[0] == EXIT_OK

    # 4. Symlink inside `docs/epistemic/` is refused immediately!
    outside_target = tmp_path / "outside.json"
    outside_target.write_text("{}", encoding="utf-8")
    sym_ch = campaign_dir / "docs/epistemic/chapters/ch099.json"
    sym_ch.symlink_to(outside_target)
    rc_sym, sym_payload = _run_json(capsys, ["epistemic", "check", "--campaign-dir", str(campaign_dir), "--json"])
    assert rc_sym == EXIT_VIOLATION
    assert sym_payload["code"] == EPISTEMIC_LOCK_TAMPERED
    sym_ch.unlink()


def test_i2_inplace_alias_canonicalization_and_sync_rollback_on_invalidated_history(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """I2: in-place `approve` canonicalizes aliases in chNNN.json (restoring on failure); invalid `init --sync` rolls back."""
    campaign_dir = tmp_path / "i2_campaign"
    _write_sample_campaign(campaign_dir)
    _write_default_secrets(campaign_dir)
    assert _run_json(capsys, ["epistemic", "init", "--campaign-dir", str(campaign_dir), "--json"])[0] == EXIT_OK

    ch17_path = campaign_dir / "docs/epistemic/chapters/ch017.json"
    # Failing in-place candidate preserves original bytes untouched.
    failing_raw = json.dumps(
        {
            "version": 1,
            "chapter": 17,
            "events": [
                {
                    "scene": "017.01",
                    "kind": "revealed",
                    "speaker": "Vucravinios",
                    "listener": "Brewbarry",
                    "secret": "kaella_is_carver_spymaster",
                }
            ],
        },
        indent=2,
    )
    ch17_path.write_text(failing_raw, encoding="utf-8")
    rc_fail, _ = _run_json(
        capsys,
        ["epistemic", "approve", "--chapter", "17", "--campaign-dir", str(campaign_dir), "--json"],
    )
    assert rc_fail == EXIT_VIOLATION
    assert ch17_path.read_text(encoding="utf-8") == failing_raw

    # Passing in-place candidate canonicalizes `"Kaella"` -> `"Sister Kaella"` and `"Vucravinios"` -> `"Vukradin"`.
    ch17_path.write_text(
        json.dumps(
            {
                "version": 1,
                "chapter": 17,
                "events": [
                    {
                        "scene": "  017.02 verbatim  ",
                        "kind": "revealed",
                        "speaker": "Kaella",
                        "listener": "Vucravinios",
                        "secret": "kaella_is_carver_spymaster",
                    }
                ],
            }
        ),
        encoding="utf-8",
    )
    rc_pass, _ = _run_json(
        capsys,
        ["epistemic", "approve", "--chapter", "17", "--campaign-dir", str(campaign_dir), "--json"],
    )
    assert rc_pass == EXIT_OK
    canonicalized = json.loads(ch17_path.read_text(encoding="utf-8"))
    assert canonicalized["events"][0]["speaker"] == "Sister Kaella"
    assert canonicalized["events"][0]["listener"] == "Vukradin"
    assert canonicalized["events"][0]["scene"] == "  017.02 verbatim  "

    # Now edit `secrets.yaml` to remove `"Sister Kaella"` from `initial_knowers` so locked Ch 17 becomes invalid:
    # `init --sync` MUST fail with EPISTEMIC_VIOLATION (exit 1) and roll back `vocab.json` & `Schema.lean`!
    secrets_path = campaign_dir / "docs/epistemic/secrets.yaml"
    orig_secrets_bytes = secrets_path.read_bytes()
    orig_vocab_bytes = (campaign_dir / "docs/epistemic/vocab.json").read_bytes()
    orig_schema_bytes = (campaign_dir / "docs/epistemic/lean/Epistemic/Schema.lean").read_bytes()

    broken_secrets = yaml.safe_load(orig_secrets_bytes.decode("utf-8"))
    broken_secrets["secrets"][0]["initial_knowers"] = ["The Carver"]
    secrets_path.write_text(yaml.safe_dump(broken_secrets, sort_keys=False), encoding="utf-8")

    rc_sync_fail, sync_fail_payload = _run_json(
        capsys,
        ["epistemic", "init", "--sync", "--campaign-dir", str(campaign_dir), "--json"],
    )
    assert rc_sync_fail == EXIT_VIOLATION
    assert sync_fail_payload["code"] == EPISTEMIC_VIOLATION
    assert (campaign_dir / "docs/epistemic/vocab.json").read_bytes() == orig_vocab_bytes
    assert (campaign_dir / "docs/epistemic/lean/Epistemic/Schema.lean").read_bytes() == orig_schema_bytes

    # Restoring `secrets.yaml` leaves `check` 100% valid.
    secrets_path.write_bytes(orig_secrets_bytes)
    assert _run_json(capsys, ["epistemic", "check", "--campaign-dir", str(campaign_dir), "--json"])[0] == EXIT_OK


def test_i4_m1_m2_human_cli_cwd_autodetect_missing_config_and_init_cleanup(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """I4, M1, M2, M3: nonexistent `--config`, CWD auto-detect, human CLI output, init failure cleanup, ViolationReport fields."""
    # M2: ViolationReport does not carry unused `listener` or `caster` fields.
    vr_fields = set(ViolationReport.__dataclass_fields__.keys())
    assert "listener" not in vr_fields
    assert "caster" not in vr_fields

    # I4: Nonexistent explicit `--config` fails cleanly with EPISTEMIC_CONFIG_ERROR (exit 2).
    missing_cfg = tmp_path / "nope/config/config.yaml"
    rc_cfg, cfg_payload = _run_json(
        capsys,
        ["epistemic", "init", "--config", str(missing_cfg), "--json"],
    )
    assert rc_cfg == EXIT_USAGE
    assert cfg_payload["code"] == EPISTEMIC_CONFIG_ERROR

    # M1: Mid-flight `init` failure cleans up newly created `lean/` and `vocab.json` while preserving pre-existing `secrets.yaml`.
    campaign_dir = tmp_path / "human_cli_campaign"
    _write_sample_campaign(campaign_dir)
    _write_default_secrets(campaign_dir)
    preexisting_secrets = (campaign_dir / "docs/epistemic/secrets.yaml").read_bytes()

    def _boom(*_args, **_kwargs):
        raise EpistemicError(EPISTEMIC_KERNEL_FAILED, "simulated lake failure", exit_code=EXIT_VIOLATION)

    monkeypatch.setattr("pipelines.summary_native.epistemic.service.run_lake_build", _boom)
    rc_boom = summary_native_cli.main(["epistemic", "init", "--campaign-dir", str(campaign_dir)])
    assert rc_boom == EXIT_VIOLATION
    err_boom = capsys.readouterr().err
    assert "Error [EPISTEMIC_KERNEL_FAILED]: simulated lake failure" in err_boom
    assert (campaign_dir / "docs/epistemic/secrets.yaml").read_bytes() == preexisting_secrets
    assert not (campaign_dir / "docs/epistemic/lean").exists()
    assert not (campaign_dir / "docs/epistemic/vocab.json").exists()
    assert not (campaign_dir / "docs/epistemic/locks.json").exists()
    monkeypatch.undo()

    # CWD auto-detection via `find_default_config()` + human-mode stdout/stderr output!
    monkeypatch.chdir(campaign_dir)
    rc_h_init = summary_native_cli.main(["epistemic", "init"])
    io_init = capsys.readouterr()
    assert rc_h_init == EXIT_OK
    assert "Initialized epistemic ledger" in io_init.out
    assert io_init.err == ""

    # Human-mode multi-violation stderr formatting on `approve`.
    (campaign_dir / "docs/epistemic/chapters/ch017.json").write_text(
        json.dumps(
            {
                "version": 1,
                "chapter": 17,
                "events": [
                    {
                        "scene": "017.01",
                        "kind": "discovered",
                        "actor": "Brewbarry",
                        "secret": "kaella_is_carver_spymaster",
                    },
                    {
                        "scene": "017.02",
                        "kind": "speakWithDead",
                        "caster": "Soma",
                        "corpse": "Skippy",
                        "secret": "kaella_is_carver_spymaster",
                    },
                ],
            }
        ),
        encoding="utf-8",
    )
    rc_h_bad = summary_native_cli.main(["epistemic", "approve", "--chapter", "17"])
    io_bad = capsys.readouterr()
    assert rc_h_bad == EXIT_VIOLATION
    assert "Error [EPISTEMIC_VIOLATION]:" in io_bad.err
    assert "  - [ch017 017.01]" in io_bad.err
    assert "  - [ch017 017.02]" in io_bad.err

    # Human-mode `check` output.
    rc_h_chk = summary_native_cli.main(["epistemic", "check"])
    io_chk = capsys.readouterr()
    assert rc_h_chk == EXIT_OK
    assert "Epistemic ledger verified" in io_chk.out

