"""Inputs and approved artifacts for corrections to existing native dossiers."""
from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, replace
from pathlib import Path, PurePosixPath

from pipelines.summary_native import npc_authored, npc_check, npc_compose, npc_publish, npc_slug, schema
from pipelines.summary_native.delta import npc_baseline, npc_update
from pipelines.summary_native.delta.errors import DeltaRefusal
from pipelines.summary_native.review import custody
from pipelines.summary_native.review.store import _reject_symlinks

ROOT = f"{schema.NPCS_DIR}/summary_native"
CORRECTIONS = f"{ROOT}/corrections"
_SHA = re.compile(r"[0-9a-f]{64}")


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def require_sha(value: str) -> str:
    if not _SHA.fullmatch(value):
        raise DeltaRefusal("expected a full preview digest")
    return value


@dataclass(frozen=True)
class Member:
    slug: str
    draft: str


def selection(values) -> tuple[Member, ...]:
    members = {}
    for value in values:
        slug, sep, draft = value.partition("=")
        path = PurePosixPath(draft)
        parts = path.parts
        if (not sep or not re.fullmatch(r"[a-z0-9][a-z0-9_-]*", slug)
                or len(parts) != 6 or parts[:3] != tuple(ROOT.split("/"))
                or parts[4] != "draft" or not npc_baseline.horizon_of(parts[3])
                or path.as_posix() != draft or path.suffix != ".md" or any(c in draft for c in "\\\n\r\0")):
            raise DeltaRefusal("each member must be SLUG=managed campaign-relative native draft path")
        if slug in members:
            raise DeltaRefusal(f"{slug}: duplicate correction choice")
        members[slug] = Member(slug, draft)
    if not members:
        raise DeltaRefusal("select at least one correction member")
    return tuple(members[slug] for slug in sorted(members))


def load_file(root: Path, relative: str) -> bytes:
    path = _reject_symlinks(root, root / relative)
    return path.read_bytes()


def _history(text: str) -> tuple:
    """Event inventory in existing dossier history order, independent of its wording."""
    rows = []
    for heading, section in npc_update.split_sections(text):
        if heading != "## History with the Party":
            continue
        for block in npc_update._blocks(section, per_bullet=True):
            if not re.match(r"^\s*(?:[-*+] |\d+\. )", block):
                continue
            refs = tuple(ref for line in block.splitlines() for _, ref in npc_check.citation_parts(line))
            manual = "[GM]" in block or bool(schema.MANUAL_CITATION_RE.search(block))
            if not refs and not manual:
                raise DeltaRefusal("history event has no stable citation")
            rows.append((refs, manual))
    return tuple(rows)


@dataclass(frozen=True)
class Prepared:
    member: Member
    previous: dict
    target: str
    old: bytes
    rendered: bytes
    entry: dict
    approval: dict
    artifacts: dict[str, bytes]

    def facts(self) -> dict:
        return {"slug": self.member.slug, "draft": self.member.draft,
                "previous": self.previous, "target": self.target,
                "old_sha256": sha(self.old), "published_sha256": sha(self.rendered),
                "approval": self.approval,
                "artifacts": {key: sha(data) for key, data in sorted(self.artifacts.items())}}


