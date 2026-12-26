# Player Dashboard (HostGator Static Site)

Builds a self-contained, player-safe static dashboard from `kostadis/campaigns` and `kostadis/campaigns-public`, and deploys it to a HostGator Blank Site over SFTP.

## What It Publishes (Player-Safe Only)
For each campaign (`toee`, `Phandalin`, `out-of-the-abyss`, `obelisk`, `Hillsfar`):
1. **Summary** — latest session summary + chapter archive (`campaigns-public/<campaign>/summaries/`)
2. **Quest Log** — in-character player logs (`notes/handouts/*-log*.md`, excluding `*-gm-notes.md`, critiques, and drafts)
3. **Comic Strip** — comic strips (`*comic*.png`), web-optimized JPEG with click-to-zoom lightbox
4. **Player Maps** — player-safe maps only (`*player*.png`, `*map*.png`, strictly excluding `*_gm.*` and `*preview*`)
5. **NPC Sidekicks** — interactive HTML sheets (`notes/companions/*.html`, `notes/handouts/*/index.html`) and Markdown sidekick handouts (`*sidekick*.md`, `*companion*.md`)
6. **Treasure** — party purse & loot ledger from `docs/treasure/ledger.json` / `ledger.md` (`gm-treasure` format)
7. **Quick Links** — `player_calendar.html`, World Anvil, and Kanka

## Build & Deploy Commands

### 1. Build the static site
```bash
./player-dashboard/build-dashboard.py \
  --campaigns-repo /path/to/campaigns \
  --public-repo /path/to/campaigns-public \
  --out ./dist
```

### 2. Deploy to HostGator via SFTP
```bash
export HOSTGATOR_HOST="yourdomain.com"          # or HostGator server hostname/IP
export HOSTGATOR_USER="your_cpanel_user"
export HOSTGATOR_PASSWORD="your_sftp_password"  # or set HOSTGATOR_KEY_PATH
export HOSTGATOR_REMOTE_DIR="/home/your_cpanel_user/public_html/players"
export HOSTGATOR_PORT="2222"                    # default for HostGator shared hosting

./player-dashboard/deploy-hostgator.py --dist ./dist
```

Use `--dry-run` on `deploy-hostgator.py` to preview the file list before uploading.
