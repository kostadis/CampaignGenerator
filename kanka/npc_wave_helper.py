#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.11"
# dependencies = ["python-kanka>=1.0.0", "PyYAML>=6.0", "Pillow>=10.0.0"]
# ///
"""Batch helper for researching NPC appearances, staging/optimizing portraits, logging prompts, and syncing to Kanka.

Layout convention:
  - Code & tooling live in ``CampaignGenerator/kanka/``.
  - Published NPC dossiers & summaries are read from ``--public-repo`` (e.g. ``campaigns-public``).
  - Portraits & prompt logs are written into ``--campaigns-repo`` under each campaign's
    canonical art folder: ``<campaign>/notes/art/portraits/<slug>.jpg`` and
    ``<campaign>/notes/art/prompts/kanka_npc_portraits.{yaml,md}``.
"""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import os
import pathlib
import re
import subprocess
import sys
import time
from typing import Any

import yaml

PORTRAIT_MAX_DIM = 512
PORTRAIT_JPEG_QUALITY = 82
DEFAULT_STATE_DIR = pathlib.Path.home() / ".local" / "state" / "campaigns-public"
TOKEN_FILE = pathlib.Path.home() / ".config" / "kanka" / "token"

STYLE_SPEC = (
    "Painterly oil painting RPG character portrait, 1:1 square, centered head-and-shoulders "
    "with generous headroom above head, no borders or frames or text or watermarks, no proper "
    "names in prompts, optimized to 512x512 progressive JPEG (quality 82, ~55 KB)."
)

CUE_RE = re.compile(
    r"\b(appear\w*|look\w*|wear\w*|wore|clad|dress\w*|robe\w*|armor|plate|chainmail|leather|"
    r"cloak|cape|hood|hat|helm|crown|mask|headband|scar\w*|tattoo\w*|hair|beard|mustache|"
    r"bald|braid\w*|eyes?|iris\w*|skin|scales?|horns?|wings?|feathers?|beak|snout|tail|"
    r"tall|short|stout|gaunt|thin|burly|muscular|slender|old|elderly|aged|young|youthful|"
    r"pale|dark|bronze|purple|green|white|black|silver|golden|red|blue|blind|prosthetic|"
    r"ghost\w*|spirit|undead|vampire|lich|demon|devil|fey|archfey|fairy|sprite|satyr|dryad|"
    r"elf|elven|half-elf|dwarf|dwarven|gnome|gnomish|halfling|human|tiefling|dragonborn|"
    r"orc|half-orc|goblin|hobgoblin|bugbear|kenku|giant|dragon|drake|pseudodragon|drow|"
    r"tabaxi|lizardfolk|kobold|yuan-ti|ogre|troll|goliath|aasimar|genasi|spectacles|eyepatch)\b",
    re.I,
)


def _default_sibling(name: str, env_var: str) -> pathlib.Path:
    if os.environ.get(env_var):
        return pathlib.Path(os.environ[env_var]).expanduser()
    here = pathlib.Path(__file__).resolve().parent.parent
    for cand in (here.parent / name, pathlib.Path.home() / name, pathlib.Path.home() / "kostadis" / name):
        if cand.is_dir():
            return cand
    return here.parent / name


def load_token() -> str:
    token = os.environ.get("KANKA_TOKEN", "").strip()
    if not token and TOKEN_FILE.exists():
        token = TOKEN_FILE.read_text(encoding="utf-8").strip()
    if not token:
        sys.exit(f"Missing KANKA_TOKEN (export KANKA_TOKEN or save to {TOKEN_FILE})")
    return token


def optimize_portrait(src: pathlib.Path | str, dst: pathlib.Path) -> int:
    """Save a crisp 512x512 progressive JPEG (~55 KB) so 387+ NPCs fit comfortably in Kanka's 150 MB tier."""
    from PIL import Image

    dst.parent.mkdir(parents=True, exist_ok=True)
    with Image.open(pathlib.Path(src)) as im:
        im = im.convert("RGB")
        if im.width > PORTRAIT_MAX_DIM or im.height > PORTRAIT_MAX_DIM:
            im = im.resize((PORTRAIT_MAX_DIM, PORTRAIT_MAX_DIM), Image.Resampling.LANCZOS)
        tmp = dst.with_suffix(".tmp.jpg")
        im.save(tmp, format="JPEG", quality=PORTRAIT_JPEG_QUALITY, optimize=True, progressive=True)
        tmp.replace(dst)
    return dst.stat().st_size


