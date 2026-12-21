"""Git transport for exact, reviewed NPC publication."""

from __future__ import annotations

import hashlib
import json
import os
import re
import stat
import subprocess
import tempfile
import uuid
from collections.abc import Callable, Collection, Iterable, Mapping
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from urllib.parse import urlsplit, urlunsplit

from pipelines.summary_native import npc_publish

from .errors import DeltaRefusal, EXIT_REFUSAL, EXIT_STALE

DESTINATION_REL = "config/summary-native-publication.json"
IDENTITY_REL = "docs/reviews/campaign.json"
PUBLISH_LOG_REL = "docs/npcs/summary_native/publish_log.json"
_OID = re.compile(r"(?:[0-9a-f]{40}|[0-9a-f]{64})")
_SHA256 = re.compile(r"[0-9a-f]{64}")
_ALIAS = re.compile(r"[A-Za-z0-9][A-Za-z0-9._/-]*")
_REGULAR_MODES = {b"100644", b"100755"}
_FULL_INDEX = ("-c", "core.sparseCheckout=false", "-c", "index.sparse=false")
_GIT_CONTEXT = {
    "GIT_DIR", "GIT_WORK_TREE", "GIT_COMMON_DIR", "GIT_INDEX_FILE", "GIT_OBJECT_DIRECTORY",
    "GIT_ALTERNATE_OBJECT_DIRECTORIES", "GIT_NAMESPACE", "GIT_PREFIX", "GIT_SHALLOW_FILE",
}


@dataclass(frozen=True)
class LineageExempt:
    """The one published slug a signed lineage plan may retire while its bytes differ from the log.

    It is accepted only when the old file's whole-file digest and its log entry are exactly what the plan
    recorded; any other slug, or any other bytes, is still a broken baseline.
    """

    slug: str
    file_sha256: str
    log_entry: dict


class PublicationRemoteError(DeltaRefusal):
    """The destination could not be validated or a Git operation could not be confirmed."""


class PushRejected(PublicationRemoteError):
    """Git explicitly rejected the requested ref update."""

    def __init__(self, reason: str) -> None:
        super().__init__(f"publication push rejected ({reason})",
                         EXIT_STALE if reason == "stale" else EXIT_REFUSAL)
        self.reason = reason


