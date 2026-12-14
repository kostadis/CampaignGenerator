"""Pure read-only disk discovery of a who_is_who run directory (Principle VIII)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import yaml

from .schema import ARMS


def _inspect_rulings(campaign_dir: Path | None) -> tuple[int | None, list[str]]:
    if campaign_dir is None:
        return None, []
    rpath = Path(campaign_dir).expanduser().resolve() / "docs" / "identity" / "identity_rulings.yaml"
    if not rpath.is_file():
        return 0, []
    try:
        data = yaml.safe_load(rpath.read_text(encoding="utf-8")) or {}
    except (OSError, yaml.YAMLError):
        return None, []
    rulings = data.get("rulings") if isinstance(data, dict) else None
    if not isinstance(rulings, list):
        return 0, []
    review_ids = sorted(
        {
            str(r["review_id"])
            for r in rulings
            if isinstance(r, dict) and r.get("review_id")
        }
    )
    return len(rulings), review_ids


def _inspect_cards(run_dir: Path) -> dict[str, Any] | None:
    cards_dir = run_dir / "cards"
    items_path = cards_dir / "review_items.json"
    map_path = cards_dir / "review_map.json"
    if not items_path.is_file():
        return None
    item_count = 0
    try:
        items_data = json.loads(items_path.read_text(encoding="utf-8"))
        item_count = len(items_data.get("items", []))
    except (OSError, ValueError):
        item_count = 0
    bundle_index = cards_dir / "bundle" / "index.html"
    return {
        "items_path": str(items_path),
        "map_path": str(map_path) if map_path.is_file() else None,
        "bundle_index_path": str(bundle_index) if bundle_index.is_file() else None,
        "item_count": item_count,
    }


def _inspect_evaluation(run_dir: Path) -> dict[str, Any] | None:
    report_path = run_dir / "report.json"
    if not report_path.is_file():
        return None
    try:
        report = json.loads(report_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    arms_block = report.get("arms") if isinstance(report, dict) else None
    if not isinstance(arms_block, dict):
        return None
    compact: dict[str, Any] = {}
    for arm_name, entry in arms_block.items():
        if not isinstance(entry, dict):
            continue
        compact[arm_name] = {k: v for k, v in entry.items() if k != "rows"}
    return compact


def inspect_run_status(
    *,
    run_dir: Path | str,
    campaign_dir: Path | str | None = None,
) -> dict[str, Any]:
    """Discover the full state of ``run_dir`` purely from disk files."""
    rdir = Path(run_dir).expanduser().resolve()
    rulings_count, recorded_review_ids = _inspect_rulings(
        Path(campaign_dir) if campaign_dir is not None else None
    )
    payload_path = rdir / "payload.json"
    if not payload_path.is_file():
        return {
            "exists": False,
            "run_dir": str(rdir),
            "stage": "unprepared",
            "source_mode": None,
            "cross_chapter_enabled": None,
            "chapters": [],
            "question_count": 0,
            "arms": {},
            "evaluation": None,
            "cards": None,
            "rulings_count": rulings_count,
            "recorded_review_ids": recorded_review_ids,
        }

    payload = json.loads(payload_path.read_text(encoding="utf-8"))
    chapters_map: dict[str, Any] = payload.get("chapters") or {}
    chapters = sorted(int(ch["chapter"]) for ch in chapters_map.values())
    question_count = sum(len(ch.get("questions", [])) for ch in chapters_map.values())

    arms_status: dict[str, dict[str, list[int]]] = {}
    any_completed = False
    any_arm_full = False
    for arm in ARMS:
        arm_dir = rdir / arm
        completed: list[int] = []
        failed: list[int] = []
        missing: list[int] = []
        for ckey, ch in sorted(chapters_map.items(), key=lambda kv: int(kv[1]["chapter"])):
            cnum = int(ch["chapter"])
            if (arm_dir / f"{ckey}.response.json").is_file() and (arm_dir / f"{ckey}.record.json").is_file():
                completed.append(cnum)
            elif (arm_dir / f"{ckey}.failure.txt").is_file():
                failed.append(cnum)
            else:
                missing.append(cnum)
        if completed:
            any_completed = True
        if chapters and len(completed) == len(chapters):
            any_arm_full = True
        arms_status[arm] = {
            "completed": completed,
            "failed": failed,
            "missing": missing,
        }

    evaluation = _inspect_evaluation(rdir)
    cards = _inspect_cards(rdir)

    if cards is not None:
        stage = "cards_emitted"
    elif evaluation is not None:
        stage = "evaluated"
    elif any_arm_full and all(not a["failed"] for a in arms_status.values()):
        stage = "executed"
    elif any_completed or any(a["failed"] for a in arms_status.values()):
        stage = "partial"
    else:
        stage = "prepared"

    return {
        "exists": True,
        "run_dir": str(rdir),
        "campaign_name": payload.get("campaign_name"),
        "stage": stage,
        "source_mode": payload.get("source_mode"),
        "cross_chapter_enabled": payload.get("cross_chapter_enabled", True),
        "chapters": chapters,
        "question_count": question_count,
        "arms": arms_status,
        "evaluation": evaluation,
        "cards": cards,
        "rulings_count": rulings_count,
        "recorded_review_ids": recorded_review_ids,
    }
