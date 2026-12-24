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

# 17-unit Harptos calendar (1-indexed months).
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

# 16-unit Greyhawk Common Year (CY) calendar: 12 x 28-day months + 4 x 7-day festival weeks = 364 days.
GREYHAWK_UNITS: list[tuple[str, int, bool]] = [
    ("Needfest", 7, True),
    ("Fireseek", 28, False),
    ("Readying", 28, False),
    ("Coldeven", 28, False),
    ("Growfest", 7, True),
    ("Planting", 28, False),
    ("Flocktime", 28, False),
    ("Wealsun", 28, False),
    ("Richfest", 7, True),
    ("Reaping", 28, False),
    ("Goodmonth", 28, False),
    ("Harvester", 28, False),
    ("Brewfest", 7, True),
    ("Patchwall", 28, False),
    ("Ready'reat", 28, False),
    ("Sunsebb", 28, False),
]
GREYHAWK_WEEKDAYS = ["Starday", "Sunday", "Moonday", "Godsday", "Waterday", "Earthday", "Freeday"]

CALENDAR_SYSTEMS: dict[str, dict[str, Any]] = {
    "harptos": {
        "units": HARPTOS_UNITS,
        "index": {name.lower(): idx + 1 for idx, (name, _, _) in enumerate(HARPTOS_UNITS)},
        "suffix": "DR",
        "title": "Calendar of Harptos",
        "weekdays": [f"Day {i}" for i in range(1, 11)],
    },
    "greyhawk": {
        "units": GREYHAWK_UNITS,
        "index": {name.lower(): idx + 1 for idx, (name, _, _) in enumerate(GREYHAWK_UNITS)},
        "suffix": "CY",
        "title": "Greyhawk Calendar (Common Year)",
        "weekdays": GREYHAWK_WEEKDAYS,
    },
}

# Kanka Reminder color names aligned with gm-player-calendar's 8 group slots.
GROUP_COLOURS = ["purple", "teal", "green", "yellow", "red", "blue", "orange", "pink"]


def load_token() -> str:
    token = os.environ.get("KANKA_TOKEN", "").strip()
    if not token and TOKEN_FILE.exists():
        token = TOKEN_FILE.read_text().strip()
    if not token:
        sys.exit("Missing KANKA_TOKEN env var.")
    return token


def month_length(system: str, year: int, month: int) -> int:
    if system == "days":
        return 365
    units = CALENDAR_SYSTEMS[system]["units"]
    _, base_len, _ = units[month - 1]
    if system == "harptos" and month == 10 and year % 4 == 0:
        return 2  # Midsummer (day 1) + Shieldmeet (day 2)
    return base_len


def parse_calendar_date(system: str, text: str) -> tuple[int, int, int]:
    """Parse '29 Alturiak 1492', '15 Planting 579', 'Highharvestide 1492', 'Day 12' -> (year, month, day)."""
    s = text.strip()
    if system == "days":
        m = re.match(r"^Day\s+(\d+)$", s, flags=re.IGNORECASE)
        if not m:
            raise ValueError(f"Cannot parse days date: {text!r}")
        return 1, 1, int(m.group(1))
    idx_map = CALENDAR_SYSTEMS[system]["index"]
    m = re.match(r"^(\d+)\s+(.+?)\s+(\d{3,4})$", s)
    if m:
        day = int(m.group(1))
        month_name = m.group(2).strip().lower()
        year = int(m.group(3))
        if month_name not in idx_map:
            raise ValueError(f"Unknown {system} month in {text!r}")
        return year, idx_map[month_name], day

    m = re.match(r"^(.+?)\s+(\d{3,4})$", s)
    if m:
        fest = m.group(1).strip().lower()
        year = int(m.group(2))
        if system == "harptos" and fest == "shieldmeet":
            return year, 10, 2
        if fest not in idx_map:
            raise ValueError(f"Unknown {system} festival in {text!r}")
        return year, idx_map[fest], 1

    raise ValueError(f"Cannot parse {system} date: {text!r}")


