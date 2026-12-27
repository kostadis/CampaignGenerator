#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.11"
# dependencies = [
#   "paramiko>=3.4",
# ]
# ///
"""
Deploy a static Player Dashboard directory (built by build-dashboard.py) to HostGator
over FTPS (explicit FTP over TLS, default port 21 — works with cPanel FTP accounts)
or SFTP (default port 2222 — works with main cPanel SSH accounts).

Required environment variables:
  HOSTGATOR_HOST        e.g. adventures.kostadis.com or server IP
  HOSTGATOR_USER        cPanel / FTP / SFTP username
  HOSTGATOR_PASSWORD    cPanel / FTP / SFTP password (or set HOSTGATOR_KEY_PATH for SFTP)

Optional environment variables:
  HOSTGATOR_PROTOCOL    "ftps" (default) or "sftp"
  HOSTGATOR_REMOTE_DIR  default "/" (for chrooted FTP accounts) or e.g. /home/<user>/public_html/players
  HOSTGATOR_PORT        default 21 for ftps, 2222 for sftp
  HOSTGATOR_KEY_PATH    optional path to SSH private key (implies sftp)

Usage:
  /home/antigravity/kostadis/CampaignGenerator/player-dashboard/deploy-hostgator.py \
    --dist /tmp/player-dashboard-dist
"""
from __future__ import annotations

import argparse
import ftplib
import os
import pathlib
import posixpath
import sys

import paramiko


def ensure_sftp_dir(sftp: paramiko.SFTPClient, remote_dir: str) -> None:
    parts = [p for p in remote_dir.split("/") if p]
    cur = "/" if remote_dir.startswith("/") else ""
    for part in parts:
        cur = posixpath.join(cur, part)
        try:
            sftp.stat(cur)
        except FileNotFoundError:
            sftp.mkdir(cur)


def ensure_ftps_dir(ftps: ftplib.FTP_TLS, remote_dir: str) -> None:
    parts = [p for p in remote_dir.split("/") if p]
    cur = "/" if remote_dir.startswith("/") else ""
    for part in parts:
        cur = posixpath.join(cur, part)
        try:
            ftps.cwd(cur)
        except ftplib.error_perm:
            ftps.mkd(cur)
    ftps.cwd("/")


def deploy_ftps(
    host: str,
    port: int,
    user: str,
    password: str,
    remote_root: str,
    dist: pathlib.Path,
    files: list[pathlib.Path],
) -> None:
    ftps = ftplib.FTP_TLS()
    ftps.connect(host, port, timeout=30)
    try:
        ftps.login(user, password)
        ftps.prot_p()
        root = remote_root or "/"
        if root != "/":
            ensure_ftps_dir(ftps, root)
        created_dirs: set[str] = {root}
        for f in files:
            rel = f.relative_to(dist).as_posix()
            rpath = posixpath.join(root, rel) if root != "/" else f"/{rel}"
            rdir = posixpath.dirname(rpath)
            if rdir not in created_dirs:
                ensure_ftps_dir(ftps, rdir)
                created_dirs.add(rdir)
            with f.open("rb") as fh:
                ftps.storbinary(f"STOR {rpath}", fh)
            print(f"  [uploaded] {rel}")
    finally:
        try:
            ftps.quit()
        except Exception:
            ftps.close()


def deploy_sftp(
    host: str,
    port: int,
    user: str,
    password: str,
    key_path: str,
    remote_root: str,
    dist: pathlib.Path,
    files: list[pathlib.Path],
) -> None:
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
            ensure_sftp_dir(sftp, remote_root)
            created_dirs: set[str] = {remote_root}
            for f in files:
                rel = f.relative_to(dist).as_posix()
                rpath = posixpath.join(remote_root, rel)
                rdir = posixpath.dirname(rpath)
                if rdir not in created_dirs:
                    ensure_sftp_dir(sftp, rdir)
                    created_dirs.add(rdir)
                sftp.put(str(f), rpath)
                print(f"  [uploaded] {rel}")
        finally:
            sftp.close()
    finally:
        ssh.close()


def main() -> None:
    ap = argparse.ArgumentParser(description="Upload static Player Dashboard to HostGator via FTPS or SFTP")
    ap.add_argument("--dist", required=True, type=pathlib.Path, help="Local dist directory built by build-dashboard.py")
    ap.add_argument("--protocol", choices=["ftps", "sftp"], default=None, help="Override HOSTGATOR_PROTOCOL")
    ap.add_argument("--host", default=None, help="Override HOSTGATOR_HOST")
    ap.add_argument("--remote-dir", default=None, help="Override HOSTGATOR_REMOTE_DIR (default '/')")
    ap.add_argument("--port", type=int, default=None, help="Override HOSTGATOR_PORT")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    if not args.dist.is_dir():
        sys.exit(f"Error: dist directory not found: {args.dist}")

    host = (args.host or os.environ.get("HOSTGATOR_HOST", "")).strip()
    user = os.environ.get("HOSTGATOR_USER", "").strip()
    password = os.environ.get("HOSTGATOR_PASSWORD", "")
    key_path = os.environ.get("HOSTGATOR_KEY_PATH", "").strip()
    protocol = (args.protocol or os.environ.get("HOSTGATOR_PROTOCOL", "")).strip().lower()
    if not protocol:
        protocol = "sftp" if key_path else "ftps"
    remote_root = (args.remote_dir or os.environ.get("HOSTGATOR_REMOTE_DIR", "/")).strip()
    if remote_root != "/":
        remote_root = remote_root.rstrip("/")
    default_port = 2222 if protocol == "sftp" else 21
    port = args.port or int(os.environ.get("HOSTGATOR_PORT", str(default_port)))

    if not (host and user and (password or key_path)):
        sys.exit(
            "Error: set HOSTGATOR_HOST, HOSTGATOR_USER, and HOSTGATOR_PASSWORD (or HOSTGATOR_KEY_PATH)."
        )

    files = sorted(p for p in args.dist.rglob("*") if p.is_file())
    print(f"Found {len(files)} file(s) in {args.dist} -> {protocol}://{host}:{port}{remote_root}")
    if args.dry_run:
        for f in files:
            print(f"  [dry-run] {f.relative_to(args.dist)}")
        return

    if protocol == "ftps":
        deploy_ftps(host, port, user, password, remote_root, args.dist, files)
    else:
        deploy_sftp(host, port, user, password, key_path, remote_root, args.dist, files)

    print(f"Done! Deployed {len(files)} file(s) to {host}{remote_root}.")


if __name__ == "__main__":
    main()
