"""Bipo Converter - a desktop file converter (PySide6)."""
from __future__ import annotations

import ctypes
import os
import subprocess
import sys
import traceback
from pathlib import Path

from PySide6.QtCore import (QEasingCurve, QObject, QPropertyAnimation, QRectF, QRunnable, QSize, Qt,
                            QThreadPool, Signal)
from PySide6.QtGui import (QAction, QColor, QFont, QFontMetrics, QIcon, QLinearGradient, QPainter,
                           QPainterPath, QPen, QPixmap)
from PySide6.QtWidgets import (QApplication, QButtonGroup, QComboBox, QFileDialog, QFrame,
                               QGraphicsDropShadowEffect, QHBoxLayout, QLabel, QLineEdit, QMainWindow, QMenu,
                               QProgressBar, QPushButton, QScrollArea, QSizePolicy, QStackedWidget,
                               QVBoxLayout, QWidget)

import engine
import ytdl

HERE = Path(__file__).resolve().parent
ASSETS = HERE / "assets"

# ---------------------------------------------------------------- palette
BG = "#0D0E1A"
PANEL = "#151628"
CARD = "#1B1D33"
CARD_HOVER = "#212440"
BORDER = "#2A2D4A"
TEXT = "#EEEDFB"
MUTED = "#8D90B4"
ACCENT_A = "#7C5CFF"
ACCENT_B = "#FF5CA8"
GOOD = "#3DDC97"
BAD = "#FF6070"
WARN = "#FFB547"

CATEGORY_COLORS = {
    "image": "#3DDC97",
    "pdf": "#FF5C6C",
    "document": "#4C9AFF",
    "data": "#2BD4C9",
    "video": "#FFAA33",
    "audio": "#C46BFF",
    "other": "#6B6F8F",
    "unknown": "#6B6F8F",
}

# order used for the "convert all to" menu
POPULAR = ["jpg", "png", "pdf", "webp", "gif", "mp4", "mp3", "wav", "docx", "txt", "md", "xlsx", "csv",
           "json", "bmp", "tiff", "ico", "mov", "mkv", "webm", "avi", "m4a", "flac", "ogg", "opus"]


def human_size(n: int) -> str:
    for unit in ("B", "KB", "MB", "GB"):
        if n < 1024 or unit == "GB":
            return f"{n:.0f} {unit}" if unit == "B" else f"{n:.1f} {unit}"
        n /= 1024
    return f"{n} B"


def rgba(hex_color: str, alpha: float) -> str:
    c = QColor(hex_color)
    return f"rgba({c.red()},{c.green()},{c.blue()},{int(alpha * 255)})"