def calendar_ordinal(system: str, year: int, month: int, day: int) -> int:
    """Convert (year, month, day) to a monotonic day number for exact span length."""
    if system == "days":
        return day
    y_prev = year - 1
    if system == "harptos":
        days = y_prev * 365 + (y_prev // 4)
    else:
        days = y_prev * 364
    for m in range(1, month):
        days += month_length(system, year, m)
    return days + day


def span_length(system: str, start: tuple[int, int, int], end: tuple[int, int, int]) -> int:
    diff = calendar_ordinal(system, *end) - calendar_ordinal(system, *start) + 1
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


def ensure_kanka_calendar(
    client: KankaClient | None,
    system: str,
    cal_data: dict[str, Any],
    dry_run: bool,
    *,
    calendar_name: str | None = None,
    days_meta: dict[str, Any] | None = None,
) -> int:
    """Find an existing Kanka calendar matching the target title, or create one."""
    if system == "days":
        meta = days_meta or {}
        target_name = calendar_name or meta.get("title") or cal_data.get("title") or "Day Count Calendar"
        month_title = meta.get("unit_name") or cal_data.get("count_gloss") or "Days"
        max_day = max(int(meta.get("to_day") or cal_data.get("to_day") or 30), 1)
        units = [(month_title, max_day, False)]
        weekdays = [f"Day {i}" for i in range(1, 8)]
        suffix = meta.get("suffix") or ""
    else:
        spec = CALENDAR_SYSTEMS[system]
        target_name = calendar_name or spec["title"]
        units = spec["units"]
        weekdays = spec["weekdays"]
        suffix = spec["suffix"]
    if not dry_run:
        assert client is not None
        for c in client.calendars.list():
            if (c.name or "").strip().lower() == target_name.lower():
                return int(c.id)
    date_str = ""
    raw_today = (cal_data.get("today_day") or "").strip()
    if raw_today:
        try:
            ty, tm, td = parse_calendar_date(system, raw_today)
            date_str = f"{ty}-{tm}-{td}"
        except ValueError:
            date_str = ""
    payload = {
        "name": target_name,
        "type": "World Calendar" if system != "days" else "Realm Day Count",
        "suffix": suffix,
        "date": date_str or None,
        "month_name": [name for name, _, _ in units],
        "month_length": [length for _, length, _ in units],
        "month_type": ["intercalary" if is_fest else "standard" for _, _, is_fest in units],
        "weekday": weekdays,
        "has_leap_year": system == "harptos",
        "leap_year_amount": 1 if system == "harptos" else None,
        "leap_year_month": 10 if system == "harptos" else None,
        "leap_year_offset": 4 if system == "harptos" else None,
        "leap_year_start": 4 if system == "harptos" else None,
        "is_private": False,
    }
    if dry_run:
        print(f"  [dry] create calendar {target_name!r} ({len(units)} months/festivals, suffix={suffix!r})")
        return 0
    assert client is not None
    created = client.calendars.create(**{k: v for k, v in payload.items() if v is not None})
    print(f"Created Kanka calendar {target_name!r} (id={created.id})")
    return int(created.id)


def sync_player_calendar(
    *,
    client: KankaClient | None,
    calendar_id: int,
    system: str,
    campaign: str,
    campaign_title: str,
    tag_id: int | None,
    cal_data: dict[str, Any],
    world_state: dict[str, Any],
    state: dict[str, Any],
    state_path: Path,
    dry_run: bool,
    pacer: Pacer,
    key_prefix: str = "",
    date_suffix_override: str | None = None,
) -> dict[str, int]:
    if date_suffix_override is not None:
        suffix = date_suffix_override
    elif system == "days":
        suffix = ""
    else:
        suffix = CALENDAR_SYSTEMS[system]["suffix"]
    groups = {g["id"]: (idx, g["name"]) for idx, g in enumerate(cal_data.get("groups") or [])}
    events_state = state.setdefault("events", {})
    counts = {"created": 0, "updated": 0, "unchanged": 0}

    for idx, ev in enumerate(cal_data.get("events") or [], 1):
        start = parse_calendar_date(system, ev["from"])
        end = parse_calendar_date(system, ev["to"])
        length = span_length(system, start, end)
        g_idx, g_name = groups.get(ev.get("group", ""), (0, ""))
        colour = GROUP_COLOURS[g_idx % len(GROUP_COLOURS)]

        date_str = ev["from"] if ev["from"] == ev["to"] else f"{ev['from']} – {ev['to']}"
        display_date = f"{date_str} {suffix}".strip()
        chapters = ev.get("chapters") or ""
        title = ev["what"]
        desc = ev.get("desc") or ""

        ch_links = find_synced_chapter_links(chapters, campaign, world_state)
        parts = [f"<p><strong>{html.escape(display_date)}</strong>"]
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

        key = f"{campaign}:{key_prefix}{idx:02d}:{title.lower()}"
        event_payload: dict[str, Any] = {
            "name": title,
            "type": f"{campaign_title} Arc" if not g_name else g_name,
            "date": display_date,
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
    ap.add_argument("--calendar-id", type=int, help="Kanka Calendar ID (or pass --ensure-calendar to create/reuse)")
    ap.add_argument("--ensure-calendar", action="store_true",
                    help="find or create the Kanka Calendar matching the JSON's calendar system (harptos/greyhawk/days/realms)")
    ap.add_argument("--calendar-name", help="override Kanka Calendar title when using --ensure-calendar")
    ap.add_argument("--realm", help="for system='realms', sync only this realm id onto its own calendar")
    ap.add_argument("--system", choices=sorted([*CALENDAR_SYSTEMS.keys(), "days", "realms"]),
                    help="override calendar system (default: auto-detected from JSON 'system' field, fallback 'harptos')")
    ap.add_argument("--campaign", required=True, help="campaign dir key (e.g. stormgiants or toee)")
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
    raw_sys = (args.system or cal_data.get("system") or "harptos").strip().lower()
    supported = (*CALENDAR_SYSTEMS.keys(), "days", "realms")
    if raw_sys not in supported:
        sys.exit(f"Unsupported calendar system={raw_sys!r} (supported: {', '.join(sorted(supported))})")

    world_state = load_json(args.state_dir / f"kanka-world-{args.campaign_id}.json", {})
    tag_id = args.tag_id or (world_state.get("tags", {}).get(args.campaign) or {}).get("id")

    state_path = args.state_dir / f"kanka-calendar-{args.campaign_id}.json"
    state = load_json(state_path, {"events": {}})
    client = None if args.dry_run else KankaClient(load_token(), args.campaign_id, enable_rate_limit_retry=True)
    pacer = Pacer(args.pacing)
    prefix = "[dry run] " if args.dry_run else ""

    if raw_sys == "realms":
        realms = cal_data.get("realms") or []
        if args.realm:
            realms = [r for r in realms if r.get("id") == args.realm]
            if not realms:
                sys.exit(f"Realm {args.realm!r} not found in {args.calendar_json}")
        total = {"created": 0, "updated": 0, "unchanged": 0}
        for r in realms:
            rid = r["id"]
            rname = r.get("name") or rid
            cal_title = args.calendar_name or f"{rname} ({args.campaign_title})"
            r_events = [e for e in (cal_data.get("events") or []) if e.get("realm") == rid]
            r_data = {**cal_data, "events": r_events, "today_day": ""}
            cal_id = ensure_kanka_calendar(
                client, "days", r_data, dry_run=args.dry_run,
                calendar_name=cal_title,
                days_meta={
                    "title": cal_title,
                    "unit_name": f"Days in {rname}",
                    "to_day": r.get("to_day") or 30,
                    "suffix": f"({rname})",
                },
            )
            print(f"{prefix}Syncing realm {rid!r} ({len(r_events)} events) -> Kanka calendar {cal_id} ({cal_title!r})")
            counts = sync_player_calendar(
                client=client,
                calendar_id=cal_id,
                system="days",
                campaign=args.campaign,
                campaign_title=args.campaign_title,
                tag_id=tag_id,
                cal_data=r_data,
                world_state=world_state,
                state=state,
                state_path=state_path,
                dry_run=args.dry_run,
                pacer=pacer,
                key_prefix=f"{rid}:",
                date_suffix_override=f"({rname})",
            )
            for k in total:
                total[k] += counts[k]
        print(f"\n{prefix}Calendar Events (realms): {total['created']} created, {total['updated']} updated, {total['unchanged']} unchanged")
        if not args.dry_run:
            print(f"State saved: {state_path}")
        return

    system = raw_sys
    calendar_id = args.calendar_id
    if not calendar_id:
        if not args.ensure_calendar:
            ap.error("Provide --calendar-id or pass --ensure-calendar")
        days_meta = None
        if system == "days":
            cal_title = args.calendar_name or f"{args.campaign_title} — {cal_data.get('count_gloss') or 'Days'}"
            days_meta = {
                "title": cal_title,
                "unit_name": cal_data.get("count_gloss") or "Days",
                "to_day": cal_data.get("to_day") or 30,
                "suffix": "(Barovia)" if args.campaign == "curse-of-strahd" else "",
            }
        calendar_id = ensure_kanka_calendar(
            client, system, cal_data, dry_run=args.dry_run,
            calendar_name=args.calendar_name,
            days_meta=days_meta,
        )

    print(f"{prefix}Syncing {args.calendar_json.name} ({args.campaign}, {system}) -> Kanka calendar {calendar_id}")
    counts = sync_player_calendar(
        client=client,
        calendar_id=calendar_id,
        system=system,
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
