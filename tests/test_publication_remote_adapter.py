"""Exercise publication plumbing against local bare repositories."""

import hashlib
import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest


def git(where, *args):
    return subprocess.check_output(["git", "-C", str(where), *args], stderr=subprocess.PIPE)


@pytest.fixture
def repo(tmp_path):
    remote = tmp_path / "authority.git"
    root = tmp_path / "campaign"
    git(tmp_path, "init", "--bare", "--initial-branch=main", str(remote))
    git(tmp_path, "clone", str(remote), str(root))
    git(root, "config", "user.name", "GM")
    git(root, "config", "user.email", "gm@example.invalid")
    _seed_campaign(root)
    git(root, "add", ".")
    git(root, "commit", "-m", "Published baseline")
    git(root, "push", "origin", "HEAD:refs/heads/main")
    return root, remote


def _seed_campaign(root, slug="keeper"):
    body = "Published dossier\n"
    digest = hashlib.sha256(body.encode()).hexdigest()
    paths = {
        "docs/reviews/campaign.json": json.dumps({
            "version": 1,
            "campaign_id": "4010342d-46ff-4695-a6c8-32644752c406",
            "canonical_root": str(root),
        }),
        "docs/npcs/summary_native/publish_log.json": json.dumps({
            slug: {"source": "summary_native", "published_sha256": digest},
        }),
        f"docs/npcs/{slug}.md": f"<!-- published by summary_native npc-publish | published sha256: {digest} -->\n{body}",
        "unrelated.txt": "Remote copy\n",
    }
    for path, content in paths.items():
        target = root / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content)


def setup(root):
    from pipelines.summary_native.delta.publication_remote import DESTINATION_REL, configure_destination

    adapter = configure_destination(root, remote_alias="origin", branch_ref="refs/heads/main")
    assert not adapter.designation_at(adapter.fetch_head())
    git(root, "add", DESTINATION_REL)
    git(root, "commit", "-m", "Designate NPC publication branch")
    git(root, "push", "origin", "HEAD:refs/heads/main")
    adapter.verify_designation_at(adapter.fetch_head())
    return adapter


def test_isolated_candidate_and_conditional_push(repo):
    from pipelines.summary_native.delta.publication_remote import PushRejected

    root, remote = repo
    adapter = setup(root)
    head = adapter.fetch_head()
    (root / "unrelated.txt").write_text("Local staged copy\n")
    git(root, "add", "unrelated.txt")
    index_before = git(root, "ls-files", "--stage")
    path = "docs/npcs/keeper.md"
    first = adapter.create_candidate(head, {path: b"First\r\n"}, allowed_paths={path}, message="First")
    second = adapter.create_candidate(head, {path: b"Second\n"}, allowed_paths={path}, message="Second")
    adapter.push_candidate(head, first)
    with pytest.raises(PushRejected):
        adapter.push_candidate(head, second)
    assert adapter.fetch_head() == first
    assert git(remote, "rev-parse", f"{first}^").decode().strip() == head
    assert adapter.read_at(first, path) == b"First\r\n"
    assert adapter.read_at(first, "unrelated.txt") == b"Remote copy\n"
    assert git(root, "ls-files", "--stage") == index_before
    assert git(root, "rev-parse", "HEAD").decode().strip() == head


def test_refuses_divergent_push_url(repo, tmp_path):
    from pipelines.summary_native.delta.publication_remote import PublicationRemoteError

    root, _ = repo
    git(root, "remote", "set-url", "--push", "origin", str(tmp_path / "other"))
    with pytest.raises(PublicationRemoteError, match="fetch and push"):
        setup(root)


def test_local_designation_cannot_publish_before_remote_adoption(repo):
    from pipelines.summary_native.delta.publication_remote import PublicationRemoteError, configure_destination

    root, _ = repo
    adapter = configure_destination(root, remote_alias="origin", branch_ref="refs/heads/main")
    assert "campaign_prefix" not in adapter.destination.record()
    head = adapter.fetch_head()
    path = "unrelated.txt"
    candidate = adapter.create_candidate(head, {path: b"Unwanted publication\n"}, allowed_paths={path}, message="Try")
    with pytest.raises(PublicationRemoteError, match="commit .* before publishing"):
        adapter.push_candidate(head, candidate)
    assert adapter.fetch_head() == head


def test_remote_policy_rejection(repo):
    from pipelines.summary_native.delta.publication_remote import PushRejected

    root, remote = repo
    adapter = setup(root)
    head = adapter.fetch_head()
    hook = remote / "hooks" / "pre-receive"
    hook.write_text("#!/bin/sh\nexit 1\n")
    hook.chmod(0o755)
    path = "docs/npcs/keeper.md"
    candidate = adapter.create_candidate(head, {path: b"New\n"}, allowed_paths={path}, message="New")
    with pytest.raises(PushRejected):
        adapter.push_candidate(head, candidate)
    assert adapter.fetch_head() == head


