#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""把 PPT 大纲中的图片落地到工作目录，改写 JSON/Markdown 路径。"""

from __future__ import annotations

import argparse
import base64
import io
import json
import mimetypes
import re
import shutil
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

try:
    from PIL import Image
except ImportError:  # pragma: no cover
    Image = None

DATA_RE = re.compile(r"^data:image/([a-zA-Z0-9.+-]+);base64,(.+)$", re.S)
IMG_MD_RE = re.compile(r"!\[([^\]]*)\]\(([^)\s]+)\)")
UA = "Mozilla/5.0 (compatible)"


def safe_name(text: str, fallback: str) -> str:
    name = re.sub(r"[^A-Za-z0-9._-]+", "-", text).strip("-._")
    return name or fallback


def image_ext(url: str, content_type: str | None = None) -> str:
    if content_type:
        ext = mimetypes.guess_extension(content_type.split(";")[0].strip())
        if ext:
            return ".jpg" if ext == ".jpe" else ext
    ext = Path(urllib.parse.urlparse(url).path).suffix.lower()
    return ext if ext in {".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp", ".svg"} else ".png"


def image_is_valid_bytes(data: bytes) -> bool:
    if len(data) < 100:
        return False
    if Image is None:
        return True
    try:
        with Image.open(io.BytesIO(data)) as im:
            width, height = im.size
            return width >= 16 and height >= 16
    except Exception:
        return False


def image_is_valid_file(path: Path) -> bool:
    if path.stat().st_size < 100:
        return False
    if Image is None:
        return True
    try:
        with Image.open(path) as im:
            width, height = im.size
            return width >= 16 and height >= 16
    except Exception:
        return False


def resolve_local(src: str, base: Path, workdir: Path | None = None) -> Path | None:
    p = Path(src)
    if p.is_absolute():
        return p if p.exists() else None
    roots = [base]
    if workdir is not None:
        roots.append(workdir)
    roots.append(Path.cwd())
    for root in roots:
        candidate = (root / p).resolve()
        if candidate.exists():
            return candidate
    return None


def download(src: str, timeout: int) -> tuple[bytes | None, str | None]:
    req = urllib.request.Request(src, headers={"User-Agent": UA})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.read(), resp.headers.get("Content-Type")
    except (urllib.error.URLError, TimeoutError, ValueError) as exc:
        print(f"警告：下载失败 {src}：{exc}", file=sys.stderr)
        return None, None


