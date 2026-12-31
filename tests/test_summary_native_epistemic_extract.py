"""Unit and real Lean 4 integration tests for `summary_native epistemic extract` (Spec 074 / #826)."""

from __future__ import annotations

import ast
import json
from pathlib import Path
import time
from typing import Any

import pytest
import yaml

import pipelines.summary_native
from pipelines.summary_native import cli as summary_native_cli
import pipelines.summary_native.epistemic
from pipelines.summary_native.epistemic import extract as epistemic_extract_mod
from pipelines.summary_native.epistemic.errors import (
    EPISTEMIC_CANDIDATE_EXISTS,
    EPISTEMIC_CHAPTER_ALREADY_LOCKED,
    EPISTEMIC_CONFIG_ERROR,
    EPISTEMIC_LOCK_TAMPERED,
    EPISTEMIC_MODEL_CALL_FAILED,
    EPISTEMIC_MODEL_OUTPUT_INVALID,
    EPISTEMIC_NOT_INITIALIZED,
    EPISTEMIC_SUMMARY_AMBIGUOUS,
    EPISTEMIC_SUMMARY_NOT_FOUND,
    EPISTEMIC_SYMLINK_FORBIDDEN,
    EPISTEMIC_VIOLATION,
    EXIT_MODEL,
    EXIT_OK,
    EXIT_USAGE,
    EXIT_VIOLATION,
)
from pipelines.summary_native.epistemic.service import get_pre_chapter_state
from test_retrieve_render_isolation import (
    RENDER_NAMES,
    RETRIEVAL_NAMES,
    _collect_call_names,
    _function_bodies,
)

REPO_ROOT = Path(__file__).resolve().parent.parent


