#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.12"
# dependencies = [
#     "python-kanka>=2.6",
#     "PyYAML>=6.0",
# ]
# ///
"""Sync GM-reviewed Harptos player_calendar.json files into Kanka's Calendar of Harptos.

Creates one Kanka Event per calendar stretch (tagged with its campaign, with
GM-reviewed description and clickable links to synced chapters/characters) and
attaches a multi-day Reminder on the shared Calendar of Harptos so every stretch
appears directly on the Kanka calendar grid.

Re-runs update existing Events and Reminders in place using state saved under
~/.local/state/campaigns-public/.

Usage:
  kanka/sync-calendar-to-kanka.py --campaign-id 443045 --calendar-id 36825 \\
      --campaign stormgiants --calendar-json path/to/player_calendar.json --dry-run
"""
from __future__ import annotations

import argparse
import hashlib
import html
import json
import os
import re
import sys
import time
from pathlib import Path
from typing import Any

from kanka import KankaClient

STATE_DIR = Path.home() / ".local" / "state" / "campaigns-public"
TOKEN_FILE = Path.home() / ".config" / "kanka" / "token"

# 17-unit Harptos calendar matching Kanka Calendar 36825 (1-indexed months).
# In leap years (year % 4 == 0), month 10 (Midsummer) has 2 days: day 1 = Midsummer, day 2 = Shieldmeet.
HARPTOS_UNITS: list[tuple[str, int, bool]] = [
    ("Hammer", 30, False),
    ("Midwinter", 1, True),
    ("Alturiak", 30, False),
    ("Ches", 30, False),
    ("Tarsakh", 30, False),
    ("Greengrass", 1, True),
    ("Mirtul", 30, False),
    ("Kythorn", 30, False),
    ("Flamerule", 30, False),
    ("Midsummer", 1, True),
    ("Eleasis", 30, False),
    ("Eleint", 30, False),
    ("Highharvestide", 1, True),
    ("Marpenoth", 30, False),
    ("Uktar", 30, False),
    ("Feast of the Moon", 1, True),
    ("Nightal", 30, False),
]
UNIT_INDEX = {name.lower(): idx + 1 for idx, (name, _, _) in enumerate(HARPTOS_UNITS)}

# Kanka Reminder color names aligned with gm-player-calendar's 8 group slots.
GROUP_COLOURS = ["purple", "teal", "green", "yellow", "red", "blue", "orange", "pink"]


def load_token() -> str:
    token = os.environ.get("KANKA_TOKEN", "").strip()
    if not token and TOKEN_FILE.exists():
        token = TOKEN_FILE.read_text().strip()
    if not token:
        sys.exit("Missing KANKA_TOKEN env var.")
    return token


def month_length(year: int, month: int) -> int:
    _, base_len, _ = HARPTOS_UNITS[month - 1]
    if month == 10 and year % 4 == 0:
        return 2  # Midsummer (day 1) + Shieldmeet (day 2)
    return base_len


def parse_harptos_date(text: str) -> tuple[int, int, int]:
    """Parse '29 Alturiak 1492', 'Highharvestide 1492', 'Shieldmeet 1492' -> (year, month, day)."""
    s = text.strip()
    m = re.match(r"^(\d+)\s+(.+?)\s+(\d{3,4})$", s)
    if m:
        day = int(m.group(1))
        month_name = m.group(2).strip().lower()
        year = int(m.group(3))
        if month_name not in UNIT_INDEX:
            raise ValueError(f"Unknown Harptos month in {text!r}")
        return year, UNIT_INDEX[month_name], day

    m = re.match(r"^(.+?)\s+(\d{3,4})$", s)
    if m:
        fest = m.group(1).strip().lower()
        year = int(m.group(2))
        if fest == "shieldmeet":
            return year, 10, 2
        if fest not in UNIT_INDEX:
            raise ValueError(f"Unknown Harptos festival in {text!r}")
        return year, UNIT_INDEX[fest], 1

    raise ValueError(f"Cannot parse Harptos date: {text!r}")


