"""Run the recorded A7 verdict through the story decision CLI in fresh processes."""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import perf_counter


HERE = Path(__file__).resolve().parent
REPO = HERE.parents[2]
FIXTURES = HERE.parent
MIGRATION = FIXTURES / "story_migration"
APPROVED_PASSAGE = (
    FIXTURES / "hillsfar_prep_replay/heist_window/before/approved-passage.md"
)
EXPECTED_VIEWS = {
    "heist-if-nobody-intervenes",
    "heist-deadline-beat",
    "heist-clock",
    "heist-vraxen-roster",
    "heist-sandbox-arc",
    "heist-audit-clock",
}


def invoke(module: str, operation: str, *arguments: str | Path) -> dict:
    """Use the same JSON CLI entry point that the skill-facing caller uses."""
    result = subprocess.run(
        [sys.executable, "-m", module, operation, *map(str, arguments), "--json"],
        cwd=REPO,
        env={**os.environ, "PYTHONDONTWRITEBYTECODE": "1"},
        capture_output=True,
        text=True,
        check=False,
    )
    if result.returncode:
        raise RuntimeError(
            f"{module} {operation} failed ({result.returncode}):\n"
            f"{result.stdout}{result.stderr}"
        )
    return json.loads(result.stdout)


def tree_digest(root: Path) -> dict[str, str]:
    """Hash every regular file so a successful retry cannot hide extra edits."""
    return {
        path.relative_to(root).as_posix(): hashlib.sha256(path.read_bytes()).hexdigest()
        for path in sorted(root.rglob("*"))
        if path.is_file()
    }


def replay(workspace: Path) -> dict:
    before = MIGRATION / "before"
    source_digest = tree_digest(before)
    inventory = workspace / "inventory"
    starting_snapshot = workspace / "starting-snapshot"
    campaign = workspace / "campaign"
    preview_file = workspace / "review.json"
    verdict_file = workspace / "verdict.json"
    views = workspace / "views"
    migration = "pipelines.story.cli"
    decision = "pipelines.story.decision_cli"

    invoke(
        migration,
        "preview",
        "--campaign-dir",
        before,
        "--selection",
        MIGRATION / "selection-before.yaml",
        "--output",
        inventory,
    )
    invoke(
        migration,
        "prepare",
        "--campaign-dir",
        before,
        "--preview",
        inventory / "preview.yaml",
        "--output",
        starting_snapshot,
    )
    invoke(
        decision, "init", "--campaign-dir", campaign, "--snapshot", starting_snapshot
    )
    initial_generations = {path.name for path in (campaign / "generations").iterdir()}
    commands: list[str] = []

    def run(operation: str, *arguments: str | Path) -> dict:
        commands.append(operation)
        return invoke(decision, operation, "--campaign-dir", campaign, *arguments)

    started = perf_counter()
    review = run(
        "preview", "--proposal", HERE / "a7-proposal.json", "--output", preview_file
    )
    verdict_file.write_text(
        json.dumps(
            {
                "preview_id": review["preview_id"],
                "operation_id": "ch62-a7",
                "choice": "approve",
                "reference": "Recorded GM ruling A7",
                "date": "2026-11-27",
            }
        ),
        encoding="utf-8",
    )
    review_args = ("--preview", preview_file, "--verdict", verdict_file)
    verdict = run("verdict", *review_args)
    assert verdict["status"] == "approved", verdict
    applied = run("apply", *review_args)
    assert applied["status"] == "applied", applied
    result = run("rebuild", "--output", views)
    current = run("status", "--output", views)
    assert current["status"] == "current", current
    assert current["authority_revision"] == current["view_revision"]
    assert current["receipt_count"] == 1
    delivery_seconds = perf_counter() - started
    delivery_calls = len(commands)

    assert result["rulings"]["heist-window"] == "undying_temple"
    assert set(result["views"]) == EXPECTED_VIEWS
    assert all(
        use == {"ruling": "heist-window", "value": "undying_temple"}
        for use in result["views"].values()
    )
    reviews = result["reviews"]
    assert len(reviews) == 1, reviews
    assert reviews[0]["passage"] == "heist-approved-passage"
    assert reviews[0]["depends_on"] == ["heist-window"]
    assert reviews[0]["status"] == "revision_requires_review"
    assert reviews[0]["replacement"] is None
    passage = APPROVED_PASSAGE.read_bytes()
    rendered = (views / "prep.md").read_bytes()
    _, heading, body = rendered.partition(b"\n## heist-approved-passage\n\n")
    assert heading and body == passage + b"\n"
    assert result["approved_passages"]["heist-approved-passage"] == (
        hashlib.sha256(passage).hexdigest()
    )

    committed_generations = {path.name for path in (campaign / "generations").iterdir()}
    assert initial_generations < committed_generations
    assert len(committed_generations - initial_generations) == 1
    committed_files = tree_digest(campaign)
    delivered_files = tree_digest(views)

    retry = run("apply", *review_args)
    assert retry["status"] == "already_applied", retry
    assert retry["receipt"] == applied["receipt"]
    assert tree_digest(campaign) == committed_files
    assert tree_digest(views) == delivered_files

    rebuilt = run("rebuild", "--output", workspace / "retry-views")
    assert rebuilt == result
    assert (workspace / "retry-views/prep.md").read_bytes() == rendered
    assert tree_digest(before) == source_digest

    return {
        "operation_id": applied["receipt"]["operation_id"],
        "measurement": {
            "scope": "A7 recorded-verdict replay, question preview through view delivery",
            "gm_questions_represented": 1,
            "live_gm_questions": 0,
            "model_directed_path_reads": 0,
            "model_directed_path_writes": 0,
            "cli_calls_through_delivery": delivery_calls,
            "elapsed_seconds_through_delivery": round(delivery_seconds, 3),
            "model_tokens": None,
            "campaigngenerator_internal_file_io": "not instrumented",
            "scratch_fixture_verdict_writes": 1,
            "output_differences": 0,
            "historical_output_comparisons": 7,
            "synthetic_exact_text_and_review_checks": "passed",
        },
        "verification": {
            "updated_declared_uses": len(result["views"]),
            "approved_prose_sha256": hashlib.sha256(passage).hexdigest(),
            "open_prose_reviews": len(reviews),
            "committed_new_generations": len(
                committed_generations - initial_generations
            ),
            "committed_receipts": current["receipt_count"],
            "fresh_process_retry_returns_original_receipt": True,
            "retry_changes_no_campaign_or_view_bytes": True,
            "fresh_view_rebuild_matches": True,
        },
        "cli_calls": {
            "setup": ["migration preview", "migration prepare", "decision init"],
            "through_delivery": commands[:delivery_calls],
            "post_delivery_verification": commands[delivery_calls:],
        },
    }


if __name__ == "__main__":
    with TemporaryDirectory(prefix="cg680-a7-") as temporary:
        print(json.dumps(replay(Path(temporary)), indent=2))
