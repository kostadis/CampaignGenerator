#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.11"
# dependencies = [
#   "markdown>=3.7",
#   "PyYAML>=6.0",
#   "Pillow>=10.0",
# ]
# ///
"""
Build a self-contained static Player Dashboard website (ready for HostGator public_html/
or any static web host) from kostadis/campaigns + kostadis/campaigns-public.

For each campaign, publishes ONLY player-safe assets:
  1. Summary      — latest session summary + full chapter archive (from campaigns-public/<camp>/summaries/)
  2. Log          — latest in-character player log + archive (from campaigns/<camp>/notes/handouts/*-log.md)
  3. Comic Strip  — latest comic strip(s) + gallery (from *comic*.png)
  4. Map          — player-safe maps only (*player*.png / *map*.png / *.svg, NEVER *_gm.*)
  + Calendar      — links to player_calendar.html if present, plus World Anvil & Kanka links.

Usage:
  /home/antigravity/kostadis/CampaignGenerator/player-dashboard/build-dashboard.py \
    --out /tmp/player-dashboard-dist
"""
from __future__ import annotations

import argparse
import base64
import html
import io
import json
import pathlib
import re
import shutil
from typing import Any

import markdown
import yaml
from PIL import Image

DEFAULT_CAMPAIGNS_REPO = pathlib.Path("/home/antigravity/kostadis/campaigns")
DEFAULT_PUBLIC_REPO = pathlib.Path("/home/antigravity/campaigns-public")

CAMPAIGN_META: dict[str, dict[str, Any]] = {
    "toee": {
        "title": "Temple of Elemental Evil",
        "subtitle": "Hommlet, Nulb, and the Elemental Temples (579 CY)",
        "accent": "#c96a42",
        "kanka": "https://app.kanka.io/w/443487",
        "worldanvil": "",
        "exclude_maps": ["falrinths_sanctum_player"],
    },
    "Phandalin": {
        "title": "Phandalin",
        "subtitle": "Sword Coast North — Phandalin, Neverwinter & Leilon (1495 DR)",
        "accent": "#3ca374",
        "kanka": "https://app.kanka.io/w/443045",
        "worldanvil": "https://www.worldanvil.com/w/interconnected-realms-kostadis",
    },
    "out-of-the-abyss": {
        "title": "Out of the Abyss",
        "subtitle": "From Velkynvelve to Candlekeep & Mantol-Derith (1493–1494 DR)",
        "accent": "#6680d4",
        "kanka": "https://app.kanka.io/w/443045",
        "worldanvil": "https://www.worldanvil.com/w/interconnected-realms-kostadis",
    },
    "obelisk": {
        "title": "Obelisk",
        "subtitle": "Phandalin & the Shattered Obelisk",
        "accent": "#4ca6b8",
        "kanka": "",
        "worldanvil": "https://www.worldanvil.com/w/obelisk-kostadis",
    },
    "Hillsfar": {
        "title": "Hillsfar",
        "subtitle": "The Moonsea & the Red Plumes (1494 DR)",
        "accent": "#c79038",
        "kanka": "https://app.kanka.io/w/443499",
        "worldanvil": "https://www.worldanvil.com/w/hillsfar-kostadis",
        "exclude_maps": [
            "bloody-coliseum-gate_player",
            "lake-of-blood-shore_player",
            "north-gate-rear-lines_player",
            "shattered-tower_player",
            "underdoor_player",
        ],
    },
}


def md_to_html(text: str) -> str:
    # Strip leading HTML comments and YAML frontmatter
    t = text.lstrip("\ufeff")
    while t.lstrip().startswith("<!--"):
        end = t.find("-->")
        if end == -1:
            break
        t = t[end + 3 :].lstrip("\r\n")
    if t.startswith("---\n") or t.startswith("---\r\n"):
        m = re.match(r"^---\r?\n.*?\r?\n---\r?\n?", t, flags=re.DOTALL)
        if m:
            t = t[m.end() :]
    return markdown.markdown(t, extensions=["extra", "sane_lists", "smarty"])


def extract_title(path: pathlib.Path, text: str) -> str:
    m = re.search(r"^#\s+(.+)$", text, flags=re.MULTILINE)
    if m:
        return m.group(1).strip()
    return path.stem.replace("-", " ").replace("_", " ").title()


def build_chapter_dates(campaign_dir: pathlib.Path) -> dict[int, int]:
    """Map chapter number -> YYYYMMDD from <campaign>/summaries/YYYY-MM-DD-chapter[-_]NNN*."""
    dates: dict[int, int] = {}
    sdir = campaign_dir / "summaries"
    if not sdir.exists():
        return dates
    for p in sdir.iterdir():
        if not p.is_dir():
            continue
        m = re.match(r"^(20\d{2})-(\d{2})-(\d{2})[-_]chapter[-_]0*(\d+)", p.name, flags=re.IGNORECASE)
        if m:
            ymd = int(f"{m.group(1)}{m.group(2)}{m.group(3)}")
            ch = int(m.group(4))
            dates[ch] = max(dates.get(ch, 0), ymd)
    return dates


def log_sort_key(path: pathlib.Path, chapter_dates: dict[int, int] | None = None) -> tuple[int, int, str]:
    """Sort player logs chronologically by YYYYMMDD date (or chapter summary date for chNNN files)."""
    name = path.name.lower()
    dm = re.search(r"(20\d{6})", name)
    if dm:
        return (2, int(dm.group(1)), name)
    cm = re.search(r"ch0*(\d+)", name)
    if cm:
        ch = int(cm.group(1))
        if chapter_dates and ch in chapter_dates:
            return (2, chapter_dates[ch], name)
        return (1, ch, name)
    return (0, int(path.stat().st_mtime), name)


def pretty_log_label(path: pathlib.Path) -> str:
    stem = path.stem
    dm = re.search(r"(20\d{2})(\d{2})(\d{2})", stem)
    date_str = f"{dm.group(1)}-{dm.group(2)}-{dm.group(3)}" if dm else ""
    cleaned = re.sub(r"20\d{6}[-_]?", "", stem)
    cleaned = re.sub(r"[-_]?log$", "", cleaned, flags=re.IGNORECASE)
    cleaned = cleaned.replace("-", " ").replace("_", " ").strip().title()
    return f"{cleaned} ({date_str})" if date_str else (cleaned or stem)


def pretty_image_label(path: pathlib.Path) -> str:
    s = path.stem
    s = re.sub(r"[_-]?player([_-]?preview)?$", "", s, flags=re.IGNORECASE)
    s = re.sub(r"[_-]?comic$", "", s, flags=re.IGNORECASE)
    return s.replace("-", " ").replace("_", " ").strip().title()


def optimize_image(src: pathlib.Path, max_dim: int = 1600, quality: int = 82) -> bytes:
    with Image.open(src) as im:
        im = im.convert("RGB")
        im.thumbnail((max_dim, max_dim), Image.Resampling.LANCZOS)
        buf = io.BytesIO()
        im.save(buf, format="JPEG", quality=quality, optimize=True)
        return buf.getvalue()