# ---------------------------------------------------------------- stylesheet
def stylesheet() -> str:
    chevron = (ASSETS / "chevron.svg").as_posix()
    return f"""
    * {{ font-family: 'Segoe UI Variable Text', 'Segoe UI', sans-serif; color: {TEXT}; }}
    QMainWindow, #root {{ background: {BG}; }}
    QToolTip {{ background: {CARD}; color: {TEXT}; border: 1px solid {BORDER}; padding: 6px; border-radius: 6px; }}

    #title {{ font-size: 22px; font-weight: 700; }}
    #subtitle {{ color: {MUTED}; font-size: 13px; }}
    #sectionLabel {{ color: {MUTED}; font-size: 12px; font-weight: 600; letter-spacing: 1px; }}
    #muted {{ color: {MUTED}; font-size: 12px; }}

    QScrollArea {{ background: transparent; border: none; }}
    QScrollArea > QWidget > QWidget {{ background: transparent; }}
    QScrollBar:vertical {{ background: transparent; width: 10px; margin: 4px 2px; }}
    QScrollBar::handle:vertical {{ background: {BORDER}; border-radius: 3px; min-height: 30px; }}
    QScrollBar::handle:vertical:hover {{ background: #3B3F66; }}
    QScrollBar::add-line, QScrollBar::sub-line, QScrollBar::add-page, QScrollBar::sub-page {{ height: 0; background: none; }}

    #fileCard {{ background: {CARD}; border: 1px solid {BORDER}; border-radius: 14px; }}
    #fileCard:hover {{ background: {CARD_HOVER}; border-color: #383C62; }}
    #fileName {{ font-size: 14px; font-weight: 600; }}
    #fileMeta {{ color: {MUTED}; font-size: 12px; }}
    #fileNote {{ color: {WARN}; font-size: 11px; }}
    #arrow {{ color: {MUTED}; font-size: 18px; }}

    QComboBox {{
        background: {PANEL}; border: 1px solid {BORDER}; border-radius: 9px;
        padding: 7px 30px 7px 12px; font-size: 13px; font-weight: 600; min-width: 128px;
    }}
    QComboBox:hover {{ border-color: {ACCENT_A}; }}
    QComboBox:disabled {{ color: {MUTED}; }}
    QComboBox::drop-down {{ border: none; width: 26px; }}
    QComboBox::down-arrow {{ image: url({chevron}); width: 12px; height: 12px; }}
    QComboBox QAbstractItemView {{
        background: {CARD}; border: 1px solid {BORDER}; border-radius: 8px; padding: 4px;
        selection-background-color: {rgba(ACCENT_A, 0.35)}; outline: none;
    }}
    QComboBox QAbstractItemView::item {{ padding: 6px 10px; min-height: 22px; border-radius: 6px; }}

    QProgressBar {{ background: {PANEL}; border: none; border-radius: 4px; height: 8px; }}
    QProgressBar::chunk {{
        border-radius: 4px;
        background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 {ACCENT_A}, stop:1 {ACCENT_B});
    }}

    QPushButton {{
        background: {PANEL}; border: 1px solid {BORDER}; border-radius: 10px;
        padding: 9px 16px; font-size: 13px; font-weight: 600;
    }}
    QPushButton:hover {{ background: {CARD_HOVER}; border-color: #3D4170; }}
    QPushButton:pressed {{ background: {BORDER}; }}
    QPushButton:disabled {{ color: {MUTED}; }}
    QPushButton::menu-indicator {{ image: none; width: 0; }}

    #primary {{
        border: none; color: white; font-size: 14px; padding: 12px 26px; border-radius: 12px;
        background: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 {ACCENT_A}, stop:1 {ACCENT_B});
    }}
    #primary:hover {{
        background: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 #8D71FF, stop:1 #FF74B6);
    }}
    #primary:disabled {{ background: #2A2C48; color: #6E7196; }}

    #ghost {{ background: transparent; border: none; color: {MUTED}; padding: 6px 10px; }}
    #ghost:hover {{ color: {TEXT}; background: {rgba('#FFFFFF', 0.05)}; }}
    #removeBtn {{
        background: transparent; border: none; color: {MUTED}; font-size: 14px;
        padding: 0; min-width: 28px; max-width: 28px; min-height: 28px; max-height: 28px; border-radius: 14px;
    }}
    #removeBtn:hover {{ background: {rgba(BAD, 0.18)}; color: {BAD}; }}
    #openBtn {{ padding: 5px 12px; font-size: 12px; border-radius: 8px; }}

    #bottomBar {{ background: {PANEL}; border: 1px solid {BORDER}; border-radius: 16px; }}
    #linkBar {{ background: {PANEL}; border: 1px solid {BORDER}; border-radius: 14px; }}
    #linkBar QLineEdit {{
        background: transparent; border: none; font-size: 14px; padding: 6px 4px;
        selection-background-color: {rgba(ACCENT_A, 0.5)};
    }}
    #segL, #segR {{
        background: transparent; border: 1px solid {BORDER}; padding: 7px 14px; font-size: 12px;
        color: {MUTED};
    }}
    #segL {{ border-radius: 0; border-top-left-radius: 9px; border-bottom-left-radius: 9px; }}
    #segR {{ border-radius: 0; border-top-right-radius: 9px; border-bottom-right-radius: 9px; }}
    #segL:checked, #segR:checked {{ background: {rgba(ACCENT_A, 0.28)}; border-color: {ACCENT_A}; color: {TEXT}; }}
    #segL:hover:!checked, #segR:hover:!checked {{ color: {TEXT}; }}
    #chip {{
        background: {PANEL}; border: 1px solid {BORDER}; border-radius: 11px;
        padding: 4px 10px; font-size: 12px; color: {MUTED};
    }}
    QMenu {{ background: {CARD}; border: 1px solid {BORDER}; border-radius: 8px; padding: 4px; }}
    QMenu::item {{ padding: 7px 18px; border-radius: 6px; }}
    QMenu::item:selected {{ background: {rgba(ACCENT_A, 0.35)}; }}
    """


# ---------------------------------------------------------------- painted pieces
def make_logo_pixmap(size: int) -> QPixmap:
    pm = QPixmap(size, size)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    g = QLinearGradient(0, 0, size, size)
    g.setColorAt(0, QColor(ACCENT_A))
    g.setColorAt(1, QColor(ACCENT_B))
    path = QPainterPath()
    path.addRoundedRect(QRectF(0, 0, size, size), size * 0.28, size * 0.28)
    p.fillPath(path, g)
    # two swap arrows
    pen = QPen(QColor("white"), size * 0.085, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin)
    p.setPen(pen)
    s = size
    p.drawLine(int(s * .27), int(s * .38), int(s * .70), int(s * .38))
    p.drawLine(int(s * .58), int(s * .26), int(s * .70), int(s * .38))
    p.drawLine(int(s * .58), int(s * .50), int(s * .70), int(s * .38))
    p.drawLine(int(s * .73), int(s * .62), int(s * .30), int(s * .62))
    p.drawLine(int(s * .42), int(s * .50), int(s * .30), int(s * .62))
    p.drawLine(int(s * .42), int(s * .74), int(s * .30), int(s * .62))
    p.end()
    return pm


def app_icon() -> QIcon:
    icon = QIcon()
    for s in (16, 24, 32, 48, 64, 128, 256):
        icon.addPixmap(make_logo_pixmap(s))
    return icon


class Badge(QLabel):
    """Rounded colored square with the file's format text."""

    def __init__(self, text: str, color: str, size: int = 48):
        super().__init__()
        self._text = text.upper()[:4]
        self._color = QColor(color)
        self.setFixedSize(size, size)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        bg = QColor(self._color)
        bg.setAlphaF(0.16)
        path = QPainterPath()
        path.addRoundedRect(r, 12, 12)
        p.fillPath(path, bg)
        border = QColor(self._color)
        border.setAlphaF(0.45)
        p.setPen(QPen(border, 1))
        p.drawPath(path)
        f = QFont(self.font())
        f.setBold(True)
        f.setPixelSize(13 if len(self._text) <= 3 else 11)
        p.setFont(f)
        p.setPen(self._color)
        p.drawText(r, Qt.AlignCenter, self._text)
        p.end()


