"""Pure validation and revision calculation for explicit story decisions."""

from __future__ import annotations

from datetime import date

from .records import RecordKind, StoryMigrationError, StoryRecord, digest, stable_id


def text(value: object, label: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise StoryMigrationError(f"{label} requires nonempty text")
    return value


def iso_date(value: object) -> str:
    value = text(value, "Date")
    try:
        if date.fromisoformat(value).isoformat() == value:
            return value
    except ValueError:
        pass
    raise StoryMigrationError("Use a calendar date in YYYY-MM-DD form")


def fields(value: object, expected: set[str], label: str) -> dict:
    if not isinstance(value, dict) or set(value) != expected:
        raise StoryMigrationError(
            f"{label} requires exactly: {', '.join(sorted(expected))}"
        )
    return value


def dependent_ids(records: dict[str, dict], target: str) -> list[str]:
    selected = {target}
    while True:
        expanded = selected | {
            key
            for key, row in records.items()
            if selected.intersection(row["dependencies"])
        }
        if expanded == selected:
            return sorted(selected)
        selected = expanded


def reviewed_source(bundle: dict, campaign: str, evidence: dict) -> dict:
    fields(
        evidence, {"kind", "id", "session", "digest", "locator"}, "Reviewed evidence"
    )
    if evidence["kind"] != "reviewed_summary":
        raise StoryMigrationError(
            "Invalid played-outcome evidence: requires a reviewed summary"
        )
    sources = bundle.get("sources")
    if not isinstance(sources, list):
        raise StoryMigrationError("Invalid reviewed evidence inventory")
    matches = [
        row
        for row in sources
        if isinstance(row, dict) and row.get("id") == evidence["id"]
    ]
    if len(matches) != 1:
        raise StoryMigrationError("Invalid evidence: missing unique reviewed summary")
    source = matches[0]
    if (
        source.get("campaign") != campaign
        or source.get("session") != evidence["session"]
        or source.get("kind") != "reviewed_summary"
        or not source.get("review")
    ):
        raise StoryMigrationError(
            "Invalid evidence: summary review and campaign/session custody must match"
        )
    body = text(source.get("body"), "Reviewed summary body")
    if digest(body.encode("utf-8")) != evidence["digest"]:
        raise StoryMigrationError("Stale evidence: reviewed summary revision changed")
    locator = text(evidence["locator"], "Summary locator")
    if not locator.startswith("#") or body.splitlines().count(locator) != 1:
        raise StoryMigrationError(
            "Invalid evidence: expected a unique chapter or scene heading"
        )
    return {**evidence, "review": text(source["review"], "Summary review reference")}


def check_proposal(
    proposal: dict, campaign: str, records: dict[str, dict], bundle: dict
) -> dict:
    fields(
        proposal,
        {
            "campaign",
            "operation_id",
            "kind",
            "target",
            "affected",
            "question",
            "change",
            "evidence",
        },
        "Proposal",
    )
    if proposal["campaign"] != campaign:
        raise StoryMigrationError("Proposal campaign does not match authority")
    stable_id(proposal["operation_id"])
    text(proposal["question"], "GM question")
    target = stable_id(proposal["target"])
    affected = proposal["affected"]
    if not isinstance(affected, list):
        raise StoryMigrationError("Select explicit affected records")
    selected = sorted(stable_id(value) for value in affected)
    kind = proposal["kind"]
    if kind not in ("ruling_change", "advance_answer", "record_outcome"):
        raise StoryMigrationError("Unsupported story decision kind")
    current = records.get(target)
    if kind == "record_outcome":
        if current is not None:
            raise StoryMigrationError("Outcome identity already exists")
        evidence = reviewed_source(bundle, campaign, proposal["evidence"])
    else:
        evidence = fields(proposal["evidence"], {"kind", "reference"}, "GM evidence")
        if evidence["kind"] != "gm_ruling":
            raise StoryMigrationError(
                "Prep and ruling changes require a GM ruling reference"
            )
        text(evidence["reference"], "GM ruling reference")
    expected = dependent_ids(records, target)
    if selected != expected:
        raise StoryMigrationError(
            "Affected scope differs from declared dependencies. Review: "
            + ", ".join(expected)
        )
    change = proposal["change"]
    if kind == "ruling_change":
        fields(change, {"value"}, "Ruling change")
        if (
            not current
            or current["kind"] != "ruling"
            or change["value"] not in ("retreat", "undying_temple")
        ):
            raise StoryMigrationError(
                "Expected a supported heist ruling and closing condition"
            )
        before = {"value": current["payload"]["value"]}
        if before == change:
            raise StoryMigrationError("Ruling already has the proposed value")
        after = change
    elif kind == "advance_answer":
        fields(change, {"date", "consequence"}, "ADVANCE answer")
        if (
            not current
            or current["kind"] != "move"
            or current["payload"]["state"] != "pending"
        ):
            raise StoryMigrationError("ADVANCE answer requires a pending move")
        when = iso_date(change["date"])
        text(change["consequence"], "Contingency")
        before = answer_at(current["payload"], when)
        after = {**change, "state": "pending"}
    else:
        fields(change, {"claim", "attribution"}, "Played outcome")
        text(change["claim"], "Outcome claim")
        text(change["attribution"], "Approved attribution")
        before, after = None, change
    return {
        "before": before,
        "after": after,
        "evidence": evidence,
        "revisions": {
            key: records[key]["revision"] if key in records else None
            for key in selected
        },
    }


def answer_at(payload: dict, when: str) -> dict | None:
    answers = payload.get("prep_answers", {})
    if when in answers:
        return answers[when]
    current = payload.get("prep_answer")
    return current if current and current.get("date") == when else None


def amended_records(records: list[dict], packet: dict, verdict: dict) -> list[dict]:
    proposal = packet["proposal"]
    target, kind = proposal["target"], proposal["kind"]
    existing = next((row for row in records if row["id"] == target), None)
    source = {
        "approved_preview": packet["preview_id"],
        "verdict": verdict,
        "evidence": packet["effects"]["evidence"],
    }
    change = proposal["change"]
    if kind == "record_outcome":
        record = StoryRecord(
            proposal["campaign"],
            target,
            RecordKind.OUTCOME,
            source,
            {**change, "status": "occurred", "visibility": "gm"},
            (),
        ).encode()
        return [*records, record]
    assert existing is not None
    payload = dict(existing["payload"])
    if kind == "ruling_change":
        payload.update(change)
    else:
        answer = {**change, "approval": verdict["reference"]}
        payload["prep_answers"] = {
            **payload.get("prep_answers", {}),
            change["date"]: answer,
        }
        # Preserve any imported answer history by keeping its date in the map.
        previous = payload.get("prep_answer")
        if previous and previous.get("date"):
            payload["prep_answers"].setdefault(previous["date"], previous)
        payload["prep_answer"] = answer
    record = StoryRecord(
        proposal["campaign"],
        target,
        RecordKind(existing["kind"]),
        {**existing["source"], **source},
        payload,
        tuple(existing["dependencies"]),
    ).encode()
    return [record if row["id"] == target else row for row in records]
