"""Tests for who_is_who prepare, sources, git_guard, and cross-chapter retrieval (US1 & US2)."""

from __future__ import annotations

import json
import subprocess
import time
from pathlib import Path
from types import SimpleNamespace

import pytest
import yaml

from pipelines.who_is_who import cli
from pipelines.who_is_who.prepare import run_prepare
from pipelines.who_is_who.schema import EXIT_OK, EXIT_REFUSAL, EXIT_VALIDATION, PolicyRefusal, ValidationError


def _write_campaign(
    root: Path,
    *,
    with_summaries: bool = True,
    with_chapters: bool = False,
    with_known_additions: bool = False,
) -> Path:
    (root / "config").mkdir(parents=True, exist_ok=True)
    (root / "docs").mkdir(parents=True, exist_ok=True)
    (root / "config" / "party.yaml").write_text(
        yaml.safe_dump(
            {
                "characters": [
                    {
                        "name": "Brynna Stormborn",
                        "sheet": "sheets/brynna.md",
                        "aliases": ["Brynna"],
                        "pronouns": "she/her",
                    },
                    {
                        "name": "Kaelen Voss",
                        "sheet": "sheets/kaelen.md",
                        "aliases": ["Kaelen"],
                        "pronouns": "he/him",
                    },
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
                    {
                        "name": "Elisande",
                        "type": "npc",
                        "aliases": ["Little Elisande"],
                        "note": "Child from the Island who swore a pact to Tiamat.",
                    },
                    {
                        "name": "Lord Vaelor",
                        "type": "npc",
                        "aliases": ["Vaelor"],
                        "note": "Harbor master of Greyreach.",
                    },
                ],
            },
            sort_keys=False,
        ),
        encoding="utf-8",
    )
    if with_known_additions:
        (root / "notes").mkdir(parents=True, exist_ok=True)
        (root / "notes" / "vtt_known_additions.md").write_text(
            "- **Captain Maren** — Dockside smuggler allied with Vaelor\n",
            encoding="utf-8",
        )
    if with_summaries:
        sdir = root / "summaries"
        sdir.mkdir(parents=True, exist_ok=True)
        (sdir / "003-island-pact.md").write_text(
            "# Chapter 3: The Island Pact\n\n"
            "## Scenes\n\n"
            "### 003.01 The Shrine\n"
            "On the Island, the little girl Elisande spoke openly of her pact to Tiamat. "
            "Brynna Stormborn tried to talk her down, while Kaelen watched the harbor.\n",
            encoding="utf-8",
        )
        (sdir / "025-return-to-harbor.md").write_text(
            "# Chapter 25: Return to Harbor\n\n"
            "## Scenes\n\n"
            "### 025.01 Whisper on the Pier\n"
            "Someone called out, \"Do not forget the little girl from the Island with the pact to Tiamat!\" "
            "The smuggler captain nodded to Lord Vaelor before vanishing into the fog.\n",
            encoding="utf-8",
        )
    if with_chapters:
        cdir = root / "docs" / "chapters"
        cdir.mkdir(parents=True, exist_ok=True)
        (cdir / "chapter_03.md").write_text(
            "Chapter 3 prose: On the Island, Elisande admitted she made a pact to Tiamat.\n",
            encoding="utf-8",
        )
        (cdir / "chapter_25.md").write_text(
            "Chapter 25 prose: Brynna asked about the little girl from the Island with the pact to Tiamat.\n",
            encoding="utf-8",
        )
    return root


def _write_questions(path: Path, rows: list[dict]) -> Path:
    path.write_text(json.dumps({"questions": rows}, indent=2), encoding="utf-8")
    return path


