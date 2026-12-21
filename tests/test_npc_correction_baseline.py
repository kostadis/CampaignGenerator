from pipelines.summary_native.delta import publication_correction as correction
from pipelines.summary_native.delta.npc_baseline import artifact_path, baseline_for
from pipelines.summary_native.delta.census import CensusEntry
from pipelines.summary_native.delta.npc_update import Member, _inherited_spans, _read_prior, assemble
from tests._npc_correction_support import CorrectionWorld


def test_corrected_baseline_resolves_retained_bytes_at_original_horizon(tmp_path, capsys):
    world = CorrectionWorld(tmp_path, capsys)
    correction.prepare_custody(world.root, world.members)
    preview = correction.preview(world.root, world.members, "gm-ruling", "Harper Seat")
    assert correction.confirm(world.root, preview["preview_sha256"])["published"]
    baseline = baseline_for(world.root, "harper-seat", require_evidence=True)
    assert baseline.ok and baseline.horizon == 70
    prior = _read_prior(world.root, baseline)
    assert "the Harper Seat" in prior
    member = Member(CensusEntry(subject="Harper Seat", slug="harper-seat", disposition="changed"),
                    baseline, "npc_harper-seat", prior_text=prior)
    inherited = _inherited_spans(world.root, member, {"harper seat"}, allow_historical_parse=False)
    assert len(inherited) == 1 and inherited[0].chapter == 2
    assert "Knew the Harper Seat" in inherited[0].span
    later, _ = assemble(prior, "## History with the Party\n\n- Returns. [ch 071 / entry]\n",
                        baseline.horizon, ["## History with the Party"])
    assert later.count("Knew the Harper Seat") == 1
    assert later.count("Returns.") == 1
    artifact_path(world.root, baseline, "evidence").write_text("corrupted")
    assert baseline_for(world.root, "harper-seat").status == "repair_required:correction_artifacts"


def test_later_delta_builds_from_corrected_history_and_pending_binding_is_not_carried(tmp_path, capsys):
    from pipelines.summary_native.delta import npc_update, plan as plans, rebind, review_binding
    from pipelines.summary_native.delta.census import Census, Span
    from pipelines.summary_native.delta.publication_remote import PublicationRemote
    from pipelines.summary_native.delta.records_io import write_json
    from tests._delta_us2 import M

    world = CorrectionWorld(tmp_path, capsys)
    source = world.root / "docs/summaries/071-return.md"
    source.write_text("# Chapter 71\n\n## NPCs\n\n### Harper Seat\n\nReturned.\n")
    plan = plans.create_plan(
        campaign_identity=PublicationRemote.load(world.root).destination.campaign_id,
        products=["npc"], stopping_point="plan", source_paths=[source],
        campaign_root=world.root, models=M,
    )
    revised = plans.revise(plan)
    row = {"slug": "harper-seat", "subject": "Harper Seat"}
    write_json(npc_update._state_path(world.root, plan.plan_id), {"members": [row]})
    write_json(review_binding.binding_path(world.root, plan.plan_id, "npc", "publication"),
               {"plan_sha256": plans.plan_digest(plan), "members": ["harper-seat"]})
    assert rebind._npc_carried(world.root, plan, revised)[0]
    correction.prepare_custody(world.root, world.members)
    preview = correction.preview(world.root, world.members, "gm-ruling", "Harper Seat")
    assert correction.confirm(world.root, preview["preview_sha256"])["published"]
    assert not rebind._npc_carried(world.root, plan, revised)[0]
    assert npc_update.stale_correction_members([row], world.log()) == [row]
    entry = CensusEntry(subject="Harper Seat", slug="harper-seat", disposition="changed", evidence=[
        Span(chapter=71, kind="entry", id="npcs/Harper Seat", strength="entry", text="Returned."),
    ])
    members = npc_update.build_members(world.root, plan, Census(plan_id=plan.plan_id, entries=[entry]))
    assert members[0].horizon == 70
    assert members[0].prior_text.count("Knew the Harper Seat") == 1


def test_ordinary_republication_preserves_the_correction_receipt(tmp_path, capsys):
    import json

    from pipelines.summary_native import npc_lineage
    from pipelines.summary_native.cli import main

    world = CorrectionWorld(tmp_path, capsys)
    correction.prepare_custody(world.root, world.members)
    preview = correction.preview(world.root, world.members, "gm-ruling", "Harper Seat")
    assert correction.confirm(world.root, preview["preview_sha256"])["published"]
    previous = world.log()["harper-seat"]
    locator = previous["correction_head"]
    rename_predecessor = npc_lineage.supersedes_record("harper-seat", previous, previous["published_sha256"], "plan")
    assert rename_predecessor["correction_head"] == locator
    draft = world.root / world.members[0].split("=", 1)[1]
    world.rd = draft.parent.parent
    world.pub(names=["Harper Seat"])
    current = world.log()["harper-seat"]
    assert current["correction_head"] == locator
    assert "correction_artifacts" not in current
    assert main(["npc-lineage", "status", "--campaign-dir", str(world.root), "--json"]) == 0
    correction_rows = json.loads(capsys.readouterr().out)["corrections"]
    assert next(row for row in correction_rows if row["slug"] == "harper-seat")["cause"]["reference"] == "Harper Seat"


def test_second_correction_links_to_first_and_keeps_its_artifacts(tmp_path, capsys):
    import json

    world = CorrectionWorld(tmp_path, capsys)
    selection = world.members[:1]
    correction.prepare_custody(world.root, selection)
    original = correction.preview(world.root, selection, "gm-ruling", "Harper Seat")
    assert correction.confirm(world.root, original["preview_sha256"])["published"]
    first = world.log()["harper-seat"]
    old_draft = world.root / first["correction_artifacts"]["draft"]["path"]
    draft = world.root / selection[0].split("=", 1)[1]
    draft.write_text(draft.read_text().replace("Knew the Harper Seat", "Knew of the Harper Seat"))
    world.compose("Harper Seat", draft)
    world.sign_draft(capsys, "Harper Seat", draft, draft.parent.parent / "evidence" / draft.name)
    incoming = correction.preview(world.root, selection, "gm-ruling", "Clarified relationship")
    assert correction.confirm(world.root, incoming["preview_sha256"])["published"]
    second = world.log()["harper-seat"]
    assert second["correction_head"] != first["correction_head"]
    receipt = json.loads((world.root / second["correction_head"]).read_text())
    assert receipt["previous"] == first
    assert "Knew the Harper Seat" in old_draft.read_text()
    assert "Knew of the Harper Seat" in (world.npcs / "harper-seat.md").read_text()