def _write_campaign_fixture(campaign_dir: Path, *, empty_secrets: bool = False) -> None:
    (campaign_dir / "docs/summaries").mkdir(parents=True, exist_ok=True)
    (campaign_dir / "config").mkdir(parents=True, exist_ok=True)
    (campaign_dir / "config/config.yaml").write_text("documents: []\n", encoding="utf-8")

    registry_data = {
        "version": 1,
        "campaign": "phandalin-074-test",
        "entities": [
            {"name": "Sister Kaella", "type": "npc", "aliases": ["Kaella"]},
            {"name": "The Carver", "type": "npc", "aliases": ["Carver"]},
            {"name": "Borg the Hammer", "type": "npc", "aliases": ["Borg"]},
            {"name": "Skippy", "type": "npc"},
            {"name": "Harbin Wester", "type": "npc", "aliases": ["Harbin"]},
            {"name": 'Alfonse "Big Al" Kalazorn', "type": "npc", "aliases": ["Big Al"]},
            {"name": "Adabra Gwynn", "type": "npc", "aliases": ["Adabra"]},
            {"name": "Falcon the Hunter", "type": "npc", "aliases": ["Falcon"]},
            {"name": "Lathander", "type": "deity", "aliases": ["Morninglord"]},
            {"name": "Carver's Gang", "type": "faction", "aliases": ["Carvers"]},
        ],
    }
    (campaign_dir / "docs/entity_registry.yaml").write_text(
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
    (campaign_dir / "config/party.yaml").write_text(
        yaml.safe_dump(party_data, sort_keys=False),
        encoding="utf-8",
    )

    planning_data = {"factions": [{"name": "Harpers"}]}
    (campaign_dir / "config/planning.yaml").write_text(
        yaml.safe_dump(planning_data, sort_keys=False),
        encoding="utf-8",
    )

    if not empty_secrets:
        (campaign_dir / "docs/epistemic").mkdir(parents=True, exist_ok=True)
        secrets_data = {
            "version": 1,
            "secrets": [
                {
                    "id": "kaella_is_carver_spymaster",
                    "summary": "Sister Kaella runs the Carver's spy network inside Phandalin.",
                    "allow_direct_discovery": False,
                    "initial_knowers": ["Kaella", "The Carver", "Borg", "Skippy"],
                    "tags": ["carver"],
                },
                {
                    "id": "temple_funded_by_kaella_blood_money",
                    "summary": "The Phandalin temple transfer was paid with Sister Kaella's blood money.",
                    "allow_direct_discovery": True,
                    "initial_knowers": ["Big Al", "Harbin"],
                },
                {
                    "id": "treant_was_felled",
                    "summary": "The awakened treant in Neverwinter Wood was felled during the ritual.",
                    "allow_direct_discovery": True,
                    "initial_knowers": ["Soma"],
                },
            ],
            "faction_members": {
                "Carvers": ["The Carver", "Kaella", "Borg", "Skippy"],
                "Harpers": ["Valphine Sotorra"],
            },
        }
        (campaign_dir / "docs/epistemic/secrets.yaml").write_text(
            yaml.safe_dump(secrets_data, sort_keys=False),
            encoding="utf-8",
        )


def _run_json(capsys: pytest.CaptureFixture[str], argv: list[str]) -> tuple[int, dict[str, Any]]:
    rc = summary_native_cli.main(argv)
    captured = capsys.readouterr()
    return rc, json.loads(captured.out)


def _seed_locked_chapters_16_and_17(campaign_dir: Path, capsys: pytest.CaptureFixture[str]) -> None:
    rc_init, _ = _run_json(capsys, ["epistemic", "init", "--campaign-dir", str(campaign_dir), "--json"])
    assert rc_init == EXIT_OK

    (campaign_dir / "docs/epistemic/chapters/ch016.json").write_text(
        json.dumps(
            {
                "version": 1,
                "chapter": 16,
                "events": [
                    {
                        "scene": "016.02",
                        "kind": "deceived",
                        "speaker": "Soma",
                        "listener": "Adabra",
                        "secret": "treant_was_felled",
                        "claim": "In stable condition.\x07 Holding steady.",
                    },
                    {
                        "scene": "016.05",
                        "kind": "died",
                        "actor": "Borg",
                    },
                ],
            }
        ),
        encoding="utf-8",
    )
    assert (
        _run_json(
            capsys,
            ["epistemic", "approve", "--chapter", "16", "--campaign-dir", str(campaign_dir), "--json"],
        )[0]
        == EXIT_OK
    )

    (campaign_dir / "docs/epistemic/chapters/ch017.json").write_text(
        json.dumps(
            {
                "version": 1,
                "chapter": 17,
                "events": [
                    {
                        "scene": "017.02",
                        "kind": "speakWithDead",
                        "caster": "Brewbarry",
                        "corpse": "Borg",
                        "secret": "kaella_is_carver_spymaster",
                    },
                    {
                        "scene": "017.03",
                        "kind": "revealed",
                        "speaker": "Brewbarry",
                        "listener": "Valphine",
                        "secret": "kaella_is_carver_spymaster",
                    },
                ],
            }
        ),
        encoding="utf-8",
    )
    assert (
        _run_json(
            capsys,
            ["epistemic", "approve", "--chapter", "17", "--campaign-dir", str(campaign_dir), "--json"],
        )[0]
        == EXIT_OK
    )


def test_imports_and_untracked_ast_guardrails_in_074_worktree() -> None:
    """Verify `epistemic.extract` resolves inside `CampaignGenerator-074` and obeys all AST seam rules."""
    sn_path = Path(pipelines.summary_native.__file__).resolve()
    ep_path = Path(pipelines.summary_native.epistemic.__file__).resolve()
    ex_path = Path(epistemic_extract_mod.__file__).resolve()
    assert sn_path.is_relative_to(REPO_ROOT), sn_path
    assert ep_path.is_relative_to(REPO_ROOT), ep_path
    assert ex_path.is_relative_to(REPO_ROOT), ex_path

    for rel in (
        "pipelines/summary_native/epistemic/extract.py",
        "pipelines/summary_native/epistemic/cli.py",
    ):
        path = REPO_ROOT / rel
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        all_calls = _collect_call_names(tree)
        assert "make_client" not in all_calls, f"{rel} must not call make_client directly"
        assert not (all_calls & RETRIEVAL_NAMES), f"{rel} must not invoke RLM retrieval calls"
        for fn_name, fn_node in _function_bodies(tree):
            fn_calls = _collect_call_names(fn_node)
            assert not (fn_calls & RETRIEVAL_NAMES and fn_calls & RENDER_NAMES), (
                f"{rel}::{fn_name} mixes retrieval and render"
            )


def test_lean_pre_chapter_state_snapshot_and_control_char_escaping(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Phase 2 (`T003`–`T005`): `get_pre_chapter_state` evaluates exact Lean state and leaves `lean/` clean."""
    campaign_dir = tmp_path / "state_campaign"
    _write_campaign_fixture(campaign_dir)
    _seed_locked_chapters_16_and_17(campaign_dir, capsys)

    state = get_pre_chapter_state(campaign_dir, 20)
    assert state.through_chapter == 17
    assert state.approved_prior_chapters == (16, 17)
    assert state.dead_actors == ("Borg the Hammer",)
    assert set(state.secret_knowers["kaella_is_carver_spymaster"]) == {
        "Borg the Hammer",
        "Brewbarry",
        "Sister Kaella",
        "Skippy",
        "The Carver",
        "Valphine Sotorra",
    }
    prov = state.know_provenance["kaella_is_carver_spymaster"]
    assert any("Brewbarry (ch017 017.02, speakWithDead on Borg the Hammer)" in p for p in prov)
    assert any("Valphine Sotorra (ch017 017.03, revealed by Brewbarry)" in p for p in prov)
    assert len(state.deceptions) == 1
    assert state.deceptions[0].listener == "Adabra Gwynn"
    assert state.deceptions[0].speaker == "Soma"
    assert state.deceptions[0].claim == "In stable condition.\x07 Holding steady."

    # Ledger remains 100% clean after `#eval` state snapshot.
    rc_chk, _ = _run_json(capsys, ["epistemic", "check", "--campaign-dir", str(campaign_dir), "--json"])
    assert rc_chk == EXIT_OK


# ── User Story 1 (`T009`) ─────────────────────────────────────────────────────


def test_us1_happy_path_extract_review_sheet_force_and_approve_roundtrip(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """US1 Scenarios 1–3 & SC-001/002/004: extract -> check stays green -> --force guard -> approve locks cleanly."""
    campaign_dir = tmp_path / "us1_campaign"
    _write_campaign_fixture(campaign_dir)
    _seed_locked_chapters_16_and_17(campaign_dir, capsys)

    # Create a ~55 KB summary to verify SC-001 (< 3s deterministic pre/post overhead).
    filler = ("\nScene prose paragraph detailing negotiations in Phandalin. " * 900)
    summary_file = campaign_dir / "docs/summaries/020-session-blood-money-clean-gold-and-fine-wine.md"
    summary_file.write_text(
        "# Session 20: Blood Money, Clean Gold, and Fine Wine\n\n"
        "## 020.01 Tavern Whisper\n"
        "Valphine tells Vukradin what Brewbarry uncovered about Sister Kaella.\n\n"
        "## 020.02 Temple Ledger\n"
        "Valphine inspects the transfer ledger and discovers Sister Kaella's blood money.\n"
        'Harbin Wester tells Vukradin it was "a donation made by the community".\n'
        + filler,
        encoding="utf-8",
    )

    # Snapshot all locked files before `extract`.
    locks_before = (campaign_dir / "docs/epistemic/locks.json").read_bytes()
    secrets_before = (campaign_dir / "docs/epistemic/secrets.yaml").read_bytes()
    schema_before = (campaign_dir / "docs/epistemic/lean/Epistemic/Schema.lean").read_bytes()
    history_before = (campaign_dir / "docs/epistemic/lean/Epistemic/History.lean").read_bytes()
    ch16_before = (campaign_dir / "docs/epistemic/chapters/ch016.json").read_bytes()
    ch17_before = (campaign_dir / "docs/epistemic/chapters/ch017.json").read_bytes()

    captured_calls: list[dict[str, Any]] = []

    def _fake_client_from_args(cargs: Any, *, endpoint: str | None = None) -> object:
        captured_calls.append(
            {
                "backend": cargs.backend,
                "endpoint": cargs.endpoint,
                "model": cargs.model,
            }
        )
        return {"fake_client": True}

    def _fake_call_api(client: Any, system: str, content: str, model: str, max_tokens: int = 8096, **_kw: Any) -> str:
        assert client == {"fake_client": True}
        assert "Borg the Hammer" in content
        assert "In stable condition." in content
        assert max_tokens == 2048
        return json.dumps(
            {
                "version": 1,
                "chapter": 20,
                "events": [
                    {
                        "scene": "020.01",
                        "kind": "revealed",
                        "speaker": "Valphine",
                        "listener": "Vucravinios",
                        "secret": "kaella_is_carver_spymaster",
                    },
                    {
                        "scene": "020.02",
                        "kind": "discovered",
                        "actor": "Valphine",
                        "secret": "temple_funded_by_kaella_blood_money",
                    },
                    {
                        "scene": "020.02",
                        "kind": "deceived",
                        "speaker": "Harbin",
                        "listener": "Vucravinios",
                        "secret": "temple_funded_by_kaella_blood_money",
                        "claim": "a donation made by the community",
                    },
                ],
                "proposed_secrets": [],
            }
        )

    monkeypatch.setattr(epistemic_extract_mod, "client_from_args", _fake_client_from_args)
    monkeypatch.setattr(epistemic_extract_mod, "call_api", _fake_call_api)

    t0 = time.monotonic()
    rc = summary_native_cli.main(
        [
            "epistemic",
            "extract",
            "--chapter",
            "20",
            "--campaign-dir",
            str(campaign_dir),
            "--backend",
            "dgx",
            "--endpoint",
            "http://127.0.0.1:8001/v1",
            "--model",
            "qwen4-35b-a3b-basalt",
            "--max-tokens",
            "2048",
        ]
    )
    elapsed = time.monotonic() - t0
    io = capsys.readouterr()

    assert rc == EXIT_OK
    assert io.err == ""
    assert elapsed < 3.0, f"SC-001 exceeded: deterministic extract overhead took {elapsed:.2f}s (limit 3.0s)"
    assert len(captured_calls) == 1
    assert captured_calls[0] == {
        "backend": "dgx",
        "endpoint": "http://127.0.0.1:8001/v1",
        "model": "qwen4-35b-a3b-basalt",
    }

    # Verify review sheet content.
    assert "Epistemic Review Sheet — Chapter 020" in io.out
    assert "Summary:  docs/summaries/020-session-blood-money-clean-gold-and-fine-wine.md" in io.out
    assert "Backend:  dgx / qwen4-35b-a3b-basalt" in io.out
    assert "Artifact: docs/epistemic/chapters/ch020.json (UNLOCKED — awaiting GM approval)" in io.out
    assert "Valphine Sotorra -> Vukradin : kaella_is_carver_spymaster" in io.out
    assert 'Harbin Wester -> Vukradin : temple_funded_by_kaella_blood_money ("a donation made by the community")' in io.out
    assert "Lean 4 Kernel Check: PASS (0 violations across chapters [16, 17, 20])" in io.out
    assert "cg summary_native epistemic approve --chapter 20" in io.out

    # SC-002: All locked files remain byte-identical, no Ch020.lean left behind, and `epistemic check` passes!
    assert (campaign_dir / "docs/epistemic/locks.json").read_bytes() == locks_before
    assert (campaign_dir / "docs/epistemic/secrets.yaml").read_bytes() == secrets_before
    assert (campaign_dir / "docs/epistemic/lean/Epistemic/Schema.lean").read_bytes() == schema_before
    assert (campaign_dir / "docs/epistemic/lean/Epistemic/History.lean").read_bytes() == history_before
    assert (campaign_dir / "docs/epistemic/chapters/ch016.json").read_bytes() == ch16_before
    assert (campaign_dir / "docs/epistemic/chapters/ch017.json").read_bytes() == ch17_before
    assert not (campaign_dir / "docs/epistemic/lean/Epistemic/Chapters/Ch020.lean").exists()

    ch20_json = campaign_dir / "docs/epistemic/chapters/ch020.json"
    assert ch20_json.is_file()
    stored_ch20 = json.loads(ch20_json.read_text(encoding="utf-8"))
    assert stored_ch20["events"][0]["speaker"] == "Valphine Sotorra"
    assert stored_ch20["events"][0]["listener"] == "Vukradin"

    rc_chk, chk_payload = _run_json(capsys, ["epistemic", "check", "--campaign-dir", str(campaign_dir), "--json"])
    assert rc_chk == EXIT_OK
    assert chk_payload["data"]["approved_chapters"] == [16, 17]

    # US1 Scenario 3: Re-running without `--force` refuses BEFORE constructing a client or calling the model.
    rc_dup, dup_payload = _run_json(
        capsys,
        ["epistemic", "extract", "--chapter", "20", "--campaign-dir", str(campaign_dir), "--json"],
    )
    assert rc_dup == EXIT_USAGE
    assert dup_payload["code"] == EPISTEMIC_CANDIDATE_EXISTS
    assert len(captured_calls) == 1  # No second client construction!

    # Re-running WITH `--force --json` overwrites cleanly.
    rc_force, force_payload = _run_json(
        capsys,
        [
            "epistemic",
            "extract",
            "--chapter",
            "20",
            "--campaign-dir",
            str(campaign_dir),
            "--backend",
            "dgx",
            "--endpoint",
            "http://127.0.0.1:8001/v1",
            "--model",
            "qwen4-35b-a3b-basalt",
            "--max-tokens",
            "2048",
            "--force",
            "--json",
        ],
    )
    assert rc_force == EXIT_OK
    assert force_payload["ok"] is True
    assert force_payload["data"]["status"] == "clean"
    assert force_payload["data"]["events_count"] == 3
    assert len(captured_calls) == 2

    # SC-004: `epistemic approve --chapter 20` locks the extracted candidate directly with zero edits!
    rc_app, app_payload = _run_json(
        capsys,
        ["epistemic", "approve", "--chapter", "20", "--campaign-dir", str(campaign_dir), "--json"],
    )
    assert rc_app == EXIT_OK
    assert app_payload["data"]["approved_chapters"] == [16, 17, 20]

    # Edge Case 1: Already-locked chapter refuses immediately even when `--force` is passed!
    rc_locked, locked_payload = _run_json(
        capsys,
        [
            "epistemic",
            "extract",
            "--chapter",
            "20",
            "--campaign-dir",
            str(campaign_dir),
            "--force",
            "--json",
        ],
    )
    assert rc_locked == EXIT_USAGE
    assert locked_payload["code"] == EPISTEMIC_CHAPTER_ALREADY_LOCKED
    assert len(captured_calls) == 2  # Still zero extra model calls!


def test_us1_preflight_refusals_summary_lookup_symlinks_and_tampered_ledger(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """US1 pre-flight guards: not initialized, missing/ambiguous/symlink summary, tampered ledger all fail before model call."""
    def _never_called(*_a: Any, **_kw: Any) -> Any:
        raise AssertionError("Model seam must NEVER be invoked when pre-flight checks fail")

    monkeypatch.setattr(epistemic_extract_mod, "client_from_args", _never_called)
    monkeypatch.setattr(epistemic_extract_mod, "call_api", _never_called)

    campaign_dir = tmp_path / "preflight_campaign"
    _write_campaign_fixture(campaign_dir)

    # 1. Uninitialized ledger -> EPISTEMIC_NOT_INITIALIZED (exit 2).
    rc_uninit, uninit_payload = _run_json(
        capsys,
        ["epistemic", "extract", "--chapter", "18", "--campaign-dir", str(campaign_dir), "--json"],
    )
    assert rc_uninit == EXIT_USAGE
    assert uninit_payload["code"] == EPISTEMIC_NOT_INITIALIZED

    assert _run_json(capsys, ["epistemic", "init", "--campaign-dir", str(campaign_dir), "--json"])[0] == EXIT_OK

    # 2. Missing summary (even when `180-other.md` and `001-other.md` exist) -> EPISTEMIC_SUMMARY_NOT_FOUND (exit 2).
    (campaign_dir / "docs/summaries/180-not-chapter-18.md").write_text("# Ch 180\n", encoding="utf-8")
    (campaign_dir / "docs/summaries/001-not-chapter-18.md").write_text("# Ch 1\n", encoding="utf-8")
    rc_miss, miss_payload = _run_json(
        capsys,
        ["epistemic", "extract", "--chapter", "18", "--campaign-dir", str(campaign_dir), "--json"],
    )
    assert rc_miss == EXIT_USAGE
    assert miss_payload["code"] == EPISTEMIC_SUMMARY_NOT_FOUND

    # 3. Ambiguous summaries (`018-a.md` + `18-b.md`) -> EPISTEMIC_SUMMARY_AMBIGUOUS (exit 2).
    (campaign_dir / "docs/summaries/018-first.md").write_text("# Ch 18 A\n", encoding="utf-8")
    (campaign_dir / "docs/summaries/18-second.md").write_text("# Ch 18 B\n", encoding="utf-8")
    rc_amb, amb_payload = _run_json(
        capsys,
        ["epistemic", "extract", "--chapter", "18", "--campaign-dir", str(campaign_dir), "--json"],
    )
    assert rc_amb == EXIT_USAGE
    assert amb_payload["code"] == EPISTEMIC_SUMMARY_AMBIGUOUS

    # 4. Symlinked `--summary` -> EPISTEMIC_SYMLINK_FORBIDDEN (exit 2).
    outside_md = tmp_path / "outside_summary.md"
    outside_md.write_text("# Outside\n", encoding="utf-8")
    sym_summary = tmp_path / "sym_018.md"
    sym_summary.symlink_to(outside_md)
    rc_sym, sym_payload = _run_json(
        capsys,
        [
            "epistemic",
            "extract",
            "--chapter",
            "18",
            "--summary",
            str(sym_summary),
            "--campaign-dir",
            str(campaign_dir),
            "--json",
        ],
    )
    assert rc_sym == EXIT_USAGE
    assert sym_payload["code"] == EPISTEMIC_SYMLINK_FORBIDDEN

    # 5. Incompatible backend/effort CLI flags -> EPISTEMIC_CONFIG_ERROR (exit 2).
    rc_flag, flag_payload = _run_json(
        capsys,
        [
            "epistemic",
            "extract",
            "--chapter",
            "18",
            "--summary",
            str(campaign_dir / "docs/summaries/018-first.md"),
            "--backend",
            "dgx",
            "--batch",
            "--campaign-dir",
            str(campaign_dir),
            "--json",
        ],
    )
    assert rc_flag == EXIT_USAGE
    assert flag_payload["code"] == EPISTEMIC_CONFIG_ERROR

    # 6. Tampered ledger (stray unlocked Lean file) -> EPISTEMIC_LOCK_TAMPERED (exit 1) before model call.
    stray = campaign_dir / "docs/epistemic/lean/Epistemic/Chapters/Ch777.lean"
    stray.write_text("namespace Epistemic\nend Epistemic\n", encoding="utf-8")
    rc_tamp, tamp_payload = _run_json(
        capsys,
        [
            "epistemic",
            "extract",
            "--chapter",
            "18",
            "--summary",
            str(campaign_dir / "docs/summaries/018-first.md"),
            "--campaign-dir",
            str(campaign_dir),
            "--json",
        ],
    )
    assert rc_tamp == EXIT_VIOLATION
    assert tamp_payload["code"] == EPISTEMIC_LOCK_TAMPERED
    stray.unlink()


# ── User Story 2 (`T011`) ─────────────────────────────────────────────────────


def test_us2_multi_violation_candidate_and_gap_chapter_downstream_conflict(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """US2 Scenario 1 & Edge Case 5: non-short-circuiting violations + gap chapter `< M` check + `check` stays 0."""
    campaign_dir = tmp_path / "us2_violations"
    _write_campaign_fixture(campaign_dir)
    _seed_locked_chapters_16_and_17(campaign_dir, capsys)

    # Lock Chapter 25 (`M = 25`) where living Skippy reveals `kaella_is_carver_spymaster` to Soma.
    (campaign_dir / "docs/epistemic/chapters/ch025.json").write_text(
        json.dumps(
            {
                "version": 1,
                "chapter": 25,
                "events": [
                    {
                        "scene": "025.01",
                        "kind": "revealed",
                        "speaker": "Skippy",
                        "listener": "Soma",
                        "secret": "kaella_is_carver_spymaster",
                    }
                ],
            }
        ),
        encoding="utf-8",
    )
    assert (
        _run_json(
            capsys,
            ["epistemic", "approve", "--chapter", "25", "--campaign-dir", str(campaign_dir), "--json"],
        )[0]
        == EXIT_OK
    )

    (campaign_dir / "docs/summaries/018-gap-chapter.md").write_text(
        "# Session 18\n## 018.01 Investigation\n## 018.02 Seance\n## 018.03 Ambush\n",
        encoding="utf-8",
    )

    seen_prompts: list[str] = []

    def _fake_call_api(client: Any, system: str, content: str, model: str, **_kw: Any) -> str:
        seen_prompts.append(content)
        # Return markdown-fenced JSON with 2 immediate violations in Ch 18 PLUS killing Skippy (which breaks Ch 25!).
        fenced_payload = json.dumps(
            {
                "version": 1,
                "chapter": 18,
                "events": [
                    {
                        "scene": "018.01",
                        "kind": "discovered",
                        "actor": "Vukradin",
                        "secret": "kaella_is_carver_spymaster",
                    },
                    {
                        "scene": "018.02",
                        "kind": "speakWithDead",
                        "caster": "Soma",
                        "corpse": "Skippy",
                        "secret": "kaella_is_carver_spymaster",
                    },
                    {
                        "scene": "018.03",
                        "kind": "died",
                        "actor": "Skippy",
                    },
                ],
                "proposed_secrets": [],
            },
            indent=2,
        )
        return f"```json\n{fenced_payload}\n```\n"

    monkeypatch.setattr(epistemic_extract_mod, "client_from_args", lambda *_a, **_k: object())
    monkeypatch.setattr(epistemic_extract_mod, "call_api", _fake_call_api)

    rc = summary_native_cli.main(
        ["epistemic", "extract", "--chapter", "18", "--campaign-dir", str(campaign_dir)]
    )
    io = capsys.readouterr()
    assert rc == EXIT_VIOLATION

    # Edge Case 5 part 1: Pre-chapter state fed to model reflects ONLY locked chapters `< 18` ([16, 17], NOT 25!).
    assert len(seen_prompts) == 1
    assert "Approved prior chapters: [16, 17] (through chapter 17)" in seen_prompts[0]
    assert "ch025" not in seen_prompts[0]

    # US2 Scenario 1 + Edge Case 5 part 2: ALL 3 violations (018.01, 018.02, and downstream 025.01) appear on review sheet!
    assert "Lean 4 Kernel Check: FAIL (3 violation(s) across chapters [16, 17, 18, 25])" in io.out
    assert "[ch018 018.01]" in io.out
    assert "[ch018 018.02]" in io.out
    assert "[ch025 025.01] Skippy cannot act while dead." in io.out
    assert "Error [EPISTEMIC_VIOLATION]:" in io.err

    # Unlocked `ch018.json` is saved on disk for GM inspection/editing, while `epistemic check` STILL exits 0!
    assert (campaign_dir / "docs/epistemic/chapters/ch018.json").is_file()
    assert not (campaign_dir / "docs/epistemic/lean/Epistemic/Chapters/Ch018.lean").exists()
    rc_chk, chk_payload = _run_json(capsys, ["epistemic", "check", "--campaign-dir", str(campaign_dir), "--json"])
    assert rc_chk == EXIT_OK
    assert chk_payload["data"]["approved_chapters"] == [16, 17, 25]


def test_us2_invalid_model_outputs_and_api_errors_exit_4_without_touching_chapter_json(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """US2 Scenario 2 & SC-003: malformed JSON, duplicate keys, NUL, OOV actor/secret, and API errors exit 4."""
    campaign_dir = tmp_path / "us2_invalid_outputs"
    _write_campaign_fixture(campaign_dir)
    _seed_locked_chapters_16_and_17(campaign_dir, capsys)
    (campaign_dir / "docs/summaries/022-broken.md").write_text("# Session 22\n## 022.01 Scene\n", encoding="utf-8")

    monkeypatch.setattr(epistemic_extract_mod, "client_from_args", lambda *_a, **_k: object())
    ch22_path = campaign_dir / "docs/epistemic/chapters/ch022.json"

    bad_responses = [
        ("not-json", "Here is my analysis: {unclosed json"),
        ("dup-key", '{"version": 1, "version": 1, "chapter": 22, "events": []}'),
        ("nul-char", '{"version": 1, "chapter": 22, "events": [{"scene": "022.01\\u0000", "kind": "died", "actor": "Skippy"}]}'),
        (
            "oov-actor-and-secret",
            json.dumps(
                {
                    "version": 1,
                    "chapter": 22,
                    "events": [
                        {
                            "scene": "022.01",
                            "kind": "revealed",
                            "speaker": "Hallucinated Archmage",
                            "listener": "Vukradin",
                            "secret": "hallucinated_secret_id",
                        }
                    ],
                }
            ),
        ),
    ]

    for label, raw_text in bad_responses:
        monkeypatch.setattr(epistemic_extract_mod, "call_api", lambda *_a, _r=raw_text, **_k: _r)
        rc, payload = _run_json(
            capsys,
            ["epistemic", "extract", "--chapter", "22", "--campaign-dir", str(campaign_dir), "--json"],
        )
        assert rc == EXIT_MODEL, f"Expected EXIT_MODEL (4) for {label}, got {rc}: {payload}"
        assert payload["ok"] is False
        assert payload["code"] == EPISTEMIC_MODEL_OUTPUT_INVALID
        assert not ch22_path.exists(), f"ch022.json must not be created on {label}"
        raw_saved = campaign_dir / payload["data"]["raw_response_path"]
        assert raw_saved.is_file()
        assert raw_saved.read_text(encoding="utf-8") == raw_text
        if label == "oov-actor-and-secret":
            assert "Hallucinated Archmage" in payload["message"]
            assert "hallucinated_secret_id" in payload["message"]

    # Also verify that `--force` on an existing unlocked draft does NOT clobber it when model call fails!
    existing_draft = '{"version": 1, "chapter": 22, "events": [], "proposed_secrets": []}\n'
    ch22_path.write_text(existing_draft, encoding="utf-8")

    def _failing_api(*_a: Any, **_k: Any) -> str:
        raise RuntimeError("simulated upstream 503 timeout")

    monkeypatch.setattr(epistemic_extract_mod, "call_api", _failing_api)
    rc_err, err_payload = _run_json(
        capsys,
        [
            "epistemic",
            "extract",
            "--chapter",
            "22",
            "--force",
            "--campaign-dir",
            str(campaign_dir),
            "--json",
        ],
    )
    assert rc_err == EXIT_MODEL
    assert err_payload["code"] == EPISTEMIC_MODEL_CALL_FAILED
    assert ch22_path.read_text(encoding="utf-8") == existing_draft
    run_json = json.loads((campaign_dir / err_payload["data"]["run_dir"] / "run.json").read_text(encoding="utf-8"))
    assert run_json["status"] == "error"

    assert _run_json(capsys, ["epistemic", "check", "--campaign-dir", str(campaign_dir), "--json"])[0] == EXIT_OK


# ── User Story 3 (`T013`) ─────────────────────────────────────────────────────


def test_us3_dump_only_proposed_secrets_and_empty_secrets_yaml(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """US3 Scenarios 1 & 2 + Edge Case 4: `--dump-only` (0 model calls), `proposed_secrets`, and `secrets: []`."""
    campaign_dir = tmp_path / "us3_campaign"
    _write_campaign_fixture(campaign_dir)
    _seed_locked_chapters_16_and_17(campaign_dir, capsys)
    (campaign_dir / "docs/summaries/021-falcon-confession.md").write_text(
        "# Session 21\n## 021.02 Breakfast at Falcon's Lodge\nFalcon confesses he scavenged Iymrith's hoard.\n",
        encoding="utf-8",
    )

    # 1. `--dump-only` makes ZERO client constructions and ZERO model calls, leaving `chapters/` untouched.
    def _must_not_run(*_a: Any, **_k: Any) -> Any:
        raise AssertionError("--dump-only must never construct a client or invoke an LLM")

    monkeypatch.setattr(epistemic_extract_mod, "client_from_args", _must_not_run)
    monkeypatch.setattr(epistemic_extract_mod, "call_api", _must_not_run)

    rc_dump, dump_payload = _run_json(
        capsys,
        [
            "epistemic",
            "extract",
            "--chapter",
            "21",
            "--dump-only",
            "--campaign-dir",
            str(campaign_dir),
            "--json",
        ],
    )
    assert rc_dump == EXIT_OK
    assert dump_payload["data"]["dump_only"] is True
    assert dump_payload["data"]["status"] == "dumped"
    run_dir = campaign_dir / dump_payload["data"]["run_dir"]
    assert (run_dir / "system_prompt.txt").is_file()
    assert (run_dir / "user_prompt.txt").is_file()
    assert (run_dir / "run.json").is_file()
    assert not (run_dir / "raw_response.txt").exists()
    assert not (campaign_dir / "docs/epistemic/chapters/ch021.json").exists()
    assert "Borg the Hammer" in (run_dir / "user_prompt.txt").read_text(encoding="utf-8")

    # 2. `proposed_secrets`: strips already-tracked IDs, normalizes aliases / marks unregistered NPCs,
    #    leaves `secrets.yaml` and `Schema.lean` byte-identical, and `approve` locks cleanly!
    secrets_before = (campaign_dir / "docs/epistemic/secrets.yaml").read_bytes()
    schema_before = (campaign_dir / "docs/epistemic/lean/Epistemic/Schema.lean").read_bytes()

    monkeypatch.setattr(epistemic_extract_mod, "client_from_args", lambda *_a, **_k: object())
    monkeypatch.setattr(
        epistemic_extract_mod,
        "call_api",
        lambda *_a, **_k: json.dumps(
            {
                "version": 1,
                "chapter": 21,
                "events": [],
                "proposed_secrets": [
                    {
                        "suggested_id": "kaella_is_carver_spymaster",
                        "summary": "Already tracked duplicate that should be stripped.",
                        "scene": "021.01",
                        "allow_direct_discovery": False,
                        "initial_knowers": ["Kaella"],
                    },
                    {
                        "suggested_id": "falcon_scavenged_iymrith_hoard",
                        "summary": "Falcon scavenged coins and a ring from Iymrith's already-plundered hoard.",
                        "scene": "021.02",
                        "allow_direct_discovery": False,
                        "initial_knowers": ["Falcon", "Sridar the Collector"],
                        "rationale": "Falcon confesses this secret at breakfast and asks the party to keep it quiet.",
                    },
                ],
            }
        ),
    )

    rc_prop = summary_native_cli.main(
        ["epistemic", "extract", "--chapter", "21", "--campaign-dir", str(campaign_dir)]
    )
    io_prop = capsys.readouterr()
    assert rc_prop == EXIT_OK
    assert "Proposed New Secrets (1 — advisory only; not in secrets.yaml):" in io_prop.out
    assert "falcon_scavenged_iymrith_hoard [021.02]" in io_prop.out
    assert "Falcon the Hunter, Sridar the Collector (unregistered)" in io_prop.out
    assert "cg summary_native epistemic init --sync" in io_prop.out

    assert (campaign_dir / "docs/epistemic/secrets.yaml").read_bytes() == secrets_before
    assert (campaign_dir / "docs/epistemic/lean/Epistemic/Schema.lean").read_bytes() == schema_before

    ch21_data = json.loads((campaign_dir / "docs/epistemic/chapters/ch021.json").read_text(encoding="utf-8"))
    assert len(ch21_data["proposed_secrets"]) == 1
    assert ch21_data["proposed_secrets"][0]["suggested_id"] == "falcon_scavenged_iymrith_hoard"
    # Finding #8: Stored JSON keeps clean actor names without `" (unregistered)"` suffix!
    assert ch21_data["proposed_secrets"][0]["initial_knowers"] == [
        "Falcon the Hunter",
        "Sridar the Collector",
    ]
    assert "re-run `cg summary_native epistemic extract --chapter 21 --force` before `approve`" in io_prop.out

    assert (
        _run_json(
            capsys,
            ["epistemic", "approve", "--chapter", "21", "--campaign-dir", str(campaign_dir), "--json"],
        )[0]
        == EXIT_OK
    )
    assert _run_json(capsys, ["epistemic", "check", "--campaign-dir", str(campaign_dir), "--json"])[0] == EXIT_OK

    # 3. Edge Case 4: Empty tracked secrets (`secrets: []`) supports `died` + `proposed_secrets` and rejects invented secrets!
    empty_campaign = tmp_path / "empty_secrets_campaign"
    _write_campaign_fixture(empty_campaign, empty_secrets=True)
    assert _run_json(capsys, ["epistemic", "init", "--campaign-dir", str(empty_campaign), "--json"])[0] == EXIT_OK
    (empty_campaign / "docs/summaries/001-opening.md").write_text("# Session 1\n## 001.01 Opening\n", encoding="utf-8")

    monkeypatch.setattr(
        epistemic_extract_mod,
        "call_api",
        lambda *_a, **_k: json.dumps(
            {
                "version": 1,
                "chapter": 1,
                "events": [{"scene": "001.01", "kind": "died", "actor": "Skippy"}],
                "proposed_secrets": [
                    {
                        "suggested_id": "first_campaign_secret",
                        "summary": "A mysterious map was found on Skippy.",
                        "scene": "001.01",
                        "allow_direct_discovery": True,
                        "initial_knowers": ["Vukradin"],
                    }
                ],
            }
        ),
    )
    rc_empty, empty_payload = _run_json(
        capsys,
        ["epistemic", "extract", "--chapter", "1", "--campaign-dir", str(empty_campaign), "--json"],
    )
    assert rc_empty == EXIT_OK
    assert empty_payload["data"]["events_count"] == 1
    assert empty_payload["data"]["proposed_secrets_count"] == 1
    assert (
        _run_json(
            capsys,
            ["epistemic", "approve", "--chapter", "1", "--campaign-dir", str(empty_campaign), "--json"],
        )[0]
        == EXIT_OK
    )
    assert _run_json(capsys, ["epistemic", "check", "--campaign-dir", str(empty_campaign), "--json"])[0] == EXIT_OK


# ── Code-Review Regression Tests (Findings #1–#9) ─────────────────────────────


def test_review_c1_c2_slice1_rules_lean_compatibility_and_stale_olean_rebuild(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Findings #1 & #2: `lean_assets.py` is byte-identical to `HEAD` and `eval_pre_chapter_state` rebuilds over stale `.olean`s."""
    import subprocess

    from pipelines.summary_native.epistemic.locks import build_lock_manifest, write_locks
    from pipelines.summary_native.epistemic.vocab import load_campaign_vocab, write_vocab_and_schema

    head_lean_assets = subprocess.check_output(
        ["git", "-C", str(REPO_ROOT), "show", "HEAD:pipelines/summary_native/epistemic/lean_assets.py"]
    )
    current_lean_assets = (REPO_ROOT / "pipelines/summary_native/epistemic/lean_assets.py").read_bytes()
    assert current_lean_assets == head_lean_assets, "lean_assets.py must remain 100% byte-identical to Slice 1 HEAD"

    campaign_dir = tmp_path / "slice1_compat"
    _write_campaign_fixture(campaign_dir)
    _seed_locked_chapters_16_and_17(campaign_dir, capsys)
    (campaign_dir / "docs/summaries/018-compat.md").write_text("# Session 18\n## 018.01 Scene\n", encoding="utf-8")

    # Confirm initial pre-chapter state does NOT have Soma knowing `kaella_is_carver_spymaster`.
    state_before = get_pre_chapter_state(campaign_dir, 18)
    assert "Soma" not in state_before.secret_knowers["kaella_is_carver_spymaster"]
    assert (campaign_dir / "docs/epistemic/lean/.lake/build/lib/lean/Epistemic/Schema.olean").is_file()

    # Finding #2: Simulate a `git pull` updating `secrets.yaml`, `vocab.json`, `Schema.lean`, and `locks.json`
    # WITHOUT running `lake build` (so `.lake/build/.../Schema.olean` is stale on disk!).
    secrets_path = campaign_dir / "docs/epistemic/secrets.yaml"
    secrets_dict = yaml.safe_load(secrets_path.read_text(encoding="utf-8"))
    secrets_dict["secrets"][0]["initial_knowers"].append("Soma")
    secrets_path.write_text(yaml.safe_dump(secrets_dict, sort_keys=False), encoding="utf-8")

    updated_vocab = load_campaign_vocab(campaign_dir)
    write_vocab_and_schema(campaign_dir, updated_vocab)
    write_locks(campaign_dir, build_lock_manifest(campaign_dir, approved_chapters=[16, 17]))

    # `get_pre_chapter_state` MUST rebuild `.olean`s and reflect `"Soma"` immediately!
    state_after = get_pre_chapter_state(campaign_dir, 18)
    assert "Soma" in state_after.secret_knowers["kaella_is_carver_spymaster"]

    # Finding #1: Full `check`, `extract`, `approve`, and `init --sync` all pass on the Slice-1-locked workspace!
    assert _run_json(capsys, ["epistemic", "check", "--campaign-dir", str(campaign_dir), "--json"])[0] == EXIT_OK

    monkeypatch.setattr(epistemic_extract_mod, "client_from_args", lambda *_a, **_k: object())
    monkeypatch.setattr(
        epistemic_extract_mod,
        "call_api",
        lambda *_a, **_k: json.dumps(
            {
                "version": 1,
                "chapter": 18,
                "events": [
                    {
                        "scene": "018.01",
                        "kind": "revealed",
                        "speaker": "Soma",
                        "listener": "Vukradin",
                        "secret": "kaella_is_carver_spymaster",
                    }
                ],
                "proposed_secrets": [],
            }
        ),
    )
    assert _run_json(capsys, ["epistemic", "extract", "--chapter", "18", "--campaign-dir", str(campaign_dir), "--json"])[0] == EXIT_OK
    assert _run_json(capsys, ["epistemic", "approve", "--chapter", "18", "--campaign-dir", str(campaign_dir), "--json"])[0] == EXIT_OK
    assert _run_json(capsys, ["epistemic", "init", "--sync", "--campaign-dir", str(campaign_dir), "--json"])[0] == EXIT_OK


def test_review_i1_i2_unicode_line_separators_and_zero_lean_workspace_mutation(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Findings #3 & #4: `U+0085`/`U+2028`/`U+2029` round-trip intact, and `evaluate_unlocked_candidate` never mutates `lean/`."""
    from pipelines.summary_native.epistemic.errors import EpistemicError
    from pipelines.summary_native.epistemic.locks import verify_locks
    from pipelines.summary_native.epistemic.models import ChapterRecord, EpistemicEvent
    from pipelines.summary_native.epistemic.service import (
        evaluate_unlocked_candidate,
        verify_ledger_projections,
    )

    campaign_dir = tmp_path / "unicode_nonmutating"
    _write_campaign_fixture(campaign_dir)
    assert _run_json(capsys, ["epistemic", "init", "--campaign-dir", str(campaign_dir), "--json"])[0] == EXIT_OK

    sep_scene = "016.02\x85nel\u2028ls\u2029ps"
    sep_claim = "Nothing happened\x85line1\u2028line2\u2029line3"
    (campaign_dir / "docs/epistemic/chapters/ch016.json").write_text(
        json.dumps(
            {
                "version": 1,
                "chapter": 16,
                "events": [
                    {
                        "scene": sep_scene,
                        "kind": "deceived",
                        "speaker": "Soma",
                        "listener": "Adabra",
                        "secret": "treant_was_felled",
                        "claim": sep_claim,
                    }
                ],
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    assert _run_json(capsys, ["epistemic", "approve", "--chapter", "16", "--campaign-dir", str(campaign_dir), "--json"])[0] == EXIT_OK

    # Finding #3 (state dump): U+0085, U+2028, U+2029 survive Lean `#eval` + `_split_lf_lines` verbatim.
    pre_state = get_pre_chapter_state(campaign_dir, 20)
    assert len(pre_state.deceptions) == 1
    assert pre_state.deceptions[0].scene == sep_scene
    assert pre_state.deceptions[0].claim == sep_claim

    # Finding #3 (violation dump) & Finding #4 (zero mutation of `History.lean` mtime and `.lake/build/Ch020*`).
    lean_dir = campaign_dir / "docs/epistemic/lean"
    history_path = lean_dir / "Epistemic/History.lean"
    mtime_before = history_path.stat().st_mtime_ns

    viol_scene = "020.01\x85\u2028\u2029viol"
    candidate = ChapterRecord(
        version=1,
        chapter=20,
        events=(
            EpistemicEvent(
                scene=viol_scene,
                kind="discovered",
                actor="Vukradin",
                secret="kaella_is_carver_spymaster",
            ),
        ),
    )
    locks = verify_locks(campaign_dir)
    vocab, _ = verify_ledger_projections(campaign_dir, locks)
    violations = evaluate_unlocked_candidate(
        campaign_dir,
        candidate,
        lock_manifest=locks,
        vocab=vocab,
    )
    assert len(violations) == 1
    assert violations[0].scene == viol_scene
    assert history_path.stat().st_mtime_ns == mtime_before
    assert list(lean_dir.rglob("Ch020*")) == []

    # Finding #4: Even when `lock_manifest` is explicitly passed, a stray `Ch020.lean` on disk is caught!
    stray_ch20 = lean_dir / "Epistemic/Chapters/Ch020.lean"
    stray_ch20.write_text("namespace Epistemic\nend Epistemic\n", encoding="utf-8")
    with pytest.raises(EpistemicError) as exc_info:
        evaluate_unlocked_candidate(campaign_dir, candidate, lock_manifest=locks, vocab=vocab)
    assert exc_info.value.code == EPISTEMIC_LOCK_TAMPERED
    stray_ch20.unlink()

    # Also verify full `epistemic extract --chapter 20` keeps `History.lean` mtime untouched and zero `Ch020*` in `.lake/`.
    (campaign_dir / "docs/summaries/020-unicode.md").write_text("# Session 20\n## 020.01 Scene\n", encoding="utf-8")
    monkeypatch.setattr(epistemic_extract_mod, "client_from_args", lambda *_a, **_k: object())
    monkeypatch.setattr(
        epistemic_extract_mod,
        "call_api",
        lambda *_a, **_k: json.dumps({"version": 1, "chapter": 20, "events": []}),
    )
    assert _run_json(capsys, ["epistemic", "extract", "--chapter", "20", "--campaign-dir", str(campaign_dir), "--json"])[0] == EXIT_OK
    assert history_path.stat().st_mtime_ns == mtime_before
    assert list(lean_dir.rglob("Ch020*")) == []


def test_review_i3_m1_m2_m3_backend_resolution_ancestor_symlink_and_schema_hardening(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Findings #5, #7, #8, #9: OpenRouter/compatible/args=None seam, deep ancestor symlinks, float version, compact fence."""
    from campaignlib.api.client import CLIModelIntent
    from pipelines.summary_native.epistemic.errors import EpistemicError
    from pipelines.summary_native.epistemic.extract import extract_chapter_epistemic

    campaign_dir = tmp_path / "seam_and_minor_guards"
    _write_campaign_fixture(campaign_dir)
    _seed_locked_chapters_16_and_17(campaign_dir, capsys)
    (campaign_dir / "docs/summaries/020-seam.md").write_text("# Session 20\n## 020.01 Scene\n", encoding="utf-8")

    # 1. Finding #5a: Incompatible `--backend dgx --model claude-sonnet-4-6` & `--backend openrouter --model claude-sonnet-4-6`
    #    fail fast with EPISTEMIC_CONFIG_ERROR (exit 2) BEFORE running Lean or building a client!
    def _must_not_run(*_a: Any, **_k: Any) -> Any:
        raise AssertionError("Incompatible model/backend must fail before Lean or client construction")

    monkeypatch.setattr(epistemic_extract_mod, "prepare_extraction_inputs", _must_not_run)
    monkeypatch.setattr(epistemic_extract_mod, "client_from_args", _must_not_run)

    for bad_backend in ("dgx", "openrouter"):
        rc_inc, inc_payload = _run_json(
            capsys,
            [
                "epistemic",
                "extract",
                "--chapter",
                "20",
                "--backend",
                bad_backend,
                "--model",
                "claude-sonnet-4-6",
                "--campaign-dir",
                str(campaign_dir),
                "--json",
            ],
        )
        assert rc_inc == EXIT_USAGE
        assert inc_payload["code"] == EPISTEMIC_CONFIG_ERROR

    monkeypatch.undo()

    # 2. Finding #5b: `--backend openrouter` with `OPENROUTER_MODEL` (no `--model`) passes `client_args.model is None`
    #    and `call_api` model `"qwen/qwen3-next-80b"`, never `"claude-sonnet-4-6"`.
    monkeypatch.setenv("OPENROUTER_MODEL", "qwen/qwen3-next-80b")
    seen_seam: list[dict[str, Any]] = []

    def _spy_client_from_args(cargs: Any, **_kw: Any) -> object:
        seen_seam.append({"client_backend": cargs.backend, "client_model": cargs.model})
        return {"openrouter_client": True}

    def _spy_call_api(client: Any, system: str, content: str, model: str, **_kw: Any) -> str:
        seen_seam[-1]["call_model"] = model
        # Finding #9b: Single-line closing fence without preceding newline!
        return '```json\n{"version": 1, "chapter": 20, "events": []}```'

    monkeypatch.setattr(epistemic_extract_mod, "client_from_args", _spy_client_from_args)
    monkeypatch.setattr(epistemic_extract_mod, "call_api", _spy_call_api)

    rc_or, or_payload = _run_json(
        capsys,
        [
            "epistemic",
            "extract",
            "--chapter",
            "20",
            "--backend",
            "openrouter",
            "--campaign-dir",
            str(campaign_dir),
            "--json",
        ],
    )
    assert rc_or == EXIT_OK
    assert seen_seam[-1] == {
        "client_backend": "openrouter",
        "client_model": None,
        "call_model": "qwen/qwen3-next-80b",
    }
    assert or_payload["data"]["backend"] == "openrouter"
    assert or_payload["data"]["model"] == "qwen/qwen3-next-80b"

    # 3. Finding #5c: Direct Python call `extract_chapter_epistemic(..., args=None, model_intent=...)` honors `model_intent.backend`!
    direct_intent = CLIModelIntent(
        backend="dgx",
        requested_model="qwen4-35b-a3b-basalt",
        legacy_default=None,
        effective_model="qwen4-35b-a3b-basalt",
        explicit=True,
    )
    direct_res, _ = extract_chapter_epistemic(
        campaign_dir,
        20,
        args=None,
        model_intent=direct_intent,
        force=True,
    )
    assert direct_res.backend == "dgx"
    assert seen_seam[-1]["client_backend"] == "dgx"
    assert seen_seam[-1]["client_model"] == "qwen4-35b-a3b-basalt"

    # 4. Finding #7: Deep ancestor symlink outside `campaign_dir` and outside `cwd` is rejected with EPISTEMIC_SYMLINK_FORBIDDEN!
    real_tree = tmp_path / "external_real/nested/deep"
    real_tree.mkdir(parents=True)
    (real_tree / "023-ext.md").write_text("# Session 23\n", encoding="utf-8")
    sym_root = tmp_path / "external_sym"
    sym_root.symlink_to(tmp_path / "external_real")
    deep_via_sym = sym_root / "nested/deep/023-ext.md"
    # Note: neither `deep_via_sym` nor `deep_via_sym.parent` (`deep`) is a symlink itself — the ancestor `sym_root` is!
    assert not deep_via_sym.is_symlink()
    assert not deep_via_sym.parent.is_symlink()

    rc_anc, anc_payload = _run_json(
        capsys,
        [
            "epistemic",
            "extract",
            "--chapter",
            "23",
            "--summary",
            str(deep_via_sym),
            "--campaign-dir",
            str(campaign_dir),
            "--json",
        ],
    )
    assert rc_anc == EXIT_USAGE
    assert anc_payload["code"] == EPISTEMIC_SYMLINK_FORBIDDEN

    # 5. Findings #8 & #9a: Float `"version": 1.0` and empty `"(unregistered)"` knower are rejected with exit 4!
    (campaign_dir / "docs/summaries/023-valid.md").write_text("# Session 23\n", encoding="utf-8")
    for bad_model_json in (
        '{"version": 1.0, "chapter": 23, "events": []}',
        json.dumps(
            {
                "version": 1,
                "chapter": 23,
                "events": [],
                "proposed_secrets": [
                    {
                        "suggested_id": "bad_knower_secret",
                        "summary": "Test",
                        "scene": "023.01",
                        "allow_direct_discovery": False,
                        "initial_knowers": ["  (unregistered)  "],
                    }
                ],
            }
        ),
    ):
        monkeypatch.setattr(epistemic_extract_mod, "call_api", lambda *_a, _b=bad_model_json, **_k: _b)
        with pytest.raises(EpistemicError) as bad_exc:
            extract_chapter_epistemic(campaign_dir, 23)
        assert bad_exc.value.exit_code == EXIT_MODEL
        assert bad_exc.value.code == EPISTEMIC_MODEL_OUTPUT_INVALID
