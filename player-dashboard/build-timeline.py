#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.11"
# dependencies = [
#   "PyYAML>=6.0",
# ]
# ///
"""
Build a self-contained interactive Cross-Campaign Chronicle Timeline (timeline.html)
for adventures.kostadis.com from all campaign player_calendar.json files.

Reuses the canonical date parsing and 4-tier scope classification (0=Local, 1=Regional,
2=National, 3=Global) from worldanvil/sync-to-worldanvil.py so priorities stay 100%
consistent everywhere.

Usage:
  /home/antigravity/kostadis/CampaignGenerator/player-dashboard/build-timeline.py \
    --out /tmp/player-dashboard-dist/timeline.html
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import pathlib
from typing import Any

DEFAULT_CAMPAIGNS_REPO = pathlib.Path("/home/antigravity/kostadis/campaigns")

REALMS: list[dict[str, Any]] = [
    {
        "id": "faerun",
        "title": "Faerûn — Interconnected Realms (DR)",
        "subtitle": "Shared Sword Coast chronology across Tyranny of Dragons, Storm Giants, Out of the Abyss, and Phandalin (1489–1495 DR)",
        "cal_kind": "harptos",
        "campaigns": [
            {"slug": "todq", "title": "Tyranny of Dragons", "color": "#d9534f"},
            {"slug": "stormgiants", "title": "Storm Giants", "color": "#38a3d1"},
            {"slug": "out-of-the-abyss", "title": "Out of the Abyss", "color": "#7b8ce6"},
            {"slug": "Phandalin", "title": "Phandalin", "color": "#3ca374"},
        ],
    },
    {
        "id": "oerth",
        "title": "Oerth — Greyhawk (CY)",
        "subtitle": "Interconnected Greyhawk chronology across Original ToEE, Drow Empire, and Curse of Strahd (576–598 CY)",
        "cal_kind": "greyhawk",
        "campaigns": [
            {"slug": "original-group-toee", "title": "Original ToEE", "color": "#7ea04d"},
            {"slug": "drow-empire", "title": "Drow Empire", "color": "#9b6bc7"},
            {"slug": "curse-of-strahd", "title": "Curse of Strahd", "color": "#c4455e"},
        ],
    },
    {
        "id": "barovia",
        "title": "Barovia (Day-by-Day)",
        "subtitle": "28 days under the shadow of Castle Ravenloft (anchored 598 CY)",
        "cal_kind": "barovia",
        "campaigns": [
            {"slug": "curse-of-strahd", "title": "Curse of Strahd", "color": "#c4455e"},
        ],
    },
    {
        "id": "toee",
        "title": "Temple of Elemental Evil (Standalone)",
        "subtitle": "Independent Hommlet, Nulb, and Elemental Temple campaign chronology (579 CY)",
        "cal_kind": "greyhawk",
        "campaigns": [
            {"slug": "toee", "title": "Temple of Elemental Evil", "color": "#c96a42"},
        ],
    },
    {
        "id": "hillsfar",
        "title": "Hillsfar (Standalone)",
        "subtitle": "Independent Moonsea & Underdark campaign chronology (1494 DR)",
        "cal_kind": "harptos",
        "campaigns": [
            {"slug": "Hillsfar", "title": "Hillsfar", "color": "#d99b38"},
        ],
    },
    {
        "id": "obelisk",
        "title": "Obelisk (Standalone)",
        "subtitle": "Independent Phandalin & the Shattered Obelisk campaign chronology (1491 DR)",
        "cal_kind": "harptos",
        "campaigns": [
            {"slug": "obelisk", "title": "Obelisk", "color": "#4ca6b8"},
        ],
    },
]

HARPTOS_MONTH_NAMES = {
    1: "Hammer",
    2: "Alturiak",
    3: "Ches",
    4: "Tarsakh",
    5: "Mirtul",
    6: "Kythorn",
    7: "Flamerule",
    8: "Eleasis",
    9: "Eleint",
    10: "Marpenoth",
    11: "Uktar",
    12: "Nightal",
}

GREYHAWK_MONTH_NAMES = {
    1: "Fireseek",
    2: "Readying",
    3: "Coldeven",
    4: "Planting",
    5: "Flocktime",
    6: "Wealsun",
    7: "Reaping",
    8: "Goodmonth",
    9: "Harvester",
    10: "Patchwall",
    11: "Ready'reat",
    12: "Sunsebb",
}


def _load_wa_module() -> Any:
    wa_path = pathlib.Path(__file__).resolve().parent.parent / "worldanvil" / "sync-to-worldanvil.py"
    spec = importlib.util.spec_from_file_location("wa_sync", wa_path)
    mod = importlib.util.module_from_spec(spec)
    assert spec and spec.loader
    spec.loader.exec_module(mod)
    return mod


def collect_realm_events(campaigns_repo: pathlib.Path) -> dict[str, Any]:
    wa = _load_wa_module()
    out_realms: list[dict[str, Any]] = []

    for realm in REALMS:
        rid = realm["id"]
        cal_kind = realm.get("cal_kind", "harptos")
        month_names = HARPTOS_MONTH_NAMES if cal_kind == "harptos" else GREYHAWK_MONTH_NAMES
        era_suffix = " DR" if cal_kind == "harptos" else (" CY" if cal_kind == "greyhawk" else "")

        events: list[dict[str, Any]] = []
        for camp in realm["campaigns"]:
            cslug = camp["slug"]
            ctitle = camp["title"]
            cal_file = wa.find_calendar_file(campaigns_repo, cslug)
            if not cal_file:
                continue
            raw_evs = wa.parse_campaign_calendar(cal_file, cslug, camp_tag=ctitle)
            for idx, ev in enumerate(raw_evs):
                # Strip leading "[Campaign] " prefix from title since we show a campaign badge
                title = ev["title"]
                prefix = f"[{ctitle}] "
                if title.startswith(prefix):
                    title = title[len(prefix) :]

                # Extract chapters & arc from content header if present
                content = ev.get("content", "")
                chapters = ""
                arc = ""
                desc = content
                lines = content.split("\n\n", 1)
                if lines and lines[0].startswith("**"):
                    hdr = lines[0]
                    desc = lines[1] if len(lines) > 1 else ""
                    # e.g. "**Ch. 1–4** (Phlan)"
                    if "**" in hdr[2:]:
                        end_b = hdr.find("**", 2)
                        chapters = hdr[2:end_b].strip()
                        rest = hdr[end_b + 2 :].strip()
                        if rest.startswith("(") and rest.endswith(")"):
                            arc = rest[1:-1].strip()

                year_int = int(ev["year"])
                month_int = int(ev["month"])
                day_int = int(ev["day"])
                if rid == "barovia":
                    year_label = "Barovia (598 CY)"
                    month_label = f"Week {((day_int - 1) // 7) + 1}"
                else:
                    year_label = f"{year_int}{era_suffix}"
                    month_label = month_names.get(month_int, f"Month {month_int}")

                events.append(
                    {
                        "id": ev["key"],
                        "campaign": cslug,
                        "campaignTitle": ctitle,
                        "color": camp["color"],
                        "title": title,
                        "year": year_int,
                        "month": month_int,
                        "day": day_int,
                        "order": idx,
                        "yearLabel": year_label,
                        "monthLabel": month_label,
                        "displayDate": ev["display_date"],
                        "chapters": chapters,
                        "arc": arc,
                        "desc": desc,
                        "scope": int(ev.get("significance", 1)),
                    }
                )

        events.sort(key=lambda e: (e["year"], e["month"], e["day"], e["campaign"], e["order"]))
        out_realms.append(
            {
                "id": rid,
                "title": realm["title"],
                "subtitle": realm["subtitle"],
                "campaigns": realm["campaigns"],
                "events": events,
            }
        )

    return {"realms": out_realms}


def render_timeline_html(payload: dict[str, Any]) -> str:
    data_json = json.dumps(payload, ensure_ascii=False).replace("</script>", "<\\/script>")
    return f"""<!DOCTYPE html>
