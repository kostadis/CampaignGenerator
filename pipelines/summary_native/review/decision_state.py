"""Read the latest ledger event and determine whether it decides the current item."""
from __future__ import annotations


class EventIndex:
    """Per item: the latest event, and the decision revision ``save_decisions`` expects next.

    The one place the latest-decision rule lives (spec 043 T046).  Build it once per snapshot and pass
    it to ``_latest`` / ``_active_revision`` to turn the per-item scans into dict lookups.
    """

    __slots__ = ("latest", "revision")

    def __init__(self, events: list[dict]):
        self.latest: dict[str, dict] = {}
        self.revision: dict[str, int] = {}
        for event in events:
            item_id = event.get("item_id")
            if item_id is None:
                continue
            self.latest[item_id] = event
            if "decision_revision" in event:
                self.revision[item_id] = int(event["decision_revision"])


def index_events(events: list[dict]) -> EventIndex:
    return EventIndex(events)


def _latest(events: list[dict], item_id: str, index: EventIndex | None = None) -> dict | None:
    return (index or EventIndex(events)).latest.get(item_id)


def _active_revision(events: list[dict], item_id: str, index: EventIndex | None = None) -> int:
    """The decision revision ``save_decisions`` expects next for ``item_id``."""
    return (index or EventIndex(events)).revision.get(item_id, 0)


def current_decision(event: dict | None, item, stale_ids: set[str]) -> bool:
    """A live decision bound to the item's present revision and digest."""
    return bool(
        event
        and event.get("kind") != "withdrawal"
        and event.get("decision_revision") is not None
        and event.get("verdict") in {"approve", "reject", "discuss"}
        and event.get("item_revision") == item.revision
        and event.get("review_digest") == item.review_digest
        and item.item_id not in stale_ids
    )