def harptos_ordinal(year: int, month: int, day: int) -> int:
    """Convert (year, month, day) to a monotonic day number for exact span length."""
    # Count days from year 1 up to (year - 1)
    y_prev = year - 1
    days = y_prev * 365 + (y_prev // 4)
    for m in range(1, month):
        days += month_length(year, m)
    return days + day


def span_length(start: tuple[int, int, int], end: tuple[int, int, int]) -> int:
    diff = harptos_ordinal(*end) - harptos_ordinal(*start) + 1
    if diff < 1:
        raise ValueError(f"End date {end} is before start date {start}")
    return diff


def md5_obj(obj: Any) -> str:
    return hashlib.md5(json.dumps(obj, sort_keys=True).encode("utf-8")).hexdigest()


def load_json(path: Path, default: Any) -> Any:
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else default


def save_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2, sort_keys=True) + "\n", encoding="utf-8")


class Pacer:
    def __init__(self, delay: float):
        self.delay = max(0.0, delay)
        self.last = 0.0

    def wait(self) -> None:
        if self.delay <= 0:
            return
        now = time.monotonic()
        rem = self.delay - (now - self.last)
        if rem > 0:
            time.sleep(rem)
        self.last = time.monotonic()


def find_synced_chapter_links(chapters_str: str, campaign: str, world_state: dict[str, Any]) -> list[str]:
    """Return Kanka [entity:ID|Ch. N] links for any chapters referenced that exist in world_state."""
    nums = [int(n) for n in re.findall(r"\d+", chapters_str or "")]
    if not nums:
        return []
    # Expand simple ranges like 'Ch. 3–4' or 'Ch. 55–56'
    expanded: set[int] = set(nums)
    for m in re.finditer(r"(\d+)\s*[–-]\s*(\d+)", chapters_str or ""):
        a, b = int(m.group(1)), int(m.group(2))
        if 0 < b - a <= 20:
            expanded.update(range(a, b + 1))

    by_num: dict[int, tuple[int, str]] = {}
    for rel, rec in (world_state.get("summaries") or {}).items():
        if rec.get("campaign") != campaign:
            continue
        m = re.search(r"/(\d+)-session-", rel)
        if m and rec.get("entity_id"):
            by_num[int(m.group(1))] = (rec["entity_id"], rec["name"])

    links = []
    for n in sorted(expanded):
        if n in by_num:
            eid, name = by_num[n]
            links.append(f"[entity:{eid}|{name}]")
    return links


