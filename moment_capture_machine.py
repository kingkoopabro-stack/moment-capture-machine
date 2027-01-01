#!/usr/bin/env python3
"""Moment Capture Machine - a dead-simple screen recorder for Windows.

A little contraption from Rare Candy Reserve: hit the big red button,
drag to pick the spot on your screen (or grab the full screen), and get
an MP4 you can play anywhere. Video only, no audio, no fuss.

Capture/encoding is done by ffmpeg (gdigrab) running as a subprocess;
the packaged build bundles ffmpeg.exe inside the .exe.
"""

import os
import shutil
import subprocess
import sys
import tempfile
from datetime import datetime

from PySide6.QtCore import Qt, QRect, QTimer, QUrl, Signal
from PySide6.QtGui import (
    QColor,
    QDesktopServices,
    QFont,
    QGuiApplication,
    QPainter,
    QPen,
    QPixmap,
)
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from logo_data import LOGO_PNG_B64

import base64

APP_NAME = "Moment Capture Machine"

# Quality presets: (ffmpeg x264 preset, crf, optional extra video filter)
QUALITY_PRESETS = {
    "High - best quality": ("veryfast", "17", None),
    "Balanced": ("veryfast", "23", None),
    "Small - easy upload": ("fast", "30", "scale='min(1280,iw)':-2"),
}

WDA_EXCLUDEFROMCAPTURE = 0x00000011


def exclude_from_capture(widget):
    """Best effort: keep this window out of screen captures (Win10 2004+)."""
    if sys.platform != "win32":
        return
    try:
        import ctypes

        ctypes.windll.user32.SetWindowDisplayAffinity(
            int(widget.winId()), WDA_EXCLUDEFROMCAPTURE
        )
    except Exception:
        pass


def find_ffmpeg():
    """Locate ffmpeg.exe: bundled copy first, then next to the app, then PATH."""
    candidates = []
    if getattr(sys, "frozen", False):
        meipass = getattr(sys, "_MEIPASS", None)
        if meipass:
            candidates.append(os.path.join(meipass, "ffmpeg.exe"))
        candidates.append(os.path.join(os.path.dirname(sys.executable), "ffmpeg.exe"))
    here = os.path.dirname(os.path.abspath(__file__))
    candidates.append(os.path.join(here, "ffmpeg.exe"))
    on_path = shutil.which("ffmpeg")
    if on_path:
        candidates.append(on_path)
    for candidate in candidates:
        if candidate and os.path.isfile(candidate):
            return candidate
    return None


def even_at_least(value, minimum=16):
    """Snap a dimension down to an even number (H.264/yuv420p needs even)."""
    value = int(value) - (int(value) % 2)
    return max(value, minimum)


