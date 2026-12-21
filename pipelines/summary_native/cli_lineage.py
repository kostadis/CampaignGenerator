"""``summary_native npc-lineage``: rename or retire a published NPC dossier (spec 050).

plan rename|retire -> review -> sign -> publish (local) | npc-publish --lineage-plan (remote) -> status.
No model call anywhere: this is publication bookkeeping.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

from pipelines.summary_native import npc_lineage, npc_lineage_apply, npc_publish
from pipelines.summary_native.authority import AuthorityError
from pipelines.summary_native.review.store import ReviewStoreError
from pipelines.summary_native.delta.errors import EXIT_OK, EXIT_REFUSAL, EXIT_USAGE, DeltaRefusal
from pipelines.summary_native.npc_lineage import LineageRefusal


def add_parser(sub: argparse._SubParsersAction) -> None:
    lineage = sub.add_parser("npc-lineage", help="rename or retire a published NPC dossier, keeping its lineage")
    leaves = lineage.add_subparsers(dest="lineage_command", required=True)

    def shared(p: argparse.ArgumentParser, *, plan: bool = False) -> argparse.ArgumentParser:
        p.add_argument("--campaign-dir", default=None, metavar="DIR", help="campaign root (default: cwd)")
        p.add_argument("--json", action="store_true", help="emit machine-readable output on stdout")
        if plan:
            p.add_argument("--plan", required=True, metavar="PLAN_ID")
        return p

    plan = leaves.add_parser("plan", help="build a reviewable plan (writes only the plan file)")
    kinds = plan.add_subparsers(dest="lineage_kind", required=True)
    rename = shared(kinds.add_parser("rename", help="publish a signed draft under a new slug and retire the old slug"))
    rename.add_argument("--old", required=True, metavar="SLUG", help="the published slug to retire")
    rename.add_argument("--name", required=True, metavar="NAME", help="the new canonical name")
    rename.add_argument("--since", type=int, required=True, metavar="N")
    rename.add_argument("--until", type=int, required=True, metavar="M")
    rename.add_argument("--npc-root", default=None, metavar="DIR", help="NPC root (default docs/npcs/summary_native)")
    rename.add_argument("--reason", default=None, metavar="TEXT")
    retire = shared(kinds.add_parser("retire", help="remove a published dossier with no successor"))
    retire.add_argument("--old", required=True, metavar="SLUG")
    retire.add_argument("--reason", default=None, metavar="TEXT", help="the GM's stated reason (required)")
    shared(leaves.add_parser("review", help="create the review carrying the GM sign-off item"), plan=True)
    sign = shared(leaves.add_parser("sign", help="record the GM's sign-off on this exact plan"), plan=True)
    sign.add_argument("--reviewer", default="GM", metavar="NAME")
    shared(leaves.add_parser("show", help="print the plan and its current checks (no writes)"), plan=True)
    shared(leaves.add_parser("publish", help="apply a signed plan to this campaign (no destination configured)"), plan=True)
    status = shared(leaves.add_parser("status", help="print a slug's lineage chain from the publish log"))
    status.add_argument("--slug", default=None, metavar="SLUG")


def _emit(args, record: dict, text: str) -> None:
    print(json.dumps(record, indent=2, sort_keys=True, ensure_ascii=False) if args.json else text)


def _summary(plan: npc_lineage.LineagePlan) -> str:
    old = plan.old
    what = (f"rename {plan.old_slug} -> {plan.new_slug} ({plan.new['name']})" if plan.new
            else f"retire {plan.old_slug} ({plan.reason})")
    return (f"Plan {plan.plan_id}: {what}\n"
            f"Old dossier file sha256 {old['file_sha256']}"
            + ("\nThe old dossier was LIVE-PATCHED after publication; this plan records those exact bytes." if old["live_patched"] else ""))


def _plan(root: Path, args) -> int:
    if args.lineage_kind == "rename":
        npc_root = Path(args.npc_root) if args.npc_root else Path(npc_lineage.NPC_ROOT_REL)
        npc_root = npc_root if npc_root.is_absolute() else root / npc_root
        range_dir = npc_root / f"ch{args.since:03d}-{args.until:03d}"
        plan = npc_lineage.build_rename_plan(root, args.old, args.name, range_dir, reason=args.reason)
    else:
        plan = npc_lineage.build_retire_plan(root, args.old, args.reason)
    path = npc_lineage.write_plan(root, plan)
    _emit(args, {**plan.record(), "plan_path": path.relative_to(root).as_posix()},
          _summary(plan) + f"\nNext: summary_native npc-lineage review --plan {plan.plan_id}")
    return EXIT_OK


def _review(root: Path, args) -> int:
    from pipelines.summary_native.review.lineage import create_lineage_review

    plan = npc_lineage.load_plan(root, args.plan)
    created = create_lineage_review(root, plan.plan_id)
    _emit(args, created, f"Review {created['review_id']} created for plan {plan.plan_id}; item {created['item_id']}.\n"
          f"Sign it with: summary_native npc-lineage sign --plan {plan.plan_id}")
    return EXIT_OK


def _sign(root: Path, args) -> int:
    from pipelines.summary_native.review.lineage import sign_lineage
    plan = npc_lineage.load_plan(root, args.plan)
    try:
        result = sign_lineage(root, f"npc-lineage-{plan.plan_id}", item_id=f"npc-lineage-{plan.plan_id}",
                              plan_sha256=npc_lineage.plan_sha256(plan), reviewer=args.reviewer)
    except ReviewStoreError as exc:
        raise DeltaRefusal(str(exc)) from exc
    _emit(args, {"plan_id": plan.plan_id, "signed": True, **result}, f"Signed plan {plan.plan_id}.")
    return EXIT_OK


def _checks(root: Path, plan: npc_lineage.LineagePlan) -> dict:
    out: dict = {}
    for name, call in (
        ("bytes_and_log", lambda: npc_lineage.validate(plan, npc_lineage.disk_reader(root))),
        ("lineage_signoff", lambda: npc_lineage.require_signoff(root, plan)),
        ("draft_signoff", lambda: npc_lineage.successor_item(root, plan) if plan.new else None),
    ):
        try:
            call()
            out[name] = "ok"
        except LineageRefusal as exc:
            out[name] = str(exc)
    out["destination_configured"] = npc_lineage_apply.destination_configured(root)
    return out


def _show(root: Path, args) -> int:
    plan = npc_lineage.load_plan(root, args.plan)
    checks = _checks(root, plan)
    log = npc_lineage.parse_log(npc_lineage.disk_reader(root))
    old_entry = log.get(plan.old_slug)
    lineage_preview = npc_lineage.chain(old_entry) if old_entry else []
    diff, diff_error = npc_lineage.plan_diff(root, plan)
    lines = [_summary(plan), *(f"{name}: {value}" for name, value in checks.items())]
    _emit(args, {
        **plan.record(),
        "checks": checks,
        "plan_sha256": npc_lineage.plan_sha256(plan),
        "lineage_preview": lineage_preview,
        "diff": diff,
        "diff_error": diff_error,
    }, "\n".join(lines))
    return EXIT_OK


def _publish(root: Path, args) -> int:
    out = npc_lineage_apply.apply_local(root, args.plan)
    note = "already applied; nothing changed" if out.get("already_applied") else "applied"
    retired = out["retired"]
    succ = out.get("successor")
    _emit(args, out, f"Plan {out['plan_id']} {note}: retired {retired['slug']}"
          + (f", published {succ['slug']}" if succ else f" ({retired['reason']})"))
    return EXIT_OK


def _published_slugs(root: Path, log: dict[str, dict]) -> list[dict]:
    read = npc_lineage.disk_reader(root)
    out: list[dict] = []
    for slug in sorted(log):
        entry = log[slug]
        raw = read(npc_lineage.npc_path(slug))
        if raw is None:
            live_patched: bool | None = None
        else:
            try:
                facts = npc_lineage._old_target_facts(read, slug, entry)
                live_patched = (
                    facts["body_sha256"] != entry.get("published_sha256")
                    or facts["header_sha256"] != entry.get("published_sha256")
                )
            except npc_lineage.LineageRefusal:
                live_patched = None
        out.append({
            "slug": slug,
            "range": entry.get("range"),
            "run": entry.get("run"),
            "live_patched": live_patched,
            "has_predecessor": bool(entry.get("supersedes")),
            **({"correction_head": entry["correction_head"]} if entry.get("correction_head") else {}),
        })
    return out


def _correction_history(root: Path, entries: list[dict]) -> list[dict]:
    from pipelines.summary_native.review.store import _reject_symlinks

    result = []
    seen: set[str] = set()
    for entry in entries:
        path = entry.get("correction_head")
        while isinstance(path, str) and path not in seen and re.fullmatch(
            r"docs/npcs/summary_native/corrections/receipts/[0-9a-f]{64}/[a-z0-9_-]+/receipt\.json", path,
        ):
            seen.add(path)
            try:
                receipt = json.loads(_reject_symlinks(root, root / path).read_text(encoding="utf-8"))
            except (OSError, ValueError):
                break
            if (not isinstance(receipt, dict) or receipt.get("kind") != "correction"
                    or receipt.get("slug") != Path(path).parent.name
                    or not isinstance(receipt.get("cause"), dict)
                    or not isinstance(receipt.get("previous"), dict)):
                break
            previous = receipt["previous"]
            result.append({"slug": receipt["slug"], "cause": receipt["cause"], "receipt": path,
                           "prior_published_sha256": previous.get("published_sha256")})
            path = previous.get("correction_head")
    return result


def _status(root: Path, args) -> int:
    log = npc_lineage.parse_log(npc_lineage.disk_reader(root))
    receipts_dir = root / npc_lineage.RECEIPTS_REL
    all_retired = []
    for path in sorted(receipts_dir.glob("*.json")) if receipts_dir.is_dir() else []:
        try:
            r = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if r.get("successor") is None and r.get("retired"):
            all_retired.append({"plan_id": r.get("plan_id"), **{k: r["retired"].get(k) for k in ("slug", "reason", "run", "range")}})

    if args.slug:
        target = args.slug
        rows = {}
        if target in log:
            rows[target] = npc_lineage.chain(log[target])
        for slug, entry in sorted(log.items()):
            if slug in rows:
                continue
            ch = npc_lineage.chain(entry)
            if any(c.get("slug") == target for c in ch):
                rows[slug] = ch
        retired = [r for r in all_retired if r.get("slug") == target]
        if not rows and not retired:
            raise DeltaRefusal(f"{npc_lineage.NOT_PUBLISHED}: {target!r} is not in the publish log")
    else:
        slugs = sorted(s for s, e in log.items() if e.get("supersedes"))
        rows = {slug: npc_lineage.chain(log[slug]) for slug in slugs}
        retired = all_retired

    entries = ([log[slug] for slug in rows] if args.slug else list(log.values()))
    corrections = _correction_history(root, entries + [node for entry in entries for node in npc_lineage.chain(entry)])
    lines = [f"{slug}: " + (" <- ".join(c["slug"] for c in chain) or "no predecessor") for slug, chain in rows.items()]
    lines += [f"retired {r['slug']} ({r['reason']}) by plan {r['plan_id']}" for r in retired]
    lines += [f"corrected {row['slug']} ({row['cause'].get('reference', '')})" for row in corrections]
    _emit(args, {
        "lineage": rows,
        "corrections": corrections,
        "retired": retired,
        "published_slugs": _published_slugs(root, log),
        "plans": npc_lineage.list_plans(root),
        "destination_configured": npc_lineage_apply.destination_configured(root),
    }, "\n".join(lines) or "No lineage recorded.")
    return EXIT_OK


_LEAVES = {"plan": _plan, "review": _review, "sign": _sign, "show": _show, "publish": _publish, "status": _status}


def run(args: argparse.Namespace) -> int:
    root = Path(args.campaign_dir) if args.campaign_dir else Path.cwd()
    try:
        return _LEAVES[args.lineage_command](root.resolve(), args)
    except DeltaRefusal as exc:  # LineageRefusal is one
        if args.json:
            print(json.dumps({"error": exc.message, "exit_code": exc.exit_code}))
        print(f"Error: {exc.message}", file=sys.stderr)
        return exc.exit_code
    except (npc_publish.PublishRefusal, AuthorityError, ReviewStoreError) as exc:
        if args.json:
            print(json.dumps({"error": str(exc), "exit_code": EXIT_REFUSAL}))
        print(f"Error: {exc}", file=sys.stderr)
        return EXIT_REFUSAL
