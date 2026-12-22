"""Bipo Converter engine: file-type detection and conversion routines.

Detection looks at the file's actual bytes (magic numbers) first and falls
back to the extension, so a renamed file is still identified correctly.
"""
from __future__ import annotations

import csv
import html
import io
import json
import os
import re
import shutil
import subprocess
import zipfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, List, Optional

# --------------------------------------------------------------------------
# Format catalogue
# --------------------------------------------------------------------------

# key -> (friendly label, category, file extension)
FORMATS = {
    # images
    "png":  ("PNG Image", "image", ".png"),
    "jpg":  ("JPEG Image", "image", ".jpg"),
    "webp": ("WebP Image", "image", ".webp"),
    "gif":  ("GIF Image", "image", ".gif"),
    "bmp":  ("Bitmap Image", "image", ".bmp"),
    "tiff": ("TIFF Image", "image", ".tiff"),
    "ico":  ("Windows Icon", "image", ".ico"),
    "heic": ("HEIC Photo", "image", ".heic"),
    "avif": ("AVIF Image", "image", ".avif"),
    # documents
    "pdf":  ("PDF Document", "pdf", ".pdf"),
    "docx": ("Word Document", "document", ".docx"),
    "txt":  ("Plain Text", "document", ".txt"),
    "md":   ("Markdown", "document", ".md"),
    # data
    "csv":  ("CSV Spreadsheet", "data", ".csv"),
    "xlsx": ("Excel Workbook", "data", ".xlsx"),
    "json": ("JSON Data", "data", ".json"),
    # video
    "mp4":  ("MP4 Video", "video", ".mp4"),
    "mov":  ("QuickTime Video", "video", ".mov"),
    "mkv":  ("Matroska Video", "video", ".mkv"),
    "webm": ("WebM Video", "video", ".webm"),
    "avi":  ("AVI Video", "video", ".avi"),
    "wmv":  ("Windows Media Video", "video", ".wmv"),
    "flv":  ("Flash Video", "video", ".flv"),
    # audio
    "mp3":  ("MP3 Audio", "audio", ".mp3"),
    "wav":  ("WAV Audio", "audio", ".wav"),
    "flac": ("FLAC Audio", "audio", ".flac"),
    "m4a":  ("M4A / AAC Audio", "audio", ".m4a"),
    "aac":  ("AAC Audio", "audio", ".aac"),
    "ogg":  ("OGG Vorbis Audio", "audio", ".ogg"),
    "opus": ("Opus Audio", "audio", ".opus"),
    "wma":  ("Windows Media Audio", "audio", ".wma"),
    # misc (detected, not convertible)
    "zip":  ("ZIP Archive", "other", ".zip"),
    "pptx": ("PowerPoint Deck", "other", ".pptx"),
}

EXT_ALIASES = {
    ".jpeg": "jpg", ".jpe": "jpg", ".jfif": "jpg", ".tif": "tiff",
    ".heif": "heic", ".markdown": "md", ".text": "txt", ".log": "txt",
    ".m4v": "mp4", ".oga": "ogg", ".htm": "txt",
}

IMAGE_OUT = ["png", "jpg", "webp", "gif", "bmp", "tiff", "ico", "pdf"]
VIDEO_OUT = ["mp4", "mov", "mkv", "webm", "avi", "gif", "mp3", "wav", "m4a"]
AUDIO_OUT = ["mp3", "wav", "flac", "m4a", "ogg", "opus"]


def targets_for(key: str) -> List[str]:
    """Output formats offered for a detected input format."""
    cat = FORMATS.get(key, ("", "unknown", ""))[1]
    if cat == "image":
        out = list(IMAGE_OUT)
        if key == "gif":
            out += ["mp4", "webm"]
    elif cat == "pdf":
        out = ["png", "jpg", "txt", "docx"]
    elif key == "docx":
        out = ["pdf", "txt", "md"]
    elif key in ("txt", "md"):
        out = ["pdf", "docx", "txt", "md"]
    elif key == "csv":
        out = ["xlsx", "json"]
    elif key == "xlsx":
        out = ["csv", "json"]
    elif key == "json":
        out = ["csv", "xlsx"]
    elif cat == "video":
        out = list(VIDEO_OUT)
    elif cat == "audio":
        out = list(AUDIO_OUT)
    else:
        out = []
    return [o for o in out if o != key]


