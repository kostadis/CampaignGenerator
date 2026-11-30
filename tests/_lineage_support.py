"""Fixtures for the spec 050 rename/retire tests (import them; this is not collected).

A campaign with published dossiers (built the way ``test_summary_native_npc_publish`` builds them),
a signed-ready draft for the NPC's new name, an authority ledger and a campaign identity: the
campaigns#846 shape (``khalessa-draga`` live-patched; ``Khelessa Draga`` is the ruled spelling).
"""

from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

from pipelines.summary_native import npc_lineage, npc_publish
from pipelines.summary_native.authority import AuthorityLedger
from pipelines.summary_native.authority_apply import initialize_ledger
from pipelines.summary_native.review import lineage as review_lineage
from pipelines.summary_native.review.store import initialize_campaign
from tests.test_summary_native_npc_publish import RANGE, World

PUBLISHED_AT = datetime(2026, 10, 7, 12, 0, tzinfo=timezone.utc)
LINEAGE_AT = datetime(2026, 11, 30, 9, 30, tzinfo=timezone.utc)
OLD_NAME, NEW_NAME = "Khalessa Draga", "Khelessa Draga"
OLD_SLUG, NEW_SLUG = "khalessa-draga", "khelessa-draga"
DRAFT_OK = lambda _path, _digest: True  # noqa: E731 - the draft sign-off seam of npc_publish


def now_old():
    return PUBLISHED_AT


def now_lineage():
    return LINEAGE_AT


class LineageWorld(World):
    """A campaign whose published set is ``slugs`` (plus an unpublished draft for the new name)."""

    def __init__(self, tmp_path, *, others=("Jimjar",), live_patch=False, new_draft=True, identity=True):
        super().__init__(tmp_path)
        initialize_ledger(self.root, AuthorityLedger(version=2, campaign="lineage-fixture", revision=1), actor="test")
        if identity:
            initialize_campaign(self.root)
        for subject in (OLD_NAME, *others):
            self.npc(subject)
        npc_publish.publish(self.root, self.rd, names=[OLD_NAME, *others], now=now_old, _signoff_checker=DRAFT_OK)
        if live_patch:
            self.live_patch(OLD_SLUG)
        if new_draft:
            self.npc(NEW_NAME)

    def live_patch(self, slug, extra="\nLive-patched after publication: the GM corrected the spelling here.\n"):
        path = self.npcs / f"{slug}.md"
        path.write_text(path.read_text(encoding="utf-8") + extra, encoding="utf-8")

    def plan_rename(self, **kw):
        plan = npc_lineage.build_rename_plan(
            self.root, OLD_SLUG, NEW_NAME, self.rd, now=now_lineage, **kw)
        npc_lineage.write_plan(self.root, plan)
        return plan

    def plan_retire(self, slug="jimjar", reason="duplicate of another NPC", **kw):
        plan = npc_lineage.build_retire_plan(self.root, slug, reason, now=now_lineage, **kw)
        npc_lineage.write_plan(self.root, plan)
        return plan

    def sign(self, plan):
        created = review_lineage.create_lineage_review(self.root, plan.plan_id)
        return review_lineage.sign_lineage(
            self.root, created["review_id"], item_id=created["item_id"],
            plan_sha256=npc_lineage.plan_sha256(plan))

    def snapshot(self, *subdirs):
        """``{path: sha256}`` for every file under the given directories (default docs/npcs, config)."""
        out = {}
        for sub in subdirs or ("docs/npcs",):
            base = self.root / sub
            for p in sorted(base.rglob("*")) if base.is_dir() else []:
                if p.is_file():
                    out[p.relative_to(self.root).as_posix()] = hashlib.sha256(p.read_bytes()).hexdigest()
        return out

    def log_entry(self, slug):
        return self.log().get(slug)


def refusal_code(exc_info) -> str:
    return exc_info.value.code


__all__ = ["LineageWorld", "OLD_NAME", "NEW_NAME", "OLD_SLUG", "NEW_SLUG", "RANGE", "DRAFT_OK",
           "now_lineage", "json"]
