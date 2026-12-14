"""Campaign-agnostic who-is-who unnamed-character identity resolution pipeline.

Promotes the unnamed-identity protocol into a multi-stage CLI:
  prepare -> run -> evaluate -> cards -> record (plus status)

Constitutional boundaries:
- Retrieval lives strictly in ``retrieval.py`` (invoked only during ``prepare``).
- LLM invocation lives strictly in ``run.py`` via ``campaignlib.api.client``.
- Deterministic verification lives in ``evaluate.py`` with zero LLM imports.
- GM adjudication stays external (review-pages / CLI / chat); ``record.py``
  writes only ``docs/identity/identity_rulings.yaml`` and never edits source
  texts or ``docs/entity_registry.yaml``.
"""

from __future__ import annotations

__all__ = [
    "schema",
    "git_guard",
    "sources",
    "retrieval",
    "prepare",
    "run",
    "evaluate",
    "cards",
    "record",
    "status",
    "cli",
]
