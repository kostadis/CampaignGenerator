#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.11"
# dependencies = [
#   "paramiko>=3.4",
# ]
# ///
"""
Deploy a static Player Dashboard directory (built by build-dashboard.py) to HostGator
over SFTP (default HostGator shared hosting port: 2222).

Required environment variables:
  HOSTGATOR_HOST        e.g. yourdomain.com or server IP
  HOSTGATOR_USER        cPanel / SFTP username
  HOSTGATOR_PASSWORD    cPanel / SFTP password (or set HOSTGATOR_KEY_PATH)
  HOSTGATOR_REMOTE_DIR  e.g. /home/<user>/public_html/campaigns (or site document root)
Optional:
  HOSTGATOR_PORT        default 2222 (HostGator shared hosting SFTP port)
  HOSTGATOR_KEY_PATH    optional path to SSH private key

Usage:
  /home/antigravity/kostadis/CampaignGenerator/player-dashboard/deploy-hostgator.py \
    --dist /tmp/player-dashboard-dist
"""
from __future__ import annotations

import argparse
import os
import pathlib
import posixpath
import sys

import paramiko


def ensure_remote_dir(sftp: paramiko.SFTPClient, remote_dir: str) -> None:
    parts = [p for p in remote_dir.split("/") if p]
    cur = "/" if remote_dir.startswith("/") else ""
    for part in parts:
        cur = posixpath.join(cur, part)
        try:
            sftp.stat(cur)
        except FileNotFoundError:
            sftp.mkdir(cur)


def main() -> None:
    ap = argparse.ArgumentParser(description="Upload static Player Dashboard to HostGator via SFTP")
    ap.add_argument("--dist", required=True, type=pathlib.Path, help="Local dist directory built by build-dashboard.py")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    if not args.dist.is_dir():
        sys.exit(f"Error: dist directory not found: {args.dist}")

    host = os.environ.get("HOSTGATOR_HOST", "").strip()
    user = os.environ.get("HOSTGATOR_USER", "").strip()
    password = os.environ.get("HOSTGATOR_PASSWORD", "")
    key_path = os.environ.get("HOSTGATOR_KEY_PATH", "").strip()
    remote_root = os.environ.get("HOSTGATOR_REMOTE_DIR", "").strip().rstrip("/")
    port = int(os.environ.get("HOSTGATOR_PORT", "2222"))

    if not (host and user and remote_root and (password or key_path)):
        sys.exit(
            "Error: set HOSTGATOR_HOST, HOSTGATOR_USER, HOSTGATOR_REMOTE_DIR, and HOSTGATOR_PASSWORD (or HOSTGATOR_KEY_PATH)."
        )

    files = sorted(p for p in args.dist.rglob("*") if p.is_file())
    print(f"Found {len(files)} file(s) in {args.dist} -> sftp://{user}@{host}:{port}{remote_root}")
    if args.dry_run:
        for f in files:
            print(f"  [dry-run] {f.relative_to(args.dist)}")
        return

    ssh = paramiko.SSHClient()
    ssh.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    connect_kwargs: dict = {"hostname": host, "port": port, "username": user, "timeout": 30}
    if key_path:
        connect_kwargs["key_filename"] = key_path
    else:
        connect_kwargs["password"] = password

    ssh.connect(**connect_kwargs)
    try:
        sftp = ssh.open_sftp()
        try:
            ensure_remote_dir(sftp, remote_root)
            created_dirs: set[str] = {remote_root}
            for f in files:
                rel = f.relative_to(args.dist).as_posix()
                rpath = posixpath.join(remote_root, rel)
                rdir = posixpath.dirname(rpath)
                if rdir not in created_dirs:
                    ensure_remote_dir(sftp, rdir)
                    created_dirs.add(rdir)
                sftp.put(str(f), rpath)
                print(f"  [uploaded] {rel}")
        finally:
            sftp.close()
    finally:
        ssh.close()
    print(f"Done! Deployed {len(files)} file(s) to {remote_root}.")


if __name__ == "__main__":
    main()
