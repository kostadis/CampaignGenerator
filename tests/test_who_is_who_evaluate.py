"""Deterministic verification tests for who_is_who evaluate (US3)."""

from __future__ import annotations

import json
import time
from pathlib import Path

from pipelines.who_is_who import cli
from pipelines.who_is_who.evaluate import run_evaluate
from pipelines.who_is_who.schema import EXIT_OK
from pipelines.who_is_who.status import inspect_run_status


def _write_synthetic_run(run_dir: Path) -> Path:
    run_dir.mkdir(parents=True, exist_ok=True)
    ch3_text = "On the Island, Elisande swore a pact to Tiamat."
    ch5_text = "The hooded stranger whispered, \u201cWe\u2019ll meet at dusk.\u201d"
    ch18_text = "In chapter 18, the hooded stranger lowered his cowl, revealing Lord Vaelor."
    ch25_text = (
        "Someone mentioned the little girl from the Island with the pact to Tiamat. "
        "The Baron waited outside."
    )

    payload = {
        "schema_version": 1,
        "campaign_name": "Tide of Dragon Queens",
        "source_mode": "summaries",
        "source_root_rel": "summaries",
        "cross_chapter_enabled": True,
        "party": [{"name": "Brynna Stormborn", "aliases": [], "note": None}],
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
                        "canon_candidates": [
                            {"name": "Lord Vaelor", "aliases": [], "type": "npc", "source": "registry", "note": None}
                        ],
                        "cross_chapter_hits": [
                            {"chapter": 18, "file": "summaries/018-reveal.md", "excerpt": ch18_text, "retrieval_method": "lexical", "matched_cues": ["hooded", "stranger"], "score": 3.0}
                        ],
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
                        "canon_candidates": [
                            {"name": "Elisande", "aliases": [], "type": "npc", "source": "registry", "note": None}
                        ],
                        "cross_chapter_hits": [
                            {"chapter": 3, "file": "summaries/003-island.md", "excerpt": ch3_text, "retrieval_method": "lexical", "matched_cues": ["island", "tiamat"], "score": 4.0}
                        ],
                    },
                    {
                        "id": "q-ch25-baron",
                        "surface": "The Baron",
                        "question": "Who is the Baron?",
                        "reviewer_evidence": None,
                        "canon_candidates": [
                            {"name": "Vargas Vallakovich", "aliases": ["The Baron"], "type": "npc", "source": "registry", "note": "Known as the Baron"}
                        ],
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

    # Arm 1: context (single-chapter) — leaves ch5 & ch25-girl ambiguous, tests curly quotes & canon-note
    (run_dir / "context").mkdir()
    (run_dir / "context" / "05.response.json").write_text(
        json.dumps(
            {
                "results": [
                    {
                        "id": "q-ch5-hooded",
                        "referents": [
                            {
                                "surface": "The hooded stranger",
                                "candidate": None,
                                "relation": "ambiguous",
                                "confidence": "low",
                                "evidence": [{"chapter": 5, "quote": 'whispered, "We\'ll meet at dusk."'}],
                                "reason": "Not named in chapter 5.",
                            }
                        ],
                    }
                ]
            }
        ),
        encoding="utf-8",
    )
    (run_dir / "context" / "25.response.json").write_text(
        json.dumps(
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
                                "reason": "Not named in chapter 25.",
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
                                "evidence": [{"chapter": 25, "quote": "The Baron waited outside."}],
                                "reason": "Canon note identifies the Baron as Vargas Vallakovich.",
                            }
                        ],
                    },
                ]
            }
        ),
        encoding="utf-8",
    )

    # Arm 2: question_only control (100% abstention)
    (run_dir / "question_only").mkdir()
    for ckey, qids in (("05", ["q-ch5-hooded"]), ("25", ["q-ch25-girl", "q-ch25-baron"])):
        (run_dir / "question_only" / f"{ckey}.response.json").write_text(
            json.dumps(
                {
                    "results": [
                        {
                            "id": qid,
                            "referents": [
                                {
                                    "surface": "",
                                    "candidate": None,
                                    "relation": "ambiguous",
                                    "confidence": "low",
                                    "evidence": [],
                                    "reason": "No chapter text supplied.",
                                }
                            ],
                        }
                        for qid in qids
                    ]
                }
            ),
            encoding="utf-8",
        )

    # Arm 3: cross_chapter — resolves ch25-girl via earlier ch3, ch5-hooded via LATER ch18 (forward leak!)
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
                                    {"chapter": 5, "quote": 'whispered, "We\'ll meet at dusk."'},
                                    {"chapter": 18, "quote": "the hooded stranger lowered his cowl, revealing Lord Vaelor."},
                                ],
                                "reason": "Revealed as Lord Vaelor in chapter 18.",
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
                                "evidence": [
                                    {"chapter": 3, "quote": "On the Island, Elisande swore a pact to Tiamat."}
                                ],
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
                                "evidence": [{"chapter": 25, "quote": "The Baron waited outside."}],
                                "reason": "Canon note links the Baron to Vargas Vallakovich.",
                            }
                        ],
                    },
                ]
            }
        ),
        encoding="utf-8",
    )
    return run_dir


