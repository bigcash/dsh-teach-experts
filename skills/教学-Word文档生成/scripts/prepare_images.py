#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""把 Markdown 中的图片落地到工作目录，改写为 docx 可用的相对路径。

- 本地图片：复制到 <workdir>/images/
- 远程图片：下载到 <workdir>/images/（失败则保留 alt 与链接）
- data URI：解码为 <workdir>/images/
"""

from __future__ import annotations

import argparse
import base64
import io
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

IMAGE_RE = re.compile(r"!\[([^\]]*)\]\(([^)\s]+)(?:\s+\"[^\"]*\")?\)")
DATA_RE = re.compile(r"^data:image/([a-zA-Z0-9.+-]+);base64,(.+)$", re.S)
UA = "Mozilla/5.0 (compatible)"


def safe_name(text: str, fallback: str) -> str:
    name = re.sub(r"[^A-Za-z0-9._-]+", "-", text).strip("-._")
    return name or fallback


def image_ext(url: str, content_type: str | None = None) -> str:
    if content_type:
        ext = mimetypes.guess_extension(content_type.split(";")[0].strip())
        if ext:
            return ".jpg" if ext == ".jpe" else ext
    path = urllib.parse.urlparse(url).path
    ext = Path(path).suffix.lower()
    if ext in {".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp", ".svg"}:
        return ext
    return ".png"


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


def resolve_local(src: str, md_path: Path) -> Path | None:
    candidate = Path(src)
    if candidate.is_absolute():
        return candidate if candidate.exists() else None
    for base in (md_path.parent, Path.cwd()):
        p = (base / candidate).resolve()
        if p.exists():
            return p
    return None


def download(src: str, timeout: int) -> tuple[bytes | None, str | None]:
    req = urllib.request.Request(src, headers={"User-Agent": UA})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            data = resp.read()
            return data, resp.headers.get("Content-Type")
    except (urllib.error.URLError, TimeoutError, ValueError) as exc:
        print(f"警告：下载失败 {src}：{exc}", file=sys.stderr)
        return None, None


def main() -> int:
    parser = argparse.ArgumentParser(description="Markdown 图片落地与路径改写")
    parser.add_argument("markdown", help="输入 Markdown")
    parser.add_argument("--workdir", required=True, help="工作目录，图片写入 <workdir>/images/")
    parser.add_argument("--output", help="输出 Markdown；默认覆盖输入文件")
    parser.add_argument("--no-download", action="store_true", help="不下载远程图片，保留 alt 与链接")
    parser.add_argument("--timeout", type=int, default=20, help="下载超时秒数")
    args = parser.parse_args()

    md_path = Path(args.markdown).expanduser().resolve()
    if not md_path.exists():
        print(f"找不到 Markdown：{md_path}", file=sys.stderr)
        return 2

    workdir = Path(args.workdir).expanduser().resolve()
    images_dir = workdir / "images"
    images_dir.mkdir(parents=True, exist_ok=True)
    out_path = Path(args.output).expanduser().resolve() if args.output else md_path
    out_path.parent.mkdir(parents=True, exist_ok=True)

    text = md_path.read_text(encoding="utf-8")
    cache: dict[str, str] = {}
    copied = 0
    downloaded = 0
    decoded = 0
    failed = 0
    index = 0

    def replace(match: re.Match) -> str:
        nonlocal copied, downloaded, decoded, failed, index
        alt = match.group(1).strip() or "图片"
        src = match.group(2).strip()
        index += 1

        if src in cache:
            return f"![{alt}]({cache[src]})"

        # data URI
        data_match = DATA_RE.match(src)
        if data_match:
            mime_ext, payload = data_match.group(1), data_match.group(2)
            ext = ".jpg" if mime_ext in {"jpeg", "jpg"} else f".{mime_ext.replace('+xml', '')}"
            if ext not in {".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp", ".svg"}:
                ext = ".png"
            name = f"image-{index:03d}{ext}"
            try:
                data = base64.b64decode(payload)
            except Exception as exc:
                print(f"警告：data URI 解码失败：{exc}", file=sys.stderr)
                failed += 1
                return f"图片：{alt}（内嵌图片解码失败）"
            if not image_is_valid_bytes(data):
                print(f"警告：跳过过小或无效的内嵌图片（{alt}）", file=sys.stderr)
                failed += 1
                return f"图片：{alt}（内嵌图片过小或无效）"
            (images_dir / name).write_bytes(data)
            cache[src] = f"images/{name}"
            decoded += 1
            return f"![{alt}](images/{name})"

        # remote
        if src.lower().startswith(("http://", "https://")):
            if args.no_download:
                failed += 1
                return f"图片：{alt}（未下载，原链接：{src}）"
            data, content_type = download(src, args.timeout)
            if data is None:
                failed += 1
                return f"图片：{alt}（下载失败，原链接：{src}）"
            if not image_is_valid_bytes(data):
                print(f"警告：下载的图片过小或无效：{src}", file=sys.stderr)
                failed += 1
                return f"图片：{alt}（下载的图片无效，原链接：{src}）"
            ext = image_ext(src, content_type)
            base = Path(urllib.parse.urlparse(src).path).stem
            name = f"{safe_name(base, f'image-{index:03d}')}{ext}"
            if (images_dir / name).exists():
                name = f"{Path(name).stem}-{index:03d}{ext}"
            (images_dir / name).write_bytes(data)
            cache[src] = f"images/{name}"
            downloaded += 1
            return f"![{alt}](images/{name})"

        # local
        local = resolve_local(src, md_path)
        if local and local.exists():
            if not image_is_valid_file(local):
                print(f"警告：跳过过小或无效的图片：{local}", file=sys.stderr)
                failed += 1
                return f"图片：{alt}（图片过小或无效：{src}）"
            # 已在工作目录 images/ 内则保持
            try:
                if local.resolve().parent == images_dir.resolve():
                    cache[src] = f"images/{local.name}"
                    return f"![{alt}](images/{local.name})"
            except OSError:
                pass
            ext = local.suffix.lower() or ".png"
            name = f"{safe_name(local.stem, f'image-{index:03d}')}{ext}"
            if (images_dir / name).exists() and (images_dir / name).resolve() != local.resolve():
                name = f"{Path(name).stem}-{index:03d}{ext}"
            try:
                shutil.copy2(local, images_dir / name)
                cache[src] = f"images/{name}"
                copied += 1
                return f"![{alt}](images/{name})"
            except OSError as exc:
                print(f"警告：复制失败 {local}：{exc}", file=sys.stderr)
                failed += 1
                return f"图片：{alt}（复制失败：{src}）"

        failed += 1
        return f"图片：{alt}（未找到：{src}）"

    new_text = IMAGE_RE.sub(replace, text)
    if new_text != text:
        out_path.write_text(new_text, encoding="utf-8")

    print(f"图片处理完成：复制 {copied}，下载 {downloaded}，解码 {decoded}，失败 {failed}。")
    if failed:
        print("失败的图片已用 alt 文字/原链接替代，不阻断 Word 生成；逐条见上方警告。")
    print(f"图片目录：{images_dir}")
    print(f"Markdown：{out_path}")
    # 图片失败不阻断生成：Markdown 已写入可读的替代文字，由 quality-checklist 复核。
    return 0


if __name__ == "__main__":
    raise SystemExit(main())