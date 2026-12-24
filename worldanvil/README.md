# World Anvil Sync Tooling (`Boromir v2 API`)

Scripts for syncing published D&D campaign summaries, NPCs, portraits, and timelines from `campaigns-public` + `campaigns` to **World Anvil** using the **Boromir v2** API (`https://www.worldanvil.com/api/external/boromir/`).

## Authentication

World Anvil's Boromir API requires **two** headers on every request:
- `x-application-key` — read from `WORLDANVIL_RAW_APP_KEY` (or `WORLDANVIL_APP_KEY`)
- `x-auth-token` — read from `WORLDANVIL_RAW_AUTH_TOKEN` (or `WORLDANVIL_AUTH_TOKEN`)

## Usage

Always invoke the script directly (it uses `#!/usr/bin/env -S uv run --script`):

```bash
# Full sync for all 4 interconnected campaigns (chapters, merged NPCs with self-hosted portraits, and Harptos timeline)
/home/antigravity/kostadis/CampaignGenerator/worldanvil/sync-to-worldanvil.py \
  --world-id 028f1709-b199-4d8b-a1c9-fd8a8b295d76 \
  --campaigns todq,stormgiants,out-of-the-abyss,Phandalin \
  --config /home/antigravity/kostadis/campaigns/kanka/kanka-world.yaml \
  --portrait-base-url https://raw.githubusercontent.com/kostadis/campaigns-public/worldanvil/interconnected-realms/portraits \
  --pacing 0.3

# Smoke test (3 chapters, 3 NPCs, 3 timeline events)
/home/antigravity/kostadis/CampaignGenerator/worldanvil/sync-to-worldanvil.py \
  --world-id 028f1709-b199-4d8b-a1c9-fd8a8b295d76 \
  --campaigns todq \
  --config /home/antigravity/kostadis/campaigns/kanka/kanka-world.yaml \
  --limit-chapters 3 \
  --only-npcs leosin-erlanthar,ontharr-frume,rezmir \
  --limit-events 3 \
  --portrait-base-url https://raw.githubusercontent.com/kostadis/campaigns-public/worldanvil/interconnected-realms/portraits
```

## Portraits & Boromir API `PUT /image` Limitation

World Anvil's Boromir v2 API currently marks `PUT /image` as **NYI (Not Yet Implemented)** — calling it returns HTTP 200 with a 0-byte placeholder record (`size: 0, extension: null`).

`sync-to-worldanvil.py` supports two portrait workflows:
1. **Self-hosted via GitHub (`--portrait-base-url`, recommended):** Stage portraits in `kostadis/campaigns-public/portraits/<slug>.jpg` and pass `--portrait-base-url https://raw.githubusercontent.com/kostadis/campaigns-public/<branch>/portraits`. The script embeds `[img:<url>|right|300]` at the top of each NPC article so your art stays under your own GitHub version control.
2. **Native World Anvil gallery auto-attach:** If you also upload portraits into World Anvil's **Images** manager, `sync-to-worldanvil.py` automatically indexes `POST /world/images` by filename stem (`<slug>`) and attaches the matching image ID to each NPC's native `portrait` field.