# --------------------------------------------------------------------------
# Detection
# --------------------------------------------------------------------------

@dataclass
class Detection:
    key: Optional[str]          # format key, None when unknown
    label: str
    category: str
    note: str = ""              # e.g. extension mismatch warning
    targets: List[str] = field(default_factory=list)


def _ext_key(path: Path) -> Optional[str]:
    ext = path.suffix.lower()
    if ext in EXT_ALIASES:
        return EXT_ALIASES[ext]
    for k, (_, _, e) in FORMATS.items():
        if e == ext:
            return k
    return None


def _sniff(path: Path) -> Optional[str]:
    try:
        with open(path, "rb") as f:
            head = f.read(4096)
    except OSError:
        return None
    if not head:
        return None
    h = head
    if h.startswith(b"\x89PNG\r\n\x1a\n"):
        return "png"
    if h.startswith(b"\xff\xd8\xff"):
        return "jpg"
    if h[:6] in (b"GIF87a", b"GIF89a"):
        return "gif"
    if h.startswith(b"%PDF"):
        return "pdf"
    if h[:4] == b"RIFF" and len(h) >= 12:
        return {b"WEBP": "webp", b"WAVE": "wav", b"AVI ": "avi"}.get(h[8:12])
    if h[:4] in (b"II*\x00", b"MM\x00*"):
        return "tiff"
    if h[:4] == b"\x00\x00\x01\x00":
        return "ico"
    if h[:2] == b"BM" and len(h) > 14:
        return "bmp"
    if h[4:8] == b"ftyp":
        brand = h[8:12]
        if brand in (b"heic", b"heix", b"hevc", b"hevx", b"mif1", b"msf1", b"heim", b"heis"):
            return "heic"
        if brand in (b"avif", b"avis"):
            return "avif"
        if brand == b"qt  ":
            return "mov"
        if brand in (b"M4A ", b"M4B "):
            return "m4a"
        return "mp4"
    if h[:4] == b"\x1a\x45\xdf\xa3":
        return "webm" if b"webm" in h[:64] else "mkv"
    if h[:3] == b"FLV":
        return "flv"
    if h[:4] == b"fLaC":
        return "flac"
    if h[:4] == b"OggS":
        return "opus" if b"OpusHead" in h[:128] else "ogg"
    if h[:3] == b"ID3":
        return "mp3"
    if h[:2] in (b"\xff\xf1", b"\xff\xf9"):
        return "aac"
    if h[0] == 0xFF and (h[1] & 0xE0) == 0xE0:
        return "mp3"
    if h[:4] == b"\x30\x26\xb2\x75":
        return "wma" if path.suffix.lower() == ".wma" else "wmv"
    if h[:4] == b"PK\x03\x04":
        try:
            with zipfile.ZipFile(path) as z:
                names = z.namelist()
        except Exception:
            return "zip"
        if "word/document.xml" in names:
            return "docx"
        if "xl/workbook.xml" in names:
            return "xlsx"
        if any(n.startswith("ppt/") for n in names):
            return "pptx"
        return "zip"
    # text-ish?
    if b"\x00" not in h:
        try:
            text = h.decode("utf-8")
        except UnicodeDecodeError:
            try:
                text = h.decode("cp1252")
            except UnicodeDecodeError:
                return None
        ext = _ext_key(path)
        if ext in ("csv", "json", "md", "txt"):
            return ext
        s = text.lstrip()
        if s[:1] in "{[":
            try:
                with open(path, "r", encoding="utf-8-sig") as f:
                    json.load(f)
                return "json"
            except Exception:
                pass
        return "txt"
    return None


def detect(path) -> Detection:
    path = Path(path)
    sniffed = _sniff(path)
    by_ext = _ext_key(path)
    key = sniffed or by_ext
    if key is None or key not in FORMATS:
        return Detection(None, "Unknown file type", "unknown")
    label, cat, _ = FORMATS[key]
    note = ""
    if sniffed and by_ext and sniffed != by_ext and {sniffed, by_ext} not in ({"txt", "md"},):
        note = f"Named {path.suffix or '(no ext)'}, but it's actually a {label}"
    elif sniffed and not by_ext and path.suffix:
        note = f"Unusual extension {path.suffix}"
    return Detection(key, label, cat, note, targets_for(key))