def test_remote_read_rejects_symlink(repo):
    from pipelines.summary_native.delta.publication_remote import PublicationRemoteError

    root, _ = repo
    adapter = setup(root)
    os.symlink("unrelated.txt", root / "link")
    git(root, "add", "link")
    git(root, "commit", "-m", "Add symlink")
    git(root, "push", "origin", "HEAD:refs/heads/main")
    head = adapter.fetch_head()
    assert adapter.read_at(head, "absent") is None
    with pytest.raises(PublicationRemoteError, match="regular"):
        adapter.read_at(head, "link")
    with pytest.raises(PublicationRemoteError, match="crosses a non-directory"):
        adapter.read_at(head, "link/other.md")


def test_standalone_checkout_can_be_reached_by_symlink(repo, tmp_path):
    from pipelines.summary_native.delta.publication_remote import PublicationRemote

    root, _ = repo
    destination = setup(root).destination
    alias = tmp_path / "alternate-campaign-path"
    alias.symlink_to(root, target_is_directory=True)
    assert PublicationRemote.load(alias).destination == destination


def test_sparse_monorepo_publication_preserves_other_campaigns(tmp_path):
    from pipelines.summary_native.delta.publication_remote import PublicationRemote, journal_git_dir

    bare = tmp_path / "authority.git"
    seed = tmp_path / "seed"
    git(tmp_path, "init", "--initial-branch=main", str(seed))
    git(seed, "config", "user.name", "GM")
    git(seed, "config", "user.email", "gm@example.invalid")
    prefix = "campaigns/Featured"
    path = "docs/npcs/baron-eisglaze-drüf.md"
    _seed_campaign(seed / prefix, "baron-eisglaze-drüf")
    _seed_campaign(seed / "campaigns/Other")
    git(seed, "add", ".")
    git(seed, "commit", "-m", "Seed campaigns")
    git(seed, "clone", "--bare", str(seed), str(bare))

    def sparse_clone(name):
        clone = tmp_path / name
        git(tmp_path, "clone", "--sparse", bare.as_uri(), str(clone))
        git(clone, "sparse-checkout", "set", "--sparse-index", prefix)
        git(clone, "config", "user.name", "GM")
        git(clone, "config", "user.email", "gm@example.invalid")
        assert not (clone / "campaigns/Other").exists()
        return clone

    first = sparse_clone("first")
    git(first, "remote", "set-url", "origin", "../authority.git")
    first_adapter = setup(first / prefix)
    second = sparse_clone("second")
    git(second, "remote", "set-url", "origin", "../authority.git")
    adapter = PublicationRemote.load(second / prefix)
    head = adapter.fetch_head()
    assert adapter.destination.campaign_prefix == prefix
    assert first_adapter.destination == adapter.destination
    assert journal_git_dir(second / prefix) == second / ".git"
    assert set(adapter.baseline_at(head)) == {"baron-eisglaze-drüf"}
    assert path in adapter.list_paths(head, "docs/npcs")
    (second / prefix / path).write_bytes(b"Staged edit\n")
    git(second, "add", f"{prefix}/{path}")
    index_before = git(second, "ls-files", "--sparse", "--stage")
    assert adapter.staged_paths([path]) == {path}
    candidate = adapter.create_candidate(head, {path: b"New reviewed bytes\n"}, allowed_paths={path}, message="Update")
    adapter.push_candidate(head, candidate)
    assert first_adapter.fetch_head() == candidate
    assert adapter.read_at(candidate, path) == b"New reviewed bytes\n"
    assert git(second, "ls-files", "--sparse", "--stage") == index_before
    assert git(bare, "rev-parse", f"{candidate}:campaigns/Other") == git(bare, "rev-parse", f"{head}:campaigns/Other")


def test_monorepo_refuses_cross_campaign_paths_and_outside_commit(repo):
    from pipelines.summary_native.delta.publication_remote import PublicationRemote, PublicationRemoteError

    root, _ = repo
    prefix = "campaigns/Featured"
    nested = root / prefix
    _seed_campaign(nested)
    git(root, "add", ".")
    git(root, "commit", "-m", "Add a nested campaign")
    git(root, "push", "origin", "HEAD:refs/heads/main")
    adapter = setup(nested)
    head = adapter.fetch_head()
    (root / "unrelated.txt").write_bytes(b"Outside campaign\n")
    git(root, "add", "unrelated.txt")
    git(root, "commit", "-m", "Change content outside campaign")
    other = git(root, "rev-parse", "HEAD").decode().strip()
    with pytest.raises(PublicationRemoteError, match="outside the campaign"):
        adapter.push_candidate(head, other)
    with pytest.raises(PublicationRemoteError, match="safe relative"):
        adapter.read_at(head, "../../unrelated.txt")
    with pytest.raises(PublicationRemoteError, match="safe relative"):
        adapter.create_candidate(head, {"../../unrelated.txt": b"Bad"}, allowed_paths={"../../unrelated.txt"}, message="Bad")
    alias = root / "campaigns/Alias"
    alias.symlink_to(Path("Featured"), target_is_directory=True)
    with pytest.raises(PublicationRemoteError, match="symbolic link"):
        PublicationRemote.load(alias)

    relocated = root / "campaigns/Relocated"
    shutil.copytree(nested, relocated)
    with pytest.raises(PublicationRemoteError, match="campaign path"):
        PublicationRemote.load(relocated)