def format_clock(total_seconds):
    total_seconds = int(total_seconds)
    return "%02d:%02d" % (total_seconds // 60, total_seconds % 60)


def format_size(num_bytes):
    size = float(num_bytes)
    for unit in ("B", "KB", "MB", "GB"):
        if size < 1024 or unit == "GB":
            return "%.1f %s" % (size, unit)
        size /= 1024.0
    return "%.1f GB" % size


class RegionSelector(QWidget):
    """Translucent full-screen overlay: drag to pick the recording region."""

    selected = Signal(QRect)  # logical global coordinates
    cancelled = Signal()

    def __init__(self, screen):
        super().__init__(None)
        self.setWindowFlags(
            Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool
        )
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setGeometry(screen.geometry())
        self.setCursor(Qt.CrossCursor)
        self._start = None
        self._current = None

        self._toolbar = QWidget(self)
        self._toolbar.setObjectName("selectorToolbar")
        bar = QHBoxLayout(self._toolbar)
        bar.setContentsMargins(12, 8, 12, 8)
        hint = QLabel("Drag to select the spot to record")
        hint.setObjectName("selectorHint")
        bar.addWidget(hint)
        self._full_btn = QPushButton("Full Screen")
        self._full_btn.setObjectName("selectorButton")
        self._full_btn.clicked.connect(self._choose_full_screen)
        bar.addWidget(self._full_btn)
        self._cancel_btn = QPushButton("Cancel")
        self._cancel_btn.setObjectName("selectorButton")
        self._cancel_btn.clicked.connect(self._cancel)
        bar.addWidget(self._cancel_btn)
        self._toolbar.adjustSize()

    def showEvent(self, event):
        super().showEvent(event)
        exclude_from_capture(self)
        tb = self._toolbar
        tb.move((self.width() - tb.width()) // 2, 16)
        tb.raise_()

    def _selection_rect(self):
        if self._start is None or self._current is None:
            return None
        return QRect(self._start, self._current).normalized()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.fillRect(self.rect(), QColor(6, 6, 14, 138))
        sel = self._selection_rect()
        if sel is not None and sel.width() > 2 and sel.height() > 2:
            painter.setCompositionMode(QPainter.CompositionMode_Clear)
            painter.fillRect(sel, Qt.transparent)
            painter.setCompositionMode(QPainter.CompositionMode_SourceOver)
            painter.fillRect(sel, QColor(255, 255, 255, 18))
            pen = QPen(QColor("#ff4d8d"), 2)
            painter.setPen(pen)
            painter.drawRect(sel.adjusted(0, 0, -1, -1))
            label = "%d x %d" % (sel.width(), sel.height())
            font = QFont("Segoe UI", 11, QFont.Bold)
            painter.setFont(font)
            metrics = painter.fontMetrics()
            text_w = metrics.horizontalAdvance(label) + 16
            text_h = metrics.height() + 10
            ty = sel.top() - text_h - 6
            if ty < 4:
                ty = sel.top() + 6
            tx = max(4, sel.left())
            painter.fillRect(tx, ty, text_w, text_h, QColor(10, 10, 18, 220))
            painter.setPen(QColor("#ffd23f"))
            painter.drawText(tx + 8, ty + metrics.ascent() + 5, label)
        painter.end()

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            self._start = event.position().toPoint()
            self._current = self._start
            self.update()

    def mouseMoveEvent(self, event):
        if self._start is not None:
            self._current = event.position().toPoint()
            self.update()

    def mouseReleaseEvent(self, event):
        if event.button() != Qt.LeftButton or self._start is None:
            return
        sel = self._selection_rect()
        self._start = None
        self._current = None
        if sel is not None and sel.width() >= 32 and sel.height() >= 32:
            global_rect = QRect(sel.topLeft() + self.geometry().topLeft(), sel.size())
            self.selected.emit(global_rect)
        else:
            self.cancelled.emit()

    def keyPressEvent(self, event):
        if event.key() == Qt.Key_Escape:
            self._cancel()
        else:
            super().keyPressEvent(event)

    def _choose_full_screen(self):
        self.selected.emit(self.geometry())

    def _cancel(self):
        self.cancelled.emit()


class StopBar(QWidget):
    """Small always-on-top bar shown while recording, with the STOP button."""

    stop_clicked = Signal()

    def __init__(self):
        super().__init__(None)
        self.setWindowFlags(
            Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool
        )
        self.setObjectName("stopBar")
        layout = QHBoxLayout(self)
        layout.setContentsMargins(14, 8, 10, 8)
        self._label = QLabel("\u25cf REC 00:00")
        self._label.setObjectName("recLabel")
        layout.addWidget(self._label)
        stop_btn = QPushButton("\u25a0 STOP")
        stop_btn.setObjectName("stopButton")
        stop_btn.clicked.connect(self.stop_clicked.emit)
        layout.addWidget(stop_btn)
        self._drag_offset = None

    def showEvent(self, event):
        super().showEvent(event)
        exclude_from_capture(self)

    def set_elapsed(self, seconds):
        self._label.setText("\u25cf REC %s" % format_clock(seconds))

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            self._drag_offset = (
                event.globalPosition().toPoint() - self.frameGeometry().topLeft()
            )

    def mouseMoveEvent(self, event):
        if self._drag_offset is not None and event.buttons() & Qt.LeftButton:
            self.move(event.globalPosition().toPoint() - self._drag_offset)

    def mouseReleaseEvent(self, event):
        self._drag_offset = None


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle(APP_NAME)
        self.setFixedWidth(430)

        self._ffmpeg = find_ffmpeg()
        self._proc = None
        self._clip_path = None
        self._record_seconds = 0
        self._selector = None
        self._pending_rect = None

        self._timer = QTimer(self)
        self._timer.setInterval(250)
        self._timer.timeout.connect(self._on_timer)

        self._stop_bar = StopBar()
        self._stop_bar.stop_clicked.connect(self._stop_recording)

        central = QWidget(self)
        central.setObjectName("panel")
        self.setCentralWidget(central)
        root = QVBoxLayout(central)
        root.setContentsMargins(22, 18, 22, 18)
        root.setSpacing(12)

        # --- Logo plate ---
        logo_label = QLabel()
        logo_label.setAlignment(Qt.AlignCenter)
        pixmap = QPixmap()
        pixmap.loadFromData(base64.b64decode(LOGO_PNG_B64))
        if not pixmap.isNull():
            logo_label.setPixmap(
                pixmap.scaledToWidth(360, Qt.SmoothTransformation)
            )
        else:
            logo_label.setText("RARE CANDY RESERVE")
        root.addWidget(logo_label)

        # --- Device name ---
        title = QLabel("Moment Capture\nMachine")
        title.setObjectName("deviceTitle")
        title.setAlignment(Qt.AlignCenter)
        title_font = QFont("Arial Black", 21)
        title_font.setLetterSpacing(QFont.PercentageSpacing, 104)
        title.setFont(title_font)
        root.addWidget(title)

        # --- Status plate ---
        self._status = QLabel("READY - pick your settings, then hit RECORD")
        self._status.setObjectName("statusPlate")
        self._status.setAlignment(Qt.AlignCenter)
        self._status.setWordWrap(True)
        root.addWidget(self._status)

        # --- Settings (tiny on purpose) ---
        settings = QHBoxLayout()
        settings.addWidget(QLabel("Quality"))
        self._quality = QComboBox()
        self._quality.addItems(list(QUALITY_PRESETS.keys()))
        self._quality.setCurrentIndex(1)  # Balanced
        settings.addWidget(self._quality, 1)
        settings.addWidget(QLabel("FPS"))
        self._fps = QComboBox()
        self._fps.addItems(["30", "60"])
        settings.addWidget(self._fps)
        root.addLayout(settings)

        # --- Big red record button ---
        self._record_btn = QPushButton("\u25cf  RECORD")
        self._record_btn.setObjectName("recordButton")
        self._record_btn.clicked.connect(self._on_record_clicked)
        root.addWidget(self._record_btn)

        # --- Preview / save row ---
        row = QHBoxLayout()
        self._play_btn = QPushButton("\u25b6  Play")
        self._play_btn.setObjectName("sideButton")
        self._play_btn.setEnabled(False)
        self._play_btn.clicked.connect(self._on_play_clicked)
        row.addWidget(self._play_btn)
        self._save_btn = QPushButton("Save As...")
        self._save_btn.setObjectName("sideButton")
        self._save_btn.setEnabled(False)
        self._save_btn.clicked.connect(self._on_save_clicked)
        row.addWidget(self._save_btn)
        root.addLayout(row)

        footer = QLabel("Video only - saves as MP4 (H.264), plays anywhere")
        footer.setObjectName("footerLabel")
        footer.setAlignment(Qt.AlignCenter)
        root.addWidget(footer)

        if self._ffmpeg is None:
            self._record_btn.setEnabled(False)
            self._status.setText(
                "ffmpeg was not found, so recording is disabled. "
                "The packaged MomentCaptureMachine.exe bundles it inside."
            )

    # ------------------------------------------------------------- flow
    def _on_record_clicked(self):
        if self._ffmpeg is None or self._proc is not None:
            return
        # A fresh recording replaces the previous unsaved temp clip.
        if self._clip_path and os.path.isfile(self._clip_path):
            try:
                os.remove(self._clip_path)
            except OSError:
                pass
        self._clip_path = None
        self._play_btn.setEnabled(False)
        self._save_btn.setEnabled(False)
        self._status.setText("Drag on the screen to pick your spot...")
        self.hide()

        screen = QGuiApplication.primaryScreen()
        self._selector = RegionSelector(screen)
        self._selector.selected.connect(self._on_region_selected)
        self._selector.cancelled.connect(self._on_selection_cancelled)
        self._selector.show()
        self._selector.raise_()
        self._selector.activateWindow()

    def _on_selection_cancelled(self):
        if self._selector is not None:
            self._selector.close()
            self._selector = None
        self._status.setText("READY - pick your settings, then hit RECORD")
        self.show()

    def _on_region_selected(self, logical_rect):
        if self._selector is not None:
            self._selector.close()
            self._selector = None
        self._pending_rect = logical_rect
        # Brief pause so the overlay is fully gone before the first frame.
        QTimer.singleShot(200, self._begin_recording)

    def _begin_recording(self):
        rect = self._pending_rect
        self._pending_rect = None
        if rect is None:
            self.show()
            return

        screen = QGuiApplication.primaryScreen()
        geo = screen.geometry()
        dpr = screen.devicePixelRatio()
        x = round((rect.x() - geo.x()) * dpr)
        y = round((rect.y() - geo.y()) * dpr)
        w = even_at_least(round(rect.width() * dpr))
        h = even_at_least(round(rect.height() * dpr))

        quality_name = self._quality.currentText()
        preset, crf, extra_filter = QUALITY_PRESETS[quality_name]
        fps = self._fps.currentText()

        stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        out_path = os.path.join(
            tempfile.gettempdir(), "moment_capture_%s.mp4" % stamp
        )
        log_path = os.path.join(
            tempfile.gettempdir(), "moment_capture_ffmpeg.log"
        )

        cmd = [
            self._ffmpeg,
            "-y",
            "-f", "gdigrab",
            "-framerate", fps,
            "-offset_x", str(x),
            "-offset_y", str(y),
            "-video_size", "%dx%d" % (w, h),
            "-i", "desktop",
            "-an",
            "-c:v", "libx264",
            "-preset", preset,
            "-crf", crf,
            "-pix_fmt", "yuv420p",
            "-movflags", "+faststart",
        ]
        if extra_filter:
            cmd += ["-vf", extra_filter]
        cmd.append(out_path)

        creationflags = 0
        if sys.platform == "win32":
            creationflags = subprocess.CREATE_NO_WINDOW
        try:
            log_file = open(log_path, "wb")
            self._proc = subprocess.Popen(
                cmd,
                stdin=subprocess.PIPE,
                stdout=subprocess.DEVNULL,
                stderr=log_file,
                creationflags=creationflags,
            )
        except OSError as exc:
            self._status.setText("Could not start recording: %s" % exc)
            self.show()
            return

        self._clip_path = out_path
        self._record_seconds = 0
        self._stop_bar.set_elapsed(0)
        bar_geo = screen.geometry()
        self._stop_bar.adjustSize()
        self._stop_bar.move(
            bar_geo.x() + (bar_geo.width() - self._stop_bar.width()) // 2,
            bar_geo.y() + 14,
        )
        self._stop_bar.show()
        self._stop_bar.raise_()
        self._timer.start()

    def _on_timer(self):
        if self._proc is None:
            return
        if self._proc.poll() is not None:
            # ffmpeg ended on its own (error or finished file).
            self._finish_recording()
            return
        self._record_seconds += 0.25
        self._stop_bar.set_elapsed(self._record_seconds)

    def _stop_recording(self):
        self._finish_recording()

    def _finish_recording(self):
        self._timer.stop()
        proc = self._proc
        self._proc = None
        if proc is not None and proc.poll() is None:
            # Ask ffmpeg to stop cleanly so the MP4 index gets written.
            try:
                if proc.stdin:
                    proc.stdin.write(b"q")
                    proc.stdin.flush()
                    proc.stdin.close()
                proc.wait(timeout=15)
            except Exception:
                try:
                    proc.terminate()
                    proc.wait(timeout=5)
                except Exception:
                    try:
                        proc.kill()
                    except Exception:
                        pass
        self._stop_bar.hide()
        self.show()
        self.raise_()
        self.activateWindow()

        clip = self._clip_path
        if clip and os.path.isfile(clip) and os.path.getsize(clip) > 1024:
            size = format_size(os.path.getsize(clip))
            self._status.setText(
                "Clip ready - %s, %s. Hit Play to check it, then Save As."
                % (format_clock(self._record_seconds), size)
            )
            self._play_btn.setEnabled(True)
            self._save_btn.setEnabled(True)
        else:
            self._clip_path = None
            self._play_btn.setEnabled(False)
            self._save_btn.setEnabled(False)
            self._status.setText(
                "That recording did not come out - try again. "
                "(Details: moment_capture_ffmpeg.log in your temp folder.)"
            )

    # ------------------------------------------------------------- actions
    def _on_play_clicked(self):
        if self._clip_path and os.path.isfile(self._clip_path):
            QDesktopServices.openUrl(QUrl.fromLocalFile(self._clip_path))

    def _on_save_clicked(self):
        if not self._clip_path or not os.path.isfile(self._clip_path):
            return
        videos = os.path.join(os.path.expanduser("~"), "Videos")
        start_dir = videos if os.path.isdir(videos) else os.path.expanduser("~")
        default_name = "Moment_%s.mp4" % datetime.now().strftime("%Y-%m-%d_%H%M%S")
        target, _ = QFileDialog.getSaveFileName(
            self,
            "Save your moment",
            os.path.join(start_dir, default_name),
            "MP4 Video (*.mp4)",
        )
        if not target:
            return
        if not target.lower().endswith(".mp4"):
            target += ".mp4"
        try:
            shutil.copyfile(self._clip_path, target)
        except OSError as exc:
            QMessageBox.warning(
                self, APP_NAME, "Could not save there:\n%s" % exc
            )
            return
        self._status.setText("Saved to %s" % target)

    def closeEvent(self, event):
        if self._proc is not None:
            self._finish_recording()
        event.accept()


STYLE = """
QMainWindow { background: #17181f; }
QWidget#panel {
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 #23242f, stop:1 #14151c);
}
QLabel#deviceTitle { color: #ffd23f; }
QLabel#statusPlate {
    background: #0c2b1a;
    color: #7dffb0;
    border: 2px solid #2c5c3e;
    border-radius: 8px;
    padding: 8px;
    font-family: Consolas, monospace;
    font-size: 12px;
}
QLabel#footerLabel { color: #8a8fa3; font-size: 11px; }
QLabel { color: #e8e9f1; font-size: 13px; }
QComboBox {
    background: #2b2d3a;
    color: #f2f2f7;
    border: 2px solid #45475c;
    border-radius: 8px;
    padding: 5px 8px;
    font-size: 13px;
}
QPushButton#recordButton {
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
        stop:0 #ff5a5a, stop:0.5 #e8112d, stop:1 #b30d24);
    color: white;
    font-size: 23px;
    font-weight: bold;
    border: 3px solid #ff8f8f;
    border-radius: 40px;
    min-height: 78px;
}
QPushButton#recordButton:hover { border-color: #ffffff; }
QPushButton#recordButton:disabled { background: #55565f; border-color: #77787f; }
QPushButton#sideButton {
    background: #2b2d3a;
    color: #f2f2f7;
    border: 2px solid #45475c;
    border-radius: 10px;
    padding: 10px;
    font-size: 15px;
    font-weight: bold;
}
QPushButton#sideButton:disabled { color: #6d6f80; border-color: #33343f; }
QWidget#stopBar { background: #14151c; border: 2px solid #e8112d; border-radius: 12px; }
QLabel#recLabel { color: #ff5a5a; font-size: 15px; font-weight: bold; }
QPushButton#stopButton {
    background: #e8112d; color: white; font-weight: bold; font-size: 14px;
    border: none; border-radius: 8px; padding: 7px 16px;
}
QWidget#selectorToolbar { background: rgba(12, 12, 20, 235); border-radius: 10px; }
QLabel#selectorHint { color: #f2f2f7; font-size: 13px; font-weight: bold; }
QPushButton#selectorButton {
    background: #2b2d3a; color: #ffd23f; font-weight: bold; font-size: 13px;
    border: 2px solid #ffd23f; border-radius: 8px; padding: 6px 14px;
}
"""


def main():
    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    app.setStyleSheet(STYLE)
    window = MainWindow()
    window.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
