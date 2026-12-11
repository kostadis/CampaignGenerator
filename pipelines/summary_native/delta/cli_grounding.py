"""Grounding verbs: ``baseline status|adopt`` and ``grounding propose|decide|check`` (spec 039, T037).

``propose`` and ``check`` are the only verbs here that call a model, and neither applies or approves
anything: proposals are drafts, a check report carries no approval.  Preview and apply live in
``cli_grounding_publish``.
"""

from __future__ import annotations

import argparse
import hashlib
from pathlib import Path

from .client import client_options
from . import baseline as baseline_mod, grounding_candidates, grounding_check, grounding_edits, rebase as rebase_mod
from . import managed_grounding
from .cli import DELTA_HANDLERS
from .cli_plan import campaign_root, emit, guarded, load_plan_arg
from .errors import EXIT_OK, EXIT_REFUSAL, EXIT_STALE, EXIT_USAGE, DeltaRefusal
from .plan import DELTA_ROOT_REL, DeltaPlan


def _bound(args: argparse.Namespace, root: Path):
    """The baseline, refusing (exit 3) when a plan pinned a different one."""
    plan = load_plan_arg(args, root) if getattr(args, "plan", None) else None
    baseline = baseline_mod.bind(root)
    if plan is not None and plan.grounding_baseline_ref and plan.grounding_baseline_ref != baseline.ref:
        raise DeltaRefusal(
            f"the active grounding generation changed since the plan was made "
            f"({plan.grounding_baseline_ref} -> {baseline.ref}); re-plan.", EXIT_STALE)
    return plan, baseline


def _source_texts(plan: DeltaPlan) -> dict[str, str]:
    texts: dict[str, str] = {}
    for s in plan.sources:
        data = Path(s.path).read_bytes()
        if hashlib.sha256(data).hexdigest() != s.sha256:
            raise DeltaRefusal(f"source changed since the plan was made: {s.path}; re-plan.", EXIT_STALE)
        texts[s.path] = data.decode("utf-8")
    return texts


def _choice(args: argparse.Namespace, plan: DeltaPlan, which: str) -> tuple[str | None, str]:
    chosen = getattr(plan.models, which)
    return (args.backend or chosen.backend), (args.model or chosen.model)


@guarded
def _grounding_preflight(args: argparse.Namespace) -> int:
    root = campaign_root(args)
    plan, baseline = _bound(args, root)
    if plan is None:
        raise DeltaRefusal("--plan ID is required", EXIT_USAGE)
    report = managed_grounding.evaluate(root, plan, baseline).report
    managed_grounding.save_preflight(root, plan.plan_id, report)
    return emit(args, report, managed_grounding.describe(report),
                exit_code=EXIT_OK if report["ready"] else EXIT_REFUSAL)


def _effort_option(backend: str) -> str:
    if backend == "codex-cli":
        return "codex_reasoning_effort"
    if backend == "agy":
        return "agy_effort"
    return "claude_code_effort"


def _client_options(args, plan, choice: str) -> dict:
    options = client_options(args)
    model = getattr(plan.models, choice)
    if plan.managed_coverage is not None and model.effort is not None:
        options[_effort_option(model.backend)] = model.effort
    return options


def _managed_preflight(args: argparse.Namespace, root: Path, plan, baseline, choice: str):
    if plan.managed_coverage is None:
        return None
    selected = getattr(plan.models, choice)
    if any(value is not None and value != pinned for value, pinned in (
        (getattr(args, "backend", None), selected.backend), (getattr(args, "model", None), selected.model),
        (getattr(args, _effort_option(selected.backend), None), selected.effort),
    )):
        raise DeltaRefusal("managed model settings differ from the plan; create a new managed plan", EXIT_USAGE)
    if selected.backend == "codex-cli" and selected.effort is None:
        from types import SimpleNamespace

        from campaignlib.api.client import resolve_cli_reasoning

        try:
            intent = resolve_cli_reasoning(SimpleNamespace(backend=selected.backend))
        except ValueError as exc:
            raise DeltaRefusal(str(exc), EXIT_USAGE) from exc
        if intent.effective_effort is not None:
            raise DeltaRefusal("managed Codex effort differs from the plan; create a new managed plan", EXIT_USAGE)
    elif selected.backend == "agy" and selected.effort is None:
        from types import SimpleNamespace

        from campaignlib.api.client import resolve_cli_agy_effort

        try:
            intent = resolve_cli_agy_effort(SimpleNamespace(backend=selected.backend))
        except ValueError as exc:
            raise DeltaRefusal(str(exc), EXIT_USAGE) from exc
        if intent.effective_effort is not None:
            raise DeltaRefusal("managed Antigravity effort differs from the plan; create a new managed plan", EXIT_USAGE)
    preflight = managed_grounding.evaluate(root, plan, baseline)
    managed_grounding.save_preflight(root, plan.plan_id, preflight.report)
    return preflight