def parse_npc_meta(path: pathlib.Path) -> tuple[dict[str, Any], str]:
    txt = path.read_text(errors="ignore")
    m = re.match(r"<!--.*?-->\s*---\n(.*?)\n---", txt, re.S) or re.match(r"---\n(.*?)\n---", txt, re.S)
    meta = yaml.safe_load(m.group(1)) if m else {}
    return (meta or {}), txt


def load_npc_index(
    public_repo: pathlib.Path,
    campaigns: list[str],
    cfg: dict[str, Any],
    chars: dict[str, Any],
) -> tuple[dict[str, str], dict[str, list[str]], dict[str, str]]:
    """Return (slug_to_key, slug_to_campaigns, slug_to_name)."""
    disamb = cfg.get("disambiguate") or {}
    slug_to_key: dict[str, str] = {}
    slug_to_camps: dict[str, list[str]] = {}
    slug_to_name: dict[str, str] = {}
    for camp in campaigns:
        npcs_dir = public_repo / camp / "npcs"
        if not npcs_dir.is_dir():
            continue
        for p in sorted(npcs_dir.glob("*.md")):
            slug = p.stem
            meta, _ = parse_npc_meta(p)
            subj = disamb.get(f"{camp}/{slug}", meta.get("subject", slug))
            key = subj.lower()
            if key in chars:
                slug_to_key[slug] = key
                slug_to_name[slug] = subj
                slug_to_camps.setdefault(slug, [])
                if camp not in slug_to_camps[slug]:
                    slug_to_camps[slug].append(camp)
    return slug_to_key, slug_to_camps, slug_to_name


def portrait_paths_for_slug(
    slug: str,
    campaigns_repo: pathlib.Path,
    camps: list[str],
    extra_dirs: list[pathlib.Path] | None = None,
) -> list[pathlib.Path]:
    paths = [campaigns_repo / c / "notes" / "art" / "portraits" / f"{slug}.jpg" for c in camps]
    for d in extra_dirs or []:
        paths.append(d / f"{slug}.jpg")
    return paths


def existing_portrait_for_slug(
    slug: str,
    campaigns_repo: pathlib.Path,
    camps: list[str],
    extra_dirs: list[pathlib.Path] | None = None,
) -> pathlib.Path | None:
    for p in portrait_paths_for_slug(slug, campaigns_repo, camps, extra_dirs):
        if p.exists():
            return p
    return None


def render_prompts_md(campaign: str, data: dict[str, Any]) -> str:
    entries = data.get("portraits") or {}
    lines = [
        f"# Kanka NPC Portrait Prompts — {campaign}",
        "",
        "Canonical log of NPC portraits generated for Kanka (`notes/art/portraits/<slug>.jpg`).",
        "",
        "## Style & Pipeline Specification",
        "",
        f"- **Style:** {data.get('style', STYLE_SPEC)}",
        f"- **Model:** `{data.get('model', 'gemini-nano-banana-3')}` (`1:1` aspect ratio)",
        "- **Canon Priority:** (1) Campaign summaries & NPC dossiers, (2) Official 5e module / Forgotten Realms canon, (3) `npcgenerator.com` appearance pool (`kanka/npcgen_pool.md`) for physically unspecified humanoids.",
        f"- **Illustrated NPCs recorded:** {len(entries)}",
        "",
        "## Portrait Index",
        "",
        "| Slug | Character | Kanka EID | Source / Wave | Prompt Logged |",
        "|---|---|---|---|---|",
    ]
    for slug in sorted(entries):
        rec = entries[slug]
        has_prompt = "Verbatim" if rec.get("prompt") else ("Reused" if rec.get("reused_from") else "Pre-compaction")
        wave = rec.get("wave") or "—"
        lines.append(
            f"| `{slug}` | {rec.get('name', slug)} | `{rec.get('entity_id', '')}` | {wave} | {has_prompt} |"
        )

    verbatim = [(s, entries[s]) for s in sorted(entries) if entries[s].get("prompt")]
    if verbatim:
        lines.extend(["", "## Verbatim Generation Prompts", ""])
        for slug, rec in verbatim:
            lines.append(f"### {rec.get('name', slug)} (`{slug}`)")
            lines.append("")
            meta_bits = []
            if rec.get("wave"):
                meta_bits.append(f"Wave: {rec['wave']}")
            if rec.get("source"):
                meta_bits.append(f"Source: {rec['source']}")
            if rec.get("generated_at"):
                meta_bits.append(f"Date: {rec['generated_at']}")
            if meta_bits:
                lines.append("- " + " | ".join(meta_bits))
            lines.append(f"- Image: `../portraits/{slug}.jpg`")
            lines.append("")
            lines.append(f"> {rec['prompt']}")
            lines.append("")

    reused = [(s, entries[s]) for s in sorted(entries) if entries[s].get("reused_from")]
    if reused:
        lines.extend(["", "## Reused / Alias Portraits", ""])
        for slug, rec in reused:
            lines.append(f"- `{slug}` ({rec.get('name', slug)}) reuses `{rec['reused_from']}.jpg` for visual continuity.")
        lines.append("")

    return "\n".join(lines) + "\n"


