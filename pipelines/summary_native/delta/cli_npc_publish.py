"""Handlers for ``delta npc draft|verify|publish`` (spec 039 T055, US2)."""

from __future__ import annotations

import contextlib
import sys
from pathlib import Path

from .client import client_options
from . import npc_update
from .cli import DELTA_HANDLERS
from .cli_result import emit as _emit, guarded as _guard
from .errors import EXIT_OK, EXIT_REFUSAL, EXIT_STALE, EXIT_USAGE, DeltaRefusal
from .plan import load_plan, plans_dir
from .publication_remote import DESTINATION_REL, PublicationRemote, configure_destination


def _campaign(args) -> Path:
    return Path(args.campaign_dir) if args.campaign_dir else Path.cwd()


def _plan(args, root: Path):
    if not args.plan:
        raise DeltaRefusal("--plan ID is required", EXIT_USAGE)
    return load_plan(plans_dir(root), args.plan)


@_guard
def _npc_draft(args) -> int:
    root = _campaign(args)
    plan = _plan(args, root)
    # run_draft narrates progress on stdout; under --json stdout carries exactly one object.
    with contextlib.redirect_stdout(sys.stderr if args.json else sys.stdout):
        out = npc_update.draft(root, plan, backend=args.backend, model=args.model, client_options=client_options(args),
                               audience=getattr(args, "audience", "gm") or "gm", force=args.force,
                               allow_historical_parse=args.allow_historical_parse)
    rec = {"plan_id": plan.plan_id, "range": npc_update.range_name(out.since, out.until),
           "members": out.members, "verify": out.verify, "read_counts": out.reads, "exit_code": out.exit_code}
    return _emit(args, rec, f"drafted {len(out.members)} member(s) in {rec['range']}: "
          + ", ".join(f"{s} ({v['verdict']})" for s, v in out.verify.items()), exit_code=out.exit_code)


@_guard
def _npc_verify(args) -> int:
    root = _campaign(args)
    plan = _plan(args, root)
    results = npc_update.verify(root, plan)
    rec = {"plan_id": plan.plan_id,
           "verify": {s: {k: r.get(k) for k in ("verdict", "counts", "evidence_kind", "missing_scope", "reason")}
                      for s, r in results.items()}}
    code = EXIT_OK if all(r.get("verdict") == "pass" for r in results.values()) else EXIT_REFUSAL
    return _emit(args, rec, "\n".join(f"{s}: {r.get('verdict')} (sparse evidence)" for s, r in results.items()),
                 exit_code=code)


@_guard
def _npc_publish(args) -> int:
    root = _campaign(args)
    return _publish_selection(args, root, list(args.member or []))


@_guard
def _npc_preflight(args) -> int:
    from .publication_service import preflight

    root = _campaign(args)
    report = preflight(root, _plan(args, root), args.member or [])
    lines = [f"{path}: {reason}" for path, reason in sorted(report["issues"].items())]
    return _emit(args, report, "\n".join(lines) or "Selected NPCs are eligible for sign-off.",
                 exit_code=EXIT_OK if report["eligible"] else EXIT_STALE)


def _lineage_publish(args, root: Path) -> int:
    """``npc-publish --lineage-plan ID``: preview, then (with ``--preview-sha``) confirm a rename or retire."""
    from . import publication_lineage

    if args.plan or args.name or any((args.all_, args.authored_all, args.source, args.force)):
        raise DeltaRefusal("--lineage-plan publishes exactly one signed lineage plan; give no --plan, --name or "
                           "selection flags", EXIT_USAGE)
    if not args.preview_sha:
        pv = publication_lineage.preview_lineage(root, args.lineage_plan)
        destination = pv["destination"]
        new = pv["new"]
        what = (f"rename {pv['old']['slug']} -> {new['slug']}" if new else f"retire {pv['old']['slug']}")
        _emit(args, {**pv, "published": False},
              f"Preview {pv['preview_sha256']} to {what}"
              + (" (the old dossier was live-patched)" if pv["old"]["live_patched"] else "") + "\n"
              f"Destination {destination['endpoint']} {destination['branch_ref']} "
              f"(campaign {destination['campaign_id']})\n"
              f"Published baseline {pv['baseline']['revision']}\n"
              "Re-run with --preview-sha to confirm this exact change.")
        return EXIT_OK
    rec = publication_lineage.confirm_lineage(root, args.lineage_plan, args.preview_sha)
    return _emit_publication(args, {**rec, "plan_id": args.lineage_plan})


@_guard
def direct_publish(args, root: Path) -> int:
    if getattr(args, "lineage_plan", None):
        return _lineage_publish(args, root)
    if any((args.all_, args.authored_all, args.source, args.force, args.npc_root, args.out_root,
            args.summaries_dir, args.registry, args.canon, args.since is not None, args.until is not None)):
        if not args.plan and (args.all_ or args.authored_all):
            raise DeltaRefusal(
                "range publication requires both --since and --until (for an initial/local bulk build before "
                "designating a remote branch); for an incremental update use delta review handoff, then "
                "npc-publish --plan ID --name NAME.",
                EXIT_USAGE,
            )
        raise DeltaRefusal(
            "standalone publication requires a reviewed delta plan and explicit names. "
            "Use delta review handoff, then npc-publish --plan ID --name NAME."
        )
    if not args.plan:
        raise DeltaRefusal(
            "a reviewed delta plan is required. Use delta review handoff, then npc-publish --plan ID --name NAME.",
            EXIT_USAGE,
        )
    return _publish_selection(args, root, args.name or [], selection_flag="--name")


