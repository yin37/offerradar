"""备用下载：当 `jobradar update` 连不上 github.com 时，用 GitHub API 直接取 JD 原文库。

用法（在 offerradar 目录下）：
    .venv\\Scripts\\python.exe scripts\\fetch_jd_text.py --home data

流程：查 data-latest 发布的 jd_text.db.gz 资产 → 通过 api.github.com 的 /releases/assets/<id>
拿跳转地址 → 下载到当前快照目录 → 校验 sha256 与发布资产名一致 → 解压成 jd_text.db → 写入 .sync.json。

只依赖 httpx（jobsearchradar 已经依赖它）。
"""
from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import re
import shutil
import sys
import time
from pathlib import Path

import httpx

REPO = "lijiaqi-AI-Product-Manager/job_radar"
TAG = "data-latest"
ASSET = "jd_text.db.gz"
UA = {"User-Agent": "offerradar-fetch-jd-text"}


def _active_snapshot(home: Path) -> Path:
    active = home / ".active.json"
    if active.is_file():
        info = json.loads(active.read_text(encoding="utf-8"))
        d = home / str(info.get("directory") or "")
        if d.is_dir():
            return d
    snaps = sorted((home / "snapshots").glob("*"))
    if snaps:
        return snaps[-1]
    raise SystemExit(f"找不到快照目录：{home}")


def _asset(client: httpx.Client) -> dict:
    r = client.get(f"https://api.github.com/repos/{REPO}/releases/tags/{TAG}", headers=UA)
    r.raise_for_status()
    data = r.json()
    for a in data.get("assets", []):
        if a.get("name") == ASSET:
            return a
    raise SystemExit(f"发布里没有 {ASSET}")


def _hashed_prefixes(client: httpx.Client) -> set[str]:
    """发布里带 sha256 前缀的历史资产名，用来确认下载到的是当前这一代。"""
    r = client.get(f"https://api.github.com/repos/{REPO}/releases/tags/{TAG}", headers=UA)
    r.raise_for_status()
    out = set()
    for a in r.json().get("assets", []):
        m = re.match(r"^([a-f0-9]{20})-jd_text\.db\.gz$", a.get("name") or "")
        if m:
            out.add(m.group(1))
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description="用 GitHub API 下载 jobradar 的 JD 原文库")
    ap.add_argument("--home", default="data", help="jobradar 数据目录（默认 data）")
    ap.add_argument("--keep-gz", action="store_true", help="解压后保留 .gz")
    args = ap.parse_args()

    home = Path(args.home).resolve()
    snap = _active_snapshot(home)
    target = snap / "jd_text.db"
    part = snap / (ASSET + ".part")
    gz_path = snap / ASSET
    if target.is_file() and target.stat().st_size > 0:
        print(f"已存在 {target}（{target.stat().st_size} 字节），跳过下载")
        return 0

    timeout = httpx.Timeout(connect=30, read=120, write=30, pool=30)
    with httpx.Client(timeout=timeout, follow_redirects=False, headers=UA) as client:
        asset = _asset(client)
        print(f"资产：{asset['name']}  {asset['size']} 字节  id={asset['id']}")
        prefixes = _hashed_prefixes(client)
        r = client.get(asset["url"], headers={**UA, "Accept": "application/octet-stream"})
        loc = r.headers.get("location")
        if r.status_code not in (301, 302, 303, 307, 308) or not loc:
            raise SystemExit(f"未拿到下载跳转：HTTP {r.status_code}")
        print("开始下载…")
        h = hashlib.sha256()
        total = 0
        t0 = time.time()
        with client.stream("GET", loc, follow_redirects=True) as resp:
            resp.raise_for_status()
            with part.open("wb") as f:
                for chunk in resp.iter_bytes(1 << 20):
                    f.write(chunk)
                    h.update(chunk)
                    total += len(chunk)
                    if total % (32 << 20) < (1 << 20):
                        print(f"  {total / 1e6:.1f} MB  {total / max(1, time.time() - t0) / 1e6:.1f} MB/s")
        digest = h.hexdigest()
        print(f"下载完成：{total} 字节，sha256={digest}")
        if total != asset["size"]:
            raise SystemExit(f"大小不符：期望 {asset['size']}，得到 {total}")
        if prefixes and digest[:20] not in prefixes:
            raise SystemExit(f"sha256 前缀 {digest[:20]} 不在发布资产里，文件可能不是当前一代")
        part.replace(gz_path)

    print("解压…")
    with gzip.open(gz_path, "rb") as src, target.open("wb") as dst:
        shutil.copyfileobj(src, dst, 1 << 20)
    if not args.keep_gz:
        gz_path.unlink()
    print(f"已写入 {target}（{target.stat().st_size} 字节）")

    meta_path = snap / ".sync.json"
    meta = json.loads(meta_path.read_text(encoding="utf-8")) if meta_path.is_file() else {}
    meta.setdefault("_verified_assets", {})[ASSET] = "sha256:" + digest
    meta[ASSET] = "sha256:" + digest
    meta_path.write_text(json.dumps(meta, ensure_ascii=False), encoding="utf-8")
    print("已更新 .sync.json")
    return 0


if __name__ == "__main__":
    sys.exit(main())