def record_prompts(
    campaigns_repo: pathlib.Path,
    camps: list[str],
    slug: str,
    name: str,
    entity_id: int,
    md5: str,
    prompt: str | None = None,
    wave: str | None = None,
    reused_from: str | None = None,
) -> None:
    today = dt.date.today().isoformat()
    for camp in camps:
        pdir = campaigns_repo / camp / "notes" / "art" / "prompts"
        pdir.mkdir(parents=True, exist_ok=True)
        yml_path = pdir / "kanka_npc_portraits.yaml"
        if yml_path.exists():
            data = yaml.safe_load(yml_path.read_text(encoding="utf-8")) or {}
        else:
            data = {
                "campaign": camp,
                "model": "gemini-nano-banana-3",
                "aspect_ratio": "1:1",
                "style": STYLE_SPEC,
                "portraits": {},
            }
        portraits = data.setdefault("portraits", {})
        rec = portraits.get(slug, {})
        rec["name"] = name
        rec["entity_id"] = entity_id
        rec["image"] = f"../portraits/{slug}.jpg"
        rec["md5"] = md5
        if wave:
            rec["wave"] = wave
        if reused_from:
            rec["reused_from"] = reused_from
        if prompt:
            rec["prompt"] = prompt
            rec["generated_at"] = today
        portraits[slug] = rec
        yml_path.write_text(yaml.safe_dump(data, sort_keys=False, allow_unicode=True, width=100), encoding="utf-8")
        (pdir / "kanka_npc_portraits.md").write_text(render_prompts_md(camp, data), encoding="utf-8")


def load_queue(args: argparse.Namespace) -> list[dict[str, Any]]:
    cfg = yaml.safe_load(args.config.read_text(encoding="utf-8"))
    state = json.loads(args.state.read_text(encoding="utf-8"))
    chars = state["characters"]
    disamb = cfg.get("disambiguate") or {}
    campaigns = [c.strip() for c in args.campaigns.split(",") if c.strip()]

    seen_keys: set[str] = set()
    queue: list[dict[str, Any]] = []
    for camp in campaigns:
        player_slugs = set(cfg["campaigns"][camp].get("player_npc_slugs") or [])
        npcs_dir = args.public_repo / camp / "npcs"
        if not npcs_dir.is_dir():
            continue
        for p in sorted(npcs_dir.glob("*.md")):
            slug = p.stem
            if slug in player_slugs:
                continue
            meta, _ = parse_npc_meta(p)
            subj = disamb.get(f"{camp}/{slug}", meta.get("subject", slug))
            key = subj.lower()
            rec = chars.get(key)
            if not rec or rec.get("type") == "Player Character" or rec.get("image_md5"):
                continue
            if existing_portrait_for_slug(slug, args.campaigns_repo, [camp], args.mirror_dir):
                continue
            if key in seen_keys:
                continue
            seen_keys.add(key)
            ch = meta.get("chapters") or []
            queue.append({
                "n_ch": len(ch),
                "n_sc": int(meta.get("n_scenes") or 0),
                "camp": camp,
                "slug": slug,
                "name": subj,
                "key": key,
                "entity_id": rec["entity_id"],
                "aliases": meta.get("aliases_used") or [subj],
                "chapters": ch,
                "path": p,
            })
    queue.sort(key=lambda x: (x["n_ch"], x["n_sc"], x["name"]), reverse=True)
    return queue