@guarded
def _baseline_status(args: argparse.Namespace) -> int:
    root = campaign_root(args)
    _plan, baseline = _bound(args, root)
    record = baseline.to_record()
    lines = [f"generation {baseline.generation_id}  status: {baseline.status}"]
    lines += [f"  {d.name}: origin {d.origin_sha256[:12]} live {d.live_sha256[:12]}"
              + ("  DRIFT" if d.origin_sha256 != d.live_sha256 else "") for d in baseline.documents]
    lines += [f"  drift {h.hunk_id}:\n" + h.diff for h in baseline.drift]
    lines += [f"  member {m.name}: coverage_through={m.coverage_through} gaps={m.gaps}" for m in baseline.members]
    return emit(args, record, "\n".join(lines))


@guarded
def _baseline_adopt(args: argparse.Namespace) -> int:
    root = campaign_root(args)
    adoption = baseline_mod.adopt(root, baseline_mod.parse_resolve(args.resolve))
    record = adoption.model_dump(mode="json")
    return emit(args, record, f"adoption r{adoption.revision} recorded for generation {adoption.generation_id}: "
                + (", ".join(f"{d.hunk}={d.disposition}" for d in adoption.drift) or "no drift"))


def baseline_docs_for(root: Path, baseline) -> dict[str, bytes]:
    """The documents a plan edits against (refuses on unreviewed drift)."""
    return baseline_mod.baseline_documents(baseline, root)


@guarded
def _grounding_propose(args: argparse.Namespace) -> int:
    root = campaign_root(args)
    plan = load_plan_arg(args, root)
    _plan, baseline = _bound(args, root)
    preflight = _managed_preflight(args, root, plan, baseline, "generation")
    if preflight is not None and preflight.coverage is None:
        return emit(args, preflight.report, "managed grounding preflight is blocked; see `delta grounding preflight`",
                    exit_code=EXIT_REFUSAL)
    docs = baseline_docs_for(root, baseline)
    backend, model = _choice(args, plan, "generation")
    proposal_set = grounding_edits.propose_edits(
        docs, _source_texts(plan), plan_id=plan.plan_id, baseline_ref=baseline.ref,
        backend=backend, model=model, client_options=_client_options(args, plan, "generation"))
    saved = grounding_edits.save_proposals(root, proposal_set)
    record = {"plan_id": plan.plan_id, "revision": saved.revision, "status": "draft",
              "proposals": [p.model_dump() for p in saved.proposals],
              "rejected": [r.model_dump() for r in saved.rejected],
              "empty_justification": saved.empty_justification,
              "call_counts": {"model": 1}, "applied": 0}
    if preflight is not None:
        record["managed_preflight"] = preflight.report
    return emit(args, record, f"{len(saved.proposals)} draft proposal(s), {len(saved.rejected)} rejected; "
                "none applied. Decide each with `delta grounding decide`.")


def _plan_for_proposal(root: Path, proposal_id: str) -> str:
    base = root / DELTA_ROOT_REL / "grounding"
    owners = []
    for d in sorted(base.glob("*")) if base.is_dir() else []:
        try:
            if any(p.proposal_id == proposal_id for p in grounding_edits.load_proposals(root, d.name).proposals):
                owners.append(d.name)
        except DeltaRefusal:
            continue
    if len(owners) != 1:
        raise DeltaRefusal(f"cannot tell which plan owns proposal {proposal_id}; pass --plan ID", EXIT_USAGE)
    return owners[0]