def collect_campaign(
    slug: str,
    campaigns_repo: pathlib.Path,
    public_repo: pathlib.Path,
    out_dir: pathlib.Path | None,
    inline_images: bool = False,
    max_summaries: int = 12,
    max_logs: int = 8,
) -> dict[str, Any]:
    meta = CAMPAIGN_META.get(slug, {"title": slug, "subtitle": "", "accent": "#6b8afd", "kanka": "", "worldanvil": ""})
    cd = campaigns_repo / slug
    pd = public_repo / slug

    # 1. Summaries (newest first)
    sum_files = sorted((pd / "summaries").glob("*.md")) if (pd / "summaries").exists() else []
    summaries = []
    for f in reversed(sum_files[-max_summaries:]):
        raw = f.read_text(encoding="utf-8", errors="replace")
        summaries.append({
            "id": f.stem,
            "title": extract_title(f, raw),
            "html": md_to_html(raw),
        })

    # 2. In-character player logs (newest first, skip voice_critique drafts and GM notes)
    handouts_dir = cd / "notes" / "handouts"
    log_files = []
    if handouts_dir.exists():
        for f in handouts_dir.glob("*-log*.md"):
            lname = f.name.lower()
            if "critique" in lname or "draft" in lname or "gm-notes" in lname or "_gm" in lname or "-gm." in lname:
                continue
            log_files.append(f)
    chapter_dates = build_chapter_dates(cd)
    log_files.sort(key=lambda p: log_sort_key(p, chapter_dates), reverse=True)
    logs = []
    for f in log_files[:max_logs]:
        raw = f.read_text(encoding="utf-8", errors="replace")
        logs.append({
            "id": f.stem,
            "label": pretty_log_label(f),
            "title": extract_title(f, raw),
            "html": md_to_html(raw),
        })

    # 3. Comic strips (newest first by path/mtime)
    comic_files = sorted(cd.rglob("*comic*.png"), key=lambda p: (p.parent.name, p.name), reverse=True)
    comics = []
    for idx, cf in enumerate(comic_files[:6]):
        if inline_images:
            b64 = base64.b64encode(optimize_image(cf, max_dim=1100, quality=76)).decode("ascii")
            src_url = f"data:image/jpeg;base64,{b64}"
        else:
            rel = f"assets/{slug}/comics/{cf.stem}.jpg"
            assert out_dir is not None
            dest = out_dir / rel
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(optimize_image(cf, max_dim=1800, quality=85))
            src_url = rel
        comics.append({
            "label": pretty_image_label(cf),
            "src": src_url,
            "filename": cf.name,
        })

    # 4. Player-safe Maps ONLY (never *_gm.*, respects exclude_maps & optional notes/handouts/dashboard.yaml)
    excluded_maps: set[str] = {str(x).lower() for x in meta.get("exclude_maps", [])}
    included_maps: set[str] | None = None
    dash_cfg_path = handouts_dir / "dashboard.yaml"
    if dash_cfg_path.exists():
        try:
            cfg = yaml.safe_load(dash_cfg_path.read_text(encoding="utf-8", errors="replace")) or {}
            if isinstance(cfg, dict):
                excluded_maps.update(str(x).lower() for x in cfg.get("exclude_maps", []) or [])
                if "include_maps" in cfg and cfg["include_maps"] is not None:
                    included_maps = {str(x).lower() for x in cfg["include_maps"]}
        except Exception:
            pass

    def _map_allowed(p: pathlib.Path) -> bool:
        stem = p.stem.lower()
        name = p.name.lower()
        if stem in excluded_maps or name in excluded_maps:
            return False
        if included_maps is not None and stem not in included_maps and name not in included_maps:
            return False
        return True

    map_candidates: list[pathlib.Path] = []
    loc_dir = cd / "notes" / "location_maps"
    if loc_dir.exists():
        for p in sorted(loc_dir.glob("*player*.png")):
            if "gm" in p.stem.lower() or "preview" in p.stem.lower():
                continue
            if _map_allowed(p):
                map_candidates.append(p)
    if handouts_dir.exists():
        for p in sorted(handouts_dir.glob("*map*.png")):
            if "gm" not in p.stem.lower() and _map_allowed(p):
                map_candidates.append(p)
    map_candidates.sort(key=lambda p: p.stat().st_mtime, reverse=True)
    maps = []
    for mf in map_candidates[:8]:
        if inline_images:
            b64 = base64.b64encode(optimize_image(mf, max_dim=1100, quality=76)).decode("ascii")
            src_url = f"data:image/jpeg;base64,{b64}"
        else:
            rel = f"assets/{slug}/maps/{mf.stem}.jpg"
            assert out_dir is not None
            dest = out_dir / rel
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(optimize_image(mf, max_dim=2000, quality=84))
            src_url = rel
        maps.append({
            "label": pretty_image_label(mf),
            "src": src_url,
            "filename": mf.name,
        })

    # 5. Player Calendar HTML (copy into dist/ for static site, or inline srcdoc for preview)
    cal_html = handouts_dir / "player_calendar.html"
    cal_url = ""
    cal_srcdoc = ""
    if cal_html.exists():
        if out_dir is not None and not inline_images:
            rel_cal = f"assets/{slug}/player_calendar.html"
            dest_cal = out_dir / rel_cal
            dest_cal.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(cal_html, dest_cal)
            cal_url = rel_cal
        else:
            cal_srcdoc = cal_html.read_text(encoding="utf-8", errors="replace")

    # 6. NPC Sidekicks & Companion Sheets (HTML sheets + player-safe Markdown handouts + external links)
    sidekicks: list[dict[str, Any]] = []
    seen_sk_keys: set[str] = set()

    def _extract_html_title(path: pathlib.Path, raw_html: str) -> str:
        m = re.search(r"<title>(.*?)</title>", raw_html, flags=re.IGNORECASE | re.DOTALL)
        if m and m.group(1).strip():
            return html.unescape(m.group(1).strip())
        name = path.parent.name if path.name.lower() == "index.html" else path.stem
        return name.replace("-", " ").replace("_", " ").title()

    def _add_html_sidekick(src_path: pathlib.Path, dest_name: str) -> None:
        key = dest_name.lower()
        if key in seen_sk_keys:
            return
        seen_sk_keys.add(key)
        raw_html = src_path.read_text(encoding="utf-8", errors="replace")
        title = _extract_html_title(src_path, raw_html)
        entry: dict[str, Any] = {
            "id": dest_name,
            "title": title,
            "kind": "html",
            "url": "",
            "html": "",
        }
        if out_dir is not None and not inline_images:
            rel = f"assets/{slug}/sidekicks/{dest_name}.html"
            dest = out_dir / rel
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src_path, dest)
            entry["url"] = rel
        else:
            entry["srcdoc"] = raw_html
        sidekicks.append(entry)

    # 6a. notes/companions/*.html (e.g., Phandalin/notes/companions/bimble.html)
    comp_dir = cd / "notes" / "companions"
    if comp_dir.exists():
        for hf in sorted(comp_dir.glob("*.html")):
            lname = hf.name.lower()
            if "gm" in lname or "review" in lname:
                continue
            _add_html_sidekick(hf, hf.stem)

    # 6b. notes/handouts/<subdir>/index.html (e.g., obelisk/notes/handouts/sidekicks/index.html, lhupo/index.html)
    if handouts_dir.exists():
        for sub in sorted(handouts_dir.iterdir()):
            if sub.is_dir() and (sub / "index.html").exists():
                lname = sub.name.lower()
                if "gm" in lname or "review" in lname:
                    continue
                _add_html_sidekick(sub / "index.html", sub.name)

    # 6c. Player-safe Markdown sidekick/companion handouts (e.g., glabbagool_shadow_monk_sidekick.md)
    if handouts_dir.exists():
        for mf in sorted(handouts_dir.glob("*.md")):
            lname = mf.name.lower()
            if "gm" in lname or "critique" in lname or "draft" in lname:
                continue
            if "sidekick" not in lname and "companion" not in lname:
                continue
            key = mf.stem.lower()
            if key in seen_sk_keys:
                continue
            seen_sk_keys.add(key)
            raw_md = mf.read_text(encoding="utf-8", errors="replace")
            title = extract_title(mf, raw_md)
            body_html = md_to_html(raw_md)
            url = ""
            if out_dir is not None and not inline_images:
                rel = f"assets/{slug}/sidekicks/{mf.stem}.html"
                dest = out_dir / rel
                dest.parent.mkdir(parents=True, exist_ok=True)
                standalone = (
                    f"<!DOCTYPE html><html lang='en'><head><meta charset='UTF-8'/>"
                    f"<meta name='viewport' content='width=device-width,initial-scale=1.0'/>"
                    f"<title>{html.escape(title)}</title>"
                    f"<style>body{{background:#0f1117;color:#e6e8ef;font-family:system-ui,-apple-system,sans-serif;"
                    f"max-width:48rem;margin:2rem auto;padding:0 1.25rem;line-height:1.65;}}"
                    f"h1,h2,h3{{color:#fff;margin-top:1.3em;}}h2{{border-bottom:1px solid #2a2f3b;padding-bottom:.25rem;}}"
                    f"table{{width:100%;border-collapse:collapse;margin:1rem 0;font-size:.9rem;}}"
                    f"th,td{{border:1px solid #2a2f3b;padding:.45rem .65rem;text-align:left;}}"
                    f"blockquote{{border-left:3px solid #6366f1;padding:.4rem .9rem;margin:1rem 0;color:#cbd5e1;}}"
                    f"a{{color:#60a5fa;}}</style></head><body>{body_html}</body></html>"
                )
                dest.write_text(standalone, encoding="utf-8")
                url = rel
            sidekicks.append({
                "id": mf.stem,
                "title": title,
                "kind": "markdown",
                "url": url,
                "html": body_html,
            })

    # 6d. Optional manual/external sidekick links from CAMPAIGN_META
    for ext in meta.get("sidekicks", []):
        if isinstance(ext, dict) and ext.get("title") and ext.get("url"):
            sidekicks.append({
                "id": re.sub(r"[^a-z0-9]+", "-", ext["title"].lower()).strip("-"),
                "title": ext["title"],
                "kind": "external",
                "url": ext["url"],
                "html": "",
            })

    # 7. Treasure Ledger (docs/treasure/ledger.json + ledger.md, compatible with gm-treasure)
    treasure: dict[str, Any] = {
        "hasData": False,
        "coins": {"cp": 0, "sp": 0, "ep": 0, "gp": 0, "pp": 0},
        "coinGp": 0.0,
        "valuablesGp": 0.0,
        "totalGp": 0.0,
        "gems": [],
        "art": [],
        "magic": [],
        "other": [],
        "entries": [],
        "markdownHtml": "",
    }
    coin_rates = {"cp": 0.01, "sp": 0.1, "ep": 0.5, "gp": 1.0, "pp": 10.0}
    treasure_dir = cd / "docs" / "treasure"
    ledger_json = treasure_dir / "ledger.json"
    ledger_md = treasure_dir / "ledger.md"

    if ledger_json.exists():
        try:
            raw_entries = json.loads(ledger_json.read_text(encoding="utf-8", errors="replace"))
            if isinstance(raw_entries, list) and raw_entries:
                treasure["hasData"] = True
                coins = {"cp": 0, "sp": 0, "ep": 0, "gp": 0, "pp": 0}
                buckets: dict[str, dict[tuple[str, float], int]] = {"gem": {}, "art": {}, "magic": {}, "other": {}}
                parsed_entries = []
                for entry in raw_entries:
                    direction = -1 if str(entry.get("direction", "in")).lower() == "out" else 1
                    entry_gp = 0.0
                    entry_items = []
                    for it in entry.get("items", []):
                        kind = str(it.get("kind", "other")).lower()
                        qty = int(it.get("qty", 1) or 1)
                        if kind == "coin":
                            denom = str(it.get("denom", "gp")).lower()
                            if denom in coins:
                                coins[denom] += direction * qty
                                entry_gp += qty * coin_rates[denom]
                            entry_items.append(f"{qty:,} {denom}")
                        else:
                            name = str(it.get("name", "Unknown item"))
                            each_gp = float(it.get("each_gp", 0) or 0)
                            bkey = kind if kind in buckets else "other"
                            item_key = (name, each_gp)
                            buckets[bkey][item_key] = buckets[bkey].get(item_key, 0) + direction * qty
                            if each_gp > 0:
                                entry_gp += qty * each_gp
                            val_part = f" ({int(each_gp) if each_gp.is_integer() else each_gp:g} gp each)" if each_gp > 0 else ""
                            qty_part = f"{qty} × " if qty != 1 else ""
                            entry_items.append(f"{qty_part}{name}{val_part}")
                    parsed_entries.append({
                        "id": entry.get("id", ""),
                        "chapter": str(entry.get("chapter", "")),
                        "date": str(entry.get("date", "")),
                        "source": str(entry.get("source", "")),
                        "direction": "out" if direction < 0 else "in",
                        "deltaGp": round(entry_gp, 2),
                        "items": entry_items,
                    })
                parsed_entries.reverse()  # newest first
                coin_gp = round(sum(coins[d] * coin_rates[d] for d in coins), 2)
                valuables_gp = 0.0
                for bkey, out_key in [("gem", "gems"), ("art", "art"), ("magic", "magic"), ("other", "other")]:
                    items_out = []
                    for (name, each_gp), qty in sorted(buckets[bkey].items()):
                        if qty <= 0:
                            continue
                        total_val = round(qty * each_gp, 2)
                        if bkey in ("gem", "art") or each_gp > 0:
                            valuables_gp += total_val
                        items_out.append({
                            "name": name,
                            "qty": qty,
                            "eachGp": each_gp,
                            "totalGp": total_val,
                        })
                    treasure[out_key] = items_out
                treasure["coins"] = coins
                treasure["coinGp"] = coin_gp
                treasure["valuablesGp"] = round(valuables_gp, 2)
                treasure["totalGp"] = round(coin_gp + valuables_gp, 2)
                treasure["entries"] = parsed_entries
        except Exception:
            pass

    if ledger_md.exists():
        treasure["markdownHtml"] = md_to_html(ledger_md.read_text(encoding="utf-8", errors="replace"))
        if not treasure["hasData"] and treasure["markdownHtml"].strip():
            treasure["hasData"] = True

    return {
        "slug": slug,
        "title": meta["title"],
        "subtitle": meta["subtitle"],
        "accent": meta["accent"],
        "kanka": meta.get("kanka", ""),
        "worldanvil": meta.get("worldanvil", ""),
        "calendarUrl": cal_url,
        "calendarSrcdoc": cal_srcdoc,
        "totalChapters": len(sum_files),
        "summaries": summaries,
        "logs": logs,
        "comics": comics,
        "maps": maps,
        "sidekicks": sidekicks,
        "treasure": treasure,
    }