def cmd_inspect(args: argparse.Namespace) -> None:
    queue = load_queue(args)
    print(f"Remaining unillustrated NPCs: {len(queue)}")
    batch = queue[args.offset : args.offset + args.limit]
    if not batch:
        print("(empty)")
        return

    sum_cache: dict[str, list[tuple[str, str]]] = {}
    for camp in {x["camp"] for x in batch}:
        sum_cache[camp] = [
            (sp.name, sp.read_text(errors="ignore"))
            for sp in sorted((args.public_repo / camp / "summaries").glob("*.md"))
        ]

    for i, item in enumerate(batch, start=args.offset + 1):
        txt = item["path"].read_text(errors="ignore")
        idx = txt.find("## Identity")
        end = txt.find("## ", idx + 10) if idx != -1 else 450
        ident = re.sub(r"\s+", " ", txt[idx : end if end != -1 else idx + 450].strip())[:360]
        print(f"\n{i}. [{item['n_ch']}ch/{item['n_sc']}sc] {item['camp']}/{item['slug']} -> {item['name']} (eid={item['entity_id']})")
        print(f"   ID: {ident}")

        rest = txt[end:] if end != -1 else ""
        dos_hits: list[str] = []
        for sent in re.split(r"(?<=[.!?])\s+|\n", rest):
            if CUE_RE.search(sent) and re.search(
                r"\b(wear|wore|clad|hair|eye|skin|scale|horn|wing|beard|armor|cloak|robe|scar|tall|short|old|young|blind|dress|face|build|hat|helm|crown|mask)\b",
                sent,
                re.I,
            ):
                c = re.sub(r"\s+", " ", sent.strip())
                if 15 < len(c) < 185 and c not in dos_hits:
                    dos_hits.append(c)
                if len(dos_hits) >= 2:
                    break
        for dh in dos_hits:
            print(f"   DOS: {dh}")

        aliases = [a for a in item["aliases"] if len(a) >= 3] or [item["name"]]
        pat = re.compile(r"\b(?:" + "|".join(re.escape(a) for a in aliases) + r")\b", re.I)
        ch_set = {f"{int(c):03d}" for c in item["chapters"] if str(c).isdigit()}
        sum_hits: list[str] = []
        for sname, stxt in sum_cache[item["camp"]]:
            if ch_set and sname[:3] not in ch_set:
                continue
            for sent in re.split(r"(?<=[.!?])\s+|\n", stxt):
                if pat.search(sent) and CUE_RE.search(sent):
                    c = re.sub(r"\s+", " ", sent.strip())
                    if 15 < len(c) < 190 and c not in sum_hits:
                        sum_hits.append(f"[{sname[:3]}] {c}")
                    if len(sum_hits) >= 2:
                        break
            if len(sum_hits) >= 2:
                break
        for sh in sum_hits:
            print(f"   SUM: {sh}")


def fetch_gallery_by_name(client) -> dict[str, list]:
    by_name: dict[str, list] = {}
    for page in range(1, 30):
        batch = client.gallery(page=page)
        for item in batch:
            by_name.setdefault(item.name, []).append(item)
        last_page = (client.last_gallery_meta or {}).get("last_page", 1)
        if page >= last_page:
            break
        time.sleep(0.5)
    return by_name


def kanka_call_with_retry(fn, label: str):
    from kanka.exceptions import RateLimitError

    for attempt in range(5):
        try:
            return fn()
        except RateLimitError:
            wait_s = 25 + attempt * 15
            print(f"  rate-limited on {label}, sleeping {wait_s}s...", flush=True)
            time.sleep(wait_s)
    sys.exit(f"Failed {label} after rate-limit retries")


def _load_prompts_arg(args: argparse.Namespace) -> dict[str, str]:
    prompts: dict[str, str] = {}
    if getattr(args, "prompts_json", None):
        prompts.update(json.loads(args.prompts_json.read_text(encoding="utf-8")))
    for pair in getattr(args, "prompt", None) or []:
        slug, text = pair.split("=", 1)
        prompts[slug.strip()] = text.strip()
    return prompts


