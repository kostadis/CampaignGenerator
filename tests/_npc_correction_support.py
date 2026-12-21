"""Disposable, signed dossier corrections against a real bare publication remote."""
import hashlib
import json

from pipelines.summary_native import npc_compose, npc_publish
from pipelines.summary_native.authority import AuthorityLedger
from pipelines.summary_native.authority_apply import initialize_ledger
from pipelines.summary_native.cli import main
from pipelines.summary_native.delta.publication_remote import DESTINATION_REL, configure_destination
from pipelines.summary_native.review.store import read_snapshot
from tests.test_npc_lineage_remote import BRANCH, git
from tests.test_summary_native_npc_publish import World, _sign


class CorrectionWorld(World):
    def __init__(self, tmp_path, capsys):
        super().__init__(tmp_path)
        self.bare = tmp_path / "published.git"
        self.members = []
        self.approvals = []
        names = ("Harper Seat", "Adrian", "Cullen Sharpe")
        originals = {}
        for name in (*names, "Jimjar"):
            stem = self.npc(name, secrets="")
            draft = self.rd / "draft" / f"{stem}.md"
            originals[name] = draft.read_text().splitlines()[0] + (
                f"\n---\nsubject: {name}\n---\n\n## History with the Party\n\n"
                "- Knew the Seat. [ch 002 / entry]\n"
            )
            draft.write_text(originals[name])
            self.compose(name, draft)
        self.pub(names=(*names, "Jimjar"))
        initialize_ledger(self.root, AuthorityLedger(version=2, campaign="correction-fixture", revision=1), actor="test")
        assert main(["review", "init", "--campaign-dir", str(self.root), "--json"]) == 0
        capsys.readouterr()
        summary = self.root / "docs/summaries/002-prior.md"
        summary.parent.mkdir(parents=True, exist_ok=True)
        summary.write_text("# Chapter 2\n")
        self.summary = self.rel(summary)
        for chapter, name in zip((61, 62, 63), names):
            slug = name.lower().replace(" ", "-")
            stem = f"npc_{slug}"
            rd = self.rd.with_name(f"ch002-{chapter:03}")
            draft = rd / "draft" / f"{stem}.md"
            draft.parent.mkdir(parents=True)
            draft.write_text(originals[name].replace("the Seat", "the Harper Seat").replace("ch002-070", rd.name))
            self.compose(name, draft)
            draft.with_suffix(".verify.md").write_text("**Verdict: pass**\n")
            evidence = rd / "evidence" / draft.name
            evidence.parent.mkdir()
            evidence.write_text(f"---\nsubject: {name}\nglobal: false\n---\n\n# NPC — {name}\n\n"
                                f"## Chapter 002\n\n### Entry — {name}\n\nKnew the Harper Seat.\n")
            self.approvals.append(self.sign_draft(capsys, name, draft, evidence))
            self.members.append(f"{slug}={self.rel(draft)}")
        git(self.root, "init", "--quiet", "-b", "published")
        git(self.root, "config", "user.name", "Fixture")
        git(self.root, "config", "user.email", "fixture@example.test")
        git(self.root, "add", ".")
        git(self.root, "commit", "-qm", "Baseline")
        git(self.root, "clone", "--quiet", "--bare", str(self.root), str(self.bare))
        git(self.root, "remote", "add", "origin", str(self.bare))
        configure_destination(self.root, remote_alias="origin", branch_ref=BRANCH)
        git(self.root, "add", DESTINATION_REL)
        git(self.root, "commit", "-qm", "Designate destination")
        git(self.root, "push", "-q", "origin", f"HEAD:{BRANCH}")
        self.baseline = self.head()

    def sign_draft(self, capsys, name, draft, evidence):
        selection = self.root / "selection.json"
        selection.write_text(json.dumps({"dossiers": [{
            "id": name.lower().replace(" ", "-"), "npc": name, "draft_path": self.rel(draft),
            "evidence_path": self.rel(evidence), "summary_paths": [self.summary],
        }]}))
        assert main(["review", "create", "--kind", "npc_verification", "--selection", str(selection),
                     "--campaign-dir", str(self.root), "--json"]) == 0, capsys.readouterr().out
        review_id = json.loads(capsys.readouterr().out)["data"]["review_id"]
        _, _, items = read_snapshot(self.root, review_id)
        item = next(item for item in items if item.proposed_action.action == "signoff_npc_draft")
        result, payload = _sign(self, capsys, review_id, item, hashlib.sha256(draft.read_bytes()).hexdigest())
        assert result == 0, payload
        return review_id

    def compose(self, name, draft):
        npc_compose.compose_gm(
            draft, npc_compose.authored_path_for(self.root, name),
            draft.parent.parent / "gm" / draft.name, name,
        )

    def rel(self, path):
        return path.relative_to(self.root).as_posix()

    def head(self):
        return git(self.bare, "rev-parse", BRANCH)