def render_html(campaigns_data: list[dict[str, Any]], use_antigravity_tailwind: bool = False) -> str:
    tw_script = (
        '<script src="https://www.gstatic.com/antigravity/web/dev/tailwindcss.min.js"></script>'
        if use_antigravity_tailwind
        else '<script src="https://cdn.tailwindcss.com"></script>'
    )
    data_json = json.dumps(campaigns_data).replace("</", "<\\/")

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>Campaign Player Dashboard</title>
  {tw_script}
  <style>
    .prose-body h1, .prose-body h2, .prose-body h3, .prose-body h4 {{
      font-weight: 600;
      margin-top: 1.15em;
      margin-bottom: 0.45em;
      line-height: 1.3;
    }}
    .prose-body h1 {{ font-size: 1.25rem; }}
    .prose-body h2 {{ font-size: 1.05rem; border-bottom: 1px solid var(--border, #2e323d); padding-bottom: 0.25rem; }}
    .prose-body h3 {{ font-size: 0.95rem; }}
    .prose-body p {{ margin-bottom: 0.75em; line-height: 1.65; }}
    .prose-body ul, .prose-body ol {{ margin: 0.5em 0 0.9em 1.25em; list-style: disc; }}
    .prose-body li {{ margin-bottom: 0.35em; line-height: 1.55; }}
    .prose-body blockquote {{
      border-left: 3px solid var(--primary, #6366f1);
      padding: 0.4rem 0.85rem;
      margin: 0.75rem 0;
      opacity: 0.92;
      font-style: italic;
    }}
    .prose-body table {{ width: 100%; border-collapse: collapse; margin: 0.75rem 0; font-size: 0.82rem; }}
    .prose-body th, .prose-body td {{ border: 1px solid var(--border, #2e323d); padding: 0.4rem 0.6rem; text-align: left; }}
  </style>
</head>
<body class="bg-[var(--background,#0f1117)] text-[var(--foreground,#e6e8ef)] antialiased m-0 p-0">
  <div class="max-w-6xl mx-auto px-4 py-5 space-y-5 min-w-0">
    <!-- Top Bar -->
    <header class="bg-[var(--card,#171a22)] border border-[var(--border,#2a2f3b)] rounded-xl p-4 sm:p-5 space-y-4">
      <div class="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
        <div>
          <h1 class="text-lg sm:text-xl font-semibold tracking-tight">Player Campaign Dashboard</h1>
          <p id="campSubtitle" class="text-xs sm:text-sm text-[var(--muted-foreground,#9ca3af)] mt-0.5"></p>
        </div>
        <div id="externalLinks" class="flex flex-wrap items-center gap-2 text-xs"></div>
      </div>

      <!-- Campaign Switcher -->
      <div id="campaignTabs" class="flex items-center gap-1.5 overflow-x-auto whitespace-nowrap pb-1 border-t border-[var(--card-border,#2a2f3b)] pt-3"></div>
    </header>

    <!-- Section Tabs (Summary / Log / Comic Strip / Map) -->
    <nav id="sectionTabs" class="flex items-center gap-2 overflow-x-auto whitespace-nowrap pb-1"></nav>

    <!-- Main Content Area -->
    <main id="mainContent" class="min-w-0"></main>
  </div>

  <!-- Lightbox Modal -->
  <div id="lightbox" class="hidden fixed inset-0 z-50 bg-black/85 flex items-center justify-center p-4" role="dialog" aria-modal="true">
    <div class="max-w-5xl w-full max-h-[92vh] flex flex-col items-center gap-2">
      <div class="w-full flex items-center justify-between text-white text-xs px-1">
        <span id="lightboxCaption" class="font-medium"></span>
        <button id="lightboxClose" type="button" class="px-2.5 py-1 rounded bg-white/15 hover:bg-white/25 cursor-pointer">Close ✕</button>
      </div>
      <img id="lightboxImg" src="" alt="" class="max-h-[84vh] max-w-full rounded-lg object-contain border border-white/15" />
    </div>
  </div>

  <script>
    const CAMPAIGNS = {data_json};
    let activeCampIdx = 0;
    let activeSection = "overview"; // overview | summary | log | comic | map | sidekicks
    let selectedSummaryIdx = 0;
    let selectedLogIdx = 0;
    let selectedSidekickIdx = 0;

    function esc(s) {{
      return String(s || "").replace(/&/g,"&amp;").replace(/</g,"&lt;").replace(/>/g,"&gt;").replace(/"/g,"&quot;");
    }}

    function openLightbox(src, caption) {{
      document.getElementById("lightboxImg").src = src;
      document.getElementById("lightboxCaption").textContent = caption;
      document.getElementById("lightbox").classList.remove("hidden");
    }}

    document.getElementById("lightboxClose").addEventListener("click", () => {{
      document.getElementById("lightbox").classList.add("hidden");
    }});
    document.getElementById("lightbox").addEventListener("click", (e) => {{
      if (e.target.id === "lightbox") document.getElementById("lightbox").classList.add("hidden");
    }});

    function render() {{
      const c = CAMPAIGNS[activeCampIdx];
      const sidekicks = c.sidekicks || [];
      document.getElementById("campSubtitle").textContent = c.subtitle || c.title;

      // External & quick links (including NPC Sidekick links)
      const links = [];
      sidekicks.forEach((sk, idx) => {{
        if (sk.url) {{
          links.push(`<a href="${{esc(sk.url)}}" target="_blank" rel="noopener" class="px-2.5 py-1 rounded-lg bg-[var(--secondary,#232836)] text-[var(--foreground,#e6e8ef)] border border-[var(--border,#2a2f3b)] hover:opacity-85">${{esc(sk.title)}} ↗</a>`);
        }} else {{
          links.push(`<button type="button" data-open-sidekick="${{idx}}" class="px-2.5 py-1 rounded-lg bg-[var(--secondary,#232836)] text-[var(--foreground,#e6e8ef)] border border-[var(--border,#2a2f3b)] hover:opacity-85 cursor-pointer">${{esc(sk.title)}}</button>`);
        }}
      }});
      links.push(`<a href="timeline.html" class="px-2.5 py-1 rounded-lg bg-[var(--primary,#6366f1)] text-white font-semibold hover:opacity-90">Chronicle Timeline</a>`);
      if (c.calendarUrl) {{
        links.push(`<a href="${{esc(c.calendarUrl)}}" target="_blank" rel="noopener" class="px-2.5 py-1 rounded-lg bg-[var(--secondary,#232836)] text-[var(--foreground,#e6e8ef)] border border-[var(--border,#2a2f3b)] hover:opacity-85">Calendar ↗</a>`);
      }}
      if (c.worldanvil) {{
        links.push(`<a href="${{esc(c.worldanvil)}}" target="_blank" rel="noopener" class="px-2.5 py-1 rounded-lg bg-[var(--secondary,#232836)] text-[var(--link,#60a5fa)] border border-[var(--border,#2a2f3b)] hover:opacity-85">World Anvil ↗</a>`);
      }}
      if (c.kanka) {{
        links.push(`<a href="${{esc(c.kanka)}}" target="_blank" rel="noopener" class="px-2.5 py-1 rounded-lg bg-[var(--secondary,#232836)] text-[var(--link,#60a5fa)] border border-[var(--border,#2a2f3b)] hover:opacity-85">Kanka ↗</a>`);
      }}
      document.getElementById("externalLinks").innerHTML = links.join("");

      // Campaign tabs
      document.getElementById("campaignTabs").innerHTML = CAMPAIGNS.map((camp, i) => {{
        const active = i === activeCampIdx;
        const cls = active
          ? "px-3 py-1.5 rounded-lg text-xs font-semibold bg-[var(--primary,#6366f1)] text-[var(--primary-foreground,#ffffff)] cursor-pointer"
          : "px-3 py-1.5 rounded-lg text-xs font-medium bg-[var(--background,#0f1117)] text-[var(--muted-foreground,#9ca3af)] border border-[var(--border,#2a2f3b)] hover:text-[var(--foreground,#e6e8ef)] cursor-pointer";
        return `<button type="button" class="${{cls}}" data-camp="${{i}}">${{esc(camp.title)}}</button>`;
      }}).join("");

      // Section tabs
      const tr = c.treasure || {{ hasData: false, entries: [] }};
      const hasCal = Boolean(c.calendarUrl || c.calendarSrcdoc);
      const sections = [
        {{ id: "overview", label: "Weekly Overview" }},
        {{ id: "summary", label: `Summary (${{c.summaries.length}})` }},
        {{ id: "log", label: `Quest Log (${{c.logs.length}})` }},
        {{ id: "comic", label: `Comic Strip (${{c.comics.length}})` }},
        {{ id: "map", label: `Maps (${{c.maps.length}})` }},
        {{ id: "sidekicks", label: `NPC Sidekicks (${{sidekicks.length}})` }},
        {{ id: "treasure", label: tr.hasData ? `Treasure (${{tr.totalGp ? tr.totalGp.toLocaleString() + " gp" : tr.entries.length}})` : "Treasure" }},
        ...(hasCal ? [{{ id: "calendar", label: "Calendar" }}] : []),
      ];
      document.getElementById("sectionTabs").innerHTML = sections.map(s => {{
        const active = s.id === activeSection;
        const cls = active
          ? "px-3 py-1.5 rounded-lg text-xs font-semibold bg-[var(--card,#171a22)] text-[var(--foreground,#e6e8ef)] border-2 border-[var(--primary,#6366f1)] cursor-pointer"
          : "px-3 py-1.5 rounded-lg text-xs font-medium bg-[var(--card,#171a22)] text-[var(--muted-foreground,#9ca3af)] border border-[var(--border,#2a2f3b)] hover:text-[var(--foreground,#e6e8ef)] cursor-pointer";
        return `<button type="button" class="${{cls}}" data-sec="${{s.id}}">${{esc(s.label)}}</button>`;
      }}).join("");

      const main = document.getElementById("mainContent");
      if (activeSection === "overview") {{
        main.innerHTML = renderOverview(c);
      }} else if (activeSection === "summary") {{
        main.innerHTML = renderSummary(c);
      }} else if (activeSection === "log") {{
        main.innerHTML = renderLog(c);
      }} else if (activeSection === "comic") {{
        main.innerHTML = renderMediaGrid(c.comics, "Comic Strip", "No comic strips published for this campaign yet.");
      }} else if (activeSection === "map") {{
        main.innerHTML = renderMediaGrid(c.maps, "Player Map", "No player maps published for this campaign yet.");
      }} else if (activeSection === "sidekicks") {{
        main.innerHTML = renderSidekicks(c);
      }} else if (activeSection === "treasure") {{
        main.innerHTML = renderTreasure(c);
      }} else if (activeSection === "calendar") {{
        main.innerHTML = renderCalendar(c);
      }}
    }}

    function renderCalendar(c) {{
      if (!c.calendarUrl && !c.calendarSrcdoc) {{
        return `<div class="bg-[var(--card,#171a22)] border border-[var(--border,#2a2f3b)] rounded-xl p-8 text-center text-xs text-[var(--muted-foreground,#9ca3af)]">No calendar published for this campaign yet.</div>`;
      }}
      const openLink = c.calendarUrl
        ? `<a href="${{esc(c.calendarUrl)}}" target="_blank" rel="noopener" class="px-3 py-1.5 rounded-lg text-xs font-medium bg-[var(--secondary,#232836)] text-[var(--link,#60a5fa)] border border-[var(--border,#2a2f3b)] hover:opacity-85">Open Fullscreen ↗</a>`
        : "";
      const frame = c.calendarUrl
        ? `<iframe src="${{esc(c.calendarUrl)}}" title="${{esc(c.title)}} Calendar" class="w-full h-[78vh] rounded-lg border border-[var(--border,#2a2f3b)] bg-[#0f1117]"></iframe>`
        : `<iframe srcdoc="${{esc(c.calendarSrcdoc)}}" title="${{esc(c.title)}} Calendar" class="w-full h-[78vh] rounded-lg border border-[var(--border,#2a2f3b)] bg-[#0f1117]"></iframe>`;
      return `
        <div class="bg-[var(--card,#171a22)] border border-[var(--border,#2a2f3b)] rounded-xl p-4 sm:p-5 space-y-3">
          <div class="flex items-center justify-between gap-2 pb-2 border-b border-[var(--card-border,#2a2f3b)]">
            <h2 class="text-sm font-semibold">${{esc(c.title)}} — Campaign Calendar</h2>
            ${{openLink}}
          </div>
          ${{frame}}
        </div>
      `;
    }}

    function fmtGp(val) {{
      const n = Number(val || 0);
      return Number.isInteger(n) ? `${{n.toLocaleString()}} gp` : `${{n.toLocaleString(undefined, {{ maximumFractionDigits: 2 }})}} gp`;
    }}

    function renderTreasure(c) {{
      const tr = c.treasure || {{ hasData: false }};
      if (!tr.hasData) {{
        return `
          <div class="bg-[var(--card,#171a22)] border border-[var(--border,#2a2f3b)] rounded-xl p-8 text-center space-y-2">
            <p class="text-sm font-medium">No treasure ledger yet for ${{esc(c.title)}}</p>
            <p class="text-xs text-[var(--muted-foreground,#9ca3af)]">Add loot via <code class="px-1.5 py-0.5 rounded bg-[var(--background,#0f1117)]">docs/treasure/ledger.json</code> (or <code class="px-1.5 py-0.5 rounded bg-[var(--background,#0f1117)]">ledger.md</code>) and rebuild to publish the party purse here.</p>
          </div>
        `;
      }}
      if (!tr.entries || !tr.entries.length) {{
        return `<div class="bg-[var(--card,#171a22)] border border-[var(--border,#2a2f3b)] rounded-xl p-5 prose-body text-sm">${{tr.markdownHtml}}</div>`;
      }}

      const coins = tr.coins || {{}};
      const coinPills = ["pp", "gp", "ep", "sp", "cp"].map(d => `
        <div class="bg-[var(--background,#0f1117)] border border-[var(--border,#2a2f3b)] rounded-lg px-3 py-2 text-center">
          <div class="text-[11px] uppercase tracking-wider text-[var(--muted-foreground,#9ca3af)]">${{d}}</div>
          <div class="text-sm font-semibold tabular-nums mt-0.5">${{Number(coins[d] || 0).toLocaleString()}}</div>
        </div>
      `).join("");

      const renderBucket = (title, items) => {{
        if (!items || !items.length) return "";
        return `
          <div class="bg-[var(--card,#171a22)] border border-[var(--border,#2a2f3b)] rounded-xl p-4 space-y-2">
            <h3 class="text-xs font-semibold uppercase tracking-wider text-[var(--muted-foreground,#9ca3af)]">${{esc(title)}}</h3>
            <ul class="space-y-1.5 text-xs">
              ${{items.map(it => `
                <li class="flex items-center justify-between gap-2 border-b border-[var(--card-border,#2a2f3b)]/50 pb-1 last:border-0 last:pb-0">
                  <span>${{it.qty > 1 ? `${{it.qty}} × ` : ""}}${{esc(it.name)}}</span>
                  <span class="text-[var(--muted-foreground,#9ca3af)] tabular-nums shrink-0">${{it.totalGp > 0 ? fmtGp(it.totalGp) : "—"}}</span>
                </li>
              `).join("")}}
            </ul>
          </div>
        `;
      }};

      const bucketsHtml = [
        renderBucket("Gems", tr.gems),
        renderBucket("Art Objects", tr.art),
        renderBucket("Magic Items", tr.magic),
        renderBucket("Other Valuables", tr.other),
      ].filter(Boolean).join("");

      const entriesHtml = tr.entries.map(e => {{
        const isOut = e.direction === "out";
        const badgeCls = isOut
          ? "bg-red-500/15 text-red-400 border-red-500/30"
          : "bg-emerald-500/15 text-emerald-400 border-emerald-500/30";
        const sign = isOut ? "−" : "+";
        return `
          <article class="bg-[var(--background,#0f1117)] border border-[var(--border,#2a2f3b)] rounded-lg p-3.5 space-y-2">
            <div class="flex flex-wrap items-center justify-between gap-2">
              <div class="text-xs font-semibold">
                ${{e.chapter ? `Ch. ${{esc(e.chapter)}} · ` : ""}}${{esc(e.source || "Loot entry")}}
                ${{e.date ? `<span class="font-normal text-[var(--muted-foreground,#9ca3af)] ml-1.5">${{esc(e.date)}}</span>` : ""}}
              </div>
              ${{e.deltaGp ? `<span class="px-2 py-0.5 rounded-full text-[11px] font-medium border tabular-nums ${{badgeCls}}">${{sign}}${{fmtGp(e.deltaGp)}}</span>` : ""}}
            </div>
            <ul class="text-xs text-[var(--muted-foreground,#9ca3af)] space-y-0.5 list-disc ml-4">
              ${{(e.items || []).map(line => `<li>${{sign}} ${{esc(line)}}</li>`).join("")}}
            </ul>
          </article>
        `;
      }}).join("");

      return `
        <div class="space-y-4">
          <!-- Party Purse Summary -->
          <section class="bg-[var(--card,#171a22)] border border-[var(--border,#2a2f3b)] rounded-xl p-4 sm:p-5 space-y-4">
            <div class="flex flex-col sm:flex-row sm:items-end justify-between gap-2">
              <div>
                <span class="text-xs font-semibold uppercase tracking-wider text-[var(--muted-foreground,#9ca3af)]">Party Purse &amp; Wealth</span>
                <div class="text-2xl font-bold tabular-nums mt-0.5">${{fmtGp(tr.totalGp)}}</div>
              </div>
              <div class="text-xs text-[var(--muted-foreground,#9ca3af)] tabular-nums">
                Coin: <strong class="text-[var(--foreground,#e6e8ef)]">${{fmtGp(tr.coinGp)}}</strong> · Valuables: <strong class="text-[var(--foreground,#e6e8ef)]">${{fmtGp(tr.valuablesGp)}}</strong>
              </div>
            </div>
            <div class="grid grid-cols-5 gap-2">${{coinPills}}</div>
          </section>

          ${{bucketsHtml ? `<div class="grid grid-cols-1 md:grid-cols-2 gap-4">${{bucketsHtml}}</div>` : ""}}

          <!-- Ledger Entries -->
          <section class="bg-[var(--card,#171a22)] border border-[var(--border,#2a2f3b)] rounded-xl p-4 sm:p-5 space-y-3">
            <h3 class="text-xs font-semibold uppercase tracking-wider text-[var(--muted-foreground,#9ca3af)]">Treasure Log (${{tr.entries.length}})</h3>
            <div class="space-y-2.5">${{entriesHtml}}</div>
          </section>
        </div>
      `;
    }}

    function renderOverview(c) {{
      const latestSum = c.summaries[0];
      const latestLog = c.logs[0];
      const latestComic = c.comics[0];
      const latestMap = c.maps[0];
      const sidekicks = c.sidekicks || [];
      const tr = c.treasure || {{ hasData: false }};

      const sidekickStrip = sidekicks.length ? `
        <section class="bg-[var(--card,#171a22)] border border-[var(--border,#2a2f3b)] rounded-xl p-4 flex flex-col sm:flex-row sm:items-center justify-between gap-3">
          <div class="flex flex-wrap items-center gap-2">
            <span class="text-xs font-semibold uppercase tracking-wider text-[var(--muted-foreground,#9ca3af)] mr-1">NPC Sidekicks</span>
            ${{sidekicks.map((sk, idx) => sk.url
              ? `<a href="${{esc(sk.url)}}" target="_blank" rel="noopener" class="px-3 py-1.5 rounded-lg text-xs font-medium bg-[var(--secondary,#232836)] text-[var(--link,#60a5fa)] border border-[var(--border,#2a2f3b)] hover:opacity-85">${{esc(sk.title)}} ↗</a>`
              : `<button type="button" data-open-sidekick="${{idx}}" class="px-3 py-1.5 rounded-lg text-xs font-medium bg-[var(--secondary,#232836)] text-[var(--link,#60a5fa)] border border-[var(--border,#2a2f3b)] hover:opacity-85 cursor-pointer">${{esc(sk.title)}} →</button>`
            ).join("")}}
          </div>
          <button type="button" data-sec="sidekicks" class="text-xs text-[var(--link,#60a5fa)] hover:underline cursor-pointer shrink-0">View all sidekicks →</button>
        </section>
      ` : "";

      const treasureStrip = tr.hasData ? `
        <section class="bg-[var(--card,#171a22)] border border-[var(--border,#2a2f3b)] rounded-xl p-4 flex flex-col sm:flex-row sm:items-center justify-between gap-3">
          <div class="flex flex-wrap items-center gap-3 text-xs">
            <span class="font-semibold uppercase tracking-wider text-[var(--muted-foreground,#9ca3af)]">Party Treasure</span>
            <span class="font-semibold tabular-nums">${{fmtGp(tr.totalGp)}}</span>
            <span class="text-[var(--muted-foreground,#9ca3af)] tabular-nums">(Coin ${{fmtGp(tr.coinGp)}} · Valuables ${{fmtGp(tr.valuablesGp)}})</span>
          </div>
          <button type="button" data-sec="treasure" class="text-xs text-[var(--link,#60a5fa)] hover:underline cursor-pointer shrink-0">Open treasure ledger →</button>
        </section>
      ` : "";

      return `
        <div class="space-y-4">
          ${{sidekickStrip}}
          ${{treasureStrip}}
          <div class="grid grid-cols-1 lg:grid-cols-2 gap-4">
            <!-- Latest Summary Card -->
            <section class="bg-[var(--card,#171a22)] border border-[var(--border,#2a2f3b)] rounded-xl p-4 space-y-3 flex flex-col">
              <div class="flex items-center justify-between gap-2">
                <span class="text-xs font-semibold uppercase tracking-wider text-[var(--muted-foreground,#9ca3af)]">Latest Summary</span>
                <button type="button" data-sec="summary" class="text-xs text-[var(--link,#60a5fa)] hover:underline cursor-pointer">Read full summary →</button>
              </div>
              ${{latestSum ? `
                <h2 class="text-base font-semibold">${{esc(latestSum.title)}}</h2>
                <div class="prose-body text-xs text-[var(--muted-foreground,#9ca3af)] max-h-56 overflow-hidden relative">
                  ${{latestSum.html}}
                  <div class="absolute inset-x-0 bottom-0 h-14 bg-gradient-to-t from-[var(--card,#171a22)] to-transparent pointer-events-none"></div>
                </div>
              ` : `<p class="text-xs text-[var(--muted-foreground,#9ca3af)]">No summaries yet.</p>`}}
            </section>

            <!-- Latest In-Character Log Card -->
            <section class="bg-[var(--card,#171a22)] border border-[var(--border,#2a2f3b)] rounded-xl p-4 space-y-3 flex flex-col">
              <div class="flex items-center justify-between gap-2">
                <span class="text-xs font-semibold uppercase tracking-wider text-[var(--muted-foreground,#9ca3af)]">Latest Player Log</span>
                <button type="button" data-sec="log" class="text-xs text-[var(--link,#60a5fa)] hover:underline cursor-pointer">Read full log →</button>
              </div>
              ${{latestLog ? `
                <h2 class="text-base font-semibold">${{esc(latestLog.label)}}</h2>
                <div class="prose-body text-xs text-[var(--muted-foreground,#9ca3af)] max-h-56 overflow-hidden relative">
                  ${{latestLog.html}}
                  <div class="absolute inset-x-0 bottom-0 h-14 bg-gradient-to-t from-[var(--card,#171a22)] to-transparent pointer-events-none"></div>
                </div>
              ` : `<p class="text-xs text-[var(--muted-foreground,#9ca3af)]">No player logs yet.</p>`}}
            </section>

            <!-- Latest Comic Strip Card -->
            <section class="bg-[var(--card,#171a22)] border border-[var(--border,#2a2f3b)] rounded-xl p-4 space-y-3">
              <div class="flex items-center justify-between gap-2">
                <span class="text-xs font-semibold uppercase tracking-wider text-[var(--muted-foreground,#9ca3af)]">Latest Comic Strip</span>
                ${{c.comics.length ? `<button type="button" data-sec="comic" class="text-xs text-[var(--link,#60a5fa)] hover:underline cursor-pointer">All comics (${{c.comics.length}}) →</button>` : ""}}
              </div>
              ${{latestComic ? `
                <figure class="space-y-2">
                  <img src="${{esc(latestComic.src)}}" alt="${{esc(latestComic.label)}}" data-lb-src="${{esc(latestComic.src)}}" data-lb-cap="${{esc(latestComic.label)}}"
                    class="lb-trigger w-full max-h-72 object-cover rounded-lg border border-[var(--border,#2a2f3b)] cursor-zoom-in" />
                  <figcaption class="text-xs text-[var(--muted-foreground,#9ca3af)]">${{esc(latestComic.label)}} (click to zoom)</figcaption>
                </figure>
              ` : `<p class="text-xs text-[var(--muted-foreground,#9ca3af)] py-6 text-center">No comic strip for this campaign yet.</p>`}}
            </section>

            <!-- Latest Player Map Card -->
            <section class="bg-[var(--card,#171a22)] border border-[var(--border,#2a2f3b)] rounded-xl p-4 space-y-3">
              <div class="flex items-center justify-between gap-2">
                <span class="text-xs font-semibold uppercase tracking-wider text-[var(--muted-foreground,#9ca3af)]">Latest Player Map</span>
                ${{c.maps.length ? `<button type="button" data-sec="map" class="text-xs text-[var(--link,#60a5fa)] hover:underline cursor-pointer">All maps (${{c.maps.length}}) →</button>` : ""}}
              </div>
              ${{latestMap ? `
                <figure class="space-y-2">
                  <img src="${{esc(latestMap.src)}}" alt="${{esc(latestMap.label)}}" data-lb-src="${{esc(latestMap.src)}}" data-lb-cap="${{esc(latestMap.label)}}"
                    class="lb-trigger w-full max-h-72 object-cover rounded-lg border border-[var(--border,#2a2f3b)] cursor-zoom-in" />
                  <figcaption class="text-xs text-[var(--muted-foreground,#9ca3af)]">${{esc(latestMap.label)}} (click to zoom)</figcaption>
                </figure>
              ` : `<p class="text-xs text-[var(--muted-foreground,#9ca3af)] py-6 text-center">No player map for this campaign yet.</p>`}}
            </section>
          </div>
        </div>
      `;
    }}

    function renderSidekicks(c) {{
      const sidekicks = c.sidekicks || [];
      if (!sidekicks.length) {{
        return `<div class="bg-[var(--card,#171a22)] border border-[var(--border,#2a2f3b)] rounded-xl p-8 text-center text-xs text-[var(--muted-foreground,#9ca3af)]">No NPC sidekick sheets published for this campaign yet.</div>`;
      }}
      const cur = sidekicks[selectedSidekickIdx] || sidekicks[0];
      const pills = sidekicks.map((sk, i) => {{
        const active = i === selectedSidekickIdx;
        const cls = active
          ? "px-3 py-1.5 rounded-lg text-xs font-semibold bg-[var(--primary,#6366f1)] text-[var(--primary-foreground,#ffffff)] cursor-pointer"
          : "px-3 py-1.5 rounded-lg text-xs font-medium bg-[var(--background,#0f1117)] text-[var(--muted-foreground,#9ca3af)] border border-[var(--border,#2a2f3b)] hover:text-[var(--foreground,#e6e8ef)] cursor-pointer";
        return `<button type="button" class="${{cls}}" data-sidekick="${{i}}">${{esc(sk.title)}}</button>`;
      }}).join("");

      const openLink = cur.url
        ? `<a href="${{esc(cur.url)}}" target="_blank" rel="noopener" class="px-3 py-1.5 rounded-lg text-xs font-medium bg-[var(--secondary,#232836)] text-[var(--link,#60a5fa)] border border-[var(--border,#2a2f3b)] hover:opacity-85">Open Standalone Sheet ↗</a>`
        : "";

      let body = "";
      if (cur.kind === "html") {{
        if (cur.url) {{
          body = `<iframe src="${{esc(cur.url)}}" title="${{esc(cur.title)}}" class="w-full h-[75vh] rounded-lg border border-[var(--border,#2a2f3b)] bg-white"></iframe>`;
        }} else if (cur.srcdoc) {{
          body = `<iframe srcdoc="${{esc(cur.srcdoc)}}" title="${{esc(cur.title)}}" class="w-full h-[75vh] rounded-lg border border-[var(--border,#2a2f3b)] bg-white"></iframe>`;
        }}
      }} else if (cur.kind === "markdown") {{
        body = `<div class="prose-body text-sm">${{cur.html}}</div>`;
      }} else {{
        body = `<p class="text-xs text-[var(--muted-foreground,#9ca3af)]">External sidekick link: <a href="${{esc(cur.url)}}" target="_blank" rel="noopener" class="text-[var(--link,#60a5fa)] underline">${{esc(cur.url)}}</a></p>`;
      }}

      return `
        <div class="bg-[var(--card,#171a22)] border border-[var(--border,#2a2f3b)] rounded-xl p-4 sm:p-6 space-y-4">
          <div class="flex flex-col sm:flex-row sm:items-center justify-between gap-3 pb-3 border-b border-[var(--card-border,#2a2f3b)]">
            <div class="flex flex-wrap items-center gap-2">${{pills}}</div>
            ${{openLink}}
          </div>
          ${{body}}
        </div>
      `;
    }}

    function renderSummary(c) {{
      if (!c.summaries.length) return `<div class="bg-[var(--card,#171a22)] border border-[var(--border,#2a2f3b)] rounded-xl p-6 text-xs text-[var(--muted-foreground,#9ca3af)]">No summaries available.</div>`;
      const cur = c.summaries[selectedSummaryIdx] || c.summaries[0];
      const opts = c.summaries.map((s, i) => `<option value="${{i}}" ${{i === selectedSummaryIdx ? "selected" : ""}}>${{esc(s.title)}}</option>`).join("");
      return `
        <div class="bg-[var(--card,#171a22)] border border-[var(--border,#2a2f3b)] rounded-xl p-4 sm:p-6 space-y-4">
          <div class="flex flex-col sm:flex-row sm:items-center justify-between gap-2 pb-3 border-b border-[var(--card-border,#2a2f3b)]">
            <h2 class="text-base sm:text-lg font-semibold">${{esc(cur.title)}}</h2>
            <select id="summaryPicker" class="px-2.5 py-1.5 rounded-lg text-xs bg-[var(--background,#0f1117)] text-[var(--foreground,#e6e8ef)] border border-[var(--border,#2a2f3b)]">
              ${{opts}}
            </select>
          </div>
          <div class="prose-body text-sm">${{cur.html}}</div>
        </div>
      `;
    }}

    function renderLog(c) {{
      if (!c.logs.length) return `<div class="bg-[var(--card,#171a22)] border border-[var(--border,#2a2f3b)] rounded-xl p-6 text-xs text-[var(--muted-foreground,#9ca3af)]">No player logs available.</div>`;
      const cur = c.logs[selectedLogIdx] || c.logs[0];
      const opts = c.logs.map((l, i) => `<option value="${{i}}" ${{i === selectedLogIdx ? "selected" : ""}}>${{esc(l.label)}}</option>`).join("");
      return `
        <div class="bg-[var(--card,#171a22)] border border-[var(--border,#2a2f3b)] rounded-xl p-4 sm:p-6 space-y-4">
          <div class="flex flex-col sm:flex-row sm:items-center justify-between gap-2 pb-3 border-b border-[var(--card-border,#2a2f3b)]">
            <h2 class="text-base sm:text-lg font-semibold">${{esc(cur.label)}}</h2>
            <select id="logPicker" class="px-2.5 py-1.5 rounded-lg text-xs bg-[var(--background,#0f1117)] text-[var(--foreground,#e6e8ef)] border border-[var(--border,#2a2f3b)]">
              ${{opts}}
            </select>
          </div>
          <div class="prose-body text-sm">${{cur.html}}</div>
        </div>
      `;
    }}

    function renderMediaGrid(items, kind, emptyMsg) {{
      if (!items.length) {{
        return `<div class="bg-[var(--card,#171a22)] border border-[var(--border,#2a2f3b)] rounded-xl p-8 text-center text-xs text-[var(--muted-foreground,#9ca3af)]">${{esc(emptyMsg)}}</div>`;
      }}
      return `
        <div class="grid grid-cols-1 md:grid-cols-2 gap-4">
          ${{items.map(it => `
            <figure class="bg-[var(--card,#171a22)] border border-[var(--border,#2a2f3b)] rounded-xl p-3 space-y-2">
              <img src="${{esc(it.src)}}" alt="${{esc(it.label)}}" data-lb-src="${{esc(it.src)}}" data-lb-cap="${{esc(it.label)}}"
                class="lb-trigger w-full max-h-96 object-contain rounded-lg bg-black/20 cursor-zoom-in" />
              <figcaption class="text-xs font-medium flex items-center justify-between gap-2">
                <span>${{esc(it.label)}}</span>
                <span class="text-[var(--muted-foreground,#9ca3af)]">Click to zoom</span>
              </figcaption>
            </figure>
          `).join("")}}
        </div>
      `;
    }}

    document.addEventListener("click", (e) => {{
      const campBtn = e.target.closest("[data-camp]");
      if (campBtn) {{
        activeCampIdx = Number(campBtn.dataset.camp);
        selectedSummaryIdx = 0;
        selectedLogIdx = 0;
        selectedSidekickIdx = 0;
        render();
        return;
      }}
      const secBtn = e.target.closest("[data-sec]");
      if (secBtn) {{
        activeSection = secBtn.dataset.sec;
        render();
        return;
      }}
      const skBtn = e.target.closest("[data-sidekick]");
      if (skBtn) {{
        selectedSidekickIdx = Number(skBtn.dataset.sidekick);
        render();
        return;
      }}
      const openSk = e.target.closest("[data-open-sidekick]");
      if (openSk) {{
        selectedSidekickIdx = Number(openSk.dataset.openSidekick);
        activeSection = "sidekicks";
        render();
        return;
      }}
      const lb = e.target.closest(".lb-trigger");
      if (lb) {{
        openLightbox(lb.dataset.lbSrc, lb.dataset.lbCap);
      }}
    }});

    document.addEventListener("change", (e) => {{
      if (e.target.id === "summaryPicker") {{
        selectedSummaryIdx = Number(e.target.value);
        render();
      }} else if (e.target.id === "logPicker") {{
        selectedLogIdx = Number(e.target.value);
        render();
      }}
    }});

    render();
  </script>
</body>
</html>
"""


def main() -> None:
    ap = argparse.ArgumentParser(description="Build static Player Dashboard for HostGator / static hosting")
    ap.add_argument("--campaigns", default="toee,Phandalin,out-of-the-abyss,obelisk,Hillsfar")
    ap.add_argument("--campaigns-repo", type=pathlib.Path, default=DEFAULT_CAMPAIGNS_REPO)
    ap.add_argument("--public-repo", type=pathlib.Path, default=DEFAULT_PUBLIC_REPO)
    ap.add_argument("--out", type=pathlib.Path, default=pathlib.Path("dist"))
    ap.add_argument("--single-file", type=pathlib.Path, default=None, help="Emit a single self-contained HTML file with inline images")
    ap.add_argument("--antigravity-preview", action="store_true", help="Use allowlisted Antigravity Tailwind script for artifact preview")
    args = ap.parse_args()

    slugs = [s.strip() for s in args.campaigns.split(",") if s.strip()]
    if args.single_file:
        data = [
            collect_campaign(s, args.campaigns_repo, args.public_repo, out_dir=None, inline_images=True, max_summaries=5, max_logs=4)
            for s in slugs
        ]
        html_out = render_html(data, use_antigravity_tailwind=args.antigravity_preview)
        args.single_file.parent.mkdir(parents=True, exist_ok=True)
        args.single_file.write_text(html_out, encoding="utf-8")
        print(f"Wrote single-file dashboard ({len(html_out)//1024} KB) -> {args.single_file}")
    else:
        args.out.mkdir(parents=True, exist_ok=True)
        data = [
            collect_campaign(s, args.campaigns_repo, args.public_repo, out_dir=args.out, inline_images=False)
            for s in slugs
        ]
        html_out = render_html(data, use_antigravity_tailwind=False)
        (args.out / "index.html").write_text(html_out, encoding="utf-8")
        print(f"Built static HostGator site -> {args.out / 'index.html'}")
        # Also build the interactive cross-campaign Chronicle Timeline
        import importlib.util
        tl_script = pathlib.Path(__file__).resolve().parent / "build-timeline.py"
        if tl_script.exists():
            spec = importlib.util.spec_from_file_location("build_timeline", tl_script)
            if spec and spec.loader:
                tl_mod = importlib.util.module_from_spec(spec)
                spec.loader.exec_module(tl_mod)
                tl_out = tl_mod.build_timeline_page(args.campaigns_repo, args.out / "timeline.html")
                print(f"Built interactive Chronicle Timeline -> {tl_out}")


if __name__ == "__main__":
    main()