def prepare_member(root, member, log, read_target, probe, retired) -> Prepared:
    slug = member.slug
    previous = log.get(slug)
    target = f"{schema.NPCS_DIR}/{slug}.md"
    if not previous or previous.get("source") != npc_publish.SOURCE_SN or slug in retired:
        raise DeltaRefusal("baseline: member does not have a current native publication")
    if (root / schema.AUTHORED_DIR / f"{slug}.md").exists() or read_target(f"{schema.AUTHORED_DIR}/{slug}.md") is not None:
        raise DeltaRefusal("baseline: a manually authored dossier owns this member")
    old = read_target(target)
    draft = load_file(root, member.draft)
    stem = Path(member.draft).stem
    range_dir = Path(member.draft).parent.parent
    header = npc_publish._DRAFT_HEADER_RE.match(draft.decode())
    old_header = old.decode().split("\n", 1)[0] if old else ""
    if not header or not old_header:
        raise DeltaRefusal("draft or published dossier header is missing")
    subject = header.group("npc").strip()
    if (npc_slug.slug_for(subject) != slug or f" | npc: {subject} | " not in old_header
            or header.group("range") != range_dir.name):
        raise DeltaRefusal("draft: subject or draft range does not match the published member")

    evidence_path = (range_dir / "evidence" / f"{stem}.md").as_posix()
    composition_path = (range_dir / "gm" / f"{stem}.md").as_posix()
    verification_path = (range_dir / "draft" / f"{stem}.verify.md").as_posix()
    artifacts = {"draft": draft, "evidence": load_file(root, evidence_path),
                 "composition": load_file(root, composition_path),
                 "verification": load_file(root, verification_path)}
    authored = npc_compose.authored_path_for(root, subject)
    authored_rel = authored.relative_to(root).as_posix()
    authored_bytes = load_file(root, authored_rel) if authored.exists() else None
    if read_target(authored_rel) != authored_bytes:
        raise DeltaRefusal("composition: authored inputs differ from the designated branch")
    expected = npc_compose.compose_text(
        subject, draft.decode(), npc_authored.load_secrets(authored, subject), authored_bytes,
    ).encode()
    if expected != artifacts["composition"]:
        raise DeltaRefusal("composition: retained GM composition does not match the exact selected draft")
    verdict = npc_publish._VERDICT_RE.search(artifacts["verification"].decode())
    if not verdict or verdict.group(1) != "pass":
        raise DeltaRefusal("verification: selected draft has no current passing verdict")

    approval = {}
    scoped_approval = False

    def accept(manifest, generation, items, item, event):
        nonlocal scoped_approval
        details = item.proposed_action.details
        if str(manifest.campaign_id) != probe.remote.destination.campaign_id or details.get("npc") != subject:
            return False
        # Destination-bound approvals have different scope. A matching native
        # content approval can still be used if one exists.
        if details.get("publication_sha256") is not None:
            scoped_approval = True
            return False
        if ("composition_sha256" in details
                and (details["composition_sha256"] != sha(expected)
                     or details.get("composition_path") != composition_path)):
            return False
        dependency = custody.dependency_sets(manifest.kind, generation, items, [item.item_id], probe)[item.item_id]
        sources = [source for source in generation.sources if source.source_id in dependency.source_ids]
        if not any(source.path == evidence_path and source.sha256 == sha(artifacts["evidence"]) for source in sources):
            return False
        approval.update(review_id=manifest.review_id, generation=generation.generation,
                        custody_digest=generation.custody_digest, review_digest=item.review_digest,
                        item_id=item.item_id, item_revision=item.revision,
                        event_id=event["event_id"], chapters=probe.chapter_bindings(sources))
        return True

    signoff = npc_publish.signoff_freshness(root, root / member.draft, sha(draft), probe=probe, accept_review=accept)
    if not signoff:
        if signoff.changed:
            paths = ", ".join(path for path, _ in signoff.changed)
            raise DeltaRefusal(f"custody: stale or missing proof for {paths}; check the source and prepare custody")
        if scoped_approval:
            raise DeltaRefusal("approval: the existing sign-off is scoped to a chapter-delta publication; "
                               "use a native content sign-off for this exact draft")
        raise DeltaRefusal("approval: a current native exact-draft sign-off is required")
    item = npc_publish.PublishItem(name=subject, slug=slug, target=root / target)
    npc_publish._plan_summary_native(
        root, root / range_dir, stem, subject, item, lambda path, digest: digest == sha(draft),
    )
    if item.refusal or item.facts is None or item.body is None:
        raise DeltaRefusal(item.refusal or "draft: cannot build the approved publication")
    if item.body != npc_publish.rewrite_manual_citations(expected.decode().split("\n", 1)[1]):
        raise DeltaRefusal("composition changed during preflight")
    if _history(old.decode()) != _history(item.body):
        raise DeltaRefusal("history: correction changes the membership or order of published events")
    facts = replace(item.facts, range=previous["range"])
    rendered = npc_publish.render_published(item.source, item.body, facts).encode()
    entry = dict(previous, published_sha256=npc_publish.sha256_text(item.body), run=facts.run)
    return Prepared(member, previous, target, old, rendered, entry, approval, artifacts)
