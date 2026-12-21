# Kanka Publishing & NPC Portrait Pipeline — Agent Handoff

> **Purpose:** Self-contained briefing for a future AI agent picking up Kanka publishing, calendar syncing, or NPC portrait generation for Kostadis's D&D campaigns.
> **Last Updated:** 2026-12-21 (World `443045` reached **625 / 625** NPC portraits — 100% complete).

---

## 1. Repository Separation & Git Workflow

Three repositories are involved. **Always respect this strict separation:**

| Repository | Local Path | Owns |
|---|---|---|
| `kostadis/CampaignGenerator` | `/home/antigravity/kostadis/CampaignGenerator` | **All code, scripts, and tooling docs** under `kanka/` (`sync-to-kanka.py`, `sync-calendar-to-kanka.py`, `npc_wave_helper.py`, `README.md`, `AGENT_HANDOFF.md`). |
| `kostadis/campaigns` | `/home/antigravity/kostadis/campaigns` | **Source campaign notes, calendars, Kanka configs** (`kanka/*.yaml`), **optimized NPC portraits** (`<camp>/notes/art/portraits/*.jpg`), and **verbatim prompt logs** (`<camp>/notes/art/prompts/kanka_npc_portraits.{yaml,md}`). |
| `kostadis/campaigns-public` | `/home/antigravity/campaigns-public` | **Published public markdown** (sanitized chapter summaries & NPC dossiers used as the publishing source for Kanka). |

### Git Workflow Preference (User-Mandated)
- Use **feature branch → commit → push → PR → merge into `main`** (do **not** push directly to `main`).
- `npc_wave_helper.py upload --commit "..."` pushes to `origin HEAD`. Check out a feature branch in `kostadis/campaigns` **before** running portrait waves, then open and merge a PR via `gh pr create` / `gh pr merge --merge --delete-branch`.

---

## 2. Live Kanka Worlds & Current Status

All three Kanka worlds are live, synced, and verified:

| Kanka World | ID | URL | Campaigns Included | Chapters | Characters (PCs + NPCs) | Portraits | Calendar |
|---|---|---|---|---:|---:|---|---|
| **Interconnected Realms** | `443045` | `https://app.kanka.io/w/443045` | `todq`, `stormgiants`, `out-of-the-abyss`, `Phandalin` (+ 3 early test chapters of `original-group-toee`) | 310 | 642 total (17 PCs + **625 NPCs**) | **625 / 625 (100%)** | Harptos `36825` (`143` events: `todq` 1490–1491 DR, `stormgiants` 1492 DR, `out-of-the-abyss` 1493–1494 DR, `Phandalin` 1495 DR) |
| **Temple of Elemental Evil** *(standalone)* | `443487` | `https://app.kanka.io/w/443487` | `toee` | 46 | 109 total (4 PCs + 105 NPCs) | Complete (reused existing token/character art + generated missing) | Greyhawk `36843` (`33` events, 579 CY) |
| **Hillsfar** *(standalone)* | `443499` | `https://app.kanka.io/w/443499` | `Hillsfar` | 63 | 98 total (4 PCs + 94 NPCs) | Complete | Harptos `36846` (`57` events, 1494 DR) |

### World `443045` Tag IDs
- `stormgiants` ("Storm Giants"): `637491` (`#2c6e91`)
- `todq` ("Tyranny of Dragons"): `637516` (`#9c2f3b`)
- `out-of-the-abyss` ("Out of the Abyss"): `638172` (`#4a5fa8`)
- `Phandalin` ("Phandalin"): `638176` (`#2f7d5b`)
- `original-group-toee` ("Original ToEE"): `637515` (`#5d6e3a`)

### Unsynced Campaigns Still Available in `kostadis/campaigns`
The user's long-term goal is to connect up to ~10 interconnected campaigns into World `443045` (while keeping unrelated campaigns standalone). Remaining campaign folders in `kostadis/campaigns/` not yet added to Kanka include:
- `curse-of-strahd`
- `drow-empire`
- `greenwold`
- `obelisk`
- `original-group-toee` (only 3 test chapters were synced initially)

---

## 3. Configs, Local State, and Credentials

### Kanka World Configs (`kostadis/campaigns/kanka/`)
- `kanka-world.yaml` — Multi-campaign config for World `443045` (controls chronological post order on shared characters, PC definitions, `player_npc_slugs`, tag colours, and blurbs).
- `kanka-toee.yaml` — Standalone config for World `443487`.
- `kanka-hillsfar.yaml` — Standalone config for World `443499`.

### Local Sync State (Outside Git — Do Not Commit)
Stored in `/home/antigravity/.local/state/campaigns-public/`:
- `kanka-world-{443045,443487,443499}.json` — Maps local slugs/chapters to Kanka entity IDs, post IDs, and portrait upload state.
- `kanka-calendar-{443045,443487,443499}.json` — Maps calendar events to Kanka reminder/event IDs.

> **Important for a fresh VM:** If a future agent starts in a new VM without `/home/antigravity/.local/state/campaigns-public/`, do **not** run `sync-to-kanka.py` blindly without first checking/rebuilding state from Kanka or verifying existing entities, or you risk creating duplicate entities.

### Credentials
- Kanka API token is read from `KANKA_API_TOKEN` (never hardcode or print tokens).
- GitHub uses connected `gh` / git credential helper.

---

## 4. Tooling Reference (`kostadis/CampaignGenerator/kanka/`)

> **Critical Invocation Rule:** Always execute scripts **directly** (e.g. `/home/antigravity/kostadis/CampaignGenerator/kanka/npc_wave_helper.py ...`), **never** via `python3 script.py`. They use `#!/usr/bin/env -S uv run --script` shebangs with inline PEP 723 dependencies (`python-kanka`, `PyYAML`, `Pillow`, `requests`).