def test_evaluate_curly_quotes_forward_leak_canon_note_and_lift(tmp_path: Path):
    run_dir = _write_synthetic_run(tmp_path / "run")
    rc = cli.main(["evaluate", "--run", str(run_dir), "--json"])
    assert rc == EXIT_OK

    report = json.loads((run_dir / "report.json").read_text(encoding="utf-8"))
    assert (run_dir / "report.md").is_file()

    # Curly quote in Ch. 5 matched cleanly and stored EXACT curly disk wording!
    cc_rows = {r["id"]: r for r in report["arms"]["cross_chapter"]["rows"]}
    hooded = cc_rows["q-ch5-hooded"]
    assert hooded["errors"] == []
    assert hooded["evidence"][0]["matched"] is True
    assert hooded["evidence"][0]["normalized_quotes"] is True
    assert "\u201c" in hooded["evidence"][0]["verbatim_quote"]
    # Forward-leak flagged for Ch. 18 supporting Ch. 5!
    assert hooded["has_forward_leak"] is True
    assert hooded["forward_leak_chapters"] == [18]
    assert hooded["evidence"][1]["temporal_relation"] == "later"

    # Earlier-chapter Ch. 3 supporting Ch. 25 is NOT a forward leak
    girl = cc_rows["q-ch25-girl"]
    assert girl["errors"] == []
    assert girl["has_forward_leak"] is False
    assert girl["evidence"][0]["temporal_relation"] == "earlier"

    # Canon-note dependency flagged on Baron -> Vargas Vallakovich
    baron = cc_rows["q-ch25-baron"]
    assert baron["errors"] == []
    assert baron["canon_note_dependent"] is True

    # Control abstention = 100%
    assert report["arms"]["question_only"]["control_abstention_rate"] == 1.0

    # Cross-chapter lift (SC-004): resolved 2 ambiguous questions (1 earlier, 1 forward)
    lift = report["cross_chapter_lift"]
    assert lift["resolved_from_ambiguous"] == 2
    assert lift["earlier_or_same_only"] == ["q-ch25-girl"]
    assert lift["requires_forward_leak"] == ["q-ch5-hooded"]

    # Status picks up evaluation summary
    st = inspect_run_status(run_dir=run_dir)
    assert st["stage"] == "evaluated"
    assert st["evaluation"]["cross_chapter"]["forward_leak_positives"] == 1


