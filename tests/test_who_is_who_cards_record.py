"""Contract and integration tests for who_is_who cards and record (US4)."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

import yaml

from pipelines.who_is_who import cli
from pipelines.who_is_who.cards import PICK_DISTINCT, PICK_KEEP_UNNAMED, run_cards
from pipelines.who_is_who.evaluate import run_evaluate
from pipelines.who_is_who.record import run_record
from pipelines.who_is_who.schema import EXIT_OK, EXIT_REFUSAL, EXIT_VALIDATION
from pipelines.who_is_who.status import inspect_run_status


def _build_evaluated_fixture(tmp_path: Path) -> tuple[Path, Path]:
    camp = tmp_path / "camp"
    (camp / "summaries").mkdir(parents=True)
    (camp / "docs").mkdir(parents=True)
    (camp / "summaries" / "005-dusk.md").write_text("Original ch 5 summary.", encoding="utf-8")
    (camp / "docs" / "entity_registry.yaml").write_text("version: 1\nentities: []\n", encoding="utf-8")

    run_dir = tmp_path / "private-run"
    run_dir.mkdir()
    ch3_text = "On the Island, Elisande swore a pact to Tiamat."
    ch5_text = "In the alley, The hooded stranger whispered softly."
    ch18_text = "Later, The hooded stranger removed his hood and revealed Lord Vaelor."
    ch25_text = (
        "Someone spoke of the little girl from the Island with the pact to Tiamat.\n\n"
        "The Baron waited outside the manor."
    )
    payload = {
        "schema_version": 1,
        "campaign_name": "Tide of Dragon Queens",
        "source_mode": "summaries",
        "source_root_rel": "summaries",
        "cross_chapter_enabled": True,
        "party": [],
        "chapters": {
            "05": {
                "chapter": 5,
                "file": "summaries/005-dusk.md",
                "sha256": "a" * 64,
                "text": ch5_text,
                "questions": [
                    {
                        "id": "q-ch5-hooded",
                        "surface": "The hooded stranger",
                        "question": "Who is the hooded stranger?",
                        "reviewer_evidence": None,
                        "canon_candidates": [{"name": "Lord Vaelor", "aliases": [], "type": "npc", "source": "registry", "note": None}],
                        "cross_chapter_hits": [],
                    }
                ],
            },
            "25": {
                "chapter": 25,
                "file": "summaries/025-harbor.md",
                "sha256": "b" * 64,
                "text": ch25_text,
                "questions": [
                    {
                        "id": "q-ch25-girl",
                        "surface": "the little girl from the Island with the pact to Tiamat",
                        "question": "Who is the little girl?",
                        "reviewer_evidence": None,
                        "canon_candidates": [{"name": "Elisande", "aliases": [], "type": "npc", "source": "registry", "note": None}],
                        "cross_chapter_hits": [],
                    },
                    {
                        "id": "q-ch25-baron",
                        "surface": "The Baron",
                        "question": "Who is the Baron?",
                        "reviewer_evidence": None,
                        "canon_candidates": [{"name": "Vargas Vallakovich", "aliases": ["The Baron"], "type": "npc", "source": "registry", "note": "The Baron"}],
                        "cross_chapter_hits": [],
                    },
                    {
                        "id": "q-ch25-unknown",
                        "surface": "Someone",
                        "question": "Who spoke?",
                        "reviewer_evidence": None,
                        "canon_candidates": [],
                        "cross_chapter_hits": [],
                    },
                ],
            },
        },
        "cross_chapter_sources": {
            "03": {"chapter": 3, "file": "summaries/003-island.md", "sha256": "c" * 64, "text": ch3_text},
            "18": {"chapter": 18, "file": "summaries/018-reveal.md", "sha256": "d" * 64, "text": ch18_text},
        },
    }
    (run_dir / "payload.json").write_text(json.dumps(payload, indent=2), encoding="utf-8")
    (run_dir / "cross_chapter").mkdir()
    (run_dir / "cross_chapter" / "05.response.json").write_text(
        json.dumps(
            {
                "results": [
                    {
                        "id": "q-ch5-hooded",
                        "referents": [
                            {
                                "surface": "The hooded stranger",
                                "candidate": "Lord Vaelor",
                                "relation": "same_referent",
                                "confidence": "high",
                                "evidence": [
                                    {"chapter": 5, "quote": "The hooded stranger whispered softly."},
                                    {"chapter": 18, "quote": "The hooded stranger removed his hood and revealed Lord Vaelor."},
                                ],
                                "reason": "Revealed in chapter 18.",
                            }
                        ],
                    }
                ]
            }
        ),
        encoding="utf-8",
    )
    (run_dir / "cross_chapter" / "25.response.json").write_text(
        json.dumps(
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
                                "evidence": [{"chapter": 3, "quote": ch3_text}],
                                "reason": "Chapter 3 names Elisande.",
                            }
                        ],
                    },
                    {
                        "id": "q-ch25-baron",
                        "referents": [
                            {
                                "surface": "The Baron",
                                "candidate": "Vargas Vallakovich",
                                "relation": "same_referent",
                                "confidence": "medium",
                                "evidence": [{"chapter": 25, "quote": "The Baron waited outside the manor."}],
                                "reason": "Canon note maps The Baron to Vargas Vallakovich.",
                            }
                        ],
                    },
                    {
                        "id": "q-ch25-unknown",
                        "referents": [
                            {
                                "surface": "Someone",
                                "candidate": None,
                                "relation": "ambiguous",
                                "confidence": "low",
                                "evidence": [],
                                "reason": "Not enough evidence.",
                            }
                        ],
                    },
                ]
            }
        ),
        encoding="utf-8",
    )
    run_evaluate(run_dir=run_dir)
    return camp, run_dir


def test_cards_schema_badges_footer_and_git_guard(tmp_path: Path):
    _, run_dir = _build_evaluated_fixture(tmp_path)

    # Custom --out inside unignored git repo must be refused (exit 2)
    repo = tmp_path / "gitrepo"
    repo.mkdir()
    subprocess.run(["git", "init", "-q", str(repo)], check=True)
    rc_bad = cli.main(["cards", "--run", str(run_dir), "--out", str(repo / "tracked-cards")])
    assert rc_bad == EXIT_REFUSAL

    # Standard cards emission
    rc = cli.main(["cards", "--run", str(run_dir), "--json"])
    assert rc == EXIT_OK

    items_doc = json.loads((run_dir / "cards" / "review_items.json").read_text(encoding="utf-8"))
    rmap = json.loads((run_dir / "cards" / "review_map.json").read_text(encoding="utf-8"))

    # review-pages contract checks (T028)
    assert items_doc["reviewKind"] == "decision"
    assert items_doc["title"] and items_doc["reviewId"]
    assert "ambiguous=1" in items_doc["footer"]
    assert len(items_doc["items"]) == 3
    item_ids = [it["id"] for it in items_doc["items"]]
    assert len(item_ids) == len(set(item_ids))
    assert set(item_ids) == set(rmap.keys())

    by_id = {it["id"]: it for it in items_doc["items"]}
    for iid, it in by_id.items():
        assert rmap[iid]["scope"].strip()
        assert it["picks"] == [PICK_KEEP_UNNAMED, PICK_DISTINCT]
        assert set(it["pickTexts"].keys()) == set(it["picks"])
        assert set(rmap[iid]["picks"].keys()) == set(it["picks"])

    # Forward-leak warning badge on Ch. 5 hooded stranger
    assert "FORWARD CLUE" in by_id["q-ch5-hooded"]["ev"]
    assert rmap["q-ch5-hooded"]["approve"]["has_forward_leak"] is True
    # Canon-note badge & conservative guess="reject" on Baron
    assert "CANON NOTE DEPENDENT" in by_id["q-ch25-baron"]["ev"]
    assert by_id["q-ch25-baron"]["guess"] == "reject"
    # Grounded Ch. 3 -> Ch. 25 girl gets guess="approve"
    assert by_id["q-ch25-girl"]["guess"] == "approve"


def test_record_preserves_prior_handles_custom_discuss_and_conflicts(tmp_path: Path):
    camp, run_dir = _build_evaluated_fixture(tmp_path)
    run_cards(run_dir=run_dir)
    map_path = run_dir / "cards" / "review_map.json"

    # Seed pre-existing ruling in docs/identity/identity_rulings.yaml
    rpath = camp / "docs" / "identity" / "identity_rulings.yaml"
    rpath.parent.mkdir(parents=True, exist_ok=True)
    rpath.write_text(
        yaml.safe_dump(
            {
                "version": 1,
                "rulings": [
                    {
                        "id": "q-prior-001",
                        "chapter": 1,
                        "surface": "the tavern keeper",
                        "status": "ruled",
                        "candidate": "Durnan",
                        "relation": "same_referent",
                        "source_mode": "summaries",
                        "evidence_chapters": [1],
                        "has_forward_leak": False,
                        "forward_leak_chapters": [],
                        "summary_rewrite_allowed": True,
                        "canon_note_dependent": False,
                        "decision_source": "review_pages",
                        "review_id": "prior-review",
                        "decided_at": "2026-11-01T00:00:00Z",
                    }
                ],
            },
            sort_keys=False,
        ),
        encoding="utf-8",
    )

    decisions_file = tmp_path / "decisions.json"
    decisions_file.write_text(
        json.dumps(
            {
                "decisions": [
                    {"id": "q-ch5-hooded", "decision": "approve"},
                    {"id": "q-ch25-girl", "decision": "custom", "custom_candidate": "Elisande of the Isle", "relation": "same_referent"},
                    {"id": "q-ch25-baron", "decision": "discuss", "note": "Need to check ch 8 notes first"},
                ]
            },
            indent=2,
        ),
        encoding="utf-8",
    )

    # Dry-run writes nothing
    dry = run_record(campaign_dir=camp, decisions_path=decisions_file, map_path=map_path, dry_run=True)
    assert dry["recorded"] == 2
    assert len(dry["pending_discuss"]) == 1
    assert len(yaml.safe_load(rpath.read_text(encoding="utf-8"))["rulings"]) == 1

    # Real record appends 2 rulings, keeps prior ruling intact, leaves discuss pending
    rc = cli.main(
        [
            "record",
            "--campaign-dir",
            str(camp),
            "--decisions",
            str(decisions_file),
            "--map",
            str(map_path),
            "--json",
        ]
    )
    assert rc == EXIT_OK
    saved = yaml.safe_load(rpath.read_text(encoding="utf-8"))
    by_id = {r["id"]: r for r in saved["rulings"]}
    assert set(by_id.keys()) == {"q-prior-001", "q-ch5-hooded", "q-ch25-girl"}
    # Forward-leak ruling sets summary_rewrite_allowed=False!
    assert by_id["q-ch5-hooded"]["has_forward_leak"] is True
    assert by_id["q-ch5-hooded"]["summary_rewrite_allowed"] is False
    # Custom ruling recorded with gm_custom source
    assert by_id["q-ch25-girl"]["candidate"] == "Elisande of the Isle"
    assert by_id["q-ch25-girl"]["decision_source"] == "gm_custom"

    # Summaries and entity_registry untouched!
    assert (camp / "summaries" / "005-dusk.md").read_text(encoding="utf-8") == "Original ch 5 summary."
    assert (camp / "docs" / "entity_registry.yaml").read_text(encoding="utf-8") == "version: 1\nentities: []\n"

    # Status reports cards & rulings count
    st = inspect_run_status(run_dir=run_dir, campaign_dir=camp)
    assert st["stage"] == "cards_emitted"
    assert st["cards"]["item_count"] == 3
    assert st["rulings_count"] == 3

    # Conflicting ruling refused without --force (exit 2), allowed with --force recording supersedes
    conflict_file = tmp_path / "conflict.json"
    conflict_file.write_text(
        json.dumps([{"id": "q-ch5-hooded", "decision": "pick", "pick": PICK_KEEP_UNNAMED}]),
        encoding="utf-8",
    )
    assert (
        cli.main(
            [
                "record",
                "--campaign-dir",
                str(camp),
                "--decisions",
                str(conflict_file),
                "--map",
                str(map_path),
            ]
        )
        == EXIT_REFUSAL
    )
    assert (
        cli.main(
            [
                "record",
                "--campaign-dir",
                str(camp),
                "--decisions",
                str(conflict_file),
                "--map",
                str(map_path),
                "--force",
            ]
        )
        == EXIT_OK
    )
    saved2 = yaml.safe_load(rpath.read_text(encoding="utf-8"))
    hooded2 = next(r for r in saved2["rulings"] if r["id"] == "q-ch5-hooded")
    assert hooded2["status"] == "keep_unnamed"
    assert hooded2["supersedes"]["previous_candidate"] == "Lord Vaelor"


def test_cards_build_bundle_invokes_review_pages_script(tmp_path: Path):
    _, run_dir = _build_evaluated_fixture(tmp_path)
    fake_skill = tmp_path / "fake-review-pages"
    scripts = fake_skill / "scripts"
    scripts.mkdir(parents=True)
    (scripts / "build_pages.py").write_text(
        "import argparse, pathlib\n"
        "ap = argparse.ArgumentParser()\n"
        "ap.add_argument('--items'); ap.add_argument('--map'); ap.add_argument('--out')\n"
        "a = ap.parse_args()\n"
        "out = pathlib.Path(a.out); out.mkdir(parents=True, exist_ok=True)\n"
        "(out / 'index.html').write_text('<html>ok</html>')\n",
        encoding="utf-8",
    )
    res = run_cards(
        run_dir=run_dir,
        build_bundle=True,
        review_pages_dir=fake_skill,
    )
    assert res["bundle_index_path"] and Path(res["bundle_index_path"]).is_file()