def _git(
    root: Path,
    *args: str,
    input_bytes: bytes | None = None,
    extra_env: Mapping[str, str] | None = None,
    check: bool = True,
) -> subprocess.CompletedProcess[bytes]:
    env = {key: value for key, value in os.environ.items() if key not in _GIT_CONTEXT}
    env.update({
        "GIT_NO_REPLACE_OBJECTS": "1", "GIT_LITERAL_PATHSPECS": "1",
        "GIT_TERMINAL_PROMPT": "0", "LC_ALL": "C",
    })
    env.update(extra_env or {})
    try:
        result = subprocess.run(
            ["git", "-C", str(root), *args],
            input=input_bytes if input_bytes is not None else b"",
            capture_output=True,
            timeout=120,
            env=env,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise PublicationRemoteError(f"git {args[0]} could not complete") from exc
    if check and result.returncode:
        # The diagnostic can contain URLs with credentials.
        command = args[0]
        raise PublicationRemoteError(f"git {command} failed for NPC publication")
    return result


def _oid(value: str) -> str:
    if not isinstance(value, str) or not _OID.fullmatch(value):
        raise PublicationRemoteError("publication requires a full Git object ID")
    return value


def _path(value: str) -> str:
    if not isinstance(value, str):
        raise PublicationRemoteError("publication requires a relative campaign path")
    path = PurePosixPath(value)
    if (not path.parts or path.is_absolute() or path.as_posix() != value
            or any(part == ".." or part.lower() == ".git" for part in path.parts)
            or any(character in value for character in ("\\", "\0", "\n", "\r", "\t"))):
        raise PublicationRemoteError("publication requires a safe relative campaign path")
    return value


def _campaign_id(data: bytes | None, label: str) -> str:
    try:
        identity = json.loads(data) if data is not None else None
        if (not isinstance(identity, dict)
                or set(identity) != {"version", "campaign_id", "canonical_root"}
                or type(identity["version"]) is not int or identity["version"] != 1
                or not isinstance(identity["canonical_root"], str)
                or not Path(identity["canonical_root"]).is_absolute()):
            raise ValueError("invalid identity record")
        return str(uuid.UUID(identity["campaign_id"]))
    except (ValueError, TypeError, AttributeError) as exc:
        raise PublicationRemoteError(f"{label} has no valid campaign identity at {IDENTITY_REL}") from exc


def _local_bytes(root: Path, path: str) -> bytes | None:
    file = root
    for component in PurePosixPath(path).parts:
        file = file / component
        if file.is_symlink():
            raise PublicationRemoteError(f"campaign path is a symbolic link: {path}")
    try:
        if not stat.S_ISREG(file.stat().st_mode):
            raise PublicationRemoteError(f"campaign path is not a regular file: {path}")
        return file.read_bytes()
    except FileNotFoundError:
        return None
    except OSError as exc:
        raise PublicationRemoteError(f"cannot read campaign path: {path}") from exc


def _display_endpoint(endpoint: str) -> str:
    if "::" in endpoint and "://" not in endpoint:
        return "configured Git transport"
    if "://" not in endpoint:
        return re.sub(r"^[^/:@]+@", "", endpoint)
    try:
        parsed = urlsplit(endpoint)
        return urlunsplit((parsed.scheme, parsed.netloc.rsplit("@", 1)[-1], parsed.path, "", ""))
    except ValueError:
        return "configured remote"


def _checked_ref(root: Path, alias: str, ref: str) -> None:
    if not isinstance(alias, str) or not _ALIAS.fullmatch(alias):
        raise PublicationRemoteError("publication requires an explicit Git remote alias")
    if (not isinstance(ref, str) or not ref.startswith("refs/heads/")
            or _git(root, "check-ref-format", ref, check=False).returncode):
        raise PublicationRemoteError("publication requires a full Git branch ref under refs/heads/")


def _endpoint(root: Path, alias: str) -> tuple[str, str]:
    fetch = _git(root, "remote", "get-url", "--all", alias, check=False)
    push = _git(root, "remote", "get-url", "--push", "--all", alias, check=False)
    if fetch.returncode or push.returncode:
        raise PublicationRemoteError(f"configured Git remote {alias!r} is unavailable")
    fetch_urls = fetch.stdout.decode("utf-8", errors="surrogateescape").splitlines()
    push_urls = push.stdout.decode("utf-8", errors="surrogateescape").splitlines()
    if len(fetch_urls) != 1 or len(push_urls) != 1 or fetch_urls != push_urls:
        raise PublicationRemoteError("publication fetch and push must resolve to the same single Git destination")
    url = fetch_urls[0]
    # A relative local remote is resolved relative to the repository using it.
    if "://" not in url and ":" not in url:
        url = str((root / url).resolve())
    endpoint = _display_endpoint(url)
    return endpoint, hashlib.sha256(os.fsencode(url)).hexdigest()


def _checkout(campaign_root: Path | str) -> tuple[Path, Path, str]:
    requested = Path(os.path.abspath(campaign_root))
    root = requested.resolve()
    top = _git(root, "rev-parse", "--show-toplevel").stdout.rstrip(b"\n")
    git_root = Path(os.fsdecode(top)).resolve()
    try:
        relative = root.relative_to(git_root)
    except ValueError as exc:
        raise PublicationRemoteError("the campaign must be inside its Git checkout") from exc
    if relative.parts and root != requested:
        raise PublicationRemoteError("the campaign root cannot traverse a symbolic link")
    return root, git_root, _path(relative.as_posix()) if relative.parts else ""


def campaign_prefix(campaign_root: Path | str) -> str:
    """The campaign's Git-relative directory, empty for a standalone checkout."""
    return _checkout(campaign_root)[2]


@dataclass(frozen=True)
class PublicationDestination:
    campaign_id: str
    remote_alias: str
    branch_ref: str
    endpoint_sha256: str
    endpoint: str
    campaign_prefix: str = ""

    def record(self) -> dict:
        record = {
            "version": 1,
            "campaign_id": self.campaign_id,
            "remote_alias": self.remote_alias,
            "branch_ref": self.branch_ref,
            "endpoint_sha256": self.endpoint_sha256,
        }
        if self.campaign_prefix:
            record["campaign_prefix"] = self.campaign_prefix
        return record

    def to_dict(self) -> dict:
        return {**self.record(), "endpoint": self.endpoint}


def _destination_record(data: bytes) -> dict:
    try:
        record = json.loads(data)
        if (not isinstance(record, dict)
                or set(record) - {"campaign_prefix"}
                != {"version", "campaign_id", "remote_alias", "branch_ref", "endpoint_sha256"}
                or type(record["version"]) is not int or record["version"] != 1
                or not all(isinstance(record[key], str) for key in record.keys() - {"version"})
                or not _SHA256.fullmatch(record["endpoint_sha256"])):
            raise ValueError("invalid destination record")
        if "campaign_prefix" in record:
            _path(record["campaign_prefix"])
    except (ValueError, TypeError, PublicationRemoteError) as exc:
        raise PublicationRemoteError(f"invalid publication destination at {DESTINATION_REL}") from exc
    return record


class PublicationRemote:
    """Inspect one campaign Git ref and propose one exact fast-forward update."""

    def __init__(self, campaign_root: Path, destination: PublicationDestination, *, git_root: Path | None = None) -> None:
        if git_root is None:
            campaign_root, git_root, prefix = _checkout(campaign_root)
            if prefix != destination.campaign_prefix:
                raise PublicationRemoteError("configured publication destination conflicts with the campaign path")
        self.campaign_root = campaign_root
        self.git_root = git_root
        self.destination = destination

    @classmethod
    def load(cls, campaign_root: Path | str) -> PublicationRemote:
        root, git_root, prefix = _checkout(campaign_root)
        data = _local_bytes(root, DESTINATION_REL)
        if data is None:
            raise PublicationRemoteError(
                "no NPC publication destination is configured; designate the campaign's existing published branch"
            )
        record = _destination_record(data)
        remote = _resolve(root, git_root, prefix, record["remote_alias"], record["branch_ref"])
        if record != remote.destination.record():
            raise PublicationRemoteError(
                "configured publication destination conflicts with local campaign identity, campaign path, or Git remote"
            )
        return remote

    def _repo_path(self, path: str) -> str:
        relative = _path(path)
        prefix = self.destination.campaign_prefix
        return f"{prefix}/{relative}" if prefix else relative

    def _relative_path(self, path: str) -> str:
        prefix = self.destination.campaign_prefix
        if prefix and not path.startswith(f"{prefix}/"):
            raise PublicationRemoteError("candidate contains a change outside the campaign")
        return path[len(prefix) + 1:] if prefix else path

    def _check_endpoint(self) -> None:
        _, digest = _endpoint(self.git_root, self.destination.remote_alias)
        if digest != self.destination.endpoint_sha256:
            raise PublicationRemoteError("configured publication Git destination changed")

    def fetch_head(self, *, deepen: bool = False) -> str:
        self._check_endpoint()
        root, destination = self.git_root, self.destination
        ref = f"refs/summary-native/npc-fetch/{uuid.uuid4().hex}"
        history = ["--unshallow"] if deepen and self.is_shallow() else []
        try:
            _git(root, "fetch", "--no-auto-maintenance", "--no-tags", "--no-prune", "--no-prune-tags",
                 "--no-write-fetch-head", "--no-recurse-submodules", "--refmap=", *history,
                 "--", destination.remote_alias, f"{destination.branch_ref}:{ref}")
            revision = _oid(_git(root, "rev-parse", "--verify", ref).stdout.decode().strip())
        finally:
            _git(root, "update-ref", "-d", ref, check=False)
        self._check_endpoint()
        self.identity_at(revision)
        self.designation_at(revision)
        return revision

    def designation_at(self, revision: str) -> bool:
        configured = self.read_at(revision, DESTINATION_REL)
        if configured is None:
            return False
        if _destination_record(configured) != self.destination.record():
            raise PublicationRemoteError("the fetched branch has a conflicting publication destination")
        return True

    def verify_designation_at(self, revision: str) -> None:
        if not self.designation_at(revision):
            raise PublicationRemoteError(
                f"commit {DESTINATION_REL} to the designated publication branch before publishing"
            )

    def is_shallow(self) -> bool:
        return _git(self.git_root, "rev-parse", "--is-shallow-repository").stdout.strip() == b"true"

    def local_head(self) -> str:
        return _oid(_git(self.git_root, "rev-parse", "--verify", "HEAD").stdout.decode().strip())

    def is_ancestor(self, older: str, newer: str) -> bool:
        result = _git(self.git_root, "merge-base", "--is-ancestor", _oid(older), _oid(newer), check=False)
        if result.returncode not in (0, 1):
            raise PublicationRemoteError("Git could not establish publication ancestry")
        return result.returncode == 0

    def read_at(self, revision: str, path: str) -> bytes | None:
        blob = self._regular_blob_at(revision, path)
        return _git(self.git_root, "cat-file", "blob", blob[1]).stdout if blob else None

    def _tree_entry(self, revision: str, repo_path: str) -> bytes:
        return _git(self.git_root, "ls-tree", "--full-tree", "-z", revision, "--", repo_path).stdout

    def _regular_blob_at(self, revision: str, path: str) -> tuple[bytes, str] | None:
        revision = _oid(revision)
        repo_path = self._repo_path(path)
        entry = self._tree_entry(revision, repo_path)
        if not entry:
            for parent in PurePosixPath(repo_path).parents:
                if not parent.parts:
                    break
                ancestor = self._tree_entry(revision, parent.as_posix())
                if ancestor:
                    if not ancestor.startswith(b"040000 tree "):
                        raise PublicationRemoteError(f"publication path crosses a non-directory tracked entry: {path}")
                    break
            return None
        metadata, _, _ = entry.partition(b"\t")
        mode, kind, blob = metadata.split()
        if mode not in _REGULAR_MODES or kind != b"blob":
            raise PublicationRemoteError(f"publication path is not a regular tracked file: {path}")
        return mode, blob.decode()

    def regular_blob_id(self, revision: str, path: str) -> str | None:
        """Identity of a regular tree entry without reading its content."""
        blob = self._regular_blob_at(revision, path)
        return blob[1] if blob else None

    def blob_id(self, data: bytes) -> str:
        """Compute the repository-format Git identity of retained content."""
        return _oid(_git(self.git_root, "hash-object", "--stdin", input_bytes=data).stdout.decode().strip())

    def list_paths(self, revision: str, prefix: str) -> tuple[str, ...]:
        output = _git(self.git_root, "ls-tree", "--full-tree", "-r", "--name-only", "-z",
                      _oid(revision), "--", self._repo_path(prefix.rstrip("/"))).stdout
        return tuple(self._relative_path(os.fsdecode(entry)) for entry in output.split(b"\0") if entry)

    def staged_paths(self, paths: Iterable[str]) -> set[str]:
        selected = [self._repo_path(path) for path in paths]
        if not selected:
            return set()
        output = _git(self.git_root, "diff", "--cached", "--name-only", "--no-renames",
                      "-z", "--", *selected).stdout
        return {self._relative_path(os.fsdecode(entry)) for entry in output.split(b"\0") if entry}

    def identity_at(self, revision: str) -> bytes:
        raw = self.read_at(revision, IDENTITY_REL)
        if _campaign_id(raw, "fetched branch") != self.destination.campaign_id:
            raise PublicationRemoteError("the fetched branch belongs to a different campaign UUID")
        if raw != _local_bytes(self.campaign_root, IDENTITY_REL):
            raise PublicationRemoteError("the fetched campaign identity differs from the local identity")
        assert raw is not None
        return raw

    def baseline_at(self, revision: str, *, lineage_exempt: LineageExempt | None = None) -> dict[str, dict]:
        def read(path: str) -> bytes | None:
            return self.read_at(revision, path)

        return _verify_baseline(read, "fetched branch", lineage_exempt=lineage_exempt)

    def verify_local_baseline(self, revision: str, *, lineage_exempt: LineageExempt | None = None) -> None:
        def read(path: str) -> bytes | None:
            return _local_bytes(self.campaign_root, path)

        remote = self.baseline_at(revision, lineage_exempt=lineage_exempt)
        local = _verify_baseline(read, "local campaign", lineage_exempt=lineage_exempt)
        if local != remote:
            raise PublicationRemoteError("the local NPC publication log does not match the fetched receipt lineage", EXIT_STALE)
        for slug in sorted(local):
            path = f"docs/npcs/{slug}.md"
            if read(path) != self.read_at(revision, path):
                raise PublicationRemoteError(f"local NPC baseline differs from the fetched branch: {path}", EXIT_STALE)

    def create_candidate(
        self,
        expected_head: str,
        changes: Mapping[str, bytes | None],
        *,
        allowed_paths: Collection[str],
        message: str,
    ) -> str:
        root = self.git_root
        parent = _oid(expected_head)
        if not changes or set(changes) - set(allowed_paths):
            raise PublicationRemoteError("candidate paths fall outside the publication allowlist")
        with tempfile.TemporaryDirectory(prefix="npc-publication-") as directory:
            env = {"GIT_INDEX_FILE": str(Path(directory) / "index")}
            _git(root, *_FULL_INDEX, "read-tree", parent, extra_env=env)
            updates = bytearray()
            for path, content in sorted(changes.items()):
                raw_path = os.fsencode(self._repo_path(path))
                existing = self._regular_blob_at(parent, path)
                if content is None:
                    metadata = f"0 {'0' * len(parent)}".encode()
                else:
                    blob = _git(root, "hash-object", "-w", "--stdin", input_bytes=content).stdout.strip()
                    mode = existing[0] if existing else b"100644"
                    metadata = mode + b" " + blob
                updates.extend(metadata + b"\t" + raw_path + b"\0")
            _git(root, *_FULL_INDEX, "update-index", "-z", "--index-info", input_bytes=bytes(updates), extra_env=env)
            tree = _oid(_git(root, *_FULL_INDEX, "write-tree", extra_env=env).stdout.decode().strip())
        changed = self._changed_paths(parent, tree)
        if not changed or changed - set(changes):
            raise PublicationRemoteError("candidate must change only the explicitly selected publication paths")
        commit = _git(root, "commit-tree", tree, "-p", parent,
                      input_bytes=(message + "\n").encode("utf-8")).stdout.decode().strip()
        return _oid(commit)

    def _changed_paths(self, parent: str, tree: str) -> set[str]:
        output = _git(self.git_root, "diff-tree", "--no-commit-id", "--name-only",
                      "--no-renames", "-r", "-z", parent, tree).stdout
        return {self._relative_path(os.fsdecode(entry)) for entry in output.split(b"\0") if entry}

    def push_candidate(self, expected_head: str, candidate: str) -> None:
        self._check_endpoint()
        root, destination = self.git_root, self.destination
        parent = _oid(expected_head)
        candidate = _oid(candidate)
        self.verify_designation_at(parent)
        self.identity_at(parent)
        headers = _git(root, "cat-file", "commit", candidate).stdout.partition(b"\n\n")[0]
        parents = [line[7:] for line in headers.splitlines() if line.startswith(b"parent ")]
        if parents != [parent.encode()]:
            raise PublicationRemoteError("publication candidate must have the expected head as its sole parent")
        if destination.campaign_prefix:
            self._changed_paths(parent, candidate)
        ref = destination.branch_ref
        result = _git(root, "push", "--porcelain", "--no-follow-tags", "--no-mirror",
                      "--recurse-submodules=no", f"--force-with-lease={ref}:{parent}",
                      "--", destination.remote_alias, f"{candidate}:{ref}", check=False)
        self._check_endpoint()
        if not result.returncode:
            return
        for line in result.stdout.splitlines():
            if line.startswith(b"!\t"):
                if b"[rejected]" in line and b"(stale info)" in line:
                    raise PushRejected("stale")
                if b"[remote rejected]" in line or b"[rejected]" in line:
                    raise PushRejected("write rejected")
        raise PublicationRemoteError("Git push ended without confirming publication")


def _check_supersedes(read: Callable[[str], bytes | None], log: Mapping[str, dict], slug: str, record) -> None:
    """A ``supersedes`` record is well formed, and what it names is really gone (no split-brain)."""
    depth = 0
    while record is not None:
        depth += 1
        if depth > 64 or not isinstance(record, dict):
            raise ValueError(f"invalid lineage record on {slug}")
        old = record.get("slug")
        try:
            safe = isinstance(old, str) and PurePosixPath(_path(old)).name == old
        except PublicationRemoteError:
            safe = False
        if (not safe
                or not all(isinstance(record.get(k), str) and record[k] for k in ("run", "range", "published_at", "lineage_plan"))
                or not all(isinstance(record.get(k), str) and _SHA256.fullmatch(record[k])
                           for k in ("published_sha256", "observed_sha256"))):
            raise ValueError(f"invalid lineage record on {slug}")
        if old in log or read(f"docs/npcs/{old}.md") is not None:
            raise ValueError(f"{old} is recorded as retired by {slug} but is still published")
        record = record.get("supersedes")


def _verify_baseline(read: Callable[[str], bytes | None], label: str, *,
                     lineage_exempt: LineageExempt | None = None) -> dict[str, dict]:
    try:
        data = read(PUBLISH_LOG_REL)
        log = json.loads(data) if data is not None else None
        if not isinstance(log, dict) or not log:
            raise ValueError("no NPC publication log")
        try:
            retired = npc_publish.parse_retired(read(npc_publish.RETIRED_REL))
        except npc_publish.PublishRefusal as exc:
            raise ValueError(str(exc)) from None
        for slug, entry in log.items():
            if not isinstance(entry, dict) or PurePosixPath(_path(slug)).name != slug:
                raise ValueError("invalid NPC publication entry")
            if slug in retired:
                raise ValueError(npc_publish.retired_refusal(slug, retired[slug]))
            digest = entry.get("published_sha256")
            target = read(f"docs/npcs/{slug}.md")
            if not isinstance(digest, str) or not _SHA256.fullmatch(digest) or target is None:
                raise ValueError(f"missing published target or digest for {slug}")
            _check_supersedes(read, log, slug, entry.get("supersedes"))
            npc_publish.correction_artifact_paths(entry, slug, read)
            if (lineage_exempt is not None and slug == lineage_exempt.slug
                    and hashlib.sha256(target).hexdigest() == lineage_exempt.file_sha256
                    and entry == lineage_exempt.log_entry):
                continue  # the signed lineage plan names exactly these bytes; the rename retires them
            # Existing publication hashes use text-mode newline normalization.
            body, header = npc_publish.published_body_sha(target.decode().replace("\r\n", "\n").replace("\r", "\n"))
            if body != digest or header != digest:
                raise ValueError(f"published dossier does not match the log for {slug}")
    except (ValueError, TypeError) as exc:
        raise PublicationRemoteError(f"{label} has no verifiable existing NPC baseline: {exc}") from exc
    return log


def _resolve(root: Path, git_root: Path, prefix: str, remote_alias: str, branch_ref: str) -> PublicationRemote:
    _checked_ref(git_root, remote_alias, branch_ref)
    campaign_id = _campaign_id(_local_bytes(root, IDENTITY_REL), "local campaign")
    endpoint, digest = _endpoint(git_root, remote_alias)
    destination = PublicationDestination(campaign_id, remote_alias, branch_ref, digest, endpoint, prefix)
    return PublicationRemote(root, destination, git_root=git_root)


def configure_destination(
    campaign_root: Path | str,
    *,
    remote_alias: str,
    branch_ref: str,
    lineage_plan=None,
) -> PublicationRemote:
    """Designate the campaign's published branch after verifying both baselines.

    ``lineage_plan`` (spec 050) is a signed ``npc_lineage.LineagePlan``: the ONE slug it retires may differ
    from its logged digest, in exactly the bytes the plan recorded, so a destination can be designated before
    the rename is pushed. Without a current GM sign-off on that plan the exemption is refused; every other
    slug must still match its log.
    """
    root, git_root, prefix = _checkout(campaign_root)
    remote = _resolve(root, git_root, prefix, remote_alias, branch_ref)
    prior = _local_bytes(root, DESTINATION_REL)
    if prior is not None:
        if _destination_record(prior) != remote.destination.record():
            raise PublicationRemoteError("requested destination conflicts with the existing campaign designation")
        return remote
    exempt = None
    if lineage_plan is not None:
        from pipelines.summary_native import npc_lineage

        npc_lineage.require_signoff(root, lineage_plan)
        exempt = exempt_for(lineage_plan)
    head = remote.fetch_head()
    remote.verify_local_baseline(head, lineage_exempt=exempt)
    target = root / DESTINATION_REL
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(dir=target.parent, prefix=".npc-publication-") as temporary:
            temporary.write((json.dumps(remote.destination.record(), indent=2, sort_keys=True) + "\n").encode())
            temporary.flush()
            os.fsync(temporary.fileno())
            try:
                os.link(temporary.name, target)
            except FileExistsError:
                if PublicationRemote.load(root).destination != remote.destination:
                    raise PublicationRemoteError("another process designated a different publication destination")
    except OSError as exc:
        raise PublicationRemoteError(f"cannot save publication destination at {DESTINATION_REL}") from exc
    return remote


def exempt_for(plan) -> LineageExempt:
    """The baseline exemption a lineage plan earns for its old slug."""
    return LineageExempt(plan.old_slug, plan.old["file_sha256"], plan.old["log_entry"])


def journal_git_dir(campaign_root: Path | str) -> Path:
    _, git_root, _ = _checkout(campaign_root)
    return Path(os.fsdecode(_git(git_root, "rev-parse", "--absolute-git-dir").stdout.rstrip(b"\n")))


def pin_candidate(campaign_root: Path | str, request_id: str, candidate: str) -> None:
    if not _SHA256.fullmatch(request_id):
        raise PublicationRemoteError("invalid NPC publication request ID")
    candidate = _oid(candidate)
    _, git_root, prefix = _checkout(campaign_root)
    scope = f"campaigns/{hashlib.sha256(os.fsencode(prefix)).hexdigest()}/" if prefix else ""
    _git(git_root, "update-ref", f"refs/summary-native/npc-attempts/{scope}{request_id}/{candidate}", candidate)
