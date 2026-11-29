"""The legacy batch size leaves the remote publication selection and commit unchanged."""

from __future__ import annotations

import json

import pytest

from _delta_npc_support import git
from _delta_run_support import copy_fixture, gm_prep, install_fake, make_apply_plan, sign_stems
from pipelines.summary_native.delta import run as run_mod
from pipelines.summary_native.delta.publication_remote import PublicationRemote

SIZES = (1, 2, 10)


def drive(tmp_path, monkeypatch, capsys, size, *, sign=("npc_brannoc_ironvein", "npc_tobin_fenwick")):
    root = copy_fixture(tmp_path / f"b{size}")
    plan = make_apply_plan(root)
    install_fake(monkeypatch)
    remote = PublicationRemote.load(root)
    baseline = remote.fetch_head()
    plan_obj = plan
    first = run_mod.advance(root, plan_obj, batch_size=size)
    stems = {k: v for k, v in {"npc_brannoc_ironvein": "Brannoc Ironvein",
                               "npc_tobin_fenwick": "Tobin Fenwick"}.items() if k in sign}
    if stems:
        sign_stems(root, capsys, stems)
    gm_prep(root, plan_obj)
    last = run_mod.advance(root, plan_obj, batch_size=size)
    state = run_mod.load_run(run_mod.run_path(root, plan.plan_id))
    log = json.loads((root / "docs/npcs/summary_native/publish_log.json").read_text())
    return {
        "first": first.status.value, "last": last.status.value, "exit": last.exit_code,
        "outcomes": {m.subject: m.outcome.value for m in state.members},
        "selected": [item["subject"] for item in last.npc_publication["members"]],
        "bodies": {s: log[s]["published_sha256"] for s in ("brannoc-ironvein", "tobin-fenwick") if s in log},
        "commits": git(root, "rev-list", "--count", f"{baseline}..{remote.fetch_head()}"),
    }


def test_batch_size_keeps_selected_publication_in_one_commit(tmp_path, monkeypatch, capsys):
    results = {n: drive(tmp_path, monkeypatch, capsys, n) for n in SIZES}
    assert results[1] == results[2] == results[10]
    assert results[1]["selected"] == ["Brannoc Ironvein", "Tobin Fenwick"]
    assert results[1]["last"] == "complete"
    assert results[1]["commits"] == "1"
    assert results[1]["outcomes"]["Envoy Sella Marr"] == "unchanged"  # the mention is carried, not drafted


def test_a_held_selected_member_blocks_every_batch_size(tmp_path, monkeypatch, capsys):
    results = {n: drive(tmp_path, monkeypatch, capsys, n, sign=("npc_tobin_fenwick",)) for n in SIZES}
    assert results[1] == results[2] == results[10]
    assert results[1]["last"] == "awaiting_review"
    assert results[1]["commits"] == "0"
    assert results[1]["outcomes"]["Brannoc Ironvein"] == "held"
    assert results[1]["outcomes"]["Tobin Fenwick"] == "held"


def test_batches_are_materialised_before_dispatch_and_sorted(tmp_path):
    batches = run_mod.materialize_batches(tmp_path, "p", ["Tobin", "brannoc", "Sella", "Aeris"], 3)
    assert batches == [["Aeris", "brannoc", "Sella"], ["Tobin"]]
    record = json.loads(run_mod.batches_path(tmp_path, "p").read_text())
    assert [i["subjects"] for i in record["items"]] == batches and record["batch_size"] == 3
    with pytest.raises(run_mod.DeltaRefusal):
        run_mod.materialize_batches(tmp_path, "p", ["x"], 0)