# --------------------------------------------------------------------------
# Helpers
# --------------------------------------------------------------------------

Progress = Callable[[float], None]


class ConversionError(Exception):
    pass


def unique_path(p: Path) -> Path:
    if not p.exists():
        return p
    i = 1
    while True:
        cand = p.with_name(f"{p.stem} ({i}){p.suffix}")
        if not cand.exists():
            return cand
        i += 1


def _out_path(src: Path, out_dir: Path, target: str) -> Path:
    return unique_path(out_dir / (src.stem + FORMATS[target][2]))


_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def ffmpeg_exe() -> str:
    exe = shutil.which("ffmpeg")
    if exe:
        return exe
    try:
        import imageio_ffmpeg
        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception as e:  # pragma: no cover
        raise ConversionError("FFmpeg isn't available for audio/video conversion") from e


# --------------------------------------------------------------------------
# Images
# --------------------------------------------------------------------------

def _open_image(src: Path):
    from PIL import Image, ImageOps
    try:
        import pillow_heif
        pillow_heif.register_heif_opener()
        if hasattr(pillow_heif, "register_avif_opener"):
            pillow_heif.register_avif_opener()
    except Exception:
        pass
    img = Image.open(src)
    return img, ImageOps


def _flatten(img, bg=(255, 255, 255)):
    from PIL import Image
    if img.mode in ("RGBA", "LA") or (img.mode == "P" and "transparency" in img.info):
        img = img.convert("RGBA")
        base = Image.new("RGB", img.size, bg)
        base.paste(img, mask=img.split()[-1])
        return base
    return img.convert("RGB")


