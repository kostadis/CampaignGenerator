"""party.py — player-character (PC) name helpers.

PCs live in ``party.yaml``, NOT the entity registry: the registry importers
deliberately exclude them (players aren't module NPCs). But a registry-driven
run still has to treat PC names as *known*, or PC-named fact subjects look
"unknown" to ``Registry.known_names`` and fragment by chapter location — the
exact bug the registry rollout fixes for every other entity. So the single
consolidated home for "get the PC names for this campaign" lives here, and
``facts_to_state`` / ``registry`` both fold the result into ``known_names``.

``load_party_names`` is the path-level parser (one party.yaml file);
``load_pc_names`` is the campaign-level convenience (read the campaign's
``config/party.yaml`` and parse it).
"""

from __future__ import annotations

from pathlib import Path

import yaml

from campaignlib.constants import config_path
from campaignlib.party_config import PARTY_CONFIG_FILENAME


def load_party_names(
    path: "Path | None", *, include_aliases: bool = False
) -> list[str]:
    """Pull PC names (and optionally declared aliases) out of a party.yaml file.

    Returns [] if ``path`` is None or does not exist. Canonical names only by
    default so roster displays do not list an alias as a second PC; pass
    ``include_aliases=True`` (the default for :func:`load_pc_names`) when
    building a PC-exclusion / ``known_names`` set.
    """
    if path is None or not Path(path).exists():
        return []
    data = yaml.safe_load(Path(path).read_text(encoding="utf-8")) or {}
    names: list[str] = []
    seen: set[str] = set()

    def _add(raw: object) -> None:
        if not isinstance(raw, str):
            return
        text = raw.strip()
        if not text:
            return
        key = text.casefold()
        if key not in seen:
            seen.add(key)
            names.append(text)

    for c in data.get("characters", []):
        if not isinstance(c, dict):
            continue
        _add(c.get("name"))
        if include_aliases:
            raw_aliases = c.get("aliases") or []
            if isinstance(raw_aliases, list):
                for alias in raw_aliases:
                    _add(alias)
    return names


def load_pc_names(
    campaign_dir: "Path | str", *, include_aliases: bool = True
) -> list[str]:
    """PC names (and by default their aliases) for a campaign, from ``<campaign_dir>/config/party.yaml``.
    Returns [] if it does not exist.

    This used to probe ``docs/party.yaml`` first and ``config/party.yaml``
    second — a candidate list that no other reader shared. ``discover_campaign_
    paths`` and the ensemble router both checked ``config/`` then the campaign
    root and never looked in ``docs/`` at all, so the obelisk campaign (whose
    roster is ``docs/party.yaml``) had PC-name filtering find a roster while
    the Party page and ensemble PC-exclusion found nothing. One declared
    location now — see ``campaignlib.constants.config_path``.
    """
    candidate = config_path(campaign_dir, PARTY_CONFIG_FILENAME)
    return (
        load_party_names(candidate, include_aliases=include_aliases)
        if candidate.exists()
        else []
    )
