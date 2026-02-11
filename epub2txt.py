#!/usr/bin/env python3
"""Convert EPUB to a single token-lean TXT file."""

from __future__ import annotations

import argparse
import html
import re
import sys
from pathlib import Path
from typing import Iterable

from bs4 import BeautifulSoup
from ebooklib import epub
from ebooklib import ITEM_DOCUMENT


TOC_RE = re.compile(
    r"(table\s*of\s*contents|toc|contents|目录|目次|索引|导航)", re.IGNORECASE
)
COPYRIGHT_RE = re.compile(
    r"(copyright|all rights reserved|isbn|imprint|colophon|版[权權]|著作权|版权|出版)",
    re.IGNORECASE,
)
FOOTNOTE_RE = re.compile(
    r"(foot[\s_-]?note|end[\s_-]?note|annotation|注释|腳註|脚注)", re.IGNORECASE
)
NOISE_ID_CLASS_RE = re.compile(
    r"(toc|contents|copyright|footnote|endnote|note[-_ ]?ref|annotation|注释|脚注)",
    re.IGNORECASE,
)
META_LINE_RE = re.compile(
    r"(isbn|cip|all rights reserved|copyright|图书在版编目|中国版本图书馆|著作权合同登记|"
    r"出版发行|责任编辑|装帧设计|印刷者|版次|印次|书号|定价|客服电话|社址|邮编|"
    r"网址|http://|https://|www\.)",
    re.IGNORECASE,
)
TOC_LINE_RE = re.compile(r"^.{1,80}\.{2,}\s*\d{1,4}$")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Convert EPUB to one TXT file, optimized for AI ingestion."
    )
    parser.add_argument(
        "input",
        nargs="?",
        help="Path to an EPUB file. If omitted, auto-picks the first EPUB in cwd.",
    )
    parser.add_argument(
        "-o",
        "--output",
        help="Output TXT path. Default: <input_stem>.txt in the same directory.",
    )
    parser.add_argument(
        "--no-keep-titles",
        action="store_true",
        help="Do not keep chapter titles.",
    )
    parser.add_argument(
        "--keep-footnotes",
        action="store_true",
        help="Keep footnotes/endnotes (default: removed).",
    )
    parser.add_argument(
        "--keep-copyright",
        action="store_true",
        help="Keep copyright/legal pages (default: removed).",
    )
    parser.add_argument(
        "--keep-toc",
        action="store_true",
        help="Keep table-of-contents/navigation pages (default: removed).",
    )
    parser.add_argument(
        "--min-line-len",
        type=int,
        default=2,
        help="Drop lines shorter than this length after normalization. Default: 2",
    )
    return parser.parse_args()


def pick_input(path_arg: str | None) -> Path:
    if path_arg:
        p = Path(path_arg).expanduser().resolve()
        if not p.exists():
            raise FileNotFoundError(f"Input EPUB not found: {p}")
        return p

    epubs = sorted(Path.cwd().glob("*.epub"))
    if not epubs:
        raise FileNotFoundError(
            "No EPUB found in current directory; pass input path explicitly."
        )
    return epubs[0].resolve()


def normalize_line(text: str) -> str:
    text = html.unescape(text)
    text = text.replace("\xa0", " ").replace("\u3000", " ")
    text = re.sub(r"\s+", " ", text).strip()
    return text


def keyword_hit(value: str | None, pattern: re.Pattern[str]) -> bool:
    return bool(value and pattern.search(value))


def get_title(soup: BeautifulSoup) -> str:
    for selector in ("h1", "h2", "h3", "title"):
        node = soup.select_one(selector)
        if node:
            title = normalize_line(node.get_text(" ", strip=True))
            if title:
                return title
    return ""


def collect_lines(soup: BeautifulSoup) -> list[str]:
    body = soup.body if soup.body else soup
    raw = body.get_text("\n", strip=True)
    lines = []
    for line in raw.splitlines():
        line = normalize_line(line)
        if line:
            lines.append(line)
    return lines


def strip_noise_nodes(soup: BeautifulSoup, keep_footnotes: bool) -> None:
    for tag in soup(
        [
            "script",
            "style",
            "svg",
            "math",
            "img",
            "picture",
            "audio",
            "video",
            "source",
            "noscript",
            "canvas",
            "iframe",
        ]
    ):
        tag.decompose()

    for node in list(soup.find_all(True)):
        attrs_map = getattr(node, "attrs", None) or {}
        attrs = " ".join(
            str(attrs_map.get(k, ""))
            for k in ("id", "class", "role", "epub:type", "type")
        )
        if attrs and NOISE_ID_CLASS_RE.search(attrs):
            if keep_footnotes and FOOTNOTE_RE.search(attrs):
                continue
            node.decompose()

    if not keep_footnotes:
        for a in soup.find_all("a"):
            href = (a.get("href") or "").strip()
            if href.startswith("#") and FOOTNOTE_RE.search(href):
                a.decompose()
                continue
            text = normalize_line(a.get_text(" ", strip=True))
            if re.fullmatch(r"[\[\(]?\d{1,3}[\]\)]?", text):
                a.decompose()

        for sup in soup.find_all("sup"):
            txt = normalize_line(sup.get_text(" ", strip=True))
            if re.fullmatch(r"\d{1,3}", txt):
                sup.decompose()