class DropZone(QFrame):
    browse = Signal()

    def __init__(self):
        super().__init__()
        self._active = False
        self._compact = False
        self.setCursor(Qt.PointingHandCursor)
        lay = QVBoxLayout(self)
        lay.setAlignment(Qt.AlignCenter)
        lay.setSpacing(8)

        self.icon = QLabel()
        self.icon.setAlignment(Qt.AlignCenter)
        self.icon.setPixmap(self._upload_icon(56))
        self.title = QLabel("Drag & drop files here")
        self.title.setAlignment(Qt.AlignCenter)
        self.title.setStyleSheet("font-size: 18px; font-weight: 700;")
        self.sub = QLabel("or <a href='#' style='color:#B9A8FF; text-decoration:none; font-weight:600;'>"
                          "browse your computer</a> — add as many as you like")
        self.sub.setAlignment(Qt.AlignCenter)
        self.sub.setObjectName("subtitle")
        self.sub.linkActivated.connect(lambda _: self.browse.emit())

        chips = QHBoxLayout()
        chips.setSpacing(6)
        chips.setAlignment(Qt.AlignCenter)
        self.chip_widgets = []
        for name, cat in (("Images", "image"), ("PDF", "pdf"), ("Word & Text", "document"),
                          ("CSV · Excel · JSON", "data"), ("Video", "video"), ("Audio", "audio")):
            c = QLabel(f"<span style='color:{CATEGORY_COLORS[cat]}'>●</span>&nbsp; {name}")
            c.setObjectName("chip")
            chips.addWidget(c)
            self.chip_widgets.append(c)

        lay.addWidget(self.icon)
        lay.addWidget(self.title)
        lay.addWidget(self.sub)
        lay.addSpacing(8)
        lay.addLayout(chips)

    def _upload_icon(self, size: int) -> QPixmap:
        pm = QPixmap(size, size)
        pm.fill(Qt.transparent)
        p = QPainter(pm)
        p.setRenderHint(QPainter.Antialiasing)
        bg = QColor(ACCENT_A)
        bg.setAlphaF(0.16)
        p.setBrush(bg)
        p.setPen(Qt.NoPen)
        p.drawEllipse(0, 0, size, size)
        pen = QPen(QColor("#B9A8FF"), size * 0.06, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin)
        p.setPen(pen)
        s = size
        p.drawLine(int(s * .5), int(s * .30), int(s * .5), int(s * .62))
        p.drawLine(int(s * .37), int(s * .43), int(s * .5), int(s * .30))
        p.drawLine(int(s * .63), int(s * .43), int(s * .5), int(s * .30))
        p.drawLine(int(s * .32), int(s * .70), int(s * .68), int(s * .70))
        p.end()
        return pm

    def set_active(self, on: bool):
        self._active = on
        self.update()

    def set_compact(self, on: bool):
        self._compact = on
        self.icon.setPixmap(self._upload_icon(36 if on else 56))
        self.title.setText("Drop more files here" if on else "Drag & drop files here")
        self.title.setStyleSheet(f"font-size: {15 if on else 18}px; font-weight: 700;")
        for c in self.chip_widgets:
            c.setVisible(not on)
        self.setFixedHeight(130 if on else 300)

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton:
            self.browse.emit()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(self.rect()).adjusted(1.5, 1.5, -1.5, -1.5)
        path = QPainterPath()
        path.addRoundedRect(r, 18, 18)
        g = QLinearGradient(r.topLeft(), r.bottomRight())
        a = QColor(ACCENT_A)
        b = QColor(ACCENT_B)
        a.setAlphaF(0.16 if self._active else 0.07)
        b.setAlphaF(0.12 if self._active else 0.04)
        g.setColorAt(0, a)
        g.setColorAt(1, b)
        p.fillPath(path, g)
        pen_color = QColor(ACCENT_A if self._active else "#3A3E66")
        pen = QPen(pen_color, 2 if self._active else 1.6, Qt.DashLine)
        pen.setDashPattern([5, 4])
        p.setPen(pen)
        p.drawPath(path)
        p.end()


# ---------------------------------------------------------------- worker
class JobSignals(QObject):
    progress = Signal(float)
    finished = Signal(list)
    failed = Signal(str)


class ConvertJob(QRunnable):
    def __init__(self, path: Path, key: str, target: str, out_dir):
        super().__init__()
        self.path, self.key, self.target, self.out_dir = path, key, target, out_dir
        self.signals = JobSignals()

    def run(self):
        try:
            outs = engine.convert(self.path, self.key, self.target, self.out_dir,
                                  progress=lambda f: self.signals.progress.emit(float(f)))
            self.signals.finished.emit([str(o) for o in outs])
        except engine.ConversionError as e:
            self.signals.failed.emit(str(e))
        except Exception as e:  # noqa: BLE001
            traceback.print_exc()
            self.signals.failed.emit(f"{type(e).__name__}: {e}")