def test_evaluate_catches_fabricated_wrong_chapter_evidenceless_and_ungrounded(tmp_path: Path):
    run_dir = _write_synthetic_run(tmp_path / "run-errs")
    # Inject 4 distinct defects into cross_chapter ch 25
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
                                # Quote is actually in ch 3, but model cited ch 18!
                                "evidence": [
                                    {"chapter": 18, "quote": "On the Island, Elisande swore a pact to Tiamat."},
                                    {"chapter": 25, "quote": "Totally fabricated quote never written."},
                                ],
                                "reason": "Bad citations.",
                            }
                        ],
                    },
                    {
                        "id": "q-ch25-baron",
                        "referents": [
                            {
                                "surface": "The Baron",
                                "candidate": "InventedNobody",
                                "relation": "same_referent",
                                "confidence": "medium",
                                "evidence": [],
                                "reason": "No evidence and ungrounded candidate.",
                            }
                        ],
                    },
                ]
            }
        ),
        encoding="utf-8",
    )
    run_evaluate(run_dir=run_dir)
    report = json.loads((run_dir / "report.json").read_text(encoding="utf-8"))
    rows = {r["id"]: r for r in report["arms"]["cross_chapter"]["rows"]}

    girl_errs = " | ".join(rows["q-ch25-girl"]["errors"])
    assert "found in chapter 3" in girl_errs
    assert "quote not in cited chapter 25" in girl_errs
    assert "positive id without verified evidence" in girl_errs
    assert rows["q-ch25-girl"]["evidence"][0]["found_in_other_chapter"] == 3

    baron_errs = " | ".join(rows["q-ch25-baron"]["errors"])
    assert "positive id without verified evidence" in baron_errs
    assert "candidate not supplied or in cited text" in baron_errs


def test_evaluate_100_questions_3_arms_under_1s(tmp_path: Path):
    run_dir = tmp_path / "run-scale"
    run_dir.mkdir()
    chapters = {}
    for i in range(1, 101):
        ckey = f"{i:02d}"
        text = f"In chapter {i}, the mysterious scout spoke to Ally_{i} near the bridge."
        chapters[ckey] = {
            "chapter": i,
            "file": f"summaries/{i:03d}-s.md",
            "sha256": "a" * 64,
            "text": text,
            "questions": [
                {
                    "id": f"q-{i}",
                    "surface": "the mysterious scout",
                    "question": f"Who is the scout in ch {i}?",
                    "reviewer_evidence": None,
                    "canon_candidates": [{"name": f"Ally_{i}", "aliases": [], "type": "npc", "source": "registry", "note": None}],
                    "cross_chapter_hits": [],
                }
            ],
        }
    payload = {
        "schema_version": 1,
        "campaign_name": "ScaleTest",
        "source_mode": "summaries",
        "source_root_rel": "summaries",
        "cross_chapter_enabled": True,
        "party": [],
        "chapters": chapters,
        "cross_chapter_sources": {},
    }
    (run_dir / "payload.json").write_text(json.dumps(payload), encoding="utf-8")
    for arm in ("context", "question_only", "cross_chapter"):
        (run_dir / arm).mkdir()
        for i in range(1, 101):
            ckey = f"{i:02d}"
            (run_dir / arm / f"{ckey}.response.json").write_text(
                json.dumps(
                    {
                        "results": [
                            {
                                "id": f"q-{i}",
                                "referents": [
                                    {
                                        "surface": "the mysterious scout",
                                        "candidate": f"Ally_{i}" if arm != "question_only" else None,
                                        "relation": "same_referent" if arm != "question_only" else "ambiguous",
                                        "confidence": "high" if arm != "question_only" else "low",
                                        "evidence": [{"chapter": i, "quote": f"the mysterious scout spoke to Ally_{i}"}] if arm != "question_only" else [],
                                        "reason": "Matched.",
                                    }
                                ],
                            }
                        ]
                    }
                ),
                encoding="utf-8",
            )
    t0 = time.perf_counter()
    summary = run_evaluate(run_dir=run_dir)
    elapsed = time.perf_counter() - t0
    assert elapsed < 1.0, f"evaluate took {elapsed:.2f}s (> 1.0s budget)"
    assert summary["arms"]["cross_chapter"]["referents"] == 100
    assert summary["arms"]["cross_chapter"]["rows_with_errors"] == 0