def looks_like_toc(soup: BeautifulSoup, title: str, lines: list[str], meta: str) -> bool:
    if keyword_hit(title, TOC_RE) or keyword_hit(meta, TOC_RE):
        return True
    nav_count = len(soup.find_all("nav"))
    link_count = len(soup.find_all("a"))
    char_count = sum(len(x) for x in lines)
    return nav_count > 0 and link_count >= 20 and char_count < 25000


def should_skip_chapter(
    soup: BeautifulSoup,
    title: str,
    lines: list[str],
    item_id: str,
    file_name: str,
    keep_toc: bool,
    keep_copyright: bool,
    keep_footnotes: bool,
) -> bool:
    meta = f"{item_id} {file_name}"
    if not keep_toc and looks_like_toc(soup, title, lines, meta):
        return True
    if not keep_copyright and (keyword_hit(title, COPYRIGHT_RE) or keyword_hit(meta, COPYRIGHT_RE)):
        return True
    if not keep_footnotes and (keyword_hit(title, FOOTNOTE_RE) or keyword_hit(meta, FOOTNOTE_RE)):
        return True
    return False


def dedupe_preserve_order(items: Iterable[str]) -> list[str]:
    out: list[str] = []
    prev = None
    for item in items:
        if item != prev:
            out.append(item)
        prev = item
    return out


def should_drop_line(
    line: str,
    keep_footnotes: bool,
    keep_copyright: bool,
    keep_toc: bool,
) -> bool:
    if not line:
        return True
    if re.fullmatch(r"[\W_]+", line):
        return True
    if re.fullmatch(r"\d{1,4}", line):
        return True
    if not keep_copyright and META_LINE_RE.search(line):
        return True
    if not keep_toc and TOC_LINE_RE.search(line):
        return True
    if not keep_footnotes and re.match(r"^\s*(\[\d{1,3}\]|\(\d{1,3}\)|\d{1,3}[\.、])\s*$", line):
        return True
    return False


def epub_to_txt(
    input_path: Path,
    output_path: Path,
    keep_titles: bool,
    keep_footnotes: bool,
    keep_copyright: bool,
    keep_toc: bool,
    min_line_len: int,
) -> tuple[int, int]:
    book = epub.read_epub(str(input_path))
    sections: list[str] = []
    chapter_count = 0

    for spine_item in book.spine:
        if not spine_item:
            continue
        if isinstance(spine_item, tuple):
            item_id = spine_item[0]
            linear = (spine_item[1] if len(spine_item) > 1 else "yes") or "yes"
        else:
            item_id = str(spine_item)
            linear = "yes"
        if linear == "no":
            continue

        item = book.get_item_with_id(item_id)
        if not item or item.get_type() != ITEM_DOCUMENT:
            continue

        content = item.get_content()
        if not content:
            continue
        soup = BeautifulSoup(content, "lxml-xml")
        strip_noise_nodes(soup, keep_footnotes=keep_footnotes)

        title = get_title(soup)
        lines = collect_lines(soup)
        if title and lines and normalize_line(lines[0]) == normalize_line(title):
            lines = lines[1:]
        if lines:
            drop_probe = [
                ln
                for ln in lines
                if should_drop_line(
                    ln,
                    keep_footnotes=keep_footnotes,
                    keep_copyright=keep_copyright,
                    keep_toc=keep_toc,
                )
            ]
            if (
                not title
                and len(lines) <= 120
                and len(drop_probe) / max(1, len(lines)) >= 0.35
            ):
                continue
        lines = [
            ln
            for ln in dedupe_preserve_order(lines)
            if len(ln) >= min_line_len
            and not should_drop_line(
                ln,
                keep_footnotes=keep_footnotes,
                keep_copyright=keep_copyright,
                keep_toc=keep_toc,
            )
        ]
        if not lines:
            continue

        if should_skip_chapter(
            soup=soup,
            title=title,
            lines=lines,
            item_id=item.get_id() or "",
            file_name=getattr(item, "file_name", "") or "",
            keep_toc=keep_toc,
            keep_copyright=keep_copyright,
            keep_footnotes=keep_footnotes,
        ):
            continue

        chunk_lines: list[str] = []
        if keep_titles and title:
            chunk_lines.append(title)
        chunk_lines.extend(lines)
        chunk = "\n".join(chunk_lines).strip()
        if chunk:
            sections.append(chunk)
            chapter_count += 1

    output = "\n\n".join(sections).strip() + "\n"
    output_path.write_text(output, encoding="utf-8")
    return chapter_count, len(output)


def main() -> int:
    args = parse_args()
    try:
        input_path = pick_input(args.input)
    except FileNotFoundError as exc:
        print(exc, file=sys.stderr)
        return 2

    output_path = (
        Path(args.output).expanduser().resolve()
        if args.output
        else input_path.with_suffix(".txt")
    )

    try:
        chapters, chars = epub_to_txt(
            input_path=input_path,
            output_path=output_path,
            keep_titles=not args.no_keep_titles,
            keep_footnotes=args.keep_footnotes,
            keep_copyright=args.keep_copyright,
            keep_toc=args.keep_toc,
            min_line_len=max(1, args.min_line_len),
        )
    except Exception as exc:  # noqa: BLE001
        print(f"Conversion failed: {exc}", file=sys.stderr)
        return 1

    print(f"Input : {input_path}")
    print(f"Output: {output_path}")
    print(f"Chapters kept: {chapters}")
    print(f"Output chars : {chars}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
