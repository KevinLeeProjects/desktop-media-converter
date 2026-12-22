"""Download a YouTube (or other yt-dlp supported) link as MP4 video or MP3 audio."""
from __future__ import annotations

import shutil
from pathlib import Path
from typing import Callable, List, Optional

import engine

# H.264 + AAC first so the MP4 plays everywhere (Windows Media Player, phones, editors)
MP4_FORMAT = ("bv*[ext=mp4][vcodec^=avc1]+ba[ext=m4a]/"
              "bv*[ext=mp4]+ba[ext=m4a]/b[ext=mp4]/bv*+ba/b")


class DownloadError(Exception):
    pass


def looks_like_url(text: str) -> bool:
    t = text.strip().lower()
    return t.startswith(("http://", "https://", "www.", "youtube.com", "youtu.be", "m.youtube.com"))


def normalize_url(text: str) -> str:
    t = text.strip()
    if not t.lower().startswith(("http://", "https://")):
        t = "https://" + t
    return t


def download(url: str, mode: str, out_dir, progress: Callable[[float, str], None],
             on_title: Optional[Callable[[str], None]] = None) -> List[Path]:
    """mode is 'mp4' or 'mp3'. progress(fraction, status_text)."""
    import yt_dlp

    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    state = {"parts_done": 0, "current": None, "title_sent": False}
    parts_expected = 2 if mode == "mp4" else 1
    dl_share = 0.9 if mode == "mp4" else 0.85

    def hook(d):
        info = d.get("info_dict") or {}
        if on_title and not state["title_sent"] and info.get("title"):
            state["title_sent"] = True
            on_title(info["title"])
        if d["status"] == "downloading":
            fn = d.get("filename")
            if state["current"] not in (None, fn):
                state["parts_done"] += 1
            state["current"] = fn
            total = d.get("total_bytes") or d.get("total_bytes_estimate") or 0
            frac = (d.get("downloaded_bytes", 0) / total) if total else 0
            part = min(state["parts_done"], parts_expected - 1)
            overall = (part + frac) / parts_expected * dl_share
            speed = d.get("speed")
            txt = f"Downloading… {int(overall * 100)}%"
            if speed:
                txt += f"  ·  {speed / 1_048_576:.1f} MB/s"
            progress(overall, txt)

    def pp_hook(d):
        if d["status"] == "started":
            name = d.get("postprocessor", "")
            label = "Converting to MP3…" if "ExtractAudio" in name else "Finishing up…"
            progress(max(dl_share, 0.9), label)

    opts = {
        "outtmpl": str(out_dir / "%(title).150B.%(ext)s"),
        "windowsfilenames": True,
        "noplaylist": True,
        "quiet": True,
        "no_warnings": True,
        "noprogress": True,
        "progress_hooks": [hook],
        "postprocessor_hooks": [pp_hook],
        "ffmpeg_location": engine.ffmpeg_exe(),
        "overwrites": False,
    }
    # YouTube needs a JavaScript runtime; use Node if Deno isn't installed.
    if not shutil.which("deno") and shutil.which("node"):
        opts["js_runtimes"] = {"node": {}}

    if mode == "mp4":
        opts.update(format=MP4_FORMAT, merge_output_format="mp4")
    elif mode == "mp3":
        opts.update(
            format="bestaudio/best",
            writethumbnail=True,
            postprocessors=[
                {"key": "FFmpegExtractAudio", "preferredcodec": "mp3", "preferredquality": "0"},
                {"key": "FFmpegMetadata"},
                {"key": "EmbedThumbnail"},
            ],
        )
    else:
        raise DownloadError(f"Unknown download type {mode}")

    try:
        with yt_dlp.YoutubeDL(opts) as ydl:
            info = ydl.extract_info(normalize_url(url), download=True)
    except yt_dlp.utils.DownloadError as e:
        msg = str(e).replace("ERROR: ", "")
        if "[youtube]" in msg and ":" in msg:
            msg = msg.split(":", 2)[-1].strip()
        raise DownloadError(msg) from None

    if info is None:
        raise DownloadError("Nothing was downloaded")
    if "entries" in info:  # shouldn't happen with noplaylist, but be safe
        info = next((e for e in info["entries"] if e), info)
    outs = [Path(r["filepath"]) for r in info.get("requested_downloads", []) if r.get("filepath")]
    if mode == "mp3":
        outs = [p.with_suffix(".mp3") if p.suffix.lower() != ".mp3" else p for p in outs]
    progress(1.0, "Done")
    return outs