# ---------------------------------------------------------------- file card
class FileCard(QFrame):
    removed = Signal(object)
    changed = Signal()

    def __init__(self, path: Path):
        super().__init__()
        self.path = path
        self.det = engine.detect(path)
        self.state = "pending"   # pending | running | done | error
        self.outputs: list[str] = []
        self.setObjectName("fileCard")
        self.setFixedHeight(78)

        color = CATEGORY_COLORS.get(self.det.category, CATEGORY_COLORS["unknown"])
        badge_text = self.det.key or (path.suffix[1:] or "?")
        lay = QHBoxLayout(self)
        lay.setContentsMargins(14, 12, 12, 12)
        lay.setSpacing(14)
        lay.addWidget(Badge(badge_text, color))

        info = QVBoxLayout()
        info.setSpacing(2)
        self.name = QLabel()
        self.name.setObjectName("fileName")
        self.name.setToolTip(str(path))
        self.name.setMinimumWidth(80)
        self.name.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        try:
            size = human_size(path.stat().st_size)
        except OSError:
            size = "?"
        dot = f"<span style='color:{color}'>●</span>"
        self.meta = QLabel(f"{dot}&nbsp; Detected: <b style='color:{TEXT}'>{self.det.label}</b> &nbsp;·&nbsp; {size}")
        self.meta.setObjectName("fileMeta")
        info.addStretch()
        info.addWidget(self.name)
        info.addWidget(self.meta)
        if self.det.note:
            note = QLabel("⚠ " + self.det.note)
            note.setObjectName("fileNote")
            info.addWidget(note)
            self.setFixedHeight(92)
        info.addStretch()
        lay.addLayout(info, 1)

        # status area
        self.status = QStackedWidget()
        self.status.setFixedWidth(170)
        self.status.addWidget(QWidget())                       # 0 idle
        prog_w = QWidget()
        pl = QVBoxLayout(prog_w)
        pl.setContentsMargins(0, 0, 0, 0)
        pl.setSpacing(4)
        self.prog = QProgressBar()
        self.prog.setRange(0, 1000)
        self.prog.setTextVisible(False)
        self.prog.setFixedHeight(8)
        self.prog_label = QLabel("Converting…")
        self.prog_label.setObjectName("muted")
        pl.addStretch()
        pl.addWidget(self.prog_label)
        pl.addWidget(self.prog)
        pl.addStretch()
        self.status.addWidget(prog_w)                          # 1 running
        done_w = QWidget()
        dl = QHBoxLayout(done_w)
        dl.setContentsMargins(0, 0, 0, 0)
        ok = QLabel(f"<span style='color:{GOOD}; font-weight:700;'>✓ Done</span>")
        self.open_btn = QPushButton("Show")
        self.open_btn.setObjectName("openBtn")
        self.open_btn.setCursor(Qt.PointingHandCursor)
        self.open_btn.clicked.connect(self.reveal)
        dl.addWidget(ok)
        dl.addStretch()
        dl.addWidget(self.open_btn)
        self.status.addWidget(done_w)                          # 2 done
        self.err = QLabel()
        self.err.setWordWrap(True)
        self.err.setStyleSheet(f"color:{BAD}; font-size:12px;")
        self.status.addWidget(self.err)                        # 3 error

        arrow = QLabel("→")
        arrow.setObjectName("arrow")
        self.combo = QComboBox()
        self.combo.setCursor(Qt.PointingHandCursor)
        self.combo.setMinimumWidth(150)
        if self.det.targets:
            for t in self.det.targets:
                audio_only = self.det.category == "video" and engine.FORMATS[t][1] == "audio"
                self.combo.addItem(f"{t.upper()}  ♪ audio" if audio_only else t.upper(), t)
                self.combo.setItemData(self.combo.count() - 1, engine.FORMATS[t][0], Qt.ToolTipRole)
            self.combo.currentIndexChanged.connect(self._on_target_changed)
        else:
            self.combo.addItem("Not supported")
            self.combo.setEnabled(False)
            self.state = "unsupported"

        self.remove_btn = QPushButton("✕")
        self.remove_btn.setObjectName("removeBtn")
        self.remove_btn.setCursor(Qt.PointingHandCursor)
        self.remove_btn.setToolTip("Remove")
        self.remove_btn.clicked.connect(lambda: self.removed.emit(self))

        lay.addWidget(arrow)
        lay.addWidget(self.combo)
        lay.addSpacing(6)
        lay.addWidget(self.status)
        lay.addWidget(self.remove_btn)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        fm = QFontMetrics(self.name.font())
        self.name.setText(fm.elidedText(self.path.name, Qt.ElideMiddle, max(60, self.name.width())))

    @property
    def target(self):
        return self.combo.currentData()

    def set_target(self, t: str) -> bool:
        if self.state == "running":
            return False
        i = self.combo.findData(t)
        if i >= 0:
            self.combo.setCurrentIndex(i)
            return True
        return False

    def _on_target_changed(self):
        if self.state in ("done", "error"):
            self.state = "pending"
            self.status.setCurrentIndex(0)
        self.changed.emit()

    def start(self, out_dir) -> ConvertJob:
        self.state = "running"
        self.combo.setEnabled(False)
        self.remove_btn.setEnabled(False)
        self.prog.setValue(0)
        self.prog_label.setText("Waiting…")
        self.status.setCurrentIndex(1)
        job = ConvertJob(self.path, self.det.key, self.target, out_dir)
        job.signals.progress.connect(self._on_progress)
        job.signals.finished.connect(self._on_done)
        job.signals.failed.connect(self._on_failed)
        return job

    def _on_progress(self, f: float):
        self.prog_label.setText(f"Converting… {int(f * 100)}%")
        self.prog.setValue(int(f * 1000))

    def _on_done(self, outs: list):
        self.state = "done"
        self.outputs = outs
        self.combo.setEnabled(True)
        self.remove_btn.setEnabled(True)
        self.status.setCurrentIndex(2)
        self.open_btn.setToolTip("\n".join(outs))
        self.changed.emit()

    def _on_failed(self, msg: str):
        self.state = "error"
        self.combo.setEnabled(True)
        self.remove_btn.setEnabled(True)
        short = msg if len(msg) < 60 else msg[:57] + "…"
        self.err.setText("✕ " + short)
        self.err.setToolTip(msg)
        self.status.setCurrentIndex(3)
        self.changed.emit()

    def reveal(self):
        reveal_in_explorer(self.outputs)