def convert_image(src: Path, target: str, out_dir: Path, progress: Progress) -> List[Path]:
    from PIL import ImageSequence
    img, ImageOps = _open_image(src)
    out = _out_path(src, out_dir, target)
    animated = getattr(img, "n_frames", 1) > 1
    progress(0.2)

    if animated and target in ("gif", "webp"):
        frames, durations = [], []
        for fr in ImageSequence.Iterator(img):
            frames.append(fr.convert("RGBA"))
            durations.append(fr.info.get("duration", 100))
        kw = dict(save_all=True, append_images=frames[1:], duration=durations, loop=0)
        if target == "gif":
            kw["disposal"] = 2
        else:
            kw["quality"] = 90
        frames[0].save(out, **kw)
        progress(1.0)
        return [out]

    img.seek(0)
    img = ImageOps.exif_transpose(img)
    if target in ("jpg", "pdf", "bmp"):
        im = _flatten(img)
    elif img.mode not in ("RGB", "RGBA", "L", "LA", "P"):
        im = img.convert("RGBA")
    else:
        im = img
    progress(0.6)

    if target == "jpg":
        im.save(out, "JPEG", quality=92, optimize=True, subsampling=0)
    elif target == "webp":
        im.save(out, "WEBP", quality=90, method=5)
    elif target == "png":
        im.save(out, "PNG", optimize=True)
    elif target == "gif":
        im.convert("RGBA").save(out, "GIF")
    elif target == "bmp":
        im.save(out, "BMP")
    elif target == "tiff":
        im.save(out, "TIFF", compression="tiff_lzw")
    elif target == "ico":
        sq = im.convert("RGBA")
        side = max(sq.size)
        from PIL import Image
        canvas = Image.new("RGBA", (side, side), (0, 0, 0, 0))
        canvas.paste(sq, ((side - sq.width) // 2, (side - sq.height) // 2))
        sizes = [s for s in (16, 24, 32, 48, 64, 128, 256) if s <= max(side, 16)]
        canvas.save(out, "ICO", sizes=[(s, s) for s in sizes])
    elif target == "pdf":
        im.save(out, "PDF", resolution=150.0)
    else:
        raise ConversionError(f"Can't convert image to {target}")
    progress(1.0)
    return [out]


# --------------------------------------------------------------------------
# PDF
# --------------------------------------------------------------------------

def convert_pdf(src: Path, target: str, out_dir: Path, progress: Progress) -> List[Path]:
    import pymupdf as fitz
    doc = fitz.open(src)
    n = doc.page_count
    if target in ("png", "jpg"):
        if n == 1:
            outs = [_out_path(src, out_dir, target)]
        else:
            folder = unique_path(out_dir / f"{src.stem} pages")
            folder.mkdir(parents=True)
            outs = [folder / f"{src.stem} - page {i + 1:0{len(str(n))}d}{FORMATS[target][2]}" for i in range(n)]
        mat = fitz.Matrix(200 / 72, 200 / 72)
        for i, page in enumerate(doc):
            pix = page.get_pixmap(matrix=mat, alpha=False)
            if target == "png":
                pix.save(str(outs[i]))
            else:
                pix.save(str(outs[i]), jpg_quality=92)
            progress((i + 1) / n)
        return outs if n == 1 else [outs[0].parent]

    pages = []
    for i, page in enumerate(doc):
        pages.append(page.get_text("text"))
        progress((i + 1) / n * 0.8)
    out = _out_path(src, out_dir, target)
    if target == "txt":
        out.write_text("\n\f\n".join(pages), encoding="utf-8")
    elif target == "docx":
        from docx import Document
        d = Document()
        for i, text in enumerate(pages):
            for para in re.split(r"\n\s*\n", text):
                para = para.strip()
                if para:
                    d.add_paragraph(re.sub(r"\s*\n\s*", " ", para))
            if i < len(pages) - 1:
                d.add_page_break()
        d.save(out)
    else:
        raise ConversionError(f"Can't convert PDF to {target}")
    progress(1.0)
    return [out]


# --------------------------------------------------------------------------
# Documents (docx / txt / md)
# --------------------------------------------------------------------------

def _read_text(src: Path) -> str:
    raw = src.read_bytes()
    for enc in ("utf-8-sig", "utf-16", "cp1252", "latin-1"):
        try:
            text = raw.decode(enc)
            if enc == "utf-16" and not raw[:2] in (b"\xff\xfe", b"\xfe\xff"):
                continue
            return text
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", errors="replace")


def _inline_md(s: str) -> str:
    s = html.escape(s)
    s = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", s)
    s = re.sub(r"(?<!\*)\*(?!\*)(.+?)(?<!\*)\*(?!\*)", r"<i>\1</i>", s)
    s = re.sub(r"`(.+?)`", r"<code>\1</code>", s)
    return s


# A small markdown model shared by md->pdf and md->docx:
# list of (kind, level, text) where kind in heading/bullet/number/para/code/hr
def _parse_md(text: str):
    blocks, para, code, in_code = [], [], [], False
    def flush():
        if para:
            blocks.append(("para", 0, " ".join(para)))
            para.clear()
    for line in text.splitlines():
        if line.strip().startswith("```"):
            if in_code:
                blocks.append(("code", 0, "\n".join(code)))
                code.clear()
            else:
                flush()
            in_code = not in_code
            continue
        if in_code:
            code.append(line)
            continue
        st = line.strip()
        m = re.match(r"^(#{1,6})\s+(.*)", st)
        if m:
            flush(); blocks.append(("heading", len(m.group(1)), m.group(2))); continue
        m = re.match(r"^[-*+]\s+(.*)", st)
        if m:
            flush(); blocks.append(("bullet", 0, m.group(1))); continue
        m = re.match(r"^\d+[.)]\s+(.*)", st)
        if m:
            flush(); blocks.append(("number", 0, m.group(1))); continue
        if re.match(r"^(-{3,}|\*{3,}|_{3,})$", st):
            flush(); blocks.append(("hr", 0, "")); continue
        if not st:
            flush(); continue
        para.append(st)
    if in_code and code:
        blocks.append(("code", 0, "\n".join(code)))
    flush()
    return blocks


def _plain_blocks(text: str):
    """Plain text -> paragraphs, preserving single line breaks."""
    out = []
    for chunk in re.split(r"\n\s*\n", text.replace("\r\n", "\n")):
        if chunk.strip():
            out.append(("pre_para", 0, chunk.rstrip()))
    return out


def _docx_blocks(src: Path):
    from docx import Document
    d = Document(src)
    blocks = []
    body = d.element.body
    from docx.table import Table
    from docx.text.paragraph import Paragraph
    for child in body.iterchildren():
        tag = child.tag.rsplit("}", 1)[-1]
        if tag == "p":
            p = Paragraph(child, d)
            style = (p.style.name if p.style is not None else "") or ""
            runs_html = ""
            for r in p.runs:
                t = html.escape(r.text)
                if not t:
                    continue
                if r.bold:
                    t = f"<b>{t}</b>"
                if r.italic:
                    t = f"<i>{t}</i>"
                if r.underline:
                    t = f"<u>{t}</u>"
                runs_html += t
            plain = p.text
            if not plain.strip():
                continue
            m = re.match(r"Heading (\d)", style)
            if style == "Title":
                blocks.append(("heading", 1, plain, runs_html))
            elif m:
                blocks.append(("heading", min(int(m.group(1)) + 1, 6), plain, runs_html))
            elif "List Bullet" in style:
                blocks.append(("bullet", 0, plain, runs_html))
            elif "List Number" in style:
                blocks.append(("number", 0, plain, runs_html))
            else:
                blocks.append(("para", 0, plain, runs_html))
        elif tag == "tbl":
            t = Table(child, d)
            rows = [[c.text for c in row.cells] for row in t.rows]
            blocks.append(("table", 0, rows, None))
    return blocks


_PDF_CSS = """
* { font-family: sans-serif; }
body { font-size: 11pt; line-height: 1.45; color: #1d1d27; }
h1 { font-size: 22pt; margin: 0 0 10pt 0; color: #2a1a5e; }
h2 { font-size: 17pt; margin: 14pt 0 6pt 0; color: #2a1a5e; }
h3 { font-size: 14pt; margin: 12pt 0 4pt 0; }
h4, h5, h6 { font-size: 12pt; margin: 10pt 0 4pt 0; }
p { margin: 0 0 8pt 0; }
li { margin: 0 0 3pt 0; }
pre, code { font-family: monospace; font-size: 9.5pt; }
pre { background-color: #f1f0f7; padding: 6pt; margin: 0 0 8pt 0; }
table { border-collapse: collapse; margin: 0 0 10pt 0; }
td { border: 1px solid #b8b6c8; padding: 3pt 5pt; font-size: 10pt; }
"""


def _blocks_to_html(blocks) -> str:
    parts, list_kind = [], None
    for b in blocks:
        kind, level, text = b[0], b[1], b[2]
        rich = b[3] if len(b) > 3 and b[3] else None
        if kind in ("bullet", "number"):
            tag = "ul" if kind == "bullet" else "ol"
            if list_kind != tag:
                if list_kind:
                    parts.append(f"</{list_kind}>")
                parts.append(f"<{tag}>")
                list_kind = tag
            parts.append(f"<li>{rich or _inline_md(text)}</li>")
            continue
        if list_kind:
            parts.append(f"</{list_kind}>")
            list_kind = None
        if kind == "heading":
            parts.append(f"<h{level}>{rich or _inline_md(text)}</h{level}>")
        elif kind == "para":
            parts.append(f"<p>{rich or _inline_md(text)}</p>")
        elif kind == "pre_para":
            parts.append("<p>" + "<br/>".join(html.escape(l) for l in text.split("\n")) + "</p>")
        elif kind == "code":
            parts.append(f"<pre>{html.escape(text)}</pre>")
        elif kind == "hr":
            parts.append("<hr/>")
        elif kind == "table":
            rows = "".join("<tr>" + "".join(f"<td>{html.escape(c)}</td>" for c in r) + "</tr>" for r in text)
            parts.append(f"<table>{rows}</table>")
    if list_kind:
        parts.append(f"</{list_kind}>")
    return "<body>" + "\n".join(parts) + "</body>"


def _html_to_pdf(body: str, out: Path):
    import pymupdf as fitz
    story = fitz.Story(html=body, user_css=_PDF_CSS)
    writer = fitz.DocumentWriter(str(out))
    mediabox = fitz.paper_rect("letter")
    where = mediabox + (60, 60, -60, -60)
    more = True
    while more:
        dev = writer.begin_page(mediabox)
        more, _ = story.place(where)
        story.draw(dev)
        writer.end_page()
    writer.close()


def _blocks_to_docx(blocks, out: Path):
    from docx import Document
    d = Document()
    for b in blocks:
        kind, level, text = b[0], b[1], b[2]
        if kind == "heading":
            d.add_heading(re.sub(r"[*`]", "", text), level=max(0, min(level - 1, 9)))
        elif kind == "bullet":
            _add_md_runs(d.add_paragraph(style="List Bullet"), text)
        elif kind == "number":
            _add_md_runs(d.add_paragraph(style="List Number"), text)
        elif kind == "code":
            p = d.add_paragraph()
            r = p.add_run(text)
            r.font.name = "Consolas"
        elif kind == "pre_para":
            p = d.add_paragraph()
            lines = text.split("\n")
            for i, line in enumerate(lines):
                r = p.add_run(line)
                if i < len(lines) - 1:
                    r.add_break()
        elif kind == "hr":
            d.add_paragraph("―" * 20)
        else:
            _add_md_runs(d.add_paragraph(), text)
    d.save(out)


def _add_md_runs(p, text: str):
    for tok in re.split(r"(\*\*.+?\*\*|\*.+?\*|`.+?`)", text):
        if not tok:
            continue
        if tok.startswith("**") and tok.endswith("**") and len(tok) > 4:
            p.add_run(tok[2:-2]).bold = True
        elif tok.startswith("`") and tok.endswith("`") and len(tok) > 2:
            p.add_run(tok[1:-1]).font.name = "Consolas"
        elif tok.startswith("*") and tok.endswith("*") and len(tok) > 2:
            p.add_run(tok[1:-1]).italic = True
        else:
            p.add_run(tok)


def _blocks_to_md(blocks) -> str:
    lines = []
    for b in blocks:
        kind, level, text = b[0], b[1], b[2]
        if kind == "heading":
            lines += ["#" * level + " " + text, ""]
        elif kind == "bullet":
            lines.append("- " + text)
        elif kind == "number":
            lines.append("1. " + text)
        elif kind == "table":
            if text:
                lines.append("| " + " | ".join(text[0]) + " |")
                lines.append("|" + "---|" * len(text[0]))
                for r in text[1:]:
                    lines.append("| " + " | ".join(r) + " |")
                lines.append("")
        else:
            lines += [text, ""]
    return "\n".join(lines).strip() + "\n"


def convert_document(src: Path, key: str, target: str, out_dir: Path, progress: Progress) -> List[Path]:
    progress(0.1)
    if key == "docx":
        blocks = _docx_blocks(src)
    elif key == "md":
        blocks = _parse_md(_read_text(src))
    else:
        blocks = _plain_blocks(_read_text(src))
    progress(0.5)
    out = _out_path(src, out_dir, target)
    if target == "pdf":
        _html_to_pdf(_blocks_to_html(blocks), out)
    elif target == "docx":
        _blocks_to_docx(blocks, out)
    elif target == "txt":
        if key == "docx":
            txt = []
            for b in blocks:
                if b[0] == "table":
                    txt.append("\n".join("\t".join(r) for r in b[2]))
                elif b[0] == "bullet":
                    txt.append("• " + b[2])
                else:
                    txt.append(b[2])
            out.write_text("\n\n".join(txt) + "\n", encoding="utf-8")
        else:
            out.write_text(_read_text(src), encoding="utf-8")
    elif target == "md":
        if key == "docx":
            out.write_text(_blocks_to_md(blocks), encoding="utf-8")
        else:
            out.write_text(_read_text(src), encoding="utf-8")
    else:
        raise ConversionError(f"Can't convert {key} to {target}")
    progress(1.0)
    return [out]


# --------------------------------------------------------------------------
# Data (csv / xlsx / json)
# --------------------------------------------------------------------------

def _load_table(src: Path, key: str):
    """Return (headers, rows) where rows are lists of values."""
    if key == "csv":
        text = _read_text(src)
        try:
            dialect = csv.Sniffer().sniff(text[:8192], delimiters=",;\t|")
        except csv.Error:
            dialect = csv.excel
        rows = list(csv.reader(io.StringIO(text), dialect))
        rows = [r for r in rows if any(c.strip() for c in r)]
        if not rows:
            return [], []
        return rows[0], rows[1:]
    if key == "xlsx":
        from openpyxl import load_workbook
        wb = load_workbook(src, read_only=True, data_only=True)
        ws = wb.worksheets[0]
        rows = [list(r) for r in ws.iter_rows(values_only=True)]
        wb.close()
        rows = [r for r in rows if any(v is not None and str(v).strip() for v in r)]
        if not rows:
            return [], []
        headers = [str(h) if h is not None else f"Column {i + 1}" for i, h in enumerate(rows[0])]
        return headers, rows[1:]
    if key == "json":
        data = json.loads(_read_text(src))
        if isinstance(data, dict):
            # {"items": [...]} style wrapper, or a single record
            lists = [v for v in data.values() if isinstance(v, list) and v and all(isinstance(x, dict) for x in v)]
            data = lists[0] if len(lists) == 1 else [data]
        if not isinstance(data, list):
            raise ConversionError("JSON must be a list of records to make a table")
        if data and not isinstance(data[0], dict):
            return ["value"], [[_cell(x)] for x in data]
        headers: List[str] = []
        for rec in data:
            for k in rec:
                if k not in headers:
                    headers.append(k)
        return headers, [[_cell(rec.get(h)) for h in headers] for rec in data]
    raise ConversionError(f"Can't read {key} as a table")


def _cell(v):
    if isinstance(v, (dict, list)):
        return json.dumps(v, ensure_ascii=False)
    return v


def _jsonable(v):
    if v is None or isinstance(v, (int, float, bool, str)):
        return v
    if hasattr(v, "isoformat"):
        return v.isoformat()
    return str(v)


def convert_data(src: Path, key: str, target: str, out_dir: Path, progress: Progress) -> List[Path]:
    progress(0.1)
    headers, rows = _load_table(src, key)
    progress(0.5)
    out = _out_path(src, out_dir, target)
    if target == "csv":
        with open(out, "w", newline="", encoding="utf-8-sig") as f:
            w = csv.writer(f)
            w.writerow(headers)
            w.writerows([["" if v is None else v for v in r] for r in rows])
    elif target == "xlsx":
        from openpyxl import Workbook
        from openpyxl.styles import Font, PatternFill
        wb = Workbook()
        ws = wb.active
        ws.title = src.stem[:31] or "Sheet1"
        ws.append(headers)
        for r in rows:
            ws.append([_num(v) for v in r])
        for c in ws[1]:
            c.font = Font(bold=True, color="FFFFFF")
            c.fill = PatternFill("solid", fgColor="6D4AFF")
        for i, h in enumerate(headers, 1):
            width = max([len(str(h))] + [len(str(r[i - 1])) for r in rows[:500] if i - 1 < len(r) and r[i - 1] is not None])
            ws.column_dimensions[ws.cell(1, i).column_letter].width = min(max(10, width + 2), 60)
        ws.freeze_panes = "A2"
        wb.save(out)
    elif target == "json":
        records = []
        for r in rows:
            rec = {}
            for i, h in enumerate(headers):
                v = r[i] if i < len(r) else None
                rec[str(h)] = _jsonable(_num(v) if key == "csv" else v)
            records.append(rec)
        out.write_text(json.dumps(records, indent=2, ensure_ascii=False), encoding="utf-8")
    else:
        raise ConversionError(f"Can't convert {key} to {target}")
    progress(1.0)
    return [out]


def _num(v):
    """Turn numeric-looking strings into numbers (for csv sources)."""
    if isinstance(v, str):
        s = v.strip()
        if re.fullmatch(r"-?\d{1,15}", s) and not (len(s) > 1 and s.lstrip("-").startswith("0")):
            return int(s)
        if re.fullmatch(r"-?\d+\.\d+", s):
            try:
                return float(s)
            except ValueError:
                pass
    return v


# --------------------------------------------------------------------------
# Audio / video (FFmpeg)
# --------------------------------------------------------------------------

_EVEN = "scale=trunc(iw/2)*2:trunc(ih/2)*2"

_FF_ARGS = {
    "mp4":  ["-vf", _EVEN, "-c:v", "libx264", "-preset", "medium", "-crf", "22", "-pix_fmt", "yuv420p",
             "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart"],
    "mov":  ["-vf", _EVEN, "-c:v", "libx264", "-preset", "medium", "-crf", "22", "-pix_fmt", "yuv420p",
             "-c:a", "aac", "-b:a", "192k"],
    "mkv":  ["-vf", _EVEN, "-c:v", "libx264", "-preset", "medium", "-crf", "22", "-pix_fmt", "yuv420p",
             "-c:a", "aac", "-b:a", "192k"],
    "webm": ["-c:v", "libvpx-vp9", "-crf", "32", "-b:v", "0", "-deadline", "good", "-cpu-used", "4",
             "-row-mt", "1", "-pix_fmt", "yuv420p", "-c:a", "libopus", "-b:a", "128k"],
    "avi":  ["-c:v", "mpeg4", "-q:v", "3", "-c:a", "libmp3lame", "-q:a", "3"],
    "gif":  ["-vf", "fps=12,scale='min(640,iw)':-2:flags=lanczos,split[a][b];[a]palettegen=stats_mode=diff[p];"
                    "[b][p]paletteuse=dither=bayer:bayer_scale=5", "-loop", "0", "-an"],
    "mp3":  ["-vn", "-c:a", "libmp3lame", "-q:a", "2"],
    "wav":  ["-vn", "-c:a", "pcm_s16le"],
    "flac": ["-vn", "-c:a", "flac"],
    "m4a":  ["-vn", "-c:a", "aac", "-b:a", "192k"],
    "ogg":  ["-vn", "-c:a", "libvorbis", "-q:a", "5"],
    "opus": ["-vn", "-c:a", "libopus", "-b:a", "128k"],
}


def _probe_duration(ff: str, src: Path) -> float:
    try:
        r = subprocess.run([ff, "-hide_banner", "-i", str(src)], capture_output=True, text=True,
                           errors="replace", creationflags=_NO_WINDOW, timeout=60)
        m = re.search(r"Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)", r.stderr)
        if m:
            return int(m.group(1)) * 3600 + int(m.group(2)) * 60 + float(m.group(3))
    except Exception:
        pass
    return 0.0


def convert_media(src: Path, key: str, target: str, out_dir: Path, progress: Progress) -> List[Path]:
    ff = ffmpeg_exe()
    out = _out_path(src, out_dir, target)
    duration = _probe_duration(ff, src)
    args = list(_FF_ARGS[target])
    if key == "gif" and target in ("mp4", "webm"):
        if target == "mp4":
            args = ["-vf", _EVEN, "-c:v", "libx264", "-crf", "20", "-pix_fmt", "yuv420p", "-movflags", "+faststart", "-an"]
        else:
            args = ["-c:v", "libvpx-vp9", "-crf", "30", "-b:v", "0", "-pix_fmt", "yuv420p", "-an"]
    cmd = [ff, "-hide_banner", "-nostats", "-y", "-i", str(src), *args,
           "-progress", "pipe:1", str(out)]
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                            errors="replace", creationflags=_NO_WINDOW)
    tail: List[str] = []
    assert proc.stdout is not None
    for line in proc.stdout:
        line = line.strip()
        if line.startswith("out_time_us=") or line.startswith("out_time_ms="):
            try:
                us = int(line.split("=", 1)[1])
                if duration > 0:
                    progress(min(0.99, us / 1e6 / duration))
            except ValueError:
                pass
        elif not re.match(r"^[a-z_]+=", line):
            tail.append(line)
            tail = tail[-12:]
    code = proc.wait()
    if code != 0:
        try:
            out.unlink()
        except OSError:
            pass
        msg = next((l for l in reversed(tail) if l), "FFmpeg failed")
        raise ConversionError(msg)
    progress(1.0)
    return [out]


# --------------------------------------------------------------------------
# Dispatcher
# --------------------------------------------------------------------------

def convert(src, key: str, target: str, out_dir=None, progress: Optional[Progress] = None) -> List[Path]:
    src = Path(src)
    out_dir = Path(out_dir) if out_dir else src.parent
    out_dir.mkdir(parents=True, exist_ok=True)
    progress = progress or (lambda f: None)
    cat = FORMATS[key][1]
    if target not in targets_for(key):
        raise ConversionError(f"{FORMATS[key][0]} can't be converted to {target.upper()}")
    if cat == "image" and target in IMAGE_OUT:
        return convert_image(src, target, out_dir, progress)
    if cat == "image" and key == "gif":
        return convert_media(src, key, target, out_dir, progress)
    if cat == "pdf":
        return convert_pdf(src, target, out_dir, progress)
    if cat == "document":
        return convert_document(src, key, target, out_dir, progress)
    if cat == "data":
        return convert_data(src, key, target, out_dir, progress)
    if cat in ("video", "audio"):
        return convert_media(src, key, target, out_dir, progress)
    raise ConversionError("Unsupported conversion")