<html lang="en" class="dark">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>Chronicle Timeline — Interconnected Realms</title>
  <script src="https://cdn.tailwindcss.com"></script>
  <style>
    :root {{
      --bg: #0f1117;
      --card: #171a22;
      --card-hover: #1c202a;
      --border: #2a2f3b;
      --fg: #e6e8ef;
      --muted: #9ca3af;
      --primary: #6366f1;
    }}
    body {{ background: var(--bg); color: var(--fg); }}
    .scope-0 {{ background: rgba(148,163,184,0.14); color: #cbd5e1; border-color: rgba(148,163,184,0.3); }}
    .scope-1 {{ background: rgba(56,189,248,0.14); color: #7dd3fc; border-color: rgba(56,189,248,0.35); }}
    .scope-2 {{ background: rgba(251,191,36,0.14); color: #fcd34d; border-color: rgba(251,191,36,0.38); }}
    .scope-3 {{ background: rgba(244,63,94,0.18); color: #fda4af; border-color: rgba(244,63,94,0.45); }}
    .rail-line {{
      position: absolute;
      left: 0.65rem;
      top: 0;
      bottom: 0;
      width: 2px;
      background: linear-gradient(180deg, rgba(99,102,241,0.45), rgba(42,47,59,0.5));
    }}
  </style>
</head>
<body class="antialiased m-0 p-0 min-h-screen">
  <div class="max-w-7xl mx-auto px-4 py-5 space-y-5">
    <!-- Header -->
    <header class="bg-[var(--card)] border border-[var(--border)] rounded-xl p-4 sm:p-5 space-y-4">
      <div class="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
        <div>
          <div class="flex items-center gap-2.5 flex-wrap">
            <a href="index.html" class="px-2.5 py-1 rounded-lg text-xs font-medium bg-[#232836] text-[#93c5fd] border border-[var(--border)] hover:opacity-85">← Player Dashboard</a>
            <h1 class="text-lg sm:text-xl font-semibold tracking-tight">Chronicle Timeline</h1>
          </div>
          <p id="realmSubtitle" class="text-xs sm:text-sm text-[var(--muted)] mt-1"></p>
        </div>
        <div class="flex items-center gap-2 flex-wrap">
          <div class="inline-flex rounded-lg border border-[var(--border)] bg-[var(--bg)] p-0.5 text-xs">
            <button id="viewFeedBtn" type="button" class="px-3 py-1.5 rounded-md font-medium cursor-pointer">Chronological Feed</button>
            <button id="viewLanesBtn" type="button" class="px-3 py-1.5 rounded-md font-medium cursor-pointer">Parallel Lanes</button>
          </div>
        </div>
      </div>

      <!-- Realm Switcher -->
      <div id="realmTabs" class="flex items-center gap-2 overflow-x-auto whitespace-nowrap border-t border-[var(--border)] pt-3"></div>
    </header>

    <!-- Filter Bar -->
    <section class="bg-[var(--card)] border border-[var(--border)] rounded-xl p-4 space-y-3.5 sticky top-2 z-20 shadow-lg shadow-black/30">
      <div class="flex flex-col lg:flex-row lg:items-center justify-between gap-3">
        <!-- Campaign toggles -->
        <div class="space-y-1.5">
          <div class="flex items-center gap-2 text-[11px] uppercase tracking-wider text-[var(--muted)] font-semibold">
            <span>Campaigns</span>
            <button id="campAllBtn" type="button" class="text-[#93c5fd] hover:underline normal-case font-medium cursor-pointer">All</button>
            <span>·</span>
            <button id="campNoneBtn" type="button" class="text-[#93c5fd] hover:underline normal-case font-medium cursor-pointer">None</button>
          </div>
          <div id="campPills" class="flex flex-wrap items-center gap-1.5"></div>
        </div>

        <!-- Scope / Priority filter -->
        <div class="space-y-1.5">
          <div class="flex items-center gap-2 text-[11px] uppercase tracking-wider text-[var(--muted)] font-semibold">
            <span>Priority / Scope</span>
            <label class="inline-flex items-center gap-1 normal-case font-normal cursor-pointer text-[var(--fg)]">
              <input id="exactScopeToggle" type="checkbox" class="rounded border-[var(--border)] bg-[var(--bg)]" />
              <span>Exact tier only</span>
            </label>
          </div>
          <div id="scopePills" class="flex flex-wrap items-center gap-1.5"></div>
        </div>
      </div>

      <!-- Search + Year Quick Jump + Count -->
      <div class="flex flex-col sm:flex-row sm:items-center justify-between gap-2.5 pt-2 border-t border-[var(--border)]">
        <div class="flex items-center gap-2 flex-1 min-w-0">
          <input id="searchInput" type="search" placeholder="Filter by event, arc, chapter, or date…"
            class="w-full sm:max-w-sm px-3 py-1.5 rounded-lg text-xs bg-[var(--bg)] text-[var(--fg)] border border-[var(--border)] focus:outline-none focus:border-[var(--primary)]" />
          <span id="matchCount" class="text-xs text-[var(--muted)] whitespace-nowrap"></span>
        </div>
        <div id="yearJumps" class="flex items-center gap-1.5 overflow-x-auto whitespace-nowrap text-xs"></div>
      </div>
    </section>

    <!-- Main Timeline Output -->
    <main id="timelineRoot" class="space-y-6 pb-12"></main>
  </div>

  <script>
    const DATA = {data_json};
    const SCOPE_META = [
      {{ id: 0, label: "Local", desc: "Party-scale, downtime, travel" }},
      {{ id: 1, label: "Regional", desc: "Town & regional crises" }},
      {{ id: 2, label: "National", desc: "Major factions & realm politics" }},
      {{ id: 3, label: "Global", desc: "World-shaking turning points" }},
    ];

    let activeRealmIdx = 0;
    let activeCampaigns = new Set();
    let minScope = 0; // 0=All, 1=Regional+, 2=National+, 3=Global
    let exactScope = false;
    let viewMode = "feed"; // feed | lanes
    let searchQuery = "";

    function esc(s) {{
      return String(s || "").replace(/&/g,"&amp;").replace(/</g,"&lt;").replace(/>/g,"&gt;").replace(/"/g,"&quot;");
    }}

    function initRealm(idx) {{
      activeRealmIdx = idx;
      const r = DATA.realms[activeRealmIdx];
      activeCampaigns = new Set(r.campaigns.map(c => c.slug));
      minScope = 0;
      exactScope = false;
      document.getElementById("exactScopeToggle").checked = false;
      render();
    }}

    function filteredEvents(realm, ignoreScope = false) {{
      const q = searchQuery.trim().toLowerCase();
      return realm.events.filter(ev => {{
        if (!activeCampaigns.has(ev.campaign)) return false;
        if (!ignoreScope) {{
          if (exactScope) {{
            if (ev.scope !== minScope) return false;
          }} else {{
            if (ev.scope < minScope) return false;
          }}
        }}
        if (q) {{
          const hay = (ev.title + " " + ev.desc + " " + ev.arc + " " + ev.chapters + " " + ev.displayDate + " " + ev.campaignTitle).toLowerCase();
          if (!hay.includes(q)) return false;
        }}
        return true;
      }});
    }}

    function renderEventCard(ev, compact = false) {{
      const sm = SCOPE_META[ev.scope] || SCOPE_META[1];
      const chapBadge = ev.chapters
        ? `<span class="px-1.5 py-0.5 rounded text-[11px] font-medium bg-white/5 text-[#cbd5e1] border border-white/10">${{esc(ev.chapters)}}</span>`
        : "";
      const arcText = ev.arc
        ? `<span class="text-[11px] text-[var(--muted)]">${{esc(ev.arc)}}</span>`
        : "";
      return `
        <article class="bg-[var(--card)] hover:bg-[var(--card-hover)] border border-[var(--border)] rounded-xl p-3.5 sm:p-4 transition-colors"
                 style="border-left: 4px solid ${{ev.color}};">
          <div class="flex flex-wrap items-center justify-between gap-2 mb-1.5">
            <div class="flex flex-wrap items-center gap-1.5">
              <span class="text-xs font-semibold text-[#e2e8f0]">${{esc(ev.displayDate)}}</span>
              ${{!compact ? `<span class="px-2 py-0.5 rounded-full text-[11px] font-semibold" style="background:${{ev.color}}22;color:${{ev.color}};border:1px solid ${{ev.color}}55;">${{esc(ev.campaignTitle)}}</span>` : ""}}
              ${{chapBadge}}
            </div>
            <span class="px-2 py-0.5 rounded-full text-[10px] font-semibold uppercase tracking-wide border scope-${{ev.scope}}" title="${{esc(sm.desc)}}">${{esc(sm.label)}}</span>
          </div>
          <h3 class="text-sm sm:text-base font-semibold text-white leading-snug">${{esc(ev.title)}}</h3>
          ${{arcText ? `<div class="mt-0.5">${{arcText}}</div>` : ""}}
          ${{ev.desc ? `<p class="text-xs sm:text-sm text-[#cbd5e1] mt-2 leading-relaxed">${{esc(ev.desc)}}</p>` : ""}}
        </article>
      `;
    }}

    function renderFeed(events) {{
      if (!events.length) {{
        return `<div class="bg-[var(--card)] border border-[var(--border)] rounded-xl p-10 text-center text-sm text-[var(--muted)]">No events match the current filters.</div>`;
      }}
      // Group by yearLabel -> monthLabel
      const years = [];
      const yearMap = new Map();
      for (const ev of events) {{
        if (!yearMap.has(ev.yearLabel)) {{
          const obj = {{ label: ev.yearLabel, id: "yr-" + ev.year, months: [], monthMap: new Map() }};
          yearMap.set(ev.yearLabel, obj);
          years.push(obj);
        }}
        const yObj = yearMap.get(ev.yearLabel);
        if (!yObj.monthMap.has(ev.monthLabel)) {{
          const mObj = {{ label: ev.monthLabel, items: [] }};
          yObj.monthMap.set(ev.monthLabel, mObj);
          yObj.months.push(mObj);
        }}
        yObj.monthMap.get(ev.monthLabel).items.push(ev);
      }}

      return years.map(y => `
        <section id="${{esc(y.id)}}" class="space-y-4 scroll-mt-36">
          <div class="flex items-center gap-3">
            <h2 class="text-base sm:text-lg font-bold tracking-tight text-white bg-[var(--card)] border border-[var(--border)] px-3.5 py-1 rounded-lg">${{esc(y.label)}}</h2>
            <div class="h-px flex-1 bg-[var(--border)]"></div>
          </div>
          <div class="space-y-5">
            ${{y.months.map(m => `
              <div class="space-y-2.5">
                <div class="text-xs font-semibold uppercase tracking-wider text-[#93c5fd] pl-1">${{esc(m.label)}}</div>
                <div class="relative pl-6 space-y-3">
                  <div class="rail-line"></div>
                  ${{m.items.map(ev => `
                    <div class="relative">
                      <span class="absolute -left-[1.28rem] top-4 w-3 h-3 rounded-full ring-4 ring-[var(--bg)]" style="background:${{ev.color}};"></span>
                      ${{renderEventCard(ev, false)}}
                    </div>
                  `).join("")}}
                </div>
              </div>
            `).join("")}}
          </div>
        </section>
      `).join("");
    }}

    function renderLanes(realm, events) {{
      if (!events.length) {{
        return `<div class="bg-[var(--card)] border border-[var(--border)] rounded-xl p-10 text-center text-sm text-[var(--muted)]">No events match the current filters.</div>`;
      }}
      const activeCamps = realm.campaigns.filter(c => activeCampaigns.has(c.slug) && events.some(e => e.campaign === c.slug));
      const years = [];
      const yMap = new Map();
      for (const ev of events) {{
        if (!yMap.has(ev.yearLabel)) {{
          const obj = {{ label: ev.yearLabel, id: "yr-" + ev.year, byCamp: new Map() }};
          yMap.set(ev.yearLabel, obj);
          years.push(obj);
        }}
        const yObj = yMap.get(ev.yearLabel);
        if (!yObj.byCamp.has(ev.campaign)) yObj.byCamp.set(ev.campaign, []);
        yObj.byCamp.get(ev.campaign).push(ev);
      }}

      return years.map(y => {{
        const cols = activeCamps.filter(c => y.byCamp.has(c.slug));
        const gridCols = cols.length === 1 ? "grid-cols-1" : (cols.length === 2 ? "grid-cols-1 lg:grid-cols-2" : "grid-cols-1 lg:grid-cols-3");
        return `
          <section id="${{esc(y.id)}}" class="space-y-3 scroll-mt-36">
            <div class="flex items-center gap-3">
              <h2 class="text-base sm:text-lg font-bold tracking-tight text-white bg-[var(--card)] border border-[var(--border)] px-3.5 py-1 rounded-lg">${{esc(y.label)}}</h2>
              <div class="h-px flex-1 bg-[var(--border)]"></div>
            </div>
            <div class="grid ${{gridCols}} gap-4 items-start">
              ${{cols.map(c => {{
                const items = y.byCamp.get(c.slug) || [];
                return `
                  <div class="bg-[#13161e] border border-[var(--border)] rounded-xl p-3 space-y-2.5">
                    <div class="flex items-center justify-between gap-2 pb-2 border-b border-[var(--border)]">
                      <span class="text-xs font-bold uppercase tracking-wider" style="color:${{c.color}};">${{esc(c.title)}}</span>
                      <span class="text-[11px] text-[var(--muted)]">${{items.length}} event${{items.length === 1 ? "" : "s"}}</span>
                    </div>
                    <div class="space-y-2.5">
                      ${{items.map(ev => renderEventCard(ev, true)).join("")}}
                    </div>
                  </div>
                `;
              }}).join("")}}
            </div>
          </section>
        `;
      }}).join("");
    }}

    function render() {{
      const realm = DATA.realms[activeRealmIdx];
      document.getElementById("realmSubtitle").textContent = realm.subtitle;

      // View mode buttons
      const feedBtn = document.getElementById("viewFeedBtn");
      const lanesBtn = document.getElementById("viewLanesBtn");
      feedBtn.className = viewMode === "feed"
        ? "px-3 py-1.5 rounded-md font-semibold bg-[var(--primary)] text-white cursor-pointer"
        : "px-3 py-1.5 rounded-md font-medium text-[var(--muted)] hover:text-white cursor-pointer";
      lanesBtn.className = viewMode === "lanes"
        ? "px-3 py-1.5 rounded-md font-semibold bg-[var(--primary)] text-white cursor-pointer"
        : "px-3 py-1.5 rounded-md font-medium text-[var(--muted)] hover:text-white cursor-pointer";

      // Realm tabs
      document.getElementById("realmTabs").innerHTML = DATA.realms.map((r, i) => {{
        const active = i === activeRealmIdx;
        const cls = active
          ? "px-3 py-1.5 rounded-lg text-xs font-semibold bg-[var(--primary)] text-white cursor-pointer"
          : "px-3 py-1.5 rounded-lg text-xs font-medium bg-[var(--bg)] text-[var(--muted)] border border-[var(--border)] hover:text-white cursor-pointer";
        return `<button type="button" class="${{cls}}" data-realm="${{i}}">${{esc(r.title)}} <span class="opacity-75">(${{r.events.length}})</span></button>`;
      }}).join("");

      // Campaign pills
      document.getElementById("campPills").innerHTML = realm.campaigns.map(c => {{
        const on = activeCampaigns.has(c.slug);
        const cnt = realm.events.filter(e => e.campaign === c.slug).length;
        const style = on
          ? `background:${{c.color}}28;color:#ffffff;border-color:${{c.color}};`
          : `background:var(--bg);color:var(--muted);border-color:var(--border);opacity:0.6;`;
        return `<button type="button" data-camp="${{esc(c.slug)}}" class="px-2.5 py-1 rounded-lg text-xs font-medium border transition cursor-pointer flex items-center gap-1.5" style="${{style}}">
          <span class="w-2 h-2 rounded-full" style="background:${{c.color}};"></span>
          <span>${{esc(c.title)}}</span>
          <span class="opacity-70 text-[11px]">${{cnt}}</span>
        </button>`;
      }}).join("");

      // Scope pills with live counts
      const baseEvents = filteredEvents(realm, true);
      document.getElementById("scopePills").innerHTML = SCOPE_META.map(sm => {{
        const cnt = exactScope
          ? baseEvents.filter(e => e.scope === sm.id).length
          : baseEvents.filter(e => e.scope >= sm.id).length;
        const active = minScope === sm.id;
        const label = (!exactScope && sm.id === 0) ? "All" : (!exactScope && sm.id < 3 ? sm.label + "+" : sm.label);
        const cls = active
          ? `px-2.5 py-1 rounded-lg text-xs font-semibold border scope-${{sm.id}} ring-1 ring-white/30 cursor-pointer`
          : `px-2.5 py-1 rounded-lg text-xs font-medium border border-[var(--border)] bg-[var(--bg)] text-[var(--muted)] hover:text-white cursor-pointer`;
        return `<button type="button" data-scope="${{sm.id}}" class="${{cls}}" title="${{esc(sm.desc)}}">${{esc(label)}} <span class="opacity-75">(${{cnt}})</span></button>`;
      }}).join("");

      const events = filteredEvents(realm, false);
      document.getElementById("matchCount").textContent = `${{events.length}} of ${{realm.events.length}} events`;

      // Year jump links
      const seenYears = [];
      const seenSet = new Set();
      for (const ev of events) {{
        if (!seenSet.has(ev.year)) {{
          seenSet.add(ev.year);
          seenYears.push({{ year: ev.year, label: ev.yearLabel }});
        }}
      }}
      document.getElementById("yearJumps").innerHTML = seenYears.length > 1
        ? `<span class="text-[var(--muted)]">Jump:</span>` + seenYears.map(y =>
            `<a href="#yr-${{y.year}}" class="px-2 py-0.5 rounded bg-[var(--bg)] border border-[var(--border)] text-[#cbd5e1] hover:text-white">${{esc(y.label)}}</a>`
          ).join("")
        : "";

      document.getElementById("timelineRoot").innerHTML = viewMode === "lanes"
        ? renderLanes(realm, events)
        : renderFeed(events);
    }}

    document.addEventListener("click", (e) => {{
      const rBtn = e.target.closest("[data-realm]");
      if (rBtn) {{ initRealm(Number(rBtn.dataset.realm)); return; }}
      const cBtn = e.target.closest("[data-camp]");
      if (cBtn) {{
        const slug = cBtn.dataset.camp;
        if (activeCampaigns.has(slug)) activeCampaigns.delete(slug);
        else activeCampaigns.add(slug);
        render();
        return;
      }}
      const sBtn = e.target.closest("[data-scope]");
      if (sBtn) {{ minScope = Number(sBtn.dataset.scope); render(); return; }}
      if (e.target.id === "campAllBtn") {{
        activeCampaigns = new Set(DATA.realms[activeRealmIdx].campaigns.map(c => c.slug));
        render();
      }} else if (e.target.id === "campNoneBtn") {{
        activeCampaigns = new Set();
        render();
      }} else if (e.target.id === "viewFeedBtn") {{
        viewMode = "feed";
        render();
      }} else if (e.target.id === "viewLanesBtn") {{
        viewMode = "lanes";
        render();
      }}
    }});

    document.getElementById("exactScopeToggle").addEventListener("change", (e) => {{
      exactScope = e.target.checked;
      render();
    }});
    document.getElementById("searchInput").addEventListener("input", (e) => {{
      searchQuery = e.target.value;
      render();
    }});

    initRealm(0);
  </script>
</body>
</html>
"""


def build_timeline_page(campaigns_repo: pathlib.Path, out_path: pathlib.Path) -> pathlib.Path:
    payload = collect_realm_events(campaigns_repo)
    html_out = render_timeline_html(payload)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(html_out, encoding="utf-8")
    return out_path


def main() -> None:
    ap = argparse.ArgumentParser(description="Build interactive cross-campaign Chronicle Timeline HTML")
    ap.add_argument("--campaigns-repo", type=pathlib.Path, default=DEFAULT_CAMPAIGNS_REPO)
    ap.add_argument("--out", type=pathlib.Path, default=pathlib.Path("dist/timeline.html"))
    args = ap.parse_args()
    out = build_timeline_page(args.campaigns_repo, args.out)
    print(f"Built interactive Chronicle Timeline ({out.stat().st_size // 1024} KB) -> {out}")


if __name__ == "__main__":
    main()