def reveal_in_explorer(outputs):
    if not outputs:
        return
    target = os.path.normpath(outputs[0])
    if sys.platform == "win32":
        subprocess.Popen(["explorer", "/select,", target])
    else:
        subprocess.Popen(["xdg-open", os.path.dirname(target)])


# ---------------------------------------------------------------- link downloads
YT_RED = "#FF4E45"


class DownloadSignals(QObject):
    progress = Signal(float, str)
    title = Signal(str)
    finished = Signal(list)
    failed = Signal(str)


class DownloadJob(QRunnable):
    def __init__(self, url: str, mode: str, out_dir: Path):
        super().__init__()
        self.url, self.mode, self.out_dir = url, mode, out_dir
        self.signals = DownloadSignals()

    def run(self):
        try:
            outs = ytdl.download(self.url, self.mode, self.out_dir,
                                 progress=lambda f, t: self.signals.progress.emit(float(f), t),
                                 on_title=self.signals.title.emit)
            self.signals.finished.emit([str(o) for o in outs])
        except ytdl.DownloadError as e:
            self.signals.failed.emit(str(e))
        except Exception as e:  # noqa: BLE001
            traceback.print_exc()
            self.signals.failed.emit(f"{type(e).__name__}: {e}")


class _NoTargets:
    targets: list = []


class DownloadCard(QFrame):
    """A card for a link being downloaded (starts immediately)."""
    removed = Signal(object)
    changed = Signal()

    def __init__(self, url: str, mode: str):
        super().__init__()
        self.url, self.mode = url, mode
        self.det = _NoTargets()
        self.state = "running"
        self.outputs: list[str] = []
        self.setObjectName("fileCard")
        self.setFixedHeight(78)

        lay = QHBoxLayout(self)
        lay.setContentsMargins(14, 12, 12, 12)
        lay.setSpacing(14)
        lay.addWidget(Badge("YT", YT_RED))

        info = QVBoxLayout()
        info.setSpacing(2)
        self.name = QLabel()
        self.name.setObjectName("fileName")
        self.name.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self.name.setToolTip(url)
        self._title = url
        kind = "MP4 video" if mode == "mp4" else "MP3 audio"
        self.meta = QLabel(f"<span style='color:{YT_RED}'>●</span>&nbsp; Link download &nbsp;→&nbsp; "
                           f"<b style='color:{TEXT}'>{kind}</b>")
        self.meta.setObjectName("fileMeta")
        info.addStretch()
        info.addWidget(self.name)
        info.addWidget(self.meta)
        info.addStretch()
        lay.addLayout(info, 1)

        self.status = QStackedWidget()
        self.status.setFixedWidth(250)
        prog_w = QWidget()
        pl = QVBoxLayout(prog_w)
        pl.setContentsMargins(0, 0, 0, 0)
        pl.setSpacing(4)
        self.prog = QProgressBar()
        self.prog.setRange(0, 1000)
        self.prog.setTextVisible(False)
        self.prog.setFixedHeight(8)
        self.prog_label = QLabel("Fetching video info…")
        self.prog_label.setObjectName("muted")
        pl.addStretch()
        pl.addWidget(self.prog_label)
        pl.addWidget(self.prog)
        pl.addStretch()
        self.status.addWidget(prog_w)                      # 0 running
        done_w = QWidget()
        dl = QHBoxLayout(done_w)
        dl.setContentsMargins(0, 0, 0, 0)
        ok = QLabel(f"<span style='color:{GOOD}; font-weight:700;'>✓ Downloaded</span>")
        open_btn = QPushButton("Show")
        open_btn.setObjectName("openBtn")
        open_btn.setCursor(Qt.PointingHandCursor)
        open_btn.clicked.connect(lambda: reveal_in_explorer(self.outputs))
        dl.addWidget(ok)
        dl.addStretch()
        dl.addWidget(open_btn)
        self.status.addWidget(done_w)                      # 1 done
        err_w = QWidget()
        el = QHBoxLayout(err_w)
        el.setContentsMargins(0, 0, 0, 0)
        self.err = QLabel()
        self.err.setWordWrap(True)
        self.err.setStyleSheet(f"color:{BAD}; font-size:12px;")
        retry = QPushButton("Retry")
        retry.setObjectName("openBtn")
        retry.setCursor(Qt.PointingHandCursor)
        retry.clicked.connect(self._retry)
        el.addWidget(self.err, 1)
        el.addWidget(retry)
        self.status.addWidget(err_w)                       # 2 error
        lay.addWidget(self.status)

        self.remove_btn = QPushButton("✕")
        self.remove_btn.setObjectName("removeBtn")
        self.remove_btn.setCursor(Qt.PointingHandCursor)
        self.remove_btn.setToolTip("Remove from list")
        self.remove_btn.setEnabled(False)
        self.remove_btn.clicked.connect(lambda: self.removed.emit(self))
        lay.addWidget(self.remove_btn)
        self.out_dir = None

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._elide()

    def _elide(self):
        fm = QFontMetrics(self.name.font())
        self.name.setText(fm.elidedText(self._title, Qt.ElideRight, max(60, self.name.width())))

    def set_target(self, _t):
        return False

    def start(self, out_dir: Path) -> DownloadJob:
        self.out_dir = out_dir
        self.state = "running"
        self.remove_btn.setEnabled(False)
        self.prog.setValue(0)
        self.prog_label.setText("Fetching video info…")
        self.status.setCurrentIndex(0)
        job = DownloadJob(self.url, self.mode, out_dir)
        job.signals.progress.connect(self._on_progress)
        job.signals.title.connect(self._on_title)
        job.signals.finished.connect(self._on_done)
        job.signals.failed.connect(self._on_failed)
        return job

    def _retry(self):
        QThreadPool.globalInstance().start(self.start(self.out_dir))
        self.changed.emit()

    def _on_title(self, t: str):
        self._title = t
        self.name.setToolTip(f"{t}\n{self.url}")
        self._elide()

    def _on_progress(self, f: float, text: str):
        self.prog.setValue(int(f * 1000))
        self.prog_label.setText(text)

    def _on_done(self, outs: list):
        self.state = "done"
        self.outputs = outs
        self.remove_btn.setEnabled(True)
        self.status.setCurrentIndex(1)
        self.changed.emit()

    def _on_failed(self, msg: str):
        self.state = "error"
        self.remove_btn.setEnabled(True)
        short = msg if len(msg) < 70 else msg[:67] + "…"
        self.err.setText("✕ " + short)
        self.err.setToolTip(msg)
        self.status.setCurrentIndex(2)
        self.changed.emit()