def test_prepare_default_summaries_campaign_agnostic(tmp_path: Path):
    camp = _write_campaign(tmp_path / "camp", with_summaries=True, with_known_additions=False)
    qfile = _write_questions(
        tmp_path / "questions.json",
        [
            {
                "id": "q-ch25-girl",
                "chapter": 25,
                "surface": "the little girl from the Island with the pact to Tiamat",
                "question": "Who is the little girl from the Island mentioned near Lord Vaelor?",
                "reviewer_evidence": "Prior agent guessed Elisande from memory.",
            }
        ],
    )
    run_dir = tmp_path / "private-run"
    summary = run_prepare(
        campaign_dir=camp,
        questions_path=qfile,
        run_dir=run_dir,
        no_index=True,
    )
    assert summary["source_mode"] == "summaries"
    assert summary["chapters"] == 1
    assert summary["questions"] == 1

    payload = json.loads((run_dir / "payload.json").read_text(encoding="utf-8"))
    assert payload["campaign_name"] == "Tide of Dragon Queens"
    assert payload["source_mode"] == "summaries"
    assert payload["cross_chapter_enabled"] is True
    party_names = [m["name"] for m in payload["party"]]
    assert party_names == ["Brynna Stormborn", "Kaelen Voss"]
    assert "Slerdax" not in json.dumps(payload)

    ch25 = payload["chapters"]["25"]
    assert ch25["chapter"] == 25
    q = ch25["questions"][0]
    cand_names = {c["name"] for c in q["canon_candidates"]}
    assert "Lord Vaelor" in cand_names
    assert "Elisande" in cand_names
    # Cross-chapter hit must pull Chapter 3
    hit_chapters = [h["chapter"] for h in q["cross_chapter_hits"]]
    assert 3 in hit_chapters
    assert "03" in payload["cross_chapter_sources"]

    # Input hashes and registration frozen
    hashes = json.loads((run_dir / "input_hashes.json").read_text(encoding="utf-8"))
    assert "summaries/025-return-to-harbor.md" in hashes
    assert "summaries/003-island-pact.md" in hashes
    reg = json.loads((run_dir / "registration.json").read_text(encoding="utf-8"))
    assert reg["payload_sha256"] and reg["input_hashes_sha256"]


def test_prepare_with_known_additions_included(tmp_path: Path):
    camp = _write_campaign(tmp_path / "camp", with_summaries=True, with_known_additions=True)
    qfile = _write_questions(
        tmp_path / "questions.json",
        [
            {
                "id": "q-captain",
                "chapter": 25,
                "surface": "The smuggler captain",
                "question": "Is the smuggler captain Captain Maren?",
            }
        ],
    )
    run_dir = tmp_path / "run-ka"
    run_prepare(campaign_dir=camp, questions_path=qfile, run_dir=run_dir, no_index=True)
    payload = json.loads((run_dir / "payload.json").read_text(encoding="utf-8"))
    cands = payload["chapters"]["25"]["questions"][0]["canon_candidates"]
    assert any(c["name"] == "Captain Maren" and c["source"] == "known_addition" for c in cands)


def test_prepare_no_silent_fallback_between_summaries_and_chapters(tmp_path: Path):
    camp = _write_campaign(tmp_path / "camp", with_summaries=False, with_chapters=True)
    qfile = _write_questions(
        tmp_path / "questions.json",
        [
            {
                "id": "q-ch25",
                "chapter": 25,
                "surface": "the little girl from the Island",
                "question": "Who is the little girl?",
            }
        ],
    )
    # Default summaries mode must REFUSE (exit 2) rather than silently reading docs/chapters/
    rc = cli.main(
        [
            "prepare",
            "--campaign-dir",
            str(camp),
            "--questions",
            str(qfile),
            "--run",
            str(tmp_path / "run-fail"),
            "--no-index",
        ]
    )
    assert rc == EXIT_REFUSAL

    # Explicit --source chapters succeeds cleanly
    run_ch = tmp_path / "run-chapters"
    rc_ok = cli.main(
        [
            "prepare",
            "--campaign-dir",
            str(camp),
            "--questions",
            str(qfile),
            "--run",
            str(run_ch),
            "--source",
            "chapters",
            "--no-index",
        ]
    )
    assert rc_ok == EXIT_OK
    payload = json.loads((run_ch / "payload.json").read_text(encoding="utf-8"))
    assert payload["source_mode"] == "chapters"
    assert payload["chapters"]["25"]["file"] == "docs/chapters/chapter_25.md"
    assert any(h["chapter"] == 3 for h in payload["chapters"]["25"]["questions"][0]["cross_chapter_hits"])


