"""Spec 050: ``_verify_baseline`` understands lineage (T009, T033).

Pure: a dict of campaign-relative path -> bytes stands in for a branch or a checkout.
(The git-plumbing adapter tests stay in ``test_publication_remote_adapter.py``.)
"""

from __future__ import annotations

import hashlib
import json

import pytest

from pipelines.summary_native import npc_publish
from pipelines.summary_native.delta.publication_remote import (
    LineageExempt, PublicationRemoteError, _verify_baseline,
)

LOG = "docs/npcs/summary_native/publish_log.json"


def sha(text: str | bytes) -> str:
    return hashlib.sha256(text if isinstance(text, bytes) else text.encode()).hexdigest()


def dossier(name: str, body: str) -> tuple[bytes, dict]:
    facts = npc_publish.PublishFacts(source="summary_native", npc=name, range="ch002-070", run="r1",
                                     draft_sha="d" * 64, authored_sha="a" * 64, verify="pass")
    text = npc_publish.render_published("summary_native", body, facts)
    return text.encode(), {"source": "summary_native", "range": "ch002-070", "run": "r1",
                           "published_sha256": sha(body), "published_at": "2026-10-07T12:00:00+00:00"}


def campaign(*names: str) -> dict[str, bytes]:
    files, log = {}, {}
    for name in names:
        slug = name.lower().replace(" ", "-")
        files[f"docs/npcs/{slug}.md"], log[slug] = dossier(name, f"body of {name}\n")
    files[LOG] = json.dumps(log).encode()
    return files


def reader(files):
    return lambda path: files.get(path)


def supersedes(slug="khalessa-draga", **kw) -> dict:
    return {"slug": slug, "published_sha256": "1" * 64, "observed_sha256": "2" * 64, "run": "r0",
            "range": "ch002-070", "published_at": "2026-10-01T00:00:00+00:00", "lineage_plan": "abc",
            "supersedes": None, **kw}


def with_supersedes(files, slug, record):
    log = json.loads(files[LOG])
    log[slug]["supersedes"] = record
    return {**files, LOG: json.dumps(log).encode()}


def test_ordinary_baseline_still_passes():
    assert set(_verify_baseline(reader(campaign("Jimjar", "Eldeth")), "t")) == {"jimjar", "eldeth"}


def test_a_valid_supersedes_record_passes():
    files = with_supersedes(campaign("Khelessa Draga", "Jimjar"), "khelessa-draga", supersedes())
    assert "khelessa-draga" in _verify_baseline(reader(files), "t")


def test_a_chain_is_validated_at_every_level():
    chain = supersedes("khalessa-draga", supersedes=supersedes("khallessa-draga", lineage_plan="older"))
    files = with_supersedes(campaign("Khelessa Draga", "Jimjar"), "khelessa-draga", chain)
    _verify_baseline(reader(files), "t")
    files["docs/npcs/khallessa-draga.md"] = b"resurrected"
    with pytest.raises(PublicationRemoteError, match="still published"):
        _verify_baseline(reader(files), "t")


@pytest.mark.parametrize("broken", [
    {"slug": ""}, {"slug": "../x"}, {"published_sha256": "short"}, {"observed_sha256": 5},
    {"run": ""}, {"range": None}, {"lineage_plan": ""}, {"supersedes": "nope"},
])
def test_a_malformed_supersedes_record_refuses(broken):
    files = with_supersedes(campaign("Khelessa Draga", "Jimjar"), "khelessa-draga", supersedes(**broken))
    with pytest.raises(PublicationRemoteError, match="no verifiable existing NPC baseline"):
        _verify_baseline(reader(files), "t")


def test_a_retired_slug_present_as_a_file_refuses():
    files = with_supersedes(campaign("Khelessa Draga", "Jimjar"), "khelessa-draga", supersedes())
    files["docs/npcs/khalessa-draga.md"] = dossier("Khalessa Draga", "x\n")[0]
    with pytest.raises(PublicationRemoteError, match="still published"):
        _verify_baseline(reader(files), "t")


def test_a_retired_slug_present_as_a_log_key_refuses():
    files = with_supersedes(campaign("Khelessa Draga", "Khalessa Draga"), "khelessa-draga", supersedes())
    with pytest.raises(PublicationRemoteError, match="still published"):
        _verify_baseline(reader(files), "t")


def live_patched(files, slug):
    patched = dict(files)
    patched[f"docs/npcs/{slug}.md"] += b"patched by hand\n"
    return patched


def exempt_for(files, slug):
    log = json.loads(files[LOG])
    return LineageExempt(slug, sha(files[f"docs/npcs/{slug}.md"]), log[slug])


def test_a_live_patched_slug_refuses_without_an_exemption():
    files = live_patched(campaign("Khalessa Draga", "Jimjar"), "khalessa-draga")
    with pytest.raises(PublicationRemoteError, match="does not match the log for khalessa-draga"):
        _verify_baseline(reader(files), "t")


def test_the_exemption_accepts_exactly_the_recorded_bytes():
    files = live_patched(campaign("Khalessa Draga", "Jimjar"), "khalessa-draga")
    assert "khalessa-draga" in _verify_baseline(reader(files), "t", lineage_exempt=exempt_for(files, "khalessa-draga"))


def test_the_exemption_refuses_different_bytes():
    files = live_patched(campaign("Khalessa Draga", "Jimjar"), "khalessa-draga")
    exempt = exempt_for(files, "khalessa-draga")
    files["docs/npcs/khalessa-draga.md"] += b"and once more\n"
    with pytest.raises(PublicationRemoteError, match="does not match the log"):
        _verify_baseline(reader(files), "t", lineage_exempt=exempt)


def test_the_exemption_does_not_cover_another_slug():
    files = live_patched(live_patched(campaign("Khalessa Draga", "Jimjar"), "khalessa-draga"), "jimjar")
    with pytest.raises(PublicationRemoteError, match="jimjar"):
        _verify_baseline(reader(files), "t", lineage_exempt=exempt_for(files, "khalessa-draga"))


def test_the_exemption_needs_the_logged_entry_too():
    files = live_patched(campaign("Khalessa Draga", "Jimjar"), "khalessa-draga")
    exempt = exempt_for(files, "khalessa-draga")
    log = json.loads(files[LOG])
    log["khalessa-draga"]["run"] = "other"
    files[LOG] = json.dumps(log).encode()
    with pytest.raises(PublicationRemoteError):
        _verify_baseline(reader(files), "t", lineage_exempt=exempt)


def test_an_empty_log_is_still_no_baseline():
    """Q3: retiring the last NPC is refused at plan time; the baseline keeps its empty-log rule."""
    with pytest.raises(PublicationRemoteError, match="no NPC publication log"):
        _verify_baseline(reader({LOG: b"{}"}), "t")
