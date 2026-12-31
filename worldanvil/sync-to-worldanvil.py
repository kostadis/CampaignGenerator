#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.11"
# dependencies = [
#   "PyYAML>=6.0",
# ]
# ///
"""
Sync published campaign summaries, Player Characters, NPCs, portraits (from World Anvil
image gallery), and Harptos timeline events to a World Anvil world via the Boromir v2 API.

Usage (smoke test):
  /home/antigravity/kostadis/CampaignGenerator/worldanvil/sync-to-worldanvil.py \
    --world-id 028f1709-b199-4d8b-a1c9-fd8a8b295d76 \
    --campaigns todq \
    --config /home/antigravity/kostadis/campaigns/kanka/kanka-world.yaml \
    --limit-chapters 3 \
    --only-npcs leosin-erlanthar,ontharr-frume,rezmir \
    --limit-events 3
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import pathlib
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from typing import Any

import yaml

API_BASE = "https://www.worldanvil.com/api/external/boromir/"
DEFAULT_PUBLIC_REPO = pathlib.Path("/home/antigravity/campaigns-public")
DEFAULT_CAMPAIGNS_REPO = pathlib.Path("/home/antigravity/kostadis/campaigns")
DEFAULT_STATE_DIR = pathlib.Path("/home/antigravity/.local/state/campaigns-public")

HARPTOS_MONTHS = {
    "hammer": 1,
    "midwinter": 1,
    "alturiak": 2,
    "ches": 3,
    "tarsakh": 4,
    "greengrass": 4,
    "mirtul": 5,
    "kythorn": 6,
    "flamerule": 7,
    "midsummer": 7,
    "shieldmeet": 7,
    "eleasis": 8,
    "eleint": 9,
    "highharvestide": 9,
    "marpenoth": 10,
    "uktar": 11,
    "feast of the moon": 11,
    "nightal": 12,
}
HARPTOS_FESTIVALS = {"midwinter", "greengrass", "midsummer", "shieldmeet", "highharvestide", "feast of the moon"}

GREYHAWK_MONTHS = {
    "needfest": 1,
    "fireseek": 1,
    "readying": 2,
    "coldeven": 3,
    "growfest": 3,
    "planting": 4,
    "flocktime": 5,
    "wealsun": 6,
    "richfest": 6,
    "reaping": 7,
    "goodmonth": 8,
    "harvester": 9,
    "brewfest": 9,
    "patchwall": 10,
    "ready'reat": 11,
    "readyreat": 11,
    "sunsebb": 12,
}
GREYHAWK_FESTIVALS = {"needfest", "growfest", "richfest", "brewfest"}

TIMELINE_DEFS = {
    "main": {
        "title": "History of the Interconnected Realms",
        "center_year": 1492,
        "description": "Shared Faerun Harptos timeline across Tyranny of Dragons, Storm Giants, Out of the Abyss, and Phandalin.",
    },
    "greyhawk": {
        "title": "History of Oerth (Greyhawk CY)",
        "center_year": 588,
        "description": "Shared Greyhawk Common Year (CY) timeline across Original ToEE (576 CY), Drow Empire (595–596 CY), and Curse of Strahd (598 CY).",
    },
    "barovia": {
        "title": "Days in Barovia (Curse of Strahd)",
        "center_year": 598,
        "description": "Day-by-day chronicle of the party's 28 days in Barovia under the shadow of Castle Ravenloft (anchored 598 CY).",
    },
    "hillsfar": {
        "title": "Chronicle of Hillsfar",
        "center_year": 1494,
        "description": "Harptos timeline of the Hillsfar campaign across the Moonsea, Cormanthor, and the Underdark (1494 DR).",
    },
    "obelisk": {
        "title": "Chronicle of Phandalin & the Shattered Obelisk",
        "center_year": 1491,
        "description": "Harptos timeline of the Obelisk campaign across Phandalin and the Sword Coast North.",
    },
}

CAMPAIGN_TIMELINE = {
    "todq": "main",
    "stormgiants": "main",
    "out-of-the-abyss": "main",
    "Phandalin": "main",
    "Hillsfar": "hillsfar",
    "obelisk": "obelisk",
    "original-group-toee": "greyhawk",
    "toee": "greyhawk",
    "drow-empire": "greyhawk",
    "curse-of-strahd": "barovia",
}

CAMPAIGN_EXTRA_TIMELINES = {
    "curse-of-strahd": ["greyhawk"],
}

CAMPAIGN_POSITIONS = {
    "original-group-toee": 10,
    "toee": 15,
    "drow-empire": 20,
    "curse-of-strahd": 30,
    "todq": 40,
    "stormgiants": 50,
    "out-of-the-abyss": 60,
    "Hillsfar": 65,
    "Phandalin": 70,
    "obelisk": 80,
}


class WorldAnvilClient:
    def __init__(self, app_key: str, auth_token: str, pacing: float = 0.5) -> None:
        self.app_key = app_key.strip()
        self.auth_token = auth_token.strip()
        self.pacing = pacing
        self._last_call = 0.0

    def _sleep_if_needed(self) -> None:
        if self.pacing > 0:
            elapsed = time.monotonic() - self._last_call
            if elapsed < self.pacing:
                time.sleep(self.pacing - elapsed)

    def request(
        self,
        method: str,
        path: str,
        body: dict[str, Any] | None = None,
        retries: int = 3,
    ) -> dict[str, Any]:
        url = API_BASE + path.lstrip("/")
        data = json.dumps(body).encode("utf-8") if body is not None else None
        headers = {
            "x-application-key": self.app_key,
            "x-auth-token": self.auth_token,
            "Accept": "application/json",
            "User-Agent": "CampaignGenerator (https://github.com/kostadis/CampaignGenerator, 1.0)",
        }
        if data is not None:
            headers["Content-Type"] = "application/json"

        for attempt in range(1, retries + 1):
            self._sleep_if_needed()
            self._last_call = time.monotonic()
            req = urllib.request.Request(url, data=data, headers=headers, method=method)
            try:
                with urllib.request.urlopen(req, timeout=30) as resp:
                    raw = resp.read().decode("utf-8", "replace")
                    return json.loads(raw) if raw.strip() else {"success": True}
            except urllib.error.HTTPError as e:
                err_txt = e.read().decode("utf-8", "replace")
                if e.code in (429, 500, 502, 503, 504) and attempt < retries:
                    wait = 2.0 * attempt
                    print(f"  [retry {attempt}/{retries}] {method} {path} -> HTTP {e.code}, sleeping {wait}s")
                    time.sleep(wait)
                    continue
                raise RuntimeError(f"HTTP {e.code} on {method} {path}: {err_txt[:600]}") from e

        raise RuntimeError(f"Failed {method} {path} after {retries} retries")

    def list_paginated(self, endpoint: str, world_id: str) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        offset = 0
        limit = 50
        while True:
            res = self.request("POST", f"{endpoint}?id={world_id}", {"limit": limit, "offset": offset})
            ents = res.get("entities", [])
            out.extend(ents)
            if len(ents) < limit:
                break
            offset += limit
        return out


def strip_frontmatter_and_comments(md: str) -> tuple[dict[str, Any], str]:
    text = md.lstrip("\ufeff")
    # Strip leading HTML comments (e.g. <!-- published by ... -->)
    while text.lstrip().startswith("<!--"):
        end = text.find("-->")
        if end == -1:
            break
        text = text[end + 3 :].lstrip("\r\n")
    meta: dict[str, Any] = {}
    if text.startswith("---\n") or text.startswith("---\r\n"):
        m = re.match(r"^---\r?\n(.*?)\r?\n---\r?\n?", text, flags=re.DOTALL)
        if m:
            try:
                loaded = yaml.safe_load(m.group(1))
                if isinstance(loaded, dict):
                    meta = loaded
            except Exception:
                meta = {}
            text = text[m.end() :]
    return meta, text.strip()


def _inline_md_to_bbcode(s: str) -> str:
    # Links: [text](url) -> [url:url]text[/url] (World Anvil BBCode uses colon)
    s = re.sub(r"\[([^\]]+)\]\((https?://[^)]+)\)", r"[url:\2]\1[/url]", s)
    # Bold: **text** -> [b]text[/b]
    s = re.sub(r"\*\*([^*]+)\*\*", r"[b]\1[/b]", s)
    # Italic: *text* -> [i]text[/i]
    s = re.sub(r"(?<!\*)\*([^*\n]+)\*(?!\*)", r"[i]\1[/i]", s)
    # Inline code: `text` -> [code]text[/code]
    s = re.sub(r"`([^`]+)`", r"[code]\1[/code]", s)
    return s


def link_chapter_refs(
    bb: str,
    cslug: str,
    chapter_by_num: dict[tuple[str, int], dict[str, Any]],
) -> str:
    """Turn NPC chapter citations like `[ch 030 / 030.02; ch 053 / 053.01]` into World Anvil @[...](report:UUID) mentions."""
    def replace_ch_token(m: re.Match[str]) -> str:
        prefix = m.group(1)
        num_str = m.group(2)
        num = int(num_str)
        rec = chapter_by_num.get((cslug, num))
        if not rec or not rec.get("id"):
            return m.group(0)
        return f"@[{prefix}{num_str}](report:{rec['id']})"

    def replace_bracket_block(m: re.Match[str]) -> str:
        inner = m.group(1)
        linked = re.sub(r"\b(ch\.?\s+)(\d{1,3})\b", replace_ch_token, inner, flags=re.IGNORECASE)
        if linked != inner:
            # Use parentheses around the citation so @[...](report:...) isn't nested inside [...]
            return f"({linked})"
        return m.group(0)

    # Convert citation brackets like [ch 030 / 030.02; ch 053 / 053.01]
    bb = re.sub(r"\[(ch\.?\s+\d{1,3}[^\]]*)\]", replace_bracket_block, bb, flags=re.IGNORECASE)
    return bb


def md_to_bbcode(md: str, drop_first_h1: bool = False) -> str:
    lines = md.splitlines()
    out: list[str] = []
    in_list = False
    dropped_h1 = False

    def close_list() -> None:
        nonlocal in_list
        if in_list:
            out.append("[/ul]")
            in_list = False

    for raw in lines:
        line = raw.rstrip()
        if not line.strip():
            close_list()
            out.append("")
            continue

        # Headings
        hm = re.match(r"^(#{1,4})\s+(.*)$", line)
        if hm:
            close_list()
            lvl = len(hm.group(1))
            txt = _inline_md_to_bbcode(hm.group(2).strip())
            if lvl == 1 and drop_first_h1 and not dropped_h1:
                dropped_h1 = True
                continue
            tag = f"h{min(lvl, 4)}"
            out.append(f"[{tag}]{txt}[/{tag}]")
            continue

        # Blockquote
        if line.lstrip().startswith("> "):
            close_list()
            q = _inline_md_to_bbcode(line.lstrip()[2:].strip())
            out.append(f"[quote]{q}[/quote]")
            continue

        # Bullet list
        lm = re.match(r"^\s*[-*]\s+(.*)$", line)
        if lm:
            if not in_list:
                out.append("[ul]")
                in_list = True
            out.append(f"[li]{_inline_md_to_bbcode(lm.group(1).strip())}[/li]")
            continue

        close_list()
        out.append(_inline_md_to_bbcode(line))

    close_list()
    # Collapse excessive blank lines
    res = "\n".join(out)
    res = re.sub(r"\n{3,}", "\n\n", res).strip()
    return res


def content_hash(payload: dict[str, Any]) -> str:
    return hashlib.sha256(json.dumps(payload, sort_keys=True).encode("utf-8")).hexdigest()[:16]


def load_state(path: pathlib.Path) -> dict[str, Any]:
    if path.exists():
        return json.loads(path.read_text(encoding="utf-8"))
    return {"categories": {}, "articles": {}, "timelines": {}, "histories": {}}


def save_state(path: pathlib.Path, state: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(state, indent=2, sort_keys=True), encoding="utf-8")


def ensure_category(
    client: WorldAnvilClient,
    world_id: str,
    state: dict[str, Any],
    key: str,
    title: str,
    parent_id: str | None = None,
    position: int = 100,
) -> str:
    existing = state["categories"].get(key)
    if existing and existing.get("id"):
        if existing.get("position") != position:
            client.request("PATCH", f"category?id={existing['id']}", {"position": position})
            existing["position"] = position
            print(f"  [category] updated position '{title}' -> {position}")
        return existing["id"]

    body: dict[str, Any] = {
        "title": title,
        "world": {"id": world_id},
        "state": "public",
        "position": position,
    }
    if parent_id:
        body["parent"] = {"id": parent_id}

    res = client.request("PUT", "category", body)
    cid = res["id"]
    state["categories"][key] = {"id": cid, "title": title, "url": res.get("url"), "position": position}
    print(f"  [category] created '{title}' -> {cid}")
    return cid


def upsert_article(
    client: WorldAnvilClient,
    world_id: str,
    state: dict[str, Any],
    key: str,
    title: str,
    template_type: str,
    content_bb: str,
    category_id: str | None = None,
    tags: str = "",
    subheading: str = "",
    portrait_id: int | None = None,
    extra_fields: dict[str, Any] | None = None,
) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "title": title,
        "templateType": template_type,
        "world": {"id": world_id},
        "state": "public",
        "isDraft": False,
        "isWip": False,
        "content": content_bb,
    }
    if category_id:
        payload["category"] = {"id": category_id}
    if tags:
        payload["tags"] = tags
    if subheading:
        payload["subheading"] = subheading
    if portrait_id is not None:
        payload["portrait"] = {"id": portrait_id}
    if extra_fields:
        payload.update(extra_fields)

    h = content_hash(payload)
    rec = state["articles"].get(key)
    if rec and rec.get("id") and rec.get("hash") == h:
        print(f"  [skip] {key} (unchanged)")
        return rec

    if rec and rec.get("id"):
        patch_body = {k: v for k, v in payload.items() if k not in ("world", "templateType")}
        res = client.request("PATCH", f"article?id={rec['id']}", patch_body)
        rec = {"id": rec["id"], "title": title, "url": res.get("url", rec.get("url")), "hash": h}
        state["articles"][key] = rec
        print(f"  [updated] {key} -> {rec['url']}")
        return rec

    res = client.request("PUT", "article", payload)
    rec = {"id": res["id"], "title": title, "url": res.get("url"), "hash": h}
    state["articles"][key] = rec
    print(f"  [created] {key} -> {rec['url']}")
    return rec


def _parse_campaign_date(
    date_str: str,
    calendar_kind: str = "harptos",
    fallback_year: int | None = None,
) -> tuple[int, int, int] | None:
    """Parse a Harptos (DR), Greyhawk (CY), or Barovia ('Day N') date into (year, month 1..12, day)."""
    cleaned = re.sub(r"[*_`]", "", date_str).strip()
    cleaned = re.sub(r"^(?:about|on or before|circa|~)\s+", "", cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r",.*$", "", cleaned).strip()

    if calendar_kind == "barovia":
        dm = re.search(r"day\s+(\d{1,3})", cleaned, flags=re.IGNORECASE)
        if not dm:
            return None
        return (598, 1, int(dm.group(1)))

    months = GREYHAWK_MONTHS if calendar_kind == "greyhawk" else HARPTOS_MONTHS
    festivals = GREYHAWK_FESTIVALS if calendar_kind == "greyhawk" else HARPTOS_FESTIVALS

    dm = re.search(
        r"^(?:(\d{1,2})\s+)?([A-Za-z][A-Za-z' ]+?)(?:\s+(\d{3,4})(?:\s*(?:DR|CY))?)?$",
        cleaned,
    )
    if not dm:
        return None
    month_name = dm.group(2).strip().lower()
    day = int(dm.group(1)) if dm.group(1) else (31 if month_name in festivals else 1)
    year = int(dm.group(3)) if dm.group(3) else fallback_year
    if year is None or month_name not in months:
        return None
    return (year, months[month_name], day)


def classify_event_significance(camp_slug: str, group_id: str, what: str) -> int:
    """Classify event scope for World Anvil timeline significance (0..3 scale).

    0 = Local / Personal  (party-scale quests, downtime, travel)
    1 = Regional          (town / regional crises & major dungeons)
    2 = National          (major faction / city-state / realm politics)
    3 = Global            (realm-wide turning points affecting everyone)
    """
    w = what.lower()
    g = group_id.lower()

    # Global / realm-wide turning points (3)
    global_keywords = (
        "first council of waterdeep",
        "third council",
        "the maelstrom",
        "the wedding feast",
        "twelve seconds",
        "end of strahd",
        "graz'zt",
        "maerimydra falls",
    )
    if (
        w in ("sloobludop", "zuggtmoy")
        or any(k in w for k in global_keywords)
        or (camp_slug == "original-group-toee" and g == "zugg")
        or (camp_slug == "drow-empire" and g == "lolth")
    ):
        return 3

    # Downtime / travel / personal interludes are Local / Personal (0)
    local_keywords = (
        "downtime",
        "long rest",
        "on foot",
        "surface road",
        "road to",
        "south on the high road",
        "out along",
        "overland to",
        "up the river",
        "back to",
        "back, and on to",
        "errands",
        "dessert, tea",
        "stakeout",
        "interludes",
        "voyage of captain",
        "across the darklake",
        "through the fungus",
        "the rope, the roper",
        "camp on the moonsea",
        "a play is agreed",
        "opening night",
        "home as dragon-slayers",
        "the intervention",
        "day one",
        "only viable shipper",
        "outside leilon",
        "wayside inn",
        "shopping at walter",
        "seven days in hiding",
        "waiting for the portal",
        "questions for halete",
        "on to fax",
    )
    if any(k in w for k in local_keywords):
        return 0

    if camp_slug == "todq":
        if g == "phlan":
            return 0
        if g in ("camp", "caravan", "naerytar"):
            return 1
        if g in ("skyreach", "ice", "councils", "thay"):
            return 2

    if camp_slug == "stormgiants":
        if g == "llorkh":
            return 0
        if g == "parnast":
            return 1 if ("battle for parnast" in w or "unseelie" in w) else 0
        if g in ("triboar", "mounds"):
            return 1
        if g == "north":
            return 2 if "eye of the all-father" in w else 1
        if g in ("bob", "sea", "ascore"):
            return 2

    if camp_slug == "out-of-the-abyss":
        if g in ("capt", "road", "black"):
            return 0
        if g in ("lake", "grove", "mantol"):
            return 1
        if g in ("keep", "gaunt"):
            return 2

    if camp_slug == "Phandalin":
        if g in ("arrive", "storm", "grove", "wood"):
            return 0
        if g in ("axe", "dragon", "thunder", "city"):
            return 1

    if camp_slug == "Hillsfar":
        if g in ("clover", "stop"):
            return 0
        if g in ("hills", "elven", "zort", "river"):
            return 1
        if g in ("maer", "under"):
            return 2

    if camp_slug == "obelisk":
        if g in ("road", "town", "east"):
            return 0
        if g == "castle":
            return 1

    if camp_slug == "toee":
        if g in ("hommlet", "road", "sheernobb", "monastery"):
            return 0
        if g in ("nulb", "earth"):
            return 1
        if g in ("war", "rule"):
            return 2

    if camp_slug == "original-group-toee":
        if g == "nulb":
            return 2 if "battle of nulb" in w else 0
        if g == "temple":
            return 2 if "prince thrommel" in w else 1
        if g in ("greater", "earth", "water", "air", "fire"):
            return 2

    if camp_slug == "drow-empire":
        if g == "farjvad":
            return 0
        if g in ("fax", "isle", "forge", "fey", "giants"):
            return 1
        if g in ("vallaki", "lizard", "rampart", "capital"):
            if "citadel falls" in w or "empress" in w:
                return 3
            return 2

    if camp_slug == "curse-of-strahd":
        if g in ("death", "village"):
            return 0
        if g in ("vallaki", "west", "hunt"):
            return 1
        if g in ("castle", "argyn", "north"):
            return 2

    return 1


def parse_campaign_calendar(
    cal_path: pathlib.Path, camp_slug: str, camp_tag: str = ""
) -> list[dict[str, Any]]:
    """Parse notes/handouts/player_calendar.json (preferred) or docs/arcs/calendar.md."""
    if not cal_path.exists():
        return []
    events: list[dict[str, Any]] = []
    prefix = f"[{camp_tag}] " if camp_tag else ""
    tl_key = CAMPAIGN_TIMELINE.get(camp_slug, "main")
    cal_kind = "greyhawk" if tl_key == "greyhawk" else ("barovia" if tl_key == "barovia" else "harptos")

    if cal_path.suffix.lower() == ".json":
        data = json.loads(cal_path.read_text(encoding="utf-8"))
        groups = {g["id"]: g.get("name", "") for g in data.get("groups", []) if isinstance(g, dict) and g.get("id")}
        era_suffix = " CY" if cal_kind == "greyhawk" else (" DR" if cal_kind == "harptos" else "")

        for idx, ev in enumerate(data.get("events", []), 1):
            from_str = str(ev.get("from", "")).strip()
            to_str = str(ev.get("to", "")).strip()
            parsed = _parse_campaign_date(from_str, calendar_kind=cal_kind)
            if not parsed:
                continue
            year, month, day = parsed
            what = str(ev.get("what", "")).strip()
            chapters = str(ev.get("chapters", "")).strip()
            desc = str(ev.get("desc", "")).strip()
            group_id = str(ev.get("group", "")).strip()
            arc_name = groups.get(group_id, "")
            if not to_str or to_str == from_str:
                display_date = f"{from_str}{era_suffix}"
            else:
                display_date = f"{from_str} – {to_str}{era_suffix}"
            title = f"{prefix}{what}" if what else f"{prefix}{chapters}"
            parts = []
            if chapters:
                parts.append(f"**{chapters}**" + (f" ({arc_name})" if arc_name else ""))
            if desc:
                parts.append(desc)
            events.append(
                {
                    "key": f"{camp_slug}:ev:{idx}:{year}-{month}-{day}",
                    "timeline": tl_key,
                    "title": title[:120],
                    "year": str(year),
                    "month": month,
                    "day": day,
                    "display_date": display_date,
                    "content": "\n\n".join(parts) or title,
                    "significance": classify_event_significance(camp_slug, group_id, what),
                    "tags": camp_tag,
                }
            )

        # Also parse companion multi-realm calendar parts (e.g. drow-empire/player_calendar_beyond.json)
        for part_name in data.get("parts", []):
            part_path = cal_path.parent / part_name
            if not part_path.exists():
                continue
            pdata = json.loads(part_path.read_text(encoding="utf-8"))
            pgroups = {g["id"]: g.get("name", "") for g in pdata.get("groups", []) if isinstance(g, dict) and g.get("id")}
            prealms = {r["id"]: r.get("name", "") for r in pdata.get("realms", []) if isinstance(r, dict) and r.get("id")}
            # Place off-Oerth events chronologically between 18 Goodmonth 595 and 15 Fireseek 596 CY
            # using days 19..30 of Goodmonth (month 8) 595 so they sort cleanly between Ch. 26 and Ch. 52.
            for b_idx, ev in enumerate(pdata.get("events", []), 1):
                from_str = str(ev.get("from", "")).strip()
                to_str = str(ev.get("to", "")).strip()
                what = str(ev.get("what", "")).strip()
                chapters = str(ev.get("chapters", "")).strip()
                desc = str(ev.get("desc", "")).strip()
                group_id = str(ev.get("group", "")).strip()
                realm_id = str(ev.get("realm", "")).strip()
                arc_name = pgroups.get(group_id, "")
                realm_name = prealms.get(realm_id, "Beyond Oerth")
                day_span = from_str if (not to_str or to_str == from_str) else f"{from_str}–{to_str}"
                display_date = f"Beyond Oerth ({realm_name}, {day_span})"
                title = f"{prefix}{what}" if what else f"{prefix}{chapters}"
                parts = []
                if chapters:
                    parts.append(f"**{chapters}**" + (f" ({arc_name})" if arc_name else ""))
                if desc:
                    parts.append(desc)
                # Spread across Goodmonth 19..28 then Harvester 1..28 of 595 CY
                sort_day = 18 + b_idx
                sort_month = 8 if sort_day <= 28 else 9
                sort_day = sort_day if sort_day <= 28 else (sort_day - 28)
                events.append(
                    {
                        "key": f"{camp_slug}:beyond:{b_idx}:595-{sort_month}-{sort_day}",
                        "timeline": tl_key,
                        "title": title[:120],
                        "year": "595",
                        "month": sort_month,
                        "day": sort_day,
                        "display_date": display_date,
                        "content": "\n\n".join(parts) or title,
                        "significance": classify_event_significance(camp_slug, group_id, what),
                        "tags": camp_tag,
                    }
                )

        return events

    # Fallback: Markdown table in docs/arcs/calendar.md or *calendar*.md
    text = cal_path.read_text(encoding="utf-8")
    current_year: int | None = None
    era_suffix = " CY" if cal_kind == "greyhawk" else (" DR" if cal_kind == "harptos" else "")
    for idx, line in enumerate(text.splitlines(), 1):
        ym = re.search(r"\b(14\d\d|13\d\d|5\d\d)\s*(?:DR|CY)\b", line)
        if (line.startswith("#") or line.startswith(">")) and ym:
            current_year = int(ym.group(1))
        if line.strip().startswith("|") and "---" not in line:
            cols = [c.strip() for c in line.strip().strip("|").split("|")]
            if len(cols) >= 6 and cols[0].lower() not in ("ch.", "chapter", "date", "harptos date"):
                # | Ch. | Days | Starts | Ends | How dated | Basis | Source |
                parsed = _parse_campaign_date(cols[2], calendar_kind=cal_kind, fallback_year=current_year)
                if not parsed:
                    parsed = _parse_campaign_date(cols[3], calendar_kind=cal_kind, fallback_year=current_year)
                if parsed:
                    year, month, day = parsed
                    current_year = year
                    ch_label = f"Ch. {cols[0]}"
                    basis = re.sub(r"[*_`]", "", cols[5]).strip()
                    display_date = cols[2] if cols[2] not in ("?", "—", "") else cols[3]
                    events.append(
                        {
                            "key": f"{camp_slug}:ev:{idx}:{year}-{month}-{day}",
                            "timeline": tl_key,
                            "title": f"{prefix}{ch_label}: {basis}"[:120],
                            "year": str(year),
                            "month": month,
                            "day": day,
                            "display_date": f"{display_date}{era_suffix}",
                            "content": f"**{ch_label}** ({cols[2]} – {cols[3]})\n\n{basis}",
                            "significance": 1,
                            "tags": camp_tag,
                        }
                    )
    return events


def find_calendar_file(campaigns_repo: pathlib.Path, camp_slug: str) -> pathlib.Path | None:
    camp_dir = campaigns_repo / camp_slug
    preferred = [
        camp_dir / "notes" / "handouts" / "player_calendar.json",
        camp_dir / "docs" / "arcs" / "calendar.md",
    ]
    for p in preferred:
        if p.exists():
            return p
    for pat in ("*calendar*.md", "notes/*calendar*.md", "notes/**/*calendar*.md"):
        hits = sorted(camp_dir.glob(pat))
        if hits:
            return hits[0]
    return None


def main() -> None:
    ap = argparse.ArgumentParser(description="Sync campaigns-public to World Anvil (Boromir v2 API)")
    ap.add_argument("--world-id", required=True, help="Target World Anvil world UUID")
    ap.add_argument("--campaigns", required=True, help="Comma-separated campaign slugs (e.g. todq,stormgiants)")
    ap.add_argument("--config", required=True, type=pathlib.Path, help="Path to kanka-world.yaml config")
    ap.add_argument("--public-repo", type=pathlib.Path, default=DEFAULT_PUBLIC_REPO)
    ap.add_argument("--campaigns-repo", type=pathlib.Path, default=DEFAULT_CAMPAIGNS_REPO)
    ap.add_argument("--state-file", type=pathlib.Path, default=None)
    ap.add_argument("--limit-chapters", type=int, default=None)
    ap.add_argument("--only-npcs", default=None, help="Comma-separated NPC slugs to sync")
    ap.add_argument("--limit-events", type=int, default=None)
    ap.add_argument("--skip-chapters", action="store_true")
    ap.add_argument("--skip-npcs", action="store_true")
    ap.add_argument("--skip-timeline", action="store_true")
    ap.add_argument(
        "--portrait-base-url",
        default="",
        help="Optional public base URL for externally hosted portraits (e.g. https://raw.githubusercontent.com/kostadis/campaigns-public/main/portraits)",
    )
    ap.add_argument("--pacing", type=float, default=0.5)
    args = ap.parse_args()

    app_key = os.environ.get("WORLDANVIL_RAW_APP_KEY") or os.environ.get("WORLDANVIL_APP_KEY")
    auth_tok = os.environ.get("WORLDANVIL_RAW_AUTH_TOKEN") or os.environ.get("WORLDANVIL_AUTH_TOKEN")
    if not (app_key and auth_tok):
        sys.exit("Error: WORLDANVIL_RAW_APP_KEY and WORLDANVIL_RAW_AUTH_TOKEN must be set.")

    cfg = yaml.safe_load(args.config.read_text(encoding="utf-8"))
    camp_cfgs = cfg.get("campaigns", {})
    camp_slugs = [c.strip() for c in args.campaigns.split(",") if c.strip()]
    only_npcs = {s.strip() for s in args.only_npcs.split(",") if s.strip()} if args.only_npcs else None

    state_file = args.state_file or (DEFAULT_STATE_DIR / f"worldanvil-world-{args.world_id}.json")
    state = load_state(state_file)
    client = WorldAnvilClient(app_key, auth_tok, pacing=args.pacing)

    # Index any existing gallery images in the target World Anvil world by lowercase stem/title
    gallery_images = client.list_paginated("world/images", args.world_id)
    img_by_slug: dict[str, int] = {}
    for im in gallery_images:
        iid = im.get("id")
        if not iid:
            continue
        for cand in (im.get("title"), im.get("filename")):
            if cand:
                stem = pathlib.Path(str(cand)).stem.lower().replace("_", "-")
                img_by_slug[stem] = int(iid)
    print(f"Indexed {len(gallery_images)} existing World Anvil gallery images.")

    # Top-level categories
    cat_campaigns = ensure_category(client, args.world_id, state, "root:campaigns", "Campaigns", position=10)
    cat_characters = ensure_category(client, args.world_id, state, "root:characters", "Characters", position=20)
    cat_npcs = ensure_category(client, args.world_id, state, "chars:npcs", "NPCs", parent_id=cat_characters, position=20)
    save_state(state_file, state)

    # 1. Chapters
    if not args.skip_chapters:
        for idx, cslug in enumerate(camp_slugs):
            ccfg = camp_cfgs.get(cslug, {})
            ctitle = ccfg.get("title", cslug)
            ctag = ccfg.get("tag", ctitle)
            cat_camp = ensure_category(
                client,
                args.world_id,
                state,
                f"camp:{cslug}",
                ctitle,
                parent_id=cat_campaigns,
                position=CAMPAIGN_POSITIONS.get(cslug, 10 + idx * 10),
            )
            cat_ch = ensure_category(
                client, args.world_id, state, f"camp:{cslug}:chapters", f"{ctitle} — Chapters", parent_id=cat_camp, position=10
            )
            sum_dir = args.public_repo / cslug / "summaries"
            if not sum_dir.exists():
                print(f"[warn] no summaries dir for {cslug}: {sum_dir}")
                continue
            files = sorted(sum_dir.glob("*.md"))
            if args.limit_chapters is not None:
                files = files[: args.limit_chapters]
            print(f"\n=== Syncing {len(files)} chapters for {ctitle} ===")
            for ch_idx, f in enumerate(files, 1):
                meta, body = strip_frontmatter_and_comments(f.read_text(encoding="utf-8"))
                # Extract H1 title if present
                h1 = re.search(r"^#\s+(.+)$", body, flags=re.MULTILINE)
                title = h1.group(1).strip() if h1 else f.stem
                # Zero-pad single-digit Chapter numbers (Chapter 1 -> Chapter 01) so alphabetical views also sort in order
                title = re.sub(r"^(Chapter\s+)(\d)\b", r"\g<1>0\2", title)
                pm = re.match(r"^0*(\d+)-", f.stem)
                ch_pos = int(pm.group(1)) if pm else ch_idx
                bb = md_to_bbcode(body, drop_first_h1=True)
                upsert_article(
                    client,
                    args.world_id,
                    state,
                    key=f"ch:{cslug}:{f.stem}",
                    title=title,
                    template_type="report",
                    content_bb=bb,
                    category_id=cat_ch,
                    tags=f"{ctag}, chapter",
                    subheading=ctitle,
                    extra_fields={"position": ch_pos},
                )
                save_state(state_file, state)

    # 2. NPCs (merged across campaigns by frontmatter subject / merge_into, honoring disambiguate)
    if not args.skip_npcs:
        disambig: dict[str, str] = cfg.get("disambiguate", {}) or {}
        merge_into: dict[str, str] = cfg.get("merge_into", {}) or {}
        slug_campaigns: dict[str, set[str]] = {}
        for cslug in camp_slugs:
            npc_dir = args.public_repo / cslug / "npcs"
            if not npc_dir.exists():
                continue
            for f in sorted(npc_dir.glob("*.md")):
                slug_campaigns.setdefault(f.stem, set()).add(cslug)

        merged_npcs: dict[str, list[tuple[str, dict[str, Any], str]]] = {}
        name_overrides: dict[str, str] = {}
        legacy_campaigns = {"todq", "stormgiants", "out-of-the-abyss", "Phandalin"}
        for cslug in camp_slugs:
            npc_dir = args.public_repo / cslug / "npcs"
            if not npc_dir.exists():
                continue
            for f in sorted(npc_dir.glob("*.md")):
                slug = f.stem
                meta, body = strip_frontmatter_and_comments(f.read_text(encoding="utf-8"))
                subject_slug = re.sub(r"[^a-z0-9]+", "-", str(meta.get("subject") or "").lower()).strip("-")
                target_merge = merge_into.get(f"{cslug}/{slug}")
                dname = disambig.get(f"{cslug}/{slug}")
                if target_merge:
                    merge_key = str(target_merge).strip()
                elif dname:
                    dname = str(dname).strip()
                    if f"npc:{slug}" in state["articles"] and cslug in legacy_campaigns:
                        merge_key = slug
                        if len(slug_campaigns.get(slug, set())) > 1:
                            name_overrides[merge_key] = dname
                    else:
                        merge_key = re.sub(r"[^a-z0-9]+", "-", dname.lower()).strip("-")
                        name_overrides[merge_key] = dname
                elif f"npc:{slug}" in state["articles"]:
                    merge_key = slug
                else:
                    merge_key = subject_slug or slug
                if only_npcs is not None and slug not in only_npcs and merge_key not in only_npcs:
                    continue
                merged_npcs.setdefault(merge_key, []).append((cslug, meta, body))

        # Index locally staged public portraits (shared portraits/ + per-campaign portraits/<slug>/)
        public_portraits: dict[str, str] = {}
        portrait_base = args.portrait_base_url.rstrip("/")
        portraits_dir = args.public_repo / "portraits"
        if portrait_base and portraits_dir.exists():
            for pf in sorted(portraits_dir.iterdir()):
                if pf.is_file() and pf.suffix.lower() in (".jpg", ".jpeg", ".png", ".webp"):
                    public_portraits[pf.stem.lower().replace("_", "-")] = f"{portrait_base}/{pf.name}"
            for cslug in camp_slugs:
                for sub_name in (cslug, cslug.lower()):
                    sub_dir = portraits_dir / sub_name
                    if sub_dir.is_dir():
                        for pf in sorted(sub_dir.iterdir()):
                            if pf.is_file() and pf.suffix.lower() in (".jpg", ".jpeg", ".png", ".webp"):
                                public_portraits[pf.stem.lower().replace("_", "-")] = f"{portrait_base}/{sub_name}/{pf.name}"
                        break

        # Build (campaign_slug, chapter_num) -> chapter article record for @[...](report:UUID) mentions
        chapter_by_num: dict[tuple[str, int], dict[str, Any]] = {}
        for akey, arec in state.get("articles", {}).items():
            cm = re.match(r"^ch:([^:]+):0*(\d+)-", akey)
            if cm and isinstance(arec, dict) and arec.get("id"):
                chapter_by_num[(cm.group(1), int(cm.group(2)))] = arec

        # Create per-campaign sub-categories under Characters -> NPCs (plus Cross-Campaign for shared NPCs)
        cat_npc_by_camp: dict[str, str] = {}
        cat_npc_cross: str | None = None
        needed_npc_camps = {entries[0][0] for entries in merged_npcs.values() if len(entries) == 1}
        has_cross = any(len(entries) > 1 for entries in merged_npcs.values())
        if has_cross:
            cat_npc_cross = ensure_category(
                client, args.world_id, state, "chars:npcs:cross-campaign", "Cross-Campaign", parent_id=cat_npcs, position=5
            )
        for idx, cslug in enumerate(camp_slugs):
            if cslug in needed_npc_camps:
                ctitle = camp_cfgs.get(cslug, {}).get("title", cslug)
                cat_npc_by_camp[cslug] = ensure_category(
                    client,
                    args.world_id,
                    state,
                    f"chars:npcs:{cslug}",
                    ctitle,
                    parent_id=cat_npcs,
                    position=CAMPAIGN_POSITIONS.get(cslug, 10 + idx * 10),
                )
        save_state(state_file, state)

        merge_targets = set(merge_into.values())
        print(f"\n=== Syncing {len(merged_npcs)} NPCs ===")
        for slug, entries in sorted(merged_npcs.items()):
            entries = sorted(entries, key=lambda e: CAMPAIGN_POSITIONS.get(e[0], 999))
            existing_title = state["articles"].get(f"npc:{slug}", {}).get("title") if slug in merge_targets else None
            display_name = name_overrides.get(slug) or existing_title or entries[0][1].get("subject") or slug.replace("-", " ").title()
            tags_list = []
            sections: list[str] = []
            for cslug, meta, body in entries:
                ctitle = camp_cfgs.get(cslug, {}).get("title", cslug)
                ctag = camp_cfgs.get(cslug, {}).get("tag", ctitle)
                tags_list.append(ctag)
                bb = md_to_bbcode(body, drop_first_h1=True)
                bb = link_chapter_refs(bb, cslug, chapter_by_num)
                ch_nums = meta.get("chapters")
                if isinstance(ch_nums, list) and ch_nums:
                    ch_links = []
                    for cn in ch_nums:
                        try:
                            n = int(cn)
                        except (TypeError, ValueError):
                            continue
                        rec = chapter_by_num.get((cslug, n))
                        if rec and rec.get("id"):
                            ch_links.append(f"@[Ch. {n}](report:{rec['id']})")
                        else:
                            ch_links.append(f"Ch. {n}")
                    if ch_links:
                        bb = f"[b]Chapters:[/b] {', '.join(ch_links)}\n\n{bb}"
                if len(entries) > 1:
                    sections.append(f"[h1]{ctitle}[/h1]\n{bb}")
                else:
                    sections.append(bb)

            full_bb = "\n\n[hr]\n\n".join(sections)
            if len(entries) > 1:
                full_bb = f"[articletoc]\n\n{full_bb}"
            norm_slug = slug.lower().replace("_", "-")
            portrait_id = img_by_slug.get(norm_slug)
            extra: dict[str, Any] = {}
            if portrait_id is None and norm_slug in public_portraits:
                full_bb = f"[img:{public_portraits[norm_slug]}|right|300]\n\n{full_bb}"
                extra["sidepanelcontenttop"] = ""
            npc_cat_id = cat_npc_cross if (len(entries) > 1 and cat_npc_cross) else cat_npc_by_camp.get(entries[0][0], cat_npcs)
            upsert_article(
                client,
                args.world_id,
                state,
                key=f"npc:{slug}",
                title=display_name,
                template_type="person",
                content_bb=full_bb,
                category_id=npc_cat_id,
                tags=", ".join(dict.fromkeys(tags_list + ["NPC"])),
                subheading=" / ".join(dict.fromkeys(tags_list)),
                portrait_id=portrait_id,
                extra_fields=extra or None,
            )
            save_state(state_file, state)

    # 3. Timelines & Historical Events (separated by calendar system: Harptos / Greyhawk CY / Barovia Days)
    if not args.skip_timeline:
        all_events: list[dict[str, Any]] = []
        for cslug in camp_slugs:
            ccfg = camp_cfgs.get(cslug, {})
            ctag = ccfg.get("tag", ccfg.get("title", cslug))
            cal_file = find_calendar_file(args.campaigns_repo, cslug)
            if cal_file:
                evs = parse_campaign_calendar(cal_file, cslug, camp_tag=ctag)
                all_events.extend(evs)
        if args.limit_events is not None:
            all_events = all_events[: args.limit_events]

        needed_timelines = list(
            dict.fromkeys(
                t
                for ev in all_events
                for t in ([ev.get("timeline", "main")] + CAMPAIGN_EXTRA_TIMELINES.get(ev["key"].split(":")[0], []))
            )
        )
        tl_ids: dict[str, str] = {}
        for tl_key in needed_timelines:
            tl_rec = state["timelines"].get(tl_key)
            if not tl_rec:
                tdef = TIMELINE_DEFS.get(
                    tl_key,
                    {
                        "title": f"Timeline ({tl_key})",
                        "center_year": 1492,
                        "description": "",
                    },
                )
                tl = client.request(
                    "PUT",
                    "timeline",
                    {
                        "title": tdef["title"],
                        "world": {"id": args.world_id},
                        "state": "public",
                        "type": "traditional",
                        "displayRenderType": "chronological",
                        "displayCenterYear": tdef["center_year"],
                        "description": tdef["description"],
                    },
                )
                tl_rec = {"id": tl["id"], "title": tl.get("title"), "url": tl.get("url")}
                state["timelines"][tl_key] = tl_rec
                save_state(state_file, state)
                print(f"\n[timeline:{tl_key}] created '{tdef['title']}' -> {tl_rec['url']}")
            tl_ids[tl_key] = tl_rec["id"]

        # Index existing histories by camp:(ev|beyond):idx prefix so date fixes PATCH in-place without duplicating
        hist_by_prefix: dict[str, tuple[str, dict[str, Any]]] = {}
        for hkey, hrec in list(state["histories"].items()):
            pm = re.match(r"^([^:]+:(?:ev|beyond):\d+):", hkey)
            if pm and isinstance(hrec, dict) and hrec.get("id"):
                hist_by_prefix[pm.group(1)] = (hkey, hrec)

        print(f"\n=== Syncing {len(all_events)} timeline events across {len(needed_timelines)} timeline(s) ===")
        for ev in all_events:
            cslug_ev = ev["key"].split(":")[0]
            ev_tl_keys = list(dict.fromkeys([ev.get("timeline", "main")] + CAMPAIGN_EXTRA_TIMELINES.get(cslug_ev, [])))
            bb_content = _inline_md_to_bbcode(ev["content"])
            body = {
                "title": ev["title"],
                "world": {"id": args.world_id},
                "state": "public",
                "year": ev["year"],
                "month": ev["month"],
                "day": ev["day"],
                "displayDateName": ev["display_date"],
                "content": bb_content,
                "fullcontent": bb_content,
                "significance": ev.get("significance", 1),
                "tags": ev.get("tags", ""),
                "timelines": [{"id": tl_ids[k]} for k in ev_tl_keys],
            }
            h = content_hash(body)
            pm = re.match(r"^([^:]+:(?:ev|beyond):\d+):", ev["key"])
            existing_key, existing_rec = hist_by_prefix.get(pm.group(1), (None, None)) if pm else (None, None)
            if existing_rec and existing_rec.get("hash") == h:
                print(f"  [skip] {ev['title']}")
                continue
            if existing_rec and existing_rec.get("id"):
                patch_body = {k: v for k, v in body.items() if k != "world"}
                res = client.request("PATCH", f"history?id={existing_rec['id']}", patch_body)
                if existing_key and existing_key != ev["key"]:
                    state["histories"].pop(existing_key, None)
                state["histories"][ev["key"]] = {
                    "id": existing_rec["id"],
                    "title": ev["title"],
                    "url": res.get("url", existing_rec.get("url")),
                    "hash": h,
                }
                save_state(state_file, state)
                print(f"  [updated event] {ev['display_date']} — {ev['title']}")
                continue

            res = client.request("PUT", "history", body)
            state["histories"][ev["key"]] = {"id": res["id"], "title": ev["title"], "url": res.get("url"), "hash": h}
            save_state(state_file, state)
            print(f"  [event] {ev['display_date']} — {ev['title']} -> {res.get('url')}")

    print("\nDone! State saved to:", state_file)


if __name__ == "__main__":
    main()