def test_prepare_refuses_clobber_without_force(tmp_path: Path):
    camp = _write_campaign(tmp_path / "camp", with_summaries=True)
    qfile = _write_questions(
        tmp_path / "questions.json",
        [{"id": "q1", "chapter": 25, "surface": "The smuggler captain", "question": "Who is this?"}],
    )
    run_dir = tmp_path / "run1"
    run_prepare(campaign_dir=camp, questions_path=qfile, run_dir=run_dir, no_index=True)
    with pytest.raises(PolicyRefusal):
        run_prepare(campaign_dir=camp, questions_path=qfile, run_dir=run_dir, no_index=True, force=False)
    # --force overwrites cleanly
    run_prepare(campaign_dir=camp, questions_path=qfile, run_dir=run_dir, no_index=True, force=True)


def test_prepare_git_guard_blocks_tracked_unignored_and_allows_ignored(tmp_path: Path):
    repo = tmp_path / "gitrepo"
    repo.mkdir()
    subprocess.run(["git", "init", "-q", str(repo)], check=True)
    (repo / ".gitignore").write_text("private-runtime/\n", encoding="utf-8")

    camp = _write_campaign(tmp_path / "camp", with_summaries=True)
    qfile = _write_questions(
        tmp_path / "questions.json",
        [{"id": "q1", "chapter": 25, "surface": "The smuggler captain", "question": "Who is this?"}],
    )

    # Unignored directory inside git repo -> refused (exit 2)
    rc = cli.main(
        [
            "prepare",
            "--campaign-dir",
            str(camp),
            "--questions",
            str(qfile),
            "--run",
            str(repo / "tracked-out"),
            "--no-index",
        ]
    )
    assert rc == EXIT_REFUSAL
    assert not (repo / "tracked-out" / "payload.json").exists()

    # Git-ignored private-runtime/ inside git repo -> allowed
    rc_ok = cli.main(
        [
            "prepare",
            "--campaign-dir",
            str(camp),
            "--questions",
            str(qfile),
            "--run",
            str(repo / "private-runtime" / "run1"),
            "--no-index",
        ]
    )
    assert rc_ok == EXIT_OK


def test_prepare_question_validation_exit_codes(tmp_path: Path):
    camp = _write_campaign(tmp_path / "camp", with_summaries=True)
    # Empty list -> exit 2 (PolicyRefusal)
    empty_q = _write_questions(tmp_path / "empty.json", [])
    assert (
        cli.main(
            [
                "prepare",
                "--campaign-dir",
                str(camp),
                "--questions",
                str(empty_q),
                "--run",
                str(tmp_path / "r-empty"),
            ]
        )
        == EXIT_REFUSAL
    )
    # Duplicate IDs -> exit 1 (ValidationError)
    dup_q = _write_questions(
        tmp_path / "dup.json",
        [
            {"id": "q1", "chapter": 25, "surface": "a", "question": "q?"},
            {"id": "q1", "chapter": 25, "surface": "b", "question": "q2?"},
        ],
    )
    assert (
        cli.main(
            [
                "prepare",
                "--campaign-dir",
                str(camp),
                "--questions",
                str(dup_q),
                "--run",
                str(tmp_path / "r-dup"),
            ]
        )
        == EXIT_VALIDATION
    )
    # Missing required field -> exit 1
    bad_q = _write_questions(tmp_path / "bad.json", [{"id": "q1", "chapter": 25, "surface": "a"}])
    with pytest.raises(ValidationError):
        run_prepare(campaign_dir=camp, questions_path=bad_q, run_dir=tmp_path / "r-bad")