### A. `sync-to-kanka.py` — Sync Chapters, PCs, and NPCs
Syncs chapter summaries (as Journals), Player Characters, and NPCs (merging shared characters across interconnected campaigns as per-campaign Posts on a single Character entity).
```bash
/home/antigravity/kostadis/CampaignGenerator/kanka/sync-to-kanka.py \
  --campaign-id 443045 \
  --campaigns todq,stormgiants,Phandalin,out-of-the-abyss \
  --config /home/antigravity/kostadis/campaigns/kanka/kanka-world.yaml
```

### B. `sync-calendar-to-kanka.py` — Sync Harptos / Greyhawk Calendars
Parses campaign calendar markdown files (e.g., `todq/notes/...`, `stormgiants/notes/...`, `out-of-the-abyss/notes/...`, `Phandalin/notes/...`) and syncs events to a Kanka calendar, linking chapter journals.
- Supports Harptos (17 months, 10 tenday weekdays, Shieldmeet leap year) and Greyhawk (CY) via `--ensure-calendar`.
- **CRITICAL KANKA API GOTCHA:** Kanka's `PATCH /calendars/{id}` **wipes `months` and `weekdays`** (breaking calendar rendering with *"month, weekday, or leap year configuration is invalid"*) unless the PATCH payload includes **all** of: `month_name`, `month_length`, `month_type`, `weekday`, `leap_year_*`, `current_year`, `current_month`, and `current_day`. Never send a partial `PATCH` to `/calendars/{id}`!

### C. `npc_wave_helper.py` — Inspect, Stage, Optimize, Commit & Upload NPC Portraits
1. **Inspect remaining unillustrated NPCs** (automatically skips NPCs that already have art in `campaigns/<camp>/notes/...` or Kanka):
   ```bash
   /home/antigravity/kostadis/CampaignGenerator/kanka/npc_wave_helper.py \
     --campaign-id 443045 \
     --campaigns todq,stormgiants,Phandalin,out-of-the-abyss \
     --config /home/antigravity/kostadis/campaigns/kanka/kanka-world.yaml \
     inspect --limit 25
   ```
2. **Stage, optimize (~50–65 KB JPEG), log prompts, commit to current branch, push, and upload to Kanka:**
   ```bash
   /home/antigravity/kostadis/CampaignGenerator/kanka/npc_wave_helper.py \
     --campaign-id 443045 \
     --campaigns todq,stormgiants,Phandalin,out-of-the-abyss \
     --config /home/antigravity/kostadis/campaigns/kanka/kanka-world.yaml \
     upload --new-only --pacing 2.2 \
     --wave "Wave N" \
     --prompts-json "/path/to/prompts.json" \
     --commit "Add NPC portraits Wave N (12 NPCs)" \
     --stage "slug-one=/abs/path/to/image1.jpg" \
     --stage "slug-two=/abs/path/to/image2.jpg"
   ```
   - `--stage` is a **repeatable flag** (`--stage a=b --stage c=d`), not positional arguments.
   - `--pacing 2.2` avoids Kanka's API rate limit (30 req/min on free/boosted tiers).

---

## 5. Portrait Art Direction & Hard Rules

Follow these rules strictly for any future campaigns or character updates:
1. **Never regenerate existing art:** Before generating, check if the character already has portrait or token art in `campaigns/<camp>/notes/` (including `notes/tokens/` or `notes/art/`). Reuse existing art instead of recreating it.
2. **Source appearance from canon + dossiers + chapter summaries:** Always check both the NPC's dossier and chapter summaries (`npc_wave_helper.py inspect` prints both) plus Forgotten Realms / module canon for established characters.
3. **Never edit campaign dossier Markdown files** to add invented art-direction traits.
4. **Never include proper character names in image generation prompts** — describe appearance, ancestry, age, clothing, expression, and setting cleanly.
5. **Style consistency:** Painterly fantasy RPG character portrait in classic Forgotten Realms oil-and-gouache illustration style, head-and-shoulders (`3:4` aspect ratio), atmospheric softly blurred background, no text/borders/frames.
6. **Always log prompts:** Pass `--prompts-json` to `npc_wave_helper.py upload` so every generated portrait's verbatim prompt is recorded in `<camp>/notes/art/prompts/kanka_npc_portraits.{yaml,md}`.
7. **Image quota pacing:** Image generation (`gemini-nano-banana-3`) has a rolling 5-hour cap of ~100 images. Generate in parallel batches of 6 and upload in waves of 12.

---

## 6. How to Add Another Campaign to World `443045` (Quick Playbook)

1. Verify the campaign's published summaries & NPCs exist in `kostadis/campaigns-public/<camp>/` (or publish them from `kostadis/campaigns/<camp>/`).
2. Add/verify the campaign block in `kostadis/campaigns/kanka/kanka-world.yaml` (title, tag, colour, blurb, `player_npc_slugs` / `players`).
3. Run `sync-to-kanka.py` for World `443045` with the updated `--campaigns` list (shared NPCs automatically merge as new Posts on existing Kanka Character entities).
4. If the campaign has a calendar file, run `sync-calendar-to-kanka.py` and verify Calendar `36825` retains all 17 Harptos months, 10 tenday weekdays, leap-year config, and all campaign tags.
5. Create a feature branch in `kostadis/campaigns`, run `npc_wave_helper.py inspect` → generate missing portraits → `npc_wave_helper.py upload --new-only --pacing 2.2` → open PR → merge into `main`.
