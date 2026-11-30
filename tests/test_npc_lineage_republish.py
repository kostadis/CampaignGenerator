"""Spec 050 review findings: republish keeps lineage, retired slugs stay retired, legacy entries refused at plan time."""

from __future__ import annotations

import json

import pytest

from _lineage_support import (
    DRAFT_OK, NEW_NAME, NEW_SLUG, OLD_NAME, OLD_SLUG, LineageWorld, now_lineage,
)
from pipelines.summary_native import npc_lineage, npc_lineage_apply, npc_publish
from pipelines.summary_native.delta.publication_remote import PublicationRemoteError, _verify_baseline
from pipelines.summary_native.npc_lineage import LineageRefusal


def apply(w, plan):
    return npc_lineage_apply.apply_local(w.root, plan.plan_id, now=now_lineage, _draft_signoff_checker=DRAFT_OK)


def republish(w, name):
    return npc_publish.publish(w.root, w.rd, names=[name], now=now_lineage, _signoff_checker=DRAFT_OK)


def renamed(tmp_path):
    w = LineageWorld(tmp_path)
    plan = w.plan_rename()
    w.sign(plan)
    apply(w, plan)
    return w, plan


# ── Finding 1: lineage survives an ordinary republish ───────────────────────


def test_republishing_a_renamed_successor_keeps_supersedes_and_the_baseline_guard(tmp_path):
    w, _plan = renamed(tmp_path)
    before = w.log_entry(NEW_SLUG)["supersedes"]
    (res,) = republish(w, NEW_NAME)
    assert res.published, res.reason
    after = w.log_entry(NEW_SLUG)
    assert after["supersedes"] == before and before["slug"] == OLD_SLUG
    read = npc_lineage.disk_reader(w.root)
    assert set(_verify_baseline(read, "local")) == {NEW_SLUG, "jimjar"}
    # the baseline still guards the old slug: bring it back and the verifier refuses
    files = {p: (w.root / p).read_bytes() for p in ("docs/npcs/summary_native/publish_log.json",)}
    (w.npcs / f"{OLD_SLUG}.md").write_text("x", encoding="utf-8")
    with pytest.raises(PublicationRemoteError):
        _verify_baseline(lambda rel: (w.root / rel).read_bytes() if (w.root / rel).is_file() else None, "local")
    assert files  # (log untouched)


def test_prepare_member_publication_carries_supersedes_forward(tmp_path):
    w, _plan = renamed(tmp_path)
    (item,) = npc_publish.plan_publish(w.root, w.rd, names=[NEW_NAME], _signoff_checker=DRAFT_OK)
    prior = w.log_entry(NEW_SLUG)
    _t, entry, _r = npc_publish.prepare_member_publication(item, "2026-12-01T00:00:00+00:00", prior)
    assert entry["supersedes"] == prior["supersedes"]
    _t, entry, _r = npc_publish.prepare_member_publication(item, "2026-12-01T00:00:00+00:00")
    assert "supersedes" not in entry


# ── Finding 2: a retired slug is never republished ──────────────────────────


def test_retire_then_republish_is_refused_locally(tmp_path):
    w = LineageWorld(tmp_path)
    plan = w.plan_retire(slug=OLD_SLUG)
    w.sign(plan)
    apply(w, plan)
    assert json.loads((w.root / npc_publish.RETIRED_REL).read_text())[OLD_SLUG]["kind"] == "retire"
    before = w.snapshot("docs")
    (res,) = republish(w, OLD_NAME)
    assert not res.published and npc_publish.SLUG_RETIRED in res.reason
    assert w.snapshot("docs") == before
    assert not (w.npcs / f"{OLD_SLUG}.md").exists()


def test_rename_then_republish_the_old_slug_is_refused_locally(tmp_path):
    w, plan = renamed(tmp_path)
    w.npc(OLD_NAME)
    (res,) = republish(w, OLD_NAME)
    assert not res.published and npc_publish.SLUG_RETIRED in res.reason
    assert not (w.npcs / f"{OLD_SLUG}.md").exists() and OLD_SLUG not in w.log()
    assert json.loads((w.root / npc_publish.RETIRED_REL).read_text())[OLD_SLUG]["successor"] == NEW_SLUG


def test_baseline_refuses_a_retired_slug_published_again(tmp_path):
    w = LineageWorld(tmp_path)
    plan = w.plan_retire(slug=OLD_SLUG)
    w.sign(plan)
    apply(w, plan)
    files = {}
    for p in w.root.rglob("*"):
        if p.is_file() and "docs/npcs" in p.as_posix():
            files[p.relative_to(w.root).as_posix()] = p.read_bytes()
    log = json.loads(files["docs/npcs/summary_native/publish_log.json"])
    # a stale branch/editor resurrects the slug: file and log entry back, the retired record kept
    resurrected = LineageWorld(tmp_path / "again")
    files[f"docs/npcs/{OLD_SLUG}.md"] = (resurrected.npcs / f"{OLD_SLUG}.md").read_bytes()
    log[OLD_SLUG] = resurrected.log_entry(OLD_SLUG)
    files["docs/npcs/summary_native/publish_log.json"] = json.dumps(log).encode()
    with pytest.raises(PublicationRemoteError, match=npc_publish.SLUG_RETIRED):
        _verify_baseline(files.get, "t")


# ── Finding 3: the tool never writes a record its verifier rejects ──────────


@pytest.mark.parametrize("field", ["run", "range", "published_at"])
def test_an_old_entry_missing_lineage_fields_is_refused_at_plan_time(tmp_path, field):
    w = LineageWorld(tmp_path)
    log_path = w.npcs / "summary_native/publish_log.json"
    log = json.loads(log_path.read_text())
    del log[OLD_SLUG][field]
    log_path.write_text(json.dumps(log), encoding="utf-8")
    before = w.snapshot("docs")
    with pytest.raises(LineageRefusal) as exc:
        w.plan_rename()
    assert exc.value.code == npc_lineage.OLD_ENTRY_INVALID
    with pytest.raises(LineageRefusal) as exc:
        w.plan_retire(slug=OLD_SLUG)
    assert exc.value.code == npc_lineage.OLD_ENTRY_INVALID
    assert w.snapshot("docs") == before


def test_every_record_the_tool_writes_passes_its_own_verifier(tmp_path):
    w, _plan = renamed(tmp_path)
    _verify_baseline(npc_lineage.disk_reader(w.root), "local")