def test_prepare_max_cross_hits_zero_sets_disabled_and_handles_zero_matches(tmp_path: Path):
    camp = _write_campaign(tmp_path / "camp", with_summaries=True)
    qfile = _write_questions(
        tmp_path / "questions.json",
        [{"id": "q-z", "chapter": 25, "surface": "xyzzy-unique-unmatched", "question": "Who?"}],
    )
    run_disabled = tmp_path / "run-disabled"
    run_prepare(
        campaign_dir=camp,
        questions_path=qfile,
        run_dir=run_disabled,
        max_cross_hits=0,
        no_index=True,
    )
    payload_dis = json.loads((run_disabled / "payload.json").read_text(encoding="utf-8"))
    assert payload_dis["cross_chapter_enabled"] is False
    assert payload_dis["chapters"]["25"]["questions"][0]["cross_chapter_hits"] == []

    # Enabled but zero matching cues still prepares cleanly
    run_zero = tmp_path / "run-zero-hits"
    run_prepare(
        campaign_dir=camp,
        questions_path=qfile,
        run_dir=run_zero,
        max_cross_hits=5,
        no_index=True,
    )
    payload_z = json.loads((run_zero / "payload.json").read_text(encoding="utf-8"))
    assert payload_z["cross_chapter_enabled"] is True
    assert payload_z["chapters"]["25"]["questions"][0]["cross_chapter_hits"] == []


def test_prepare_mempalace_stub_verifies_verbatim_on_disk(tmp_path: Path, monkeypatch):
    camp = _write_campaign(tmp_path / "camp", with_summaries=True)
    qfile = _write_questions(
        tmp_path / "questions.json",
        [
            {
                "id": "q-mp",
                "chapter": 25,
                "surface": "the little girl from the Island with the pact to Tiamat",
                "question": "Who is she?",
            }
        ],
    )

    class FakeMempalace:
        def __init__(self, palace=None, **kwargs):
            self.palace = palace

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return None

        def search_hierarchical(self, query, **kwargs):
            return {
                "results": [
                    {
                        "source_file": "summaries/003-island-pact.md",
                        "content": "Elisande spoke openly of her pact to Tiamat.",
                        "score": 0.95,
                    },
                    {
                        # Hallucinated/stale DB text not on disk -> must NOT be trusted verbatim
                        "source_file": "summaries/003-island-pact.md",
                        "content": "Fabricated text never present in disk summary.",
                        "score": 0.99,
                    },
                ]
            }

    from pipelines.who_is_who import retrieval

    monkeypatch.setattr(retrieval, "MempalaceClient", FakeMempalace)
    run_dir = tmp_path / "run-mp"
    run_prepare(
        campaign_dir=camp,
        questions_path=qfile,
        run_dir=run_dir,
        palace="fake-palace",
        no_index=False,
    )
    payload = json.loads((run_dir / "payload.json").read_text(encoding="utf-8"))
    hits = payload["chapters"]["25"]["questions"][0]["cross_chapter_hits"]
    assert any(h["retrieval_method"] == "mempalace" and h["chapter"] == 3 for h in hits)
    ch3_text = (camp / "summaries" / "003-island-pact.md").read_text(encoding="utf-8")
    for h in hits:
        assert h["excerpt"] in ch3_text
        assert "Fabricated text" not in h["excerpt"]


def test_prepare_100_chapter_lexical_latency_under_2s(tmp_path: Path):
    camp = _write_campaign(tmp_path / "camp100", with_summaries=True)
    sdir = camp / "summaries"
    for ch in range(1, 101):
        if ch in (3, 25):
            continue
        (sdir / f"{ch:03d}-session-{ch}.md").write_text(
            f"# Chapter {ch}: Journey Part {ch}\n\n"
            f"The party traveled past outpost {ch} and spoke with merchant Guard_{ch}.\n",
            encoding="utf-8",
        )
    qfile = _write_questions(
        tmp_path / "q100.json",
        [
            {
                "id": "q-ch25",
                "chapter": 25,
                "surface": "the little girl from the Island with the pact to Tiamat",
                "question": "Who is the little girl from the Island?",
            }
        ],
    )
    t0 = time.perf_counter()
    run_prepare(
        campaign_dir=camp,
        questions_path=qfile,
        run_dir=tmp_path / "run100",
        no_index=True,
    )
    elapsed = time.perf_counter() - t0
    assert elapsed < 2.0, f"prepare took {elapsed:.2f}s (> 2.0s budget)"