# ---------------------------------------------------------------- main window
class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Bipo Converter")
        self.setWindowIcon(app_icon())
        self.resize(1040, 760)
        self.setMinimumSize(820, 600)
        self.setAcceptDrops(True)
        self.cards: list[FileCard] = []
        self.out_dir: Path | None = None
        self.pool = QThreadPool.globalInstance()
        self.pool.setMaxThreadCount(max(2, min(4, (os.cpu_count() or 2) // 2)))

        root = QWidget()
        root.setObjectName("root")
        self.setCentralWidget(root)
        outer = QVBoxLayout(root)
        outer.setContentsMargins(28, 22, 28, 22)
        outer.setSpacing(16)

        # header
        header = QHBoxLayout()
        header.setSpacing(14)
        logo = QLabel()
        logo.setPixmap(make_logo_pixmap(46))
        titles = QVBoxLayout()
        titles.setSpacing(0)
        t = QLabel("Bipo Converter")
        t.setObjectName("title")
        s = QLabel("Drop files in, pick a format, done.")
        s.setObjectName("subtitle")
        titles.addWidget(t)
        titles.addWidget(s)
        header.addWidget(logo)
        header.addLayout(titles)
        header.addStretch()
        self.add_btn = QPushButton("＋  Add files")
        self.add_btn.setCursor(Qt.PointingHandCursor)
        self.add_btn.clicked.connect(self.browse)
        header.addWidget(self.add_btn)
        outer.addLayout(header)

        # link bar (YouTube -> MP4 / MP3)
        link = QFrame()
        link.setObjectName("linkBar")
        ll = QHBoxLayout(link)
        ll.setContentsMargins(14, 8, 8, 8)
        ll.setSpacing(10)
        yt = QLabel()
        yt.setPixmap(self._yt_icon(26))
        self.url_edit = QLineEdit()
        self.url_edit.setPlaceholderText("Paste a YouTube link to download it as MP4 or MP3…")
        self.url_edit.setClearButtonEnabled(True)
        self.url_edit.returnPressed.connect(self.start_download)
        self.seg_group = QButtonGroup(self)
        seg = QHBoxLayout()
        seg.setSpacing(0)
        for i, (label, mode) in enumerate((("MP4  Video", "mp4"), ("MP3  Audio", "mp3"))):
            b = QPushButton(label)
            b.setObjectName("segL" if i == 0 else "segR")
            b.setCheckable(True)
            b.setCursor(Qt.PointingHandCursor)
            b.setProperty("mode", mode)
            self.seg_group.addButton(b)
            seg.addWidget(b)
            if i == 0:
                b.setChecked(True)
        self.dl_btn = QPushButton("Download")
        self.dl_btn.setObjectName("primary")
        self.dl_btn.setStyleSheet("padding: 8px 20px; font-size: 13px; border-radius: 10px;")
        self.dl_btn.setCursor(Qt.PointingHandCursor)
        self.dl_btn.clicked.connect(self.start_download)
        ll.addWidget(yt)
        ll.addWidget(self.url_edit, 1)
        ll.addLayout(seg)
        ll.addWidget(self.dl_btn)
        outer.addWidget(link)

        # drop zone
        self.drop = DropZone()
        self.drop.browse.connect(self.browse)
        self.drop.set_compact(False)
        outer.addWidget(self.drop)

        # list header
        lh = QHBoxLayout()
        self.list_label = QLabel("FILES")
        self.list_label.setObjectName("sectionLabel")
        lh.addWidget(self.list_label)
        lh.addStretch()
        self.clear_btn = QPushButton("Clear all")
        self.clear_btn.setObjectName("ghost")
        self.clear_btn.setCursor(Qt.PointingHandCursor)
        self.clear_btn.clicked.connect(self.clear_all)
        lh.addWidget(self.clear_btn)
        self.list_header = QWidget()
        self.list_header.setLayout(lh)
        lh.setContentsMargins(4, 0, 0, 0)
        outer.addWidget(self.list_header)

        # list
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        holder = QWidget()
        self.list_layout = QVBoxLayout(holder)
        self.list_layout.setContentsMargins(0, 0, 6, 0)
        self.list_layout.setSpacing(10)
        self.list_layout.addStretch()
        self.scroll.setWidget(holder)
        outer.addWidget(self.scroll, 1)

        # bottom bar
        bar = QFrame()
        bar.setObjectName("bottomBar")
        bar.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Fixed)
        shadow = QGraphicsDropShadowEffect(blurRadius=40, xOffset=0, yOffset=10)
        shadow.setColor(QColor(0, 0, 0, 120))
        bar.setGraphicsEffect(shadow)
        bl = QHBoxLayout(bar)
        bl.setContentsMargins(18, 14, 14, 14)
        bl.setSpacing(12)

        col1 = QVBoxLayout()
        col1.setSpacing(4)
        l1 = QLabel("CONVERT ALL TO")
        l1.setObjectName("sectionLabel")
        self.all_combo = QComboBox()
        self.all_combo.setCursor(Qt.PointingHandCursor)
        self.all_combo.activated.connect(self.apply_all)
        col1.addWidget(l1)
        col1.addWidget(self.all_combo)
        bl.addLayout(col1)
        bl.addSpacing(8)

        col2 = QVBoxLayout()
        col2.setSpacing(4)
        l2 = QLabel("SAVE TO")
        l2.setObjectName("sectionLabel")
        self.out_btn = QPushButton()
        self.out_btn.setCursor(Qt.PointingHandCursor)
        self.out_btn.setMinimumWidth(240)
        self.out_btn.setStyleSheet("text-align: left;")
        menu = QMenu(self)
        a1 = QAction("Same folder as each original", self)
        a1.triggered.connect(lambda: self.set_out_dir(None))
        a2 = QAction("Choose a folder…", self)
        a2.triggered.connect(self.choose_out_dir)
        menu.addAction(a1)
        menu.addAction(a2)
        self.out_btn.setMenu(menu)
        col2.addWidget(l2)
        col2.addWidget(self.out_btn)
        bl.addLayout(col2)
        bl.addStretch()

        self.summary = QLabel()
        self.summary.setObjectName("muted")
        self.summary.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        bl.addWidget(self.summary)

        self.convert_btn = QPushButton("Convert")
        self.convert_btn.setObjectName("primary")
        self.convert_btn.setCursor(Qt.PointingHandCursor)
        self.convert_btn.setMinimumWidth(170)
        self.convert_btn.clicked.connect(self.convert_all)
        bl.addWidget(self.convert_btn)
        outer.addWidget(bar)

        self.set_out_dir(None)
        self.refresh()

    # ---- drag & drop
    def dragEnterEvent(self, e):
        if e.mimeData().hasUrls():
            e.acceptProposedAction()
            self.drop.set_active(True)

    def dragLeaveEvent(self, e):
        self.drop.set_active(False)

    def dropEvent(self, e):
        self.drop.set_active(False)
        paths = [Path(u.toLocalFile()) for u in e.mimeData().urls() if u.isLocalFile()]
        self.add_paths(paths)

    # ---- link downloads
    @staticmethod
    def _yt_icon(size: int) -> QPixmap:
        pm = QPixmap(size, size)
        pm.fill(Qt.transparent)
        p = QPainter(pm)
        p.setRenderHint(QPainter.Antialiasing)
        h = size * 0.72
        path = QPainterPath()
        path.addRoundedRect(QRectF(0, (size - h) / 2, size, h), size * 0.22, size * 0.22)
        p.fillPath(path, QColor(YT_RED))
        tri = QPainterPath()
        cx, cy = size * 0.52, size / 2
        tri.moveTo(cx - size * 0.13, cy - size * 0.16)
        tri.lineTo(cx + size * 0.17, cy)
        tri.lineTo(cx - size * 0.13, cy + size * 0.16)
        tri.closeSubpath()
        p.fillPath(tri, QColor("white"))
        p.end()
        return pm

    def start_download(self):
        text = self.url_edit.text().strip()
        if not text:
            self.url_edit.setFocus()
            return
        if not ytdl.looks_like_url(text):
            self.url_edit.setStyleSheet(f"color: {BAD};")
            self.url_edit.setToolTip("That doesn't look like a link")
            return
        self.url_edit.setStyleSheet("")
        self.url_edit.setToolTip("")
        mode = self.seg_group.checkedButton().property("mode")
        out_dir = self.out_dir or (Path.home() / "Downloads")
        card = DownloadCard(text, mode)
        card.removed.connect(self.remove_card)
        card.changed.connect(self.refresh)
        self.cards.insert(0, card)
        self.list_layout.insertWidget(0, card)
        self._fade_in(card)
        self.pool.start(card.start(out_dir))
        self.url_edit.clear()
        self.refresh()

    # ---- file management
    def browse(self):
        files, _ = QFileDialog.getOpenFileNames(self, "Choose files to convert")
        self.add_paths([Path(f) for f in files])

    def add_paths(self, paths):
        existing = {c.path.resolve() for c in self.cards if isinstance(c, FileCard)}
        expanded = []
        for p in paths:
            if p.is_dir():
                expanded += sorted(x for x in p.rglob("*") if x.is_file())
            elif p.is_file():
                expanded.append(p)
        for p in expanded:
            rp = p.resolve()
            if rp in existing:
                continue
            existing.add(rp)
            card = FileCard(p)
            card.removed.connect(self.remove_card)
            card.changed.connect(self.refresh)
            # if a "convert all" choice is active, apply it to new files
            sel = self.all_combo.currentData()
            if sel:
                card.set_target(sel)
            self.cards.append(card)
            self.list_layout.insertWidget(self.list_layout.count() - 1, card)
            self._fade_in(card)
        self.refresh()

    def _fade_in(self, w):
        anim = QPropertyAnimation(w, b"maximumHeight", w)
        anim.setDuration(220)
        anim.setStartValue(0)
        anim.setEndValue(w.height())
        anim.setEasingCurve(QEasingCurve.OutCubic)
        anim.finished.connect(lambda: w.setMaximumHeight(16777215))
        anim.start()

    def remove_card(self, card: FileCard):
        if card.state == "running":
            return
        self.cards.remove(card)
        card.setParent(None)
        card.deleteLater()
        self.refresh()

    def clear_all(self):
        for c in list(self.cards):
            if c.state != "running":
                self.remove_card(c)

    def set_out_dir(self, d):
        self.out_dir = Path(d) if d else None
        if self.out_dir:
            fm = QFontMetrics(self.out_btn.font())
            self.out_btn.setText("📁  " + fm.elidedText(str(self.out_dir), Qt.ElideMiddle, 210))
            self.out_btn.setToolTip(str(self.out_dir))
        else:
            self.out_btn.setText("📁  Same folder as originals")
            self.out_btn.setToolTip("Converted files are saved next to each original.\n"
                                    "YouTube downloads go to your Downloads folder.")

    def choose_out_dir(self):
        d = QFileDialog.getExistingDirectory(self, "Save converted files to…",
                                             str(self.out_dir or Path.home()))
        if d:
            self.set_out_dir(d)

    def apply_all(self):
        t = self.all_combo.currentData()
        if not t:
            return
        for c in self.cards:
            c.set_target(t)
        self.refresh()

    # ---- state
    def refresh(self):
        has = bool(self.cards)
        self.drop.set_compact(has)
        self.list_header.setVisible(has)
        self.scroll.setVisible(has)
        if not has:
            self.layout_stretch_empty()

        # union of possible targets for "convert all"
        current = self.all_combo.currentData()
        union = set()
        for c in self.cards:
            union.update(c.det.targets)
        ordered = [t for t in POPULAR if t in union] + sorted(union - set(POPULAR))
        self.all_combo.blockSignals(True)
        self.all_combo.clear()
        self.all_combo.addItem("Pick per file", None)
        for t in ordered:
            n = sum(1 for c in self.cards if t in c.det.targets)
            suffix = "" if n == len(self.cards) else f"   ({n} of {len(self.cards)})"
            self.all_combo.addItem(f"{t.upper()}{suffix}", t)
        i = self.all_combo.findData(current)
        self.all_combo.setCurrentIndex(i if i >= 0 else 0)
        self.all_combo.blockSignals(False)
        self.all_combo.setEnabled(bool(ordered))

        files = [c for c in self.cards if isinstance(c, FileCard)]
        ready = [c for c in files if c.state in ("pending", "error")]
        running = [c for c in self.cards if c.state == "running"]
        done = [c for c in self.cards if c.state == "done"]
        unsupported = [c for c in self.cards if c.state == "unsupported"]
        self.list_label.setText(f"FILES  ·  {len(self.cards)}")
        if running:
            self.convert_btn.setText(f"Converting {len(running)}…")
            self.convert_btn.setEnabled(False)
        else:
            self.convert_btn.setText(f"Convert {len(ready)} file{'s' if len(ready) != 1 else ''}" if ready else "Convert")
            self.convert_btn.setEnabled(bool(ready))
        bits = []
        if done:
            bits.append(f"<span style='color:{GOOD}'>{len(done)} done</span>")
        errs = [c for c in self.cards if c.state == "error"]
        if errs:
            bits.append(f"<span style='color:{BAD}'>{len(errs)} failed</span>")
        if unsupported:
            bits.append(f"{len(unsupported)} unsupported")
        self.summary.setText("  ·  ".join(bits))

    def layout_stretch_empty(self):
        self.drop.setFixedHeight(max(260, self.height() - 330))

    def resizeEvent(self, e):
        super().resizeEvent(e)
        if not self.cards:
            self.layout_stretch_empty()

    def convert_all(self):
        for c in self.cards:
            if isinstance(c, FileCard) and c.state in ("pending", "error"):
                job = c.start(self.out_dir)
                self.pool.start(job)
        self.refresh()


# ---------------------------------------------------------------- Windows niceties
def style_title_bar(win: QWidget):
    if sys.platform != "win32":
        return
    try:
        hwnd = int(win.winId())
        dwm = ctypes.windll.dwmapi
        on = ctypes.c_int(1)
        dwm.DwmSetWindowAttribute(hwnd, 20, ctypes.byref(on), ctypes.sizeof(on))  # dark mode
        c = QColor(BG)
        colorref = ctypes.c_int(c.red() | (c.green() << 8) | (c.blue() << 16))
        dwm.DwmSetWindowAttribute(hwnd, 35, ctypes.byref(colorref), ctypes.sizeof(colorref))  # caption
    except Exception:
        pass


def main():
    if sys.platform == "win32":
        try:
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("Bipo.Converter")
        except Exception:
            pass
    app = QApplication(sys.argv)
    app.setApplicationName("Bipo Converter")
    app.setWindowIcon(app_icon())
    app.setStyle("Fusion")
    app.setStyleSheet(stylesheet())
    win = MainWindow()
    style_title_bar(win)
    win.show()
    # files passed on the command line (e.g. dragged onto the shortcut)
    if len(sys.argv) > 1:
        win.add_paths([Path(a) for a in sys.argv[1:]])
    # save an .ico for the desktop shortcut
    ico = ASSETS / "icon.ico"
    if not ico.exists():
        try:
            make_logo_pixmap(256).save(str(ico), "ICO")
        except Exception:
            pass
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