def cmd_upload(args: argparse.Namespace) -> None:
    """Optimize & stage portraits into campaigns/<camp>/notes/art/portraits/, log prompts, commit & push, and upload."""
    from kanka import KankaClient

    cfg = yaml.safe_load(args.config.read_text(encoding="utf-8"))
    state = json.loads(args.state.read_text(encoding="utf-8"))
    chars = state["characters"]
    campaigns = [c.strip() for c in args.campaigns.split(",") if c.strip()]
    slug_to_key, slug_to_camps, slug_to_name = load_npc_index(args.public_repo, campaigns, cfg, chars)

    prompts = _load_prompts_arg(args)
    staged_slugs: set[str] = set()
    git_paths_to_add: list[str] = []

    for pair in args.stage or []:
        slug, src = pair.split("=", 1)
        slug = slug.strip()
        camps = slug_to_camps.get(slug)
        if not camps:
            sys.exit(f"Unknown NPC slug (not found in {campaigns}): {slug}")
        key = slug_to_key[slug]
        eid = int(chars[key]["entity_id"])
        md5 = ""
        for dst in portrait_paths_for_slug(slug, args.campaigns_repo, camps, args.mirror_dir):
            sz = optimize_portrait(src, dst)
            md5 = hashlib.md5(dst.read_bytes()).hexdigest()
            if dst.is_relative_to(args.campaigns_repo):
                git_paths_to_add.append(dst.relative_to(args.campaigns_repo).as_posix())
            print(f"  staged {dst} ({sz / 1024:.1f} KB)", flush=True)
        record_prompts(
            campaigns_repo=args.campaigns_repo,
            camps=camps,
            slug=slug,
            name=slug_to_name.get(slug, slug),
            entity_id=eid,
            md5=md5,
            prompt=prompts.get(slug),
            wave=args.wave,
        )
        for camp in camps:
            git_paths_to_add.append(f"{camp}/notes/art/prompts/kanka_npc_portraits.yaml")
            git_paths_to_add.append(f"{camp}/notes/art/prompts/kanka_npc_portraits.md")
        staged_slugs.add(slug)

    if args.commit and git_paths_to_add:
        unique_paths = sorted(set(git_paths_to_add))
        subprocess.run(["git", "-C", str(args.campaigns_repo), "add", *unique_paths], check=True)
        diff = subprocess.run(["git", "-C", str(args.campaigns_repo), "diff", "--cached", "--quiet"])
        if diff.returncode != 0:
            subprocess.run(["git", "-C", str(args.campaigns_repo), "commit", "-m", args.commit], check=True)
            if not args.no_push:
                subprocess.run(["git", "-C", str(args.campaigns_repo), "push", "origin", "HEAD"], check=True)

    pending: list[tuple[str, str, int, pathlib.Path, str]] = []
    seen_keys: set[str] = set()
    for slug, key in sorted(slug_to_key.items()):
        if key in seen_keys:
            continue
        camps = slug_to_camps[slug]
        img_path = existing_portrait_for_slug(slug, args.campaigns_repo, camps, args.mirror_dir)
        if not img_path:
            continue
        rec = chars[key]
        if args.new_only and rec.get("image_md5") and slug not in staged_slugs:
            continue
        md5 = hashlib.md5(img_path.read_bytes()).hexdigest()
        if rec.get("image_md5") != md5:
            pending.append((slug, key, int(rec["entity_id"]), img_path, md5))
            seen_keys.add(key)

    print(f"Pending portrait uploads: {len(pending)}")
    if not pending or args.dry_run:
        for slug, key, eid, img_path, _ in pending:
            print(f"  [dry] {slug} -> {chars[key]['name']} (eid={eid}) [{img_path}]")
        return

    client = KankaClient(load_token(), args.campaign_id)
    uploaded = 0
    for slug, key, eid, img_path, md5 in pending:
        if uploaded > 0:
            time.sleep(args.pacing)
        kanka_call_with_retry(lambda: client.characters.set_image(eid, str(img_path)), slug)
        chars[key]["image_md5"] = md5
        args.state.write_text(json.dumps(state, indent=2, sort_keys=True), encoding="utf-8")
        uploaded += 1
        print(f"  [{uploaded}/{len(pending)}] uploaded {slug} -> {chars[key]['name']} (eid={eid})", flush=True)

    total_img = sum(1 for r in chars.values() if r.get("image_md5") and r.get("type") != "Player Character")
    total_npcs = sum(1 for r in chars.values() if r.get("type") != "Player Character")
    print(f"Done! Uploaded {uploaded}. Total NPCs with portraits: {total_img} / {total_npcs}")