def sync_player_calendar(
    *,
    client: KankaClient | None,
    calendar_id: int,
    campaign: str,
    campaign_title: str,
    tag_id: int | None,
    cal_data: dict[str, Any],
    world_state: dict[str, Any],
    state: dict[str, Any],
    state_path: Path,
    dry_run: bool,
    pacer: Pacer,
) -> dict[str, int]:
    groups = {g["id"]: (idx, g["name"]) for idx, g in enumerate(cal_data.get("groups") or [])}
    events_state = state.setdefault("events", {})
    counts = {"created": 0, "updated": 0, "unchanged": 0}

    for idx, ev in enumerate(cal_data.get("events") or [], 1):
        start = parse_harptos_date(ev["from"])
        end = parse_harptos_date(ev["to"])
        length = span_length(start, end)
        g_idx, g_name = groups.get(ev.get("group", ""), (0, ""))
        colour = GROUP_COLOURS[g_idx % len(GROUP_COLOURS)]

        date_str = ev["from"] if ev["from"] == ev["to"] else f"{ev['from']} – {ev['to']}"
        chapters = ev.get("chapters") or ""
        title = ev["what"]
        desc = ev.get("desc") or ""

        ch_links = find_synced_chapter_links(chapters, campaign, world_state)
        parts = [f"<p><strong>{html.escape(date_str)} DR</strong>"]
        if chapters:
            parts[0] += f" · <em>{html.escape(chapters)}</em>"
        if g_name:
            parts[0] += f" · {html.escape(g_name)}"
        parts[0] += "</p>"
        if desc:
            parts.append(f"<p>{html.escape(desc)}</p>")
        if ch_links:
            parts.append("<p><strong>Linked Summaries:</strong> " + " · ".join(ch_links) + "</p>")
        entry_html = "\n".join(parts)

        key = f"{campaign}:{idx:02d}:{title.lower()}"
        event_payload: dict[str, Any] = {
            "name": title,
            "type": f"{campaign_title} Arc" if not g_name else g_name,
            "date": f"{date_str} DR",
            "entry": entry_html,
            "is_private": False,
        }
        if tag_id:
            event_payload["tags"] = [tag_id]

        reminder_payload = {
            "calendar_id": calendar_id,
            "year": start[0],
            "month": start[1],
            "day": start[2],
            "length": length,
            "colour": colour,
            "comment": f"{campaign_title} ({chapters}): {title}" if chapters else f"{campaign_title}: {title}",
            "is_private": False,
        }
        sig = md5_obj({"event": event_payload, "reminder": reminder_payload})
        rec = events_state.get(key) or {}
        if rec.get("sig") == sig and rec.get("id") and rec.get("reminder_id"):
            counts["unchanged"] += 1
            continue

        label = f"{start[0]}-{start[1]:02d}-{start[2]:02d} ({length:2d}d, {colour:<6}) {title}"
        if rec.get("id"):
            print(f"  update  event    {label}")
            counts["updated"] += 1
            if not dry_run and client:
                pacer.wait()
                e_obj = client.events.update(rec["id"], **event_payload)
                eid = e_obj.entity_id
                rem_id = rec.get("reminder_id")
                pacer.wait()
                if rem_id:
                    client._request("PATCH", f"entities/{eid}/reminders/{rem_id}", json=reminder_payload)
                else:
                    r = client._request("POST", f"entities/{eid}/reminders", json=reminder_payload)
                    rem_id = r["data"]["id"]
                events_state[key] = {"id": e_obj.id, "entity_id": eid, "reminder_id": rem_id, "sig": sig, "name": title}
                save_json(state_path, state)
        else:
            print(f"  create  event    {label}")
            counts["created"] += 1
            if not dry_run and client:
                pacer.wait()
                e_obj = client.events.create(**event_payload)
                eid = e_obj.entity_id
                pacer.wait()
                try:
                    r = client._request("POST", f"entities/{eid}/reminders", json=reminder_payload)
                except Exception:
                    reminder_payload["colour"] = "blue"
                    r = client._request("POST", f"entities/{eid}/reminders", json=reminder_payload)
                rem_id = r["data"]["id"]
                events_state[key] = {"id": e_obj.id, "entity_id": eid, "reminder_id": rem_id, "sig": sig, "name": title}
                save_json(state_path, state)

    return counts


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--campaign-id", type=int, required=True, help="Kanka campaign ID (e.g. 443045)")
    ap.add_argument("--calendar-id", type=int, required=True, help="Kanka Calendar ID (e.g. 36825)")
    ap.add_argument("--campaign", required=True, help="campaign dir key (e.g. stormgiants)")
    ap.add_argument("--campaign-title", required=True, help="display title (e.g. 'Storm Giants')")
    ap.add_argument("--tag-id", type=int, help="Kanka Tag ID for this campaign")
    ap.add_argument("--calendar-json", type=Path, required=True, help="path to player_calendar.json")
    ap.add_argument("--dry-run", action="store_true", help="preview without writing")
    ap.add_argument("--pacing", type=float, default=2.1, help="seconds between writes (default 2.1s)")
    ap.add_argument("--state-dir", type=Path, default=STATE_DIR,
                    help=f"state directory (default: {STATE_DIR})")
    args = ap.parse_args()
    sys.stdout.reconfigure(line_buffering=True)

    cal_data = json.loads(args.calendar_json.read_text(encoding="utf-8"))
    if cal_data.get("system") in ("greyhawk", "days", "realms"):
        sys.exit(f"This script currently targets Harptos calendars; got system={cal_data.get('system')!r}")

    world_state = load_json(args.state_dir / f"kanka-world-{args.campaign_id}.json", {})
    tag_id = args.tag_id or (world_state.get("tags", {}).get(args.campaign) or {}).get("id")

    state_path = args.state_dir / f"kanka-calendar-{args.campaign_id}.json"
    state = load_json(state_path, {"events": {}})
    client = None if args.dry_run else KankaClient(load_token(), args.campaign_id, enable_rate_limit_retry=True)
    pacer = Pacer(args.pacing)

    prefix = "[dry run] " if args.dry_run else ""
    print(f"{prefix}Syncing {args.calendar_json.name} ({args.campaign}) -> Kanka calendar {args.calendar_id}")
    counts = sync_player_calendar(
        client=client,
        calendar_id=args.calendar_id,
        campaign=args.campaign,
        campaign_title=args.campaign_title,
        tag_id=tag_id,
        cal_data=cal_data,
        world_state=world_state,
        state=state,
        state_path=state_path,
        dry_run=args.dry_run,
        pacer=pacer,
    )
    print(f"\n{prefix}Calendar Events: {counts['created']} created, {counts['updated']} updated, {counts['unchanged']} unchanged")
    if not args.dry_run:
        print(f"State saved: {state_path}")


if __name__ == "__main__":
    main()