@guarded
def _grounding_decide(args: argparse.Namespace) -> int:
    root = campaign_root(args)
    plan_id = args.plan or _plan_for_proposal(root, args.proposal_id)
    record = grounding_edits.decide(root, plan_id, args.proposal_id, args.decision, args.reason,
                                    reviewer=args.reviewer or "")
    return emit(args, record.model_dump(mode="json"),
                f"decision r{record.revision}: {args.proposal_id} = {args.decision}")


@guarded
def _grounding_check(args: argparse.Namespace) -> int:
    root = campaign_root(args)
    plan = load_plan_arg(args, root)
    _plan, baseline = _bound(args, root)
    preflight = _managed_preflight(args, root, plan, baseline, "consistency")
    if preflight is not None and preflight.coverage is None:
        return emit(args, preflight.report, "managed grounding preflight is blocked; see `delta grounding preflight`",
                    exit_code=EXIT_REFUSAL)
    docs = baseline_docs_for(root, baseline)
    rebase_block = None
    if plan.kind == "rebase":
        # spec 040: only approved repairs and holds are applied, the decisions must be complete and current, and
        # no model is consulted (the one drafting call of a rebase is `rebase propose`)
        built = rebase_mod.build_candidate(root, plan, docs)
        candidate, rebase_block = built.candidate, built.block
        kept = set(built.chapters)
        selected_new_chapters = frozenset(kept)
        texts = _source_texts(plan)
        new_targets = grounding_check.new_targets_for_sources(
            {s.chapter: texts[s.path] for s in plan.sources if s.chapter in kept})
    else:
        candidate = grounding_edits.reconstruct_for_plan(root, plan.plan_id, docs)
        texts = _source_texts(plan)
        selected_new_chapters = frozenset(s.chapter for s in plan.sources)
        new_targets = grounding_check.new_targets_for_sources(
            {s.chapter: texts[s.path] for s in plan.sources})
        if preflight is not None:
            new_targets |= {(source.chapter, target) for source in preflight.coverage.sources
                            if source.chapter in selected_new_chapters for target in source.targets}
    custody = baseline_mod.custody_resolver(baseline, root)
    if plan.kind == "rebase":
        custody = rebase_mod.rejected_custody_resolver(rebase_mod.load_state(root, plan.plan_id), custody, kept)
    prose_edits = candidate
    if preflight is not None:
        candidate = managed_grounding.refresh_prose_pointers(candidate, preflight)
    report = grounding_check.check_documents(
        docs, candidate, new_targets=new_targets, new_chapters=selected_new_chapters, custody=custody)
    calls = 0
    if plan.kind != "rebase" and any(prose_edits[k] != docs[k] for k in prose_edits):
        backend, model = _choice(args, plan, "consistency")
        report.findings += grounding_check.propose_consistency_findings(
            docs, prose_edits, texts, backend=backend, model=model, client_options=_client_options(args, plan, "consistency"))
        calls = 1
    generated = preflight.outputs if preflight is not None else {}
    saved = grounding_check.save_check_report(
        root, plan.plan_id, report,
        candidate_sha256={k: hashlib.sha256(v).hexdigest() for k, v in (candidate | generated).items()}, model_calls=calls)
    saved["call_counts"] = {"model": calls}
    lineage = grounding_candidates.materialize(
        root, plan.plan_id, baseline, candidate,
        check_path=Path(saved["path"]).relative_to(root).as_posix(), check_passed=report.passed,
        rebase=rebase_block, managed=preflight.coverage if preflight else None, generated=generated)
    saved["lineage"] = {m.name: m.mode for m in lineage.members}
    saved["candidates"] = sorted(candidate | generated)
    if preflight is not None:
        saved["managed_preflight"] = preflight.report
    return emit(args, saved, f"check {'passed' if report.passed else 'BLOCKED'}: "
                + "; ".join(f"{f.code} {f.document}:{f.line} {f.detail}" for f in report.findings),
                exit_code=EXIT_OK if report.passed else EXIT_REFUSAL)


DELTA_HANDLERS["grounding preflight"] = _grounding_preflight
DELTA_HANDLERS["baseline status"] = _baseline_status
DELTA_HANDLERS["baseline adopt"] = _baseline_adopt
DELTA_HANDLERS["grounding propose"] = _grounding_propose
DELTA_HANDLERS["grounding decide"] = _grounding_decide
DELTA_HANDLERS["grounding check"] = _grounding_check