def cmd_compact(args: argparse.Namespace) -> None:
    """Re-encode oversized portraits (>150 KB) to 512x512 JPEG, upload to Kanka, and delete superseded >200 KB gallery items."""
    from kanka import KankaClient

    campaigns = [c.strip() for c in args.campaigns.split(",") if c.strip()]
    shrunk = 0
    saved_bytes = 0
    portrait_dirs = [args.campaigns_repo / c / "notes" / "art" / "portraits" for c in campaigns]
    portrait_dirs.extend(args.mirror_dir or [])
    for pdir in portrait_dirs:
        if not pdir.is_dir():
            continue
        for img_path in sorted(pdir.glob("*.jpg")):
            before = img_path.stat().st_size
            if before > 150 * 1024:
                after = optimize_portrait(img_path, img_path)
                shrunk += 1
                saved_bytes += max(0, before - after)
    print(f"Local optimization: shrunk {shrunk} portraits, saved {saved_bytes / 1024 / 1024:.2f} MB on disk", flush=True)

    if args.commit and shrunk > 0:
        rel_dirs = [f"{c}/notes/art/portraits" for c in campaigns if (args.campaigns_repo / c / "notes" / "art" / "portraits").is_dir()]
        if rel_dirs:
            subprocess.run(["git", "-C", str(args.campaigns_repo), "add", *rel_dirs], check=True)
            diff = subprocess.run(["git", "-C", str(args.campaigns_repo), "diff", "--cached", "--quiet"])
            if diff.returncode != 0:
                subprocess.run(["git", "-C", str(args.campaigns_repo), "commit", "-m", args.commit], check=True)
                if not args.no_push:
                    subprocess.run(["git", "-C", str(args.campaigns_repo), "push", "origin", "HEAD"], check=True)

    cfg = yaml.safe_load(args.config.read_text(encoding="utf-8"))
    state = json.loads(args.state.read_text(encoding="utf-8"))
    chars = state["characters"]
    slug_to_key, slug_to_camps, _ = load_npc_index(args.public_repo, campaigns, cfg, chars)

    never_uploaded = []
    reuploads = []
    seen_keys: set[str] = set()
    for slug, key in sorted(slug_to_key.items()):
        if key in seen_keys:
            continue
        img_path = existing_portrait_for_slug(slug, args.campaigns_repo, slug_to_camps[slug], args.mirror_dir)
        if not img_path:
            continue
        rec = chars[key]
        md5 = hashlib.md5(img_path.read_bytes()).hexdigest()
        if not rec.get("image_md5"):
            never_uploaded.append((slug, key, int(rec["entity_id"]), img_path, md5))
            seen_keys.add(key)
        elif rec.get("image_md5") != md5:
            reuploads.append((slug, key, int(rec["entity_id"]), img_path, md5))
            seen_keys.add(key)

    work = never_uploaded + reuploads
    if args.limit and args.limit > 0:
        work = work[: args.limit]
    print(f"Compact work queue: {len(work)} ({len(never_uploaded)} new + {len(reuploads)} re-uploads; cap={args.limit})", flush=True)
    if not work:
        return

    client = KankaClient(load_token(), args.campaign_id)
    gallery_by_name = fetch_gallery_by_name(client)
    calls = 0
    freed_kb = 0

    for idx, (slug, key, eid, img_path, md5) in enumerate(work, 1):
        old_large = [it for it in gallery_by_name.get(slug, []) if (it.size or 0) > 200]
        if calls > 0:
            time.sleep(args.pacing)
        kanka_call_with_retry(lambda: client.characters.set_image(eid, str(img_path)), f"upload:{slug}")
        calls += 1
        chars[key]["image_md5"] = md5
        args.state.write_text(json.dumps(state, indent=2, sort_keys=True), encoding="utf-8")

        del_kb = 0
        for old_it in old_large:
            time.sleep(args.pacing)
            kanka_call_with_retry(lambda oid=old_it.id: client.gallery_delete(oid), f"delete:{slug}")
            calls += 1
            del_kb += old_it.size or 0
            freed_kb += old_it.size or 0

        print(
            f"  [{idx}/{len(work)}] {slug} ({img_path.stat().st_size / 1024:.0f} KB)"
            + (f" — freed {del_kb} KB old" if del_kb else " — new upload"),
            flush=True,
        )

    total_img = sum(1 for r in chars.values() if r.get("image_md5") and r.get("type") != "Player Character")
    total_npcs = sum(1 for r in chars.values() if r.get("type") != "Player Character")
    print(
        f"Compact batch done! Processed {len(work)}, freed {freed_kb / 1024:.2f} MB on Kanka. "
        f"Total NPCs with portraits: {total_img} / {total_npcs}",
        flush=True,
    )