def _publish_selection(args, root: Path, members: list[str], *, selection_flag: str = "--member") -> int:
    plan = _plan(args, root)
    if not members:
        raise DeltaRefusal(f"no members selected; name each NPC with {selection_flag} (there is no 'all')", EXIT_USAGE)
    if not args.preview_sha:
        from .publication_service import PublicationPreflightError

        try:
            pv = npc_update.store_preview(root, plan, members)
        except PublicationPreflightError as exc:
            return _emit_publication(args, {
                **exc.report, "published": False, "publication_status": "stale",
                "reason": exc.message, "exit_code": exc.exit_code,
            })
        destination = pv["destination"]
        baseline = pv["baseline"]
        prefix = destination.get("campaign_prefix")
        directory = f"Campaign directory {prefix}\n" if prefix else ""
        _emit(args, {**pv, "published": False},
              f"Preview {pv['preview_sha256']} for {len(pv['members'])} member(s)\n"
              f"Destination {destination['endpoint']} {destination['branch_ref']} "
              f"(campaign {destination['campaign_id']})\n"
              f"{directory}"
              f"Published baseline {baseline['revision']}\n"
              "Re-run with --preview-sha to confirm this selection.")
        return EXIT_OK
    rec = npc_update.confirm_publication(root, plan, members, args.preview_sha)
    return _emit_publication(args, {"plan_id": plan.plan_id, **rec})


def _publication_lines(rec: dict) -> list[str]:
    lines = [f"NPC publication {rec.get('publication_status', 'status')}"]
    for key, label in (
        ("request_id", "Request"), ("remote_revision", "Remote revision"),
        ("receipt_refs", "Receipts"), ("intervening_receipt", "Intervening receipt"),
        ("affected_inputs", "Affected inputs"), ("message", "Details"),
        ("reason", "Reason"),
        ("error", "Error"),
    ):
        value = rec.get(key)
        if value:
            lines.append(f"{label} {value}")
    if rec.get("local_reconciliation_pending"):
        lines.append("Local reconciliation pending.")
    if rec.get("request_id") and (
        rec.get("publication_status") == "unconfirmed" or rec.get("local_reconciliation_pending")
    ):
        lines.append(f"Retry with `summary_native delta npc retry --request-id {rec['request_id']}`.")
    for member in rec.get("members") or ():
        reason = f" ({member['reason']})" if member.get("reason") else ""
        lines.append(f"{member['subject']}: {member['outcome']}{reason}")
    return lines


def _emit_publication(args, rec: dict) -> int:
    requests = rec.get("requests")
    if isinstance(requests, list):
        text = "\n\n".join("\n".join(_publication_lines(request)) for request in requests)
        text = text or "No NPC publication requests found."
    else:
        text = "\n".join(_publication_lines(rec))
    return _emit(args, rec, text, exit_code=int(rec.get("exit_code", EXIT_OK)))


@_guard
def _npc_destination(args) -> int:
    root = _campaign(args)
    if (args.remote is None) != (args.branch_ref is None):
        raise DeltaRefusal("provide both --remote and --branch-ref to designate a destination", EXIT_USAGE)
    lineage = None
    if getattr(args, "lineage_plan", None):
        from pipelines.summary_native import npc_lineage
        from .publication_remote import exempt_for

        lineage = npc_lineage.load_plan(root, args.lineage_plan)
    remote = (
        configure_destination(root, remote_alias=args.remote, branch_ref=args.branch_ref, lineage_plan=lineage)
        if args.remote is not None else PublicationRemote.load(root)
    )
    revision = remote.fetch_head()
    baseline = remote.baseline_at(revision, lineage_exempt=exempt_for(lineage) if lineage else None)
    designated = remote.designation_at(revision)
    destination = remote.destination
    directory = f"Campaign directory {destination.campaign_prefix}\n" if destination.campaign_prefix else ""
    next_action = None if designated else f"Commit {DESTINATION_REL} to the designated branch with Git before publishing."
    _emit(
        args,
        {"destination": destination.to_dict(), "baseline": {"revision": revision, "entries": baseline},
         "designated": designated, "config_path": DESTINATION_REL, "next_action": next_action},
        f"NPC publication destination {destination.endpoint} {destination.branch_ref} "
        f"(campaign {destination.campaign_id})\n"
        f"{directory}"
        f"Published baseline {revision} ({len(baseline)} NPCs)"
        + (f"\n{next_action}" if next_action else ""),
    )
    return EXIT_OK


@_guard
def _npc_status(args) -> int:
    return _emit_publication(args, npc_update.publication_status(
        _campaign(args), plan_id=args.plan, request_id=args.request_id,
    ))


@_guard
def _npc_retry(args) -> int:
    if not args.request_id:
        raise DeltaRefusal("--request-id ID is required", EXIT_USAGE)
    return _emit_publication(args, npc_update.retry_publication(_campaign(args), args.request_id))


DELTA_HANDLERS["npc draft"] = _npc_draft
DELTA_HANDLERS["npc verify"] = _npc_verify
DELTA_HANDLERS["npc publish"] = _npc_publish
DELTA_HANDLERS["npc destination"] = _npc_destination
DELTA_HANDLERS["npc status"] = _npc_status
DELTA_HANDLERS["npc retry"] = _npc_retry

DELTA_HANDLERS["npc preflight"] = _npc_preflight
