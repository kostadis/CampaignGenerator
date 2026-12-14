"""Tests for who_is_who run and status (US1 & US2)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

import yaml

from pipelines.who_is_who import cli, run as run_mod
from pipelines.who_is_who.prepare import run_prepare
from pipelines.who_is_who.schema import EXIT_OK, EXIT_PARTIAL_FAILURE, EXIT_REFUSAL
from pipelines.who_is_who.status import inspect_run_status


def _write_campaign(root: Path) -> Path:
    (root / "config").mkdir(parents=True, exist_ok=True)
    (root / "docs").mkdir(parents=True, exist_ok=True)
    (root / "summaries").mkdir(parents=True, exist_ok=True)
    (root / "config" / "party.yaml").write_text(
        yaml.safe_dump(
            {
                "characters": [
                    {"name": "Brynna Stormborn", "sheet": "sheets/brynna.md", "aliases": ["Brynna"]},
                    {"name": "Kaelen Voss", "sheet": "sheets/kaelen.md", "aliases": ["Kaelen"]},
                ]
            },
            sort_keys=False,
        ),
        encoding="utf-8",
    )
    (root / "docs" / "entity_registry.yaml").write_text(
        yaml.safe_dump(
            {
                "version": 1,
                "campaign": "Tide of Dragon Queens",
                "entities": [
                    {"name": "Elisande", "type": "npc", "aliases": [], "note": "Island pact to Tiamat."},
                ],
            },
            sort_keys=False,
        ),
        encoding="utf-8",
    )
    (root / "summaries" / "003-island-pact.md").write_text(
        "# Chapter 3: The Island Pact\n\n"
        "On the Island, the little girl Elisande spoke openly of her pact to Tiamat.\n",
        encoding="utf-8",
    )
    (root / "summaries" / "025-return-to-harbor.md").write_text(
        "# Chapter 25: Return to Harbor\n\n"
        'Someone called out, "Do not forget the little girl from the Island with the pact to Tiamat!"\n',
        encoding="utf-8",
    )
    return root


def _prep_fixture(tmp_path: Path, *, max_cross_hits: int = 5) -> tuple[Path, Path]:
    camp = _write_campaign(tmp_path / "camp")
    qfile = tmp_path / "questions.json"
    qfile.write_text(
        json.dumps(
            {
                "questions": [
                    {
                        "id": "q-ch25-girl",
                        "chapter": 25,
                        "surface": "the little girl from the Island with the pact to Tiamat",
                        "question": "Who is the little girl from the Island?",
                        "reviewer_evidence": "SECRET_PRIOR_GUESS_MUST_NOT_BE_SENT",
                    }
                ]
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    run_dir = tmp_path / "private-run"
    run_prepare(
        campaign_dir=camp,
        questions_path=qfile,
        run_dir=run_dir,
        max_cross_hits=max_cross_hits,
        no_index=True,
    )
    return camp, run_dir


def test_run_dynamic_party_prompt_excludes_reviewer_evidence_and_resumes(tmp_path: Path, monkeypatch):
    _, run_dir = _prep_fixture(tmp_path)
    calls: list[tuple[str, str]] = []

    def fake_client_from_args(args, endpoint=None):
        return object()

    def fake_call_api(client, system, content, model, max_tokens=16384, thinking=None):
        calls.append((system, content))
        body = json.loads(content)
        if "cross_chapter_hits" in body["questions"][0]:
            return json.dumps(
                {
                    "results": [
                        {
                            "id": "q-ch25-girl",
                            "referents": [
                                {
                                    "surface": "the little girl from the Island with the pact to Tiamat",
                                    "candidate": "Elisande",
                                    "relation": "same_referent",
                                    "confidence": "high",
                                    "evidence": [
                                        {
                                            "chapter": 3,
                                            "quote": "On the Island, the little girl Elisande spoke openly of her pact to Tiamat.",
                                        }
                                    ],
                                    "reason": "Chapter 3 explicitly names Elisande as the little girl from the Island with a pact to Tiamat.",
                                }
                            ],
                        }
                    ]
                }
            )
        return json.dumps(
            {
                "results": [
                    {
                        "id": "q-ch25-girl",
                        "referents": [
                            {
                                "surface": "the little girl from the Island with the pact to Tiamat",
                                "candidate": None,
                                "relation": "ambiguous",
                                "confidence": "low",
                                "evidence": [],
                                "reason": "Chapter 25 alone does not name her.",
                            }
                        ],
                    }
                ]
            }
        )

    monkeypatch.setattr(run_mod, "client_from_args", fake_client_from_args)
    monkeypatch.setattr(run_mod, "call_api", fake_call_api)

    rc = cli.main(
        [
            "run",
            "--run",
            str(run_dir),
            "--arm",
            "context",
            "--arm",
            "question_only",
            "--arm",
            "cross_chapter",
            "--chapters",
            "25",
            "--workers",
            "1",
            "--json",
        ]
    )
    assert rc == EXIT_OK
    assert len(calls) == 3

    for system, content in calls:
        assert "Brynna Stormborn" in system
        assert "Kaelen Voss" in system
        assert "Slerdax" not in system
        assert "SECRET_PRIOR_GUESS_MUST_NOT_BE_SENT" not in content

    # Verify question_only omits chapter_text and cross_chapter includes hits
    user_payloads = [json.loads(c) for _, c in calls]
    assert any("chapter_text" not in p for p in user_payloads)
    assert any(
        "chapter_text" in p and p["questions"][0].get("cross_chapter_hits")
        for p in user_payloads
    )

    # Re-run without --force makes ZERO model calls
    calls.clear()
    rc2 = cli.main(
        [
            "run",
            "--run",
            str(run_dir),
            "--arm",
            "context",
            "--arm",
            "question_only",
            "--arm",
            "cross_chapter",
            "--chapters",
            "25",
            "--workers",
            "1",
        ]
    )
    assert rc2 == EXIT_OK
    assert len(calls) == 0

    # Status discovers executed run cleanly
    st = inspect_run_status(run_dir=run_dir)
    assert st["stage"] == "executed"
    assert st["arms"]["cross_chapter"]["completed"] == [25]

    # --force re-runs
    rc3 = cli.main(
        [
            "run",
            "--run",
            str(run_dir),
            "--arm",
            "context",
            "--chapters",
            "25",
            "--force",
            "--workers",
            "1",
        ]
    )
    assert rc3 == EXIT_OK
    assert len(calls) == 1


def test_run_refuses_empty_or_unknown_chapters_and_invalid_arm(tmp_path: Path):
    _, run_dir = _prep_fixture(tmp_path)
    # Empty --chapters list -> exit 2
    assert cli.main(["run", "--run", str(run_dir), "--chapters"]) == EXIT_REFUSAL
    # Unknown chapter -> exit 2
    assert cli.main(["run", "--run", str(run_dir), "--chapters", "999"]) == EXIT_REFUSAL
    # Invalid arm -> exit 2
    assert cli.main(["run", "--run", str(run_dir), "--arm", "bogus"]) == EXIT_REFUSAL


def test_run_default_arms_honor_cross_chapter_enabled(tmp_path: Path, monkeypatch):
    _, run_dir = _prep_fixture(tmp_path, max_cross_hits=0)
    seen_arms: list[str] = []

    monkeypatch.setattr(run_mod, "client_from_args", lambda args, endpoint=None: object())

    def fake_call_api(client, system, content, model, max_tokens=16384, thinking=None):
        body = json.loads(content)
        seen_arms.append(body["arm"])
        return json.dumps(
            {
                "results": [
                    {
                        "id": "q-ch25-girl",
                        "referents": [
                            {
                                "surface": "the little girl from the Island with the pact to Tiamat",
                                "candidate": None,
                                "relation": "ambiguous",
                                "confidence": "low",
                                "evidence": [],
                                "reason": "Insufficient context.",
                            }
                        ],
                    }
                ]
            }
        )

    monkeypatch.setattr(run_mod, "call_api", fake_call_api)
    rc = cli.main(["run", "--run", str(run_dir), "--workers", "1"])
    assert rc == EXIT_OK
    assert sorted(seen_arms) == ["context", "question_only"]


def test_run_retries_once_and_preserves_failed_attempts(tmp_path: Path, monkeypatch):
    _, run_dir = _prep_fixture(tmp_path)
    monkeypatch.setattr(run_mod, "client_from_args", lambda args, endpoint=None: object())
    attempts = {"n": 0}

    def bad_call_api(client, system, content, model, max_tokens=16384, thinking=None):
        attempts["n"] += 1
        return "not json at all"

    monkeypatch.setattr(run_mod, "call_api", bad_call_api)
    rc = cli.main(["run", "--run", str(run_dir), "--arm", "context", "--workers", "1"])
    assert rc == EXIT_PARTIAL_FAILURE
    assert attempts["n"] == 2
    assert (run_dir / "context" / "failed-attempts" / "25.attempt-1.txt").is_file()
    assert (run_dir / "context" / "failed-attempts" / "25.attempt-2.txt").is_file()
    assert (run_dir / "context" / "25.failure.txt").is_file()


def test_cross_chapter_arm_requires_chapter_on_evidence(tmp_path: Path, monkeypatch):
    _, run_dir = _prep_fixture(tmp_path)
    monkeypatch.setattr(run_mod, "client_from_args", lambda args, endpoint=None: object())

    # Evidence missing 'chapter' in cross_chapter arm must fail validation and retry
    def missing_chapter_call(client, system, content, model, max_tokens=16384, thinking=None):
        return json.dumps(
            {
                "results": [
                    {
                        "id": "q-ch25-girl",
                        "referents": [
                            {
                                "surface": "the little girl from the Island with the pact to Tiamat",
                                "candidate": "Elisande",
                                "relation": "same_referent",
                                "confidence": "high",
                                "evidence": [{"quote": "Elisande spoke openly"}],
                                "reason": "Missing chapter key.",
                            }
                        ],
                    }
                ]
            }
        )

    monkeypatch.setattr(run_mod, "call_api", missing_chapter_call)
    rc = cli.main(["run", "--run", str(run_dir), "--arm", "cross_chapter", "--workers", "1"])
    assert rc == EXIT_PARTIAL_FAILURE
    assert "chapter" in (run_dir / "cross_chapter" / "25.failure.txt").read_text(encoding="utf-8").lower()