def main() -> None:
    default_public = _default_sibling("campaigns-public", "CAMPAIGNS_PUBLIC_DIR")
    default_campaigns = _default_sibling("campaigns", "CAMPAIGNS_DIR")
    default_cid = int(os.environ.get("KANKA_CAMPAIGN_ID", "443045"))

    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--public-repo", type=pathlib.Path, default=default_public,
                    help=f"path to campaigns-public repo (default: {default_public})")
    ap.add_argument("--campaigns-repo", type=pathlib.Path, default=default_campaigns,
                    help=f"path to private campaigns repo (default: {default_campaigns})")
    ap.add_argument("--config", type=pathlib.Path, default=None,
                    help="path to kanka-world.yaml (default: <campaigns-repo>/kanka/kanka-world.yaml)")
    ap.add_argument("--state", type=pathlib.Path, default=None,
                    help="path to kanka-world-<id>.json state file")
    ap.add_argument("--campaign-id", type=int, default=default_cid,
                    help=f"Kanka campaign ID (default: {default_cid})")
    ap.add_argument("--campaigns", default="todq,stormgiants",
                    help="comma-separated campaign keys (default: todq,stormgiants)")
    ap.add_argument("--mirror-dir", type=pathlib.Path, action="append", default=[],
                    help="optional extra portrait directory to also write/search (repeatable)")

    sub = ap.add_subparsers(dest="cmd", required=True)

    p_ins = sub.add_parser("inspect", help="inspect next unillustrated NPCs with dossier & summary visual cues")
    p_ins.add_argument("--offset", type=int, default=0)
    p_ins.add_argument("--limit", type=int, default=14)
    p_ins.set_defaults(func=cmd_inspect)

    p_up = sub.add_parser("upload", help="optimize/stage portraits, log prompts, commit/push, and upload to Kanka")
    p_up.add_argument("--stage", action="append", help="slug=/abs/path/to/image.jpg")
    p_up.add_argument("--prompt", action="append", help="slug=exact generation prompt text")
    p_up.add_argument("--prompts-json", type=pathlib.Path, help="JSON mapping {slug: prompt_text}")
    p_up.add_argument("--wave", help="optional wave label recorded in prompt logs (e.g. 'Wave 14')")
    p_up.add_argument("--commit", help="git commit message for campaigns repo")
    p_up.add_argument("--no-push", action="store_true", help="commit locally without pushing")
    p_up.add_argument("--pacing", type=float, default=2.2)
    p_up.add_argument("--new-only", action="store_true", help="only upload newly staged or never-uploaded portraits")
    p_up.add_argument("--dry-run", action="store_true")
    p_up.set_defaults(func=cmd_upload)

    p_cmp = sub.add_parser("compact", help="shrink oversized portraits and clean up old large Kanka gallery files")
    p_cmp.add_argument("--limit", type=int, default=0, help="max portraits to process this run (0 = all)")
    p_cmp.add_argument("--commit", help="git commit message for local optimization")
    p_cmp.add_argument("--no-push", action="store_true")
    p_cmp.add_argument("--pacing", type=float, default=2.15)
    p_cmp.set_defaults(func=cmd_compact)

    args = ap.parse_args()
    if args.config is None:
        cand = args.campaigns_repo / "kanka" / "kanka-world.yaml"
        args.config = cand if cand.exists() else (args.public_repo / "kanka" / "kanka-world.yaml")
    if args.state is None:
        args.state = DEFAULT_STATE_DIR / f"kanka-world-{args.campaign_id}.json"

    args.func(args)


if __name__ == "__main__":
    main()