def main() -> int:
    parser = argparse.ArgumentParser(description="PPT 大纲图片落地")
    parser.add_argument("--json", help="slides-outline.json")
    parser.add_argument("--outline", help="slides-outline.md")
    parser.add_argument("--workdir", required=True, help="工作目录，图片写入 <workdir>/images/")
    parser.add_argument("--base-dir", help="HTML 源文件所在目录；默认取 JSON 的 source 或 outline 父目录")
    parser.add_argument("--no-download", action="store_true", help="不下载远程图片")
    parser.add_argument("--timeout", type=int, default=20)
    args = parser.parse_args()

    if not args.json and not args.outline:
        print("至少提供 --json 或 --outline。", file=sys.stderr)
        return 2

    workdir = Path(args.workdir).expanduser().resolve()
    images_dir = workdir / "images"
    images_dir.mkdir(parents=True, exist_ok=True)

    json_data = None
    if args.json:
        json_path = Path(args.json).expanduser().resolve()
        if json_path.exists():
            json_data = json.loads(json_path.read_text(encoding="utf-8"))
        else:
            print(f"找不到 JSON：{json_path}", file=sys.stderr)
            return 2

    if args.base_dir:
        base = Path(args.base_dir).expanduser().resolve()
    elif json_data and json_data.get("source"):
        base = Path(json_data["source"]).expanduser().resolve().parent
    elif args.outline:
        base = Path(args.outline).expanduser().resolve().parent
    else:
        base = workdir

    cache: dict[str, str] = {}
    copied = downloaded = decoded = failed = counter = 0

    def localize(src: str) -> str:
        nonlocal copied, downloaded, decoded, failed, counter
        src = src.strip()
        if not src:
            return src
        if src in cache:
            return cache[src]
        counter += 1

        data_match = DATA_RE.match(src)
        if data_match:
            mime, payload = data_match.group(1), data_match.group(2)
            ext = ".jpg" if mime in {"jpeg", "jpg"} else f".{mime.replace('+xml', '')}"
            if ext not in {".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp", ".svg"}:
                ext = ".png"
            name = f"image-{counter:03d}{ext}"
            try:
                data = base64.b64decode(payload)
            except Exception as exc:
                print(f"警告：data URI 解码失败：{exc}", file=sys.stderr)
                failed += 1
                return src
            if not image_is_valid_bytes(data):
                print(f"警告：跳过过小或无效的内嵌图片（{name}）", file=sys.stderr)
                failed += 1
                return src
            (images_dir / name).write_bytes(data)
            cache[src] = f"images/{name}"
            decoded += 1
            return cache[src]

        if src.lower().startswith(("http://", "https://")):
            if args.no_download:
                failed += 1
                return src
            data, ctype = download(src, args.timeout)
            if data is None:
                failed += 1
                return src
            if not image_is_valid_bytes(data):
                print(f"警告：下载的图片过小或无效：{src}", file=sys.stderr)
                failed += 1
                return src
            ext = image_ext(src, ctype)
            name = f"{safe_name(Path(urllib.parse.urlparse(src).path).stem, f'image-{counter:03d}')}{ext}"
            if (images_dir / name).exists():
                name = f"{Path(name).stem}-{counter:03d}{ext}"
            (images_dir / name).write_bytes(data)
            cache[src] = f"images/{name}"
            downloaded += 1
            return cache[src]

        local = resolve_local(src, base, workdir)
        if local and local.exists():
            if not image_is_valid_file(local):
                print(f"警告：跳过过小或无效的图片：{local}", file=sys.stderr)
                failed += 1
                return src
            try:
                if local.resolve().parent == images_dir.resolve():
                    cache[src] = f"images/{local.name}"
                    return cache[src]
            except OSError:
                pass
            ext = local.suffix.lower() or ".png"
            name = f"{safe_name(local.stem, f'image-{counter:03d}')}{ext}"
            if (images_dir / name).exists() and (images_dir / name).resolve() != local.resolve():
                name = f"{Path(name).stem}-{counter:03d}{ext}"
            try:
                shutil.copy2(local, images_dir / name)
                cache[src] = f"images/{name}"
                copied += 1
                return cache[src]
            except OSError as exc:
                print(f"警告：复制失败 {local}：{exc}", file=sys.stderr)
                failed += 1
                return src

        failed += 1
        return src

    if args.json:
        json_path = Path(args.json).expanduser().resolve()
        data = json_data
        if data is None:
            print(f"找不到 JSON：{json_path}", file=sys.stderr)
            return 2
        for section in data.get("sections", []):
            for block in section.get("blocks", []):
                if block.get("type") == "image" and block.get("src"):
                    block["src"] = localize(block["src"])
        json_path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"已更新 JSON：{json_path}")

    if args.outline:
        outline_path = Path(args.outline).expanduser().resolve()
        if not outline_path.exists():
            print(f"找不到大纲：{outline_path}", file=sys.stderr)
            return 2
        text = outline_path.read_text(encoding="utf-8")

        def replace(match: re.Match) -> str:
            alt, src = match.group(1), match.group(2)
            return f"![{alt}]({localize(src)})"

        outline_path.write_text(IMG_MD_RE.sub(replace, text), encoding="utf-8")
        print(f"已更新大纲：{outline_path}")

    print(f"图片处理：复制 {copied}，下载 {downloaded}，解码 {decoded}，失败 {failed}。")
    print(f"图片目录：{images_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())