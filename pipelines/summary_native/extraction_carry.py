"""Verify explicitly selected extraction artifacts outside the raw inference cache."""

from __future__ import annotations

import hashlib
import json
import re
from collections import defaultdict
from functools import cache
from pathlib import Path

from pipelines.summary_native import freshness, notes


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _read_json(path: Path) -> dict:
    value = json.loads(path.read_bytes())
    return value if isinstance(value, dict) else {}


def authority_for_ranges(root: Path, audience: str, *, configured: bool):
    """Rebuild authority input identities for the producer's exact source range."""
    from pipelines.summary_native.authority_inputs import audience_snapshot

    @cache
    def resolve(name: str) -> tuple[str | None, dict]:
        if not configured:
            return None, {}
        match = re.fullmatch(r"ch([0-9]{3,})-([0-9]{3,})", name)
        if match is None:
            raise ValueError("producer range is invalid")
        since, until = (int(value) for value in match.groups())
        _, evidence, manifest = audience_snapshot(root, audience=audience, since=since, until=until)
        return evidence.payload_digest, {
            "filtered_payload_digest": evidence.payload_digest,
            "authority_policy_version": manifest["authority_policy"],
            "authority_records_digest": freshness.authority_manifest_sha256(manifest),
            "source_digest": manifest["ledger_sha256"],
        }

    return resolve


def index_ranges(range_dir: Path, ranges: list[str], audience: str) -> dict:
    """Index checked artifacts only within the current campaign's output root."""
    sources = defaultdict(list)
    for name in dict.fromkeys(ranges):
        if not re.fullmatch(r"ch[0-9]{3,}-[0-9]{3,}", name):
            raise ValueError(f"invalid --carry-from range {name!r}; use chNNN-NNN")
        source = range_dir.parent / name
        state = freshness.audience_state_dir(source, audience)
        if not state.resolve().is_relative_to(range_dir.parent.resolve()):
            raise ValueError(f"--carry-from range leaves the campaign output root: {name}")
        directory = freshness.notes_dir(source, audience)
        try:
            manifest = _read_json(directory / freshness.NOTES_MANIFEST)
        except (OSError, ValueError):
            raise ValueError(f"--carry-from {name} has no readable notes manifest") from None
        if (manifest.get("kind") != "state_notes" or manifest.get("schema") != 1
                or manifest.get("audience", "gm") != audience):
            raise ValueError(f"--carry-from {name} does not have notes for audience {audience}")
        records = []
        for path in sorted((state / "runs").glob("*/record.json"), reverse=True):
            try:
                record = _read_json(path)
            except (OSError, ValueError):
                continue
            if record.get("step") == "extract" and record.get("audience", "gm") == audience:
                records.append(record)
        for entry in manifest.get("chunks", []):
            if isinstance(entry, dict) and entry.get("status") == "checked":
                index, label = entry.get("index"), entry.get("chapters")
                if type(index) is int and index > 0 and isinstance(label, str) and re.fullmatch(r"[0-9]+-[0-9]+", label):
                    sources[label].append((name, directory / notes.chunk_stem(index, label), entry, records))
    return sources


def _provenance(name: str, stem: Path, entry: dict, records: list[dict], checked: dict,
                key_inputs: dict, inputs: dict, sources: list[dict], user: bytes, raw: bytes, authority) -> dict | None:
    prior = checked.get("producer")
    if isinstance(prior, dict):
        candidates = [prior] if entry.get("producer") == prior else []
    else:
        candidates = []
        for record in records:
            producer_chunk = next((
                chunk for chunk in record.get("chunks", [])
                if isinstance(chunk, dict) and chunk.get("chapters") == entry.get("chapters")
                and chunk.get("cache_key") == entry.get("cache_key") and chunk.get("status") == "extracted"
                and chunk.get("raw_sha256", _sha(raw)) == _sha(raw)
            ), None)
            if producer_chunk is None:
                continue
            recorded_inputs = record.get("inputs", {})
            chapter_numbers = {source["chapter"] for source in sources}
            candidates.append({
                "range": name,
                "run_id": record.get("run_id"),
                "chunk": stem.name,
                "backend": record.get("backend"),
                "model": record.get("model"),
                "max_tokens": record.get("max_tokens"),
                "chunk_chars": record.get("chunk_chars"),
                "audience": record.get("audience", "gm"),
                "support_revision": record.get("support_revision"),
                "system_sha256": record.get("system_sha256"),
                "user_sha256": _sha(user),
                "raw_sha256": _sha(raw),
                "model_prompt_sha256": producer_chunk.get("model_prompt_sha256"),
                "endpoint": producer_chunk.get("endpoint"),
                "cache_key": entry.get("cache_key"),
                "inputs": {field: recorded_inputs.get(field)
                           for field in (*inputs, "authority_filtered_payload_sha256")},
                "sources": [source for source in recorded_inputs.get("summaries", [])
                            if source["chapter"] in chapter_numbers],
            })
    for proof in candidates:
        if (proof.get("sources") != sources
                or proof.get("audience") != key_inputs["audience"]
                or proof.get("support_revision") != notes.SUPPORT_REVISION
                or proof.get("system_sha256") != _sha(key_inputs["system"].encode())
                or proof.get("user_sha256") != _sha(user) or proof.get("raw_sha256") != _sha(raw)
                or proof.get("cache_key") != entry.get("cache_key")):
            continue
        if any(proof.get(field) is None for field in ("backend", "max_tokens", "chunk_chars", "run_id")):
            continue
        authority_payload, authority_inputs = authority(proof["range"])
        if proof.get("inputs") != {**inputs, "authority_filtered_payload_sha256": authority_payload}:
            continue
        original_key = notes.cache_key(**{
            **key_inputs, **authority_inputs, **{field: proof[field] for field in ("backend", "model", "max_tokens", "chunk_chars")},
        })
        if original_key == proof["cache_key"]:
            return proof
    return None


def verify(candidates: list, plan, key_inputs: dict, inputs: dict, sources: list[dict], authority):
    """Try explicit candidates, yielding current checked output and the unchanged producer identity."""
    for name, stem, entry, records in candidates:
        try:
            checked = _read_json(stem.with_suffix(stem.suffix + ".checked.json"))
            user = stem.with_suffix(stem.suffix + ".user.md").read_bytes()
            raw = stem.with_suffix(stem.suffix + ".out.md").read_bytes()
            if (user != plan.user.encode() or checked.get("chunk") != plan.chapters
                    or checked.get("cache_key") != entry.get("cache_key")
                    or checked.get("support_revision") != notes.SUPPORT_REVISION
                    or checked.get("raw_sha256") != _sha(raw)):
                continue
            proof = _provenance(name, stem, entry, records, checked, key_inputs, inputs, sources, user, raw, authority)
            if proof is None:
                continue
            raw_text = raw.decode("utf-8")
            result = notes.check_chunk(raw_text, plan.chunk, plan.chapters, aliases=plan.aliases)
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            continue  # An invalid artifact becomes a normal extraction miss.
        # check_chunk stamps the current check_revision; a chunk that keeps nothing is never carried.
        if not (result.missing or result.citation_failure() or result.nothing_kept()):
            return raw_text, result, proof
    return None
