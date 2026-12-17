import ctypes
import faulthandler
import logging
import math
import os
import socket
import ssl
import subprocess
import sys
import threading
import time
import traceback
import urllib.error
import urllib.parse
import urllib.request
import weakref
from PyQt6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QLabel, QLayout, QFileDialog, QColorDialog,
    QLineEdit, QCheckBox, QPushButton, QApplication, QPlainTextEdit, QStyle, QMainWindow,
    QGraphicsOpacityEffect, QMessageBox, QRadioButton, QScrollArea, QStyleOptionButton, QWidget,
    QAbstractButton
)
from PyQt6.QtCore import (QEventLoop, 
    QObject, QEvent, Qt, QThread, QPoint, QPropertyAnimation,
    QAbstractNativeEventFilter, QTimer, QRect, QRectF, QPointF, pyqtSignal, QUrl
)
from PyQt6.QtGui import QClipboard, QDesktopServices, QColor, QCursor, QFontDatabase, QGuiApplication, QPainter, QPainterPath, QRegion, QImage, QPixmap
from urllib3.connection import HTTPConnection, HTTPSConnection
from urllib3.connectionpool import HTTPConnectionPool, HTTPSConnectionPool

try:
    from .config import APPDATA_DIR, build_clean_subprocess_env
except Exception:
    APPDATA_DIR = None
    build_clean_subprocess_env = None


def _early_text(key, fallback):
    try:
        from .Languages.locales import detect_system_language, get_locale_dict
        return get_locale_dict(detect_system_language()).get(key, fallback)
    except Exception:
        return fallback


def _win32_set_clipboard_text(text):
    if sys.platform != "win32":
        return False
    user32 = ctypes.windll.user32
    kernel32 = ctypes.windll.kernel32
    kernel32.GlobalAlloc.argtypes = [ctypes.c_uint, ctypes.c_size_t]
    kernel32.GlobalAlloc.restype = ctypes.c_void_p
    kernel32.GlobalLock.argtypes = [ctypes.c_void_p]
    kernel32.GlobalLock.restype = ctypes.c_void_p
    kernel32.GlobalUnlock.argtypes = [ctypes.c_void_p]
    kernel32.GlobalFree.argtypes = [ctypes.c_void_p]
    user32.SetClipboardData.argtypes = [ctypes.c_uint, ctypes.c_void_p]
    user32.SetClipboardData.restype = ctypes.c_void_p
    user32.GetClipboardData.argtypes = [ctypes.c_uint]
    user32.GetClipboardData.restype = ctypes.c_void_p

    opened = False
    for _ in range(6):
        if user32.OpenClipboard(None):
            opened = True
            break
        time.sleep(0.02)
    if not opened:
        return False
    try:
        user32.EmptyClipboard()
        encoded = text.encode("utf-16-le") + b"\x00\x00"
        h_mem = kernel32.GlobalAlloc(0x0002, len(encoded))
        if not h_mem:
            return False
        ptr = kernel32.GlobalLock(h_mem)
        if not ptr:
            kernel32.GlobalFree(h_mem)
            return False
        ctypes.memmove(ptr, encoded, len(encoded))
        kernel32.GlobalUnlock(h_mem)
        if not user32.SetClipboardData(13, h_mem):
            kernel32.GlobalFree(h_mem)
            return False
        h_check = user32.GetClipboardData(13)
        if not h_check:
            return False
        p_check = kernel32.GlobalLock(h_check)
        if not p_check:
            return False
        try:
            return ctypes.wstring_at(p_check) == text
        finally:
            kernel32.GlobalUnlock(h_check)
    finally:
        user32.CloseClipboard()


def flush_windows_clipboard():
    if sys.platform != "win32":
        return False
    try:
        app = QApplication.instance()
        cb = app.clipboard() if app is not None else None
        if cb is not None and cb.ownsClipboard():
            txt = cb.text()
            if txt and _win32_set_clipboard_text(txt):
                return True
    except Exception:
        pass
    try:
        ctypes.windll.ole32.OleFlushClipboard()
        return True
    except Exception:
        return False


class ErrorDialog(QDialog):
    def __init__(self, title, text, details, copy_label, close_label, critical=False, parent=None, copied_label=None):
        super().__init__(parent)
        self._error_text = text or ""
        self._error_details = details or ""
        self._copy_label = copy_label
        self._copied_label = copied_label or _early_text("btn_copied", "")
        self.setWindowTitle(title)
        self.setWindowFlags(
            Qt.WindowType.Dialog
            | Qt.WindowType.WindowTitleHint
            | Qt.WindowType.WindowSystemMenuHint
            | Qt.WindowType.WindowMaximizeButtonHint
            | Qt.WindowType.WindowCloseButtonHint
        )
        self.setSizeGripEnabled(True)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(12)

        header = QHBoxLayout()
        header.setSpacing(12)
        pixmap_id = (
            QStyle.StandardPixmap.SP_MessageBoxCritical if critical
            else QStyle.StandardPixmap.SP_MessageBoxWarning
        )
        icon = QLabel()
        icon.setPixmap(self.style().standardIcon(pixmap_id).pixmap(40, 40))
        header.addWidget(icon, 0, Qt.AlignmentFlag.AlignTop)
        report_text = _early_text("crash_report_msg", "")
        message = QLabel(f"{report_text}\n\n{text}" if report_text else text)
        message.setTextFormat(Qt.TextFormat.PlainText)
        message.setWordWrap(True)
        message.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        header.addWidget(message, 1)
        layout.addLayout(header)

        self.details = QPlainTextEdit()
        self.details.setReadOnly(True)
        self.details.setPlainText(details)
        self.details.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
        self.details.setFont(QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont))
        layout.addWidget(self.details, 1)

        buttons = QHBoxLayout()
        self.copy_button = QPushButton(copy_label)
        self.copy_button.setAutoDefault(False)
        self.copy_button.clicked.connect(self._copy_error_details)
        buttons.addWidget(self.copy_button)
        report_button = QPushButton(_early_text("btn_report_github", ""))
        report_button.setAutoDefault(False)
        report_button.clicked.connect(self._report_on_github)
        buttons.addWidget(report_button)
        buttons.addStretch(1)
        quit_button = QPushButton(_early_text("btn_quit_app", ""))
        quit_button.setAutoDefault(False)
        quit_button.clicked.connect(lambda: os._exit(1))
        buttons.addWidget(quit_button)
        close_button = QPushButton(close_label)
        close_button.setDefault(True)
        close_button.setMinimumWidth(110)
        close_button.clicked.connect(self.accept)
        buttons.addWidget(close_button)
        layout.addLayout(buttons)

        self._copy_reset_timer = QTimer(self)
        self._copy_reset_timer.setSingleShot(True)
        self._copy_reset_timer.timeout.connect(lambda: self.copy_button.setText(self._copy_label))

        width, height = 760, 640
        screen = QApplication.primaryScreen()
        if screen is not None:
            area = screen.availableGeometry()
            width = min(width, int(area.width() * 0.9))
            height = min(height, int(area.height() * 0.9))
        self.setMinimumSize(min(480, width), min(360, height))
        self.resize(width, height)

    def _report_on_github(self):
        self._copy_error_details()
        open_issues_page()

    def _copy_error_details(self):
        payload = self.details.toPlainText() or self._error_details or self._error_text
        copied = False
        if sys.platform == "win32":
            try:
                copied = _win32_set_clipboard_text(payload)
            except Exception:
                copied = False
        if not copied:
            try:
                clipboard = QApplication.clipboard()
                if clipboard is not None:
                    clipboard.clear(QClipboard.Mode.Clipboard)
                    clipboard.setText(payload, QClipboard.Mode.Clipboard)
                    QApplication.processEvents()
                    copied = clipboard.text(QClipboard.Mode.Clipboard) == payload
            except Exception:
                copied = False
        if not copied and sys.platform == "darwin":
            try:
                res = subprocess.run(["pbcopy"], input=payload.encode("utf-8"), timeout=3)
                if res.returncode == 0:
                    chk = subprocess.run(["pbpaste"], stdout=subprocess.PIPE, timeout=3)
                    copied = chk.stdout.decode("utf-8", errors="replace") == payload
            except Exception:
                copied = False
        if copied:
            self.copy_button.setText(self._copied_label)
            self._copy_reset_timer.start(2000)


def exception_hook(exctype, value, tb):
    if issubclass(exctype, (KeyboardInterrupt, SystemExit)):
        sys.__excepthook__(exctype, value, tb)
        return

    tb_str = "".join(traceback.format_exception(exctype, value, tb))

    if APPDATA_DIR is not None:
        try:
            os.makedirs(str(APPDATA_DIR), exist_ok=True)
            with open(os.path.join(str(APPDATA_DIR), "crash.log"), "w", encoding="utf-8") as cf:
                cf.write(tb_str)
        except Exception:
            pass

    err_stream = sys.__stderr__ if sys.__stderr__ is not None else sys.stderr
    if err_stream is not None:
        try:
            print("\n" + "=" * 50, file=err_stream)
            print(_early_text("crash_console_title", ""), file=err_stream)
            print("=" * 50, file=err_stream)
            print(tb_str, file=err_stream)
            print("=" * 50, file=err_stream)
        except Exception:
            pass

    try:
        app = QApplication.instance()
        if app:
            ErrorDialog(
                _early_text("fatal_error_title", ""),
                _early_text("fatal_error_msg", ""),
                tb_str,
                _early_text("btn_copy", ""),
                _early_text("btn_close", ""),
                critical=True,
                copied_label=_early_text("btn_copied", ""),
            ).exec()
    except Exception:
        pass

    if not getattr(sys, "frozen", False) and sys.stdin and hasattr(sys.stdin, "isatty") and sys.stdin.isatty():
        try:
            input("\n" + _early_text("crash_press_enter", ""))
        except Exception:
            pass
    os._exit(1)


_runtime_errors = {"dialog_open": False, "shown": set()}
_CRASH_LOG_LIMIT = 256 * 1024


def _append_crash_log(tb_str):
    if APPDATA_DIR is None:
        return ""
    try:
        os.makedirs(str(APPDATA_DIR), exist_ok=True)
        log_path = os.path.join(str(APPDATA_DIR), "crash.log")
        too_big = os.path.isfile(log_path) and os.path.getsize(log_path) > _CRASH_LOG_LIMIT
        with open(log_path, "w" if too_big else "a", encoding="utf-8") as cf:
            cf.write(f"[{time.strftime('%Y-%m-%d %H:%M:%S')}]\n{tb_str}\n")
        return log_path
    except Exception:
        return ""


def report_runtime_error(exc_type, exc_value, exc_traceback, translate):
    if issubclass(exc_type, (KeyboardInterrupt, SystemExit)):
        sys.__excepthook__(exc_type, exc_value, exc_traceback)
        return

    tb_str = "".join(traceback.format_exception(exc_type, exc_value, exc_traceback))
    log_path = _append_crash_log(tb_str)

    err_stream = sys.__stderr__ if sys.__stderr__ is not None else sys.stderr
    if err_stream is not None:
        try:
            print(tb_str, file=err_stream)
        except Exception:
            pass

    signature = (exc_type.__name__, str(exc_value))
    app = QApplication.instance()
    if app is None or QThread.currentThread() != app.thread():
        return
    if _runtime_errors["dialog_open"] or signature in _runtime_errors["shown"]:
        return

    _runtime_errors["shown"].add(signature)
    _runtime_errors["dialog_open"] = True
    try:
        ErrorDialog(
            translate("runtime_error_title"),
            translate("runtime_error_msg").format(log_path),
            tb_str,
            translate("btn_copy"),
            translate("btn_close"),
            copied_label=translate("btn_copied"),
        ).exec()
    except Exception:
        pass
    finally:
        _runtime_errors["dialog_open"] = False


def inherit_main_window_style(dialog):
    if dialog.parentWidget() is not None or (dialog.styleSheet() and not dialog.property("tcdInheritedStyle")):
        return
    for window in QApplication.topLevelWidgets():
        if isinstance(window, QMainWindow) and window.styleSheet():
            if dialog.styleSheet() != window.styleSheet():
                dialog.setProperty("tcdInheritedStyle", True)
                dialog.setStyleSheet(window.styleSheet())
            return
    if dialog.property("tcdInheritedStyle"):
        dialog.setStyleSheet("")


def _resolve_target_screen(widget):
    try:
        parent = widget.parentWidget() if widget is not None else None
        if parent is not None and parent.window() is not None and parent.window().isVisible():
            scr = parent.window().screen()
            if scr is not None:
                return scr
        if widget is not None:
            scr = widget.screen()
            if scr is not None:
                return scr
        scr = QGuiApplication.screenAt(QCursor.pos())
        if scr is not None:
            return scr
        return QApplication.primaryScreen()
    except Exception:
        return QApplication.primaryScreen()


def _window_frame_overhead(widget):
    if widget is None:
        return (16, 44) if sys.platform == "win32" else (12, 36)
    try:
        if bool(widget.windowFlags() & Qt.WindowType.FramelessWindowHint):
            return (0, 0)
        if widget.isVisible():
            fg = widget.frameGeometry()
            w, h = widget.width(), widget.height()
            if w > 0 and h > 0 and fg.width() >= w and fg.height() >= h:
                fw = fg.width() - w
                fh = fg.height() - h
                if fw > 0 or fh > 0:
                    return (fw, fh)
    except Exception:
        pass
    return (16, 44) if sys.platform == "win32" else (12, 36)


def fit_and_center_window(widget, min_margin_x=24, min_margin_y=24, max_margin=48):
    if widget is None:
        return
    try:
        screen = _resolve_target_screen(widget)
        if screen is None:
            return
        avail = screen.availableGeometry()
        if avail.width() <= 0 or avail.height() <= 0:
            return

        frame_w, frame_h = _window_frame_overhead(widget)
        margin_x = min(max_margin, max(min_margin_x, int(avail.width() * 0.04)))
        margin_y = min(max_margin, max(min_margin_y, int(avail.height() * 0.04)))
        max_w = max(300, avail.width() - frame_w - margin_x)
        max_h = max(200, avail.height() - frame_h - margin_y)

        if isinstance(widget, QDialog) and not isinstance(widget, (QFileDialog, QColorDialog)):
            label_cap = max(240, max_w - 72)
            for lbl in widget.findChildren(QLabel):
                try:
                    txt = lbl.text()
                    if txt and len(txt) > 36 and not lbl.wordWrap():
                        lbl.setWordWrap(True)
                    if txt and lbl.maximumWidth() > label_cap:
                        lbl.setMaximumWidth(label_cap)
                except Exception:
                    pass
            lay = widget.layout()
            if lay is not None:
                lay.activate()
            sh = widget.sizeHint()
            msh = widget.minimumSizeHint()
            cur_w = widget.width() if widget.width() > 0 else 0
            cur_h = widget.height() if widget.height() > 0 else 0
            want_w = max(cur_w, sh.width(), msh.width())
            want_h = max(cur_h, sh.height(), msh.height())
            if want_w <= 0 or want_h <= 0:
                widget.adjustSize()
                want_w = max(widget.width(), sh.width(), 320)
                want_h = max(widget.height(), sh.height(), 160)
            target_w = min(want_w, max_w)
            target_h = min(want_h, max_h)
            overflows = (
                want_w > max_w
                or want_h > max_h
                or widget.minimumWidth() > max_w
                or widget.minimumHeight() > max_h
            )
            if overflows:
                if lay is not None and lay.sizeConstraint() == QLayout.SizeConstraint.SetFixedSize:
                    lay.setSizeConstraint(QLayout.SizeConstraint.SetDefaultConstraint)
                if widget.minimumWidth() > max_w or widget.minimumHeight() > max_h:
                    widget.setMinimumSize(
                        min(widget.minimumWidth(), max_w),
                        min(widget.minimumHeight(), max_h),
                    )
                if widget.maximumWidth() > max_w or widget.maximumHeight() > max_h:
                    widget.setMaximumSize(
                        min(widget.maximumWidth(), max_w),
                        min(widget.maximumHeight(), max_h),
                    )
                widget.resize(target_w, target_h)
            elif cur_w < target_w or cur_h < target_h:
                if not (
                    widget.minimumWidth() == widget.maximumWidth()
                    and widget.minimumHeight() == widget.maximumHeight()
                ):
                    widget.resize(target_w, target_h)
            _snap_dialog_fractional_dpi(widget, max_w=max_w, max_h=max_h)
            w = min(max(widget.width(), target_w), max_w) + frame_w
            h = min(max(widget.height(), target_h), max_h) + frame_h
        else:
            if widget.layout() is not None:
                widget.layout().activate()
            if widget.width() > max_w or widget.height() > max_h:
                if widget.minimumWidth() > max_w or widget.minimumHeight() > max_h:
                    widget.setMinimumSize(
                        min(widget.minimumWidth(), max_w),
                        min(widget.minimumHeight(), max_h),
                    )
                widget.resize(min(widget.width(), max_w), min(widget.height(), max_h))
            fg = widget.frameGeometry()
            sh = widget.sizeHint()
            if widget.isVisible() and fg.width() > 0 and fg.height() > 0:
                w, h = fg.width(), fg.height()
            else:
                w = max(widget.width(), sh.width()) + frame_w
                h = max(widget.height(), sh.height()) + frame_h

        x = avail.x() + (avail.width() - w) // 2
        y = avail.y() + (avail.height() - h) // 2
        min_x = avail.left()
        max_x = max(min_x, avail.right() - w + 1)
        min_y = avail.top()
        max_y = max(min_y, avail.bottom() - h + 1)
        x = max(min_x, min(x, max_x))
        y = max(min_y, min(y, max_y))
        widget.move(x, y)
    except Exception:
        pass


def center_window_on_screen(widget):
    fit_and_center_window(widget)


_WIN_BG_STATE = {"brush": None, "color": None}


def is_dark_theme_active(widget=None):
    try:
        app = QApplication.instance()
        pal = widget.palette() if widget is not None else (app.palette() if app is not None else None)
        if pal is None:
            return False
        bg = pal.color(pal.ColorRole.Window)
        if not bg.isValid() and app is not None:
            bg = app.palette().color(app.palette().ColorRole.Window)
        return bool(bg.isValid() and bg.lightness() < 128)
    except Exception:
        return False


def apply_win32_dark_backdrop(widget):
    if sys.platform != "win32" or widget is None:
        return
    try:
        hwnd = int(widget.winId())
        if not hwnd:
            return
        app = QApplication.instance()
        bg = app.palette().color(app.palette().ColorRole.Window) if app is not None else None
        if bg is None or not bg.isValid():
            return
        r, g, b = bg.red(), bg.green(), bg.blue()
        is_dark = bg.lightness() < 128
        colorref = (b << 16) | (g << 8) | r
        if _WIN_BG_STATE["color"] != colorref or _WIN_BG_STATE["brush"] is None:
            gdi32 = ctypes.windll.gdi32
            gdi32.CreateSolidBrush.argtypes = [ctypes.c_uint32]
            gdi32.CreateSolidBrush.restype = ctypes.c_void_p
            new_brush = gdi32.CreateSolidBrush(colorref)
            if new_brush:
                old_brush = _WIN_BG_STATE["brush"]
                _WIN_BG_STATE["brush"] = new_brush
                _WIN_BG_STATE["color"] = colorref
                if old_brush:
                    gdi32.DeleteObject.argtypes = [ctypes.c_void_p]
                    gdi32.DeleteObject(old_brush)
        if _WIN_BG_STATE["brush"]:
            user32 = ctypes.windll.user32
            set_class = getattr(user32, "SetClassLongPtrW", user32.SetClassLongW)
            set_class.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_void_p]
            set_class.restype = ctypes.c_void_p
            set_class(hwnd, -10, _WIN_BG_STATE["brush"])
        dwmapi = ctypes.windll.dwmapi
        dwmapi.DwmSetWindowAttribute.argtypes = [ctypes.c_void_p, ctypes.c_uint32, ctypes.c_void_p, ctypes.c_uint32]
        dwmapi.DwmSetWindowAttribute.restype = ctypes.c_long
        val = ctypes.c_int(1 if is_dark else 0)
        hr = dwmapi.DwmSetWindowAttribute(hwnd, 20, ctypes.byref(val), ctypes.sizeof(val))
        if hr != 0:
            dwmapi.DwmSetWindowAttribute(hwnd, 19, ctypes.byref(val), ctypes.sizeof(val))
        if is_dark:
            cap = ctypes.c_uint32(colorref)
            dwmapi.DwmSetWindowAttribute(hwnd, 35, ctypes.byref(cap), ctypes.sizeof(cap))
    except Exception:
        pass


def _set_win32_window_cloaked(widget, cloaked):
    if sys.platform != "win32" or widget is None:
        return False
    try:
        hwnd = int(widget.winId())
        if not hwnd:
            return False
        dwmapi = ctypes.windll.dwmapi
        dwmapi.DwmSetWindowAttribute.argtypes = [ctypes.c_void_p, ctypes.c_uint32, ctypes.c_void_p, ctypes.c_uint32]
        dwmapi.DwmSetWindowAttribute.restype = ctypes.c_long
        val = ctypes.c_int(1 if cloaked else 0)
        return dwmapi.DwmSetWindowAttribute(hwnd, 13, ctypes.byref(val), ctypes.sizeof(val)) == 0
    except Exception:
        return False


class SolidFadeOverlay(QWidget):
    def __init__(self, parent, color):
        super().__init__(parent)
        self._color = QColor(color)
        self._alpha = 0
        self.setAttribute(Qt.WidgetAttribute.WA_OpaquePaintEvent, False)

    def setOpacity(self, value):
        alpha = int(round(max(0.0, min(1.0, float(value))) * 255))
        if alpha != self._alpha:
            self._alpha = alpha
            self.update()

    def paintEvent(self, event):
        if self._alpha <= 0:
            return
        painter = QPainter(self)
        col = QColor(self._color)
        col.setAlpha(self._alpha)
        painter.fillRect(self.rect(), col)
        painter.end()


class PixmapFadeOverlay(QWidget):
    def __init__(self, parent, pixmap):
        super().__init__(parent)
        self._pixmap = pixmap
        self._under = None
        self._opacity = 1.0

    def setUnderlay(self, pixmap):
        self._under = pixmap
        self.setAttribute(Qt.WidgetAttribute.WA_OpaquePaintEvent, True)

    def setOpacity(self, value):
        value = max(0.0, min(1.0, float(value)))
        if abs(value - self._opacity) > 0.002:
            self._opacity = value
            self.update()

    def paintEvent(self, event):
        under = self._under
        if under is None and (self._opacity <= 0.0 or self._pixmap is None or self._pixmap.isNull()):
            return
        painter = QPainter(self)
        if under is not None:
            painter.drawPixmap(0, 0, under)
        painter.setOpacity(self._opacity)
        painter.drawPixmap(0, 0, self._pixmap)
        painter.end()


class _ZoneFadeOverlay(PixmapFadeOverlay):
    def __init__(self, parent, pixmap):
        super().__init__(parent, pixmap)
        self._zones = []

    def set_zones(self, zones):
        self._zones = []
        if self._under is None:
            return
        image = self._under.toImage()
        dpr = self._under.devicePixelRatio()
        for zone in zones:
            x = max(0, int((zone.left() - 6) * dpr))
            y = max(0, int((zone.top() + 4) * dpr))
            self._zones.append((QRect(zone), image.pixelColor(x, y)))

    def paintEvent(self, event):
        if self._under is None or not self._zones:
            super().paintEvent(event)
            return
        progress = 1.0 - self._opacity
        leaving = max(0.0, 1.0 - progress / 0.4)
        entering = max(0.0, min(1.0, (progress - 0.4) / 0.6))
        shift = int(round(14.0 * (1.0 - entering) ** 2))
        outside = QRegion(self.rect())
        for zone, _ in self._zones:
            outside = outside.subtracted(QRegion(zone))
        painter = QPainter(self)
        painter.setClipRegion(outside)
        painter.drawPixmap(0, 0, self._under)
        painter.setOpacity(self._opacity)
        painter.drawPixmap(0, 0, self._pixmap)
        for zone, fill in self._zones:
            painter.setOpacity(1.0)
            painter.setClipRect(zone)
            painter.fillRect(zone, fill)
            if leaving > 0.0:
                painter.setOpacity(leaving)
                painter.drawPixmap(0, 0, self._pixmap)
            if entering > 0.0:
                painter.setOpacity(entering)
                painter.drawPixmap(0, shift, self._under)
        painter.end()


def animations_active():
    eng = _tween_engine
    return bool(eng is not None and eng._tweens)


class Win32IconFilter(QObject):
    def eventFilter(self, obj, event):
        try:
            etype = event.type()
            if (
                etype in (QEvent.Type.WinIdChange, QEvent.Type.Show, QEvent.Type.Polish)
                and isinstance(obj, QWidget)
                and obj.isWindow()
                and obj.testAttribute(Qt.WidgetAttribute.WA_WState_Created)
            ):
                from .config import apply_win32_hwnd_icon
                apply_win32_hwnd_icon(int(obj.winId()))
        except Exception:
            pass
        return False


def install_win32_icon_filter(app):
    if sys.platform != "win32" or app is None:
        return None
    flt = Win32IconFilter(app)
    app.installEventFilter(flt)
    return flt


def preload_dark_window(widget, hide_until_painted=True):
    if widget is None or not is_dark_theme_active(widget):
        return False
    try:
        app = QApplication.instance()
        if app is not None:
            widget.setPalette(app.palette())
        widget.setAutoFillBackground(True)
        widget.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        widget.ensurePolished()
        if widget.layout() is not None:
            widget.layout().activate()
        apply_win32_dark_backdrop(widget)
        if not widget.isVisible() and widget.width() > 0 and widget.height() > 0:
            widget.grab()
        if hide_until_painted and not widget.isVisible():
            if sys.platform == "win32":
                return _set_win32_window_cloaked(widget, True)
            if not sys.platform.startswith("linux"):
                widget.setWindowOpacity(0.0)
                return True
    except Exception:
        pass
    return False


def reveal_preloaded_window(widget):
    if widget is None:
        return
    try:
        widget.repaint()
        if sys.platform == "win32":
            _set_win32_window_cloaked(widget, False)
        elif not sys.platform.startswith("linux") and widget.windowOpacity() < 1.0:
            widget.setWindowOpacity(1.0)
    except Exception:
        pass


def _silence_qmessagebox_system_beep(box):
    if not isinstance(box, QMessageBox):
        return
    try:
        icon = box.icon()
        if icon == QMessageBox.Icon.NoIcon:
            return
        if box.property("_tcdOrigMsgIcon") is None:
            box.setProperty("_tcdOrigMsgIcon", int(icon.value))
        icon_map = {
            QMessageBox.Icon.Information: QStyle.StandardPixmap.SP_MessageBoxInformation,
            QMessageBox.Icon.Warning: QStyle.StandardPixmap.SP_MessageBoxWarning,
            QMessageBox.Icon.Critical: QStyle.StandardPixmap.SP_MessageBoxCritical,
            QMessageBox.Icon.Question: QStyle.StandardPixmap.SP_MessageBoxQuestion,
        }
        sp = icon_map.get(icon)
        if sp is not None:
            pm = box.style().standardIcon(sp).pixmap(36, 36)
            if not pm.isNull():
                box.setIconPixmap(pm)
    except Exception:
        pass


def paths_exist(paths, timeout=0.6):
    import threading
    import time as _time
    paths = list(paths)
    results = [False] * len(paths)

    def probe(idx, path):
        try:
            results[idx] = bool(path) and os.path.exists(path)
        except (OSError, ValueError):
            results[idx] = False

    threads = []
    for idx, path in enumerate(paths):
        if not path:
            continue
        th = threading.Thread(target=probe, args=(idx, path), daemon=True)
        th.start()
        threads.append(th)
    deadline = _time.monotonic() + timeout
    for th in threads:
        th.join(max(0.0, deadline - _time.monotonic()))
    return results


def _restore_minimized_windows():
    for widget in QApplication.topLevelWidgets():
        try:
            if isinstance(widget, QMainWindow) and widget.isMinimized():
                widget.showNormal()
                widget.raise_()
                widget.activateWindow()
        except RuntimeError:
            pass
    modal = QApplication.activeModalWidget()
    if modal is not None:
        try:
            modal.raise_()
            modal.activateWindow()
        except RuntimeError:
            pass


class WinModalBeepFilter(QAbstractNativeEventFilter):
    def __init__(self, play_hey_cb=None):
        super().__init__()
        self._play_hey_cb = play_hey_cb

    def nativeEventFilter(self, eventType, message):
        if sys.platform == "win32" and QApplication.activeModalWidget() is not None:
            try:
                from ctypes import wintypes

                class _WinMsg(ctypes.Structure):
                    _fields_ = [
                        ("hwnd", wintypes.HWND),
                        ("message", wintypes.UINT),
                        ("wParam", wintypes.WPARAM),
                        ("lParam", wintypes.LPARAM),
                        ("time", wintypes.DWORD),
                        ("pt", wintypes.POINT),
                    ]

                addr = int(message)
                if addr:
                    msg = _WinMsg.from_address(addr)
                    if msg.message in (0x001C, 0x0006) and (msg.wParam & 0xFFFF):
                        QTimer.singleShot(0, _restore_minimized_windows)
                    if msg.message == 0x0112 and (msg.wParam & 0xFFF0) == 0xF120:
                        user32 = ctypes.windll.user32
                        if user32.IsIconic(msg.hwnd):
                            user32.ShowWindow(msg.hwnd, 9)
                            modal = QApplication.activeModalWidget()
                            if modal is not None and modal.isVisible():
                                modal.raise_()
                                modal.activateWindow()
                            return True, 0
                    hit_test = msg.lParam & 0xFFFF
                    mouse_msg = (msg.lParam >> 16) & 0xFFFF
                    if msg.message == 0x0020 and hit_test == 0xFFFE and mouse_msg in (0x0201, 0x0204, 0x0207):
                        modal = QApplication.activeModalWidget()
                        if modal is not None:
                            QApplication.alert(modal, 0)
                        return True, 1
            except Exception:
                pass
        return False, 0


def _snap_dialog_fractional_dpi(widget, max_w=None, max_h=None):
    if sys.platform != "win32" or widget is None:
        return
    try:
        dpr = float(widget.devicePixelRatioF() or 1.0)
        if abs(dpr - round(dpr)) < 1e-3:
            return
        w, h = widget.width(), widget.height()
        if w <= 0 or h <= 0:
            return
        nw = ((w + 3) // 4) * 4
        nh = ((h + 3) // 4) * 4
        if max_w is not None and nw > max_w:
            nw = (max_w // 4) * 4 or max_w
        if max_h is not None and nh > max_h:
            nh = (max_h // 4) * 4 or max_h
        if nw != w or nh != h:
            lay = widget.layout()
            if lay is not None and lay.sizeConstraint() == QLayout.SizeConstraint.SetFixedSize:
                lay.setSizeConstraint(QLayout.SizeConstraint.SetNoConstraint)
            if widget.minimumWidth() == widget.maximumWidth() and widget.minimumHeight() == widget.maximumHeight():
                widget.setFixedSize(nw, nh)
            else:
                widget.resize(nw, nh)
    except Exception:
        pass


class DialogTransitionFilter(QObject):
    def __init__(self, parent=None, play_hey_cb=None):
        super().__init__(parent)
        self._play_hey_cb = play_hey_cb

    def _prepare_dialog_before_show(self, obj):
        _silence_qmessagebox_system_beep(obj)
        inherit_main_window_style(obj)
        app = QApplication.instance()
        if app is not None:
            obj.setPalette(app.palette())
            obj.setAutoFillBackground(True)
        if obj.width() <= 0 or obj.height() <= 0:
            obj.adjustSize()
        fit_and_center_window(obj)
        preload_dark_window(obj, hide_until_painted=False)
        apply_win32_dark_backdrop(obj)
        if not _motion_state.get("instant") and not sys.platform.startswith("linux"):
            obj.setWindowOpacity(0.0)

    def eventFilter(self, obj, event):
        etype = event.type()
        if (
            etype == QEvent.Type.Polish
            and isinstance(obj, QDialog)
            and obj.isWindow()
            and not isinstance(obj, (QFileDialog, QColorDialog))
        ):
            self._prepare_dialog_before_show(obj)
        elif etype == QEvent.Type.Show and isinstance(obj, QDialog) and obj.isWindow():
            self._prepare_dialog_before_show(obj)
            def _recenter(w=obj):
                try:
                    if w.isVisible():
                        fit_and_center_window(w)
                        fade_in_window(w)
                except RuntimeError:
                    pass

            QTimer.singleShot(0, _recenter)
            try:
                from .custom_widgets import BouncePushButton
                ref_btn = BouncePushButton._last_clicked_ref
                if ref_btn is not None and (time.monotonic() - BouncePushButton._last_clicked_ts) < 0.4:
                    b = ref_btn()
                    BouncePushButton._last_clicked_ref = None
                    orig_icon = obj.property("_tcdOrigMsgIcon") if isinstance(obj, QMessageBox) else None
                    eff_icon = orig_icon if orig_icon is not None else (int(obj.icon().value) if isinstance(obj, QMessageBox) else None)
                    suppress_shake = (
                        bool(obj.property("tcdNoErrorShake"))
                        or isinstance(obj, (QFileDialog, QColorDialog, OtpInputDialog))
                        or (not isinstance(obj, QMessageBox) and len(obj.findChildren(QPushButton)) > 1)
                        or (
                            isinstance(obj, QMessageBox)
                            and (
                                eff_icon in (
                                    int(QMessageBox.Icon.Question.value),
                                    int(QMessageBox.Icon.Information.value),
                                    int(QMessageBox.Icon.NoIcon.value),
                                )
                                or len(obj.buttons()) > 1
                            )
                        )
                    )
                    if (
                        not suppress_shake
                        and b is not None
                        and b.isVisible()
                        and not getattr(b, "_waiting_state", False)
                        and b.objectName() != "btnWaiting"
                    ):
                        oh_txt = None
                        if b.objectName() == "btnDownload":
                            win = b.window()
                            if win is not None and hasattr(win, "T"):
                                oh_txt = win.T("btn_error_oh")
                        b.play_error_shake(oh_txt)
            except Exception:
                pass
            if (
                self._play_hey_cb is not None
                and not obj.property("tcdNoHeySound")
                and not isinstance(obj, (QFileDialog, QColorDialog))
            ):
                try:
                    self._play_hey_cb(True)
                except TypeError:
                    try:
                        self._play_hey_cb()
                    except Exception:
                        pass
                except Exception:
                    pass
        elif etype == QEvent.Type.Resize and isinstance(obj, QDialog) and obj.isWindow() and obj.isVisible():
            _snap_dialog_fractional_dpi(obj)
        return False


class ComboScrollFilter(QObject):
    def eventFilter(self, obj, event):
        if event.type() == QEvent.Type.Wheel:
            event.ignore()
            return True
        return super().eventFilter(obj, event)


class OtpInputDialog(QDialog):
    def __init__(self, parent, title, message, chk_text, btn_ok_text, btn_cancel_text, saved_key=""):
        super().__init__(parent)
        self.setProperty("tcdNoErrorShake", True)
        self.setWindowTitle(title)
        self.setMinimumWidth(400)
        self.setWindowFlags(self.windowFlags() & ~Qt.WindowType.WindowContextHelpButtonHint)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 20, 20, 20)
        layout.setSpacing(12)

        self.lbl_msg = QLabel(message)
        self.lbl_msg.setWordWrap(True)
        layout.addWidget(self.lbl_msg)

        self.input_key = QLineEdit(self)
        if saved_key:
            self.input_key.setText(saved_key)
        layout.addWidget(self.input_key)

        self.chk_remember = QCheckBox(chk_text)
        self.chk_remember.setCursor(Qt.CursorShape.PointingHandCursor)
        if saved_key:
            self.chk_remember.setChecked(True)
        layout.addWidget(self.chk_remember)

        btn_layout = QHBoxLayout()
        self.btn_ok = QPushButton(btn_ok_text)
        self.btn_ok.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_cancel = QPushButton(btn_cancel_text)
        self.btn_cancel.setCursor(Qt.CursorShape.PointingHandCursor)

        self.btn_ok.clicked.connect(self.accept)
        self.btn_cancel.clicked.connect(self.reject)

        btn_layout.addStretch()
        btn_layout.addWidget(self.btn_ok)
        btn_layout.addWidget(self.btn_cancel)

        layout.addLayout(btn_layout)

    def get_data(self):
        raw = self.input_key.text().strip().strip("\"'").replace(" ", "")
        return raw, self.chk_remember.isChecked()



UI_MAX_MS = 600
_motion_state = {"low": None, "installed": False}


def _remote_session():
    try:
        if sys.platform == "win32":
            import ctypes
            return bool(ctypes.windll.user32.GetSystemMetrics(0x1000))
    except Exception:
        pass
    return bool(os.environ.get("SSH_CONNECTION") or os.environ.get("XRDP_SESSION"))


def detect_low_power():
    return _remote_session()


def _forced(config=None):
    env = os.environ.get("TCD_REDUCE_MOTION", "").strip().lower()
    if env in ("1", "true", "yes", "on"):
        return True
    if env in ("0", "false", "no", "off"):
        return False
    setting = (config or {}).get("reduce_motion", "auto")
    if setting is True or str(setting).lower() in ("true", "1", "on", "yes"):
        return True
    if setting is False or str(setting).lower() in ("false", "0", "off", "no"):
        return False
    return None


def is_low_power(config=None):
    forced = _forced(config)
    if forced is not None:
        return forced
    if _motion_state["low"] is None:
        _motion_state["low"] = detect_low_power()
    return _motion_state["low"]


def frame_interval(normal=16, low=66):
    return low if _motion_state["low"] else normal


class SmoothScrollFilter(QObject):
    def __init__(self, parent=None):
        super().__init__(parent)
        self._states = weakref.WeakKeyDictionary()
        self._win_hi_res = False
        self._last_tick = 0.0
        self._timer = QTimer(self)
        self._timer.setTimerType(Qt.TimerType.PreciseTimer)
        self._timer.timeout.connect(self._tick)
        app = QApplication.instance()
        if app is not None:
            app.aboutToQuit.connect(self._release_win_timer)
        self.destroyed.connect(self._release_win_timer)

    def _set_win_timer(self, enable):
        if sys.platform != "win32":
            return
        if enable and not self._win_hi_res:
            try:
                if ctypes.windll.winmm.timeBeginPeriod(1) == 0:
                    self._win_hi_res = True
            except Exception:
                pass
        elif not enable and self._win_hi_res:
            self._win_hi_res = False
            try:
                ctypes.windll.winmm.timeEndPeriod(1)
            except Exception:
                pass

    def _release_win_timer(self, *_args):
        self._set_win_timer(False)

    def _screen_refresh_hz(self, widget):
        hz = 60.0
        try:
            win = widget.window() if widget is not None else None
            scr = (win.screen() if win is not None else None) or (widget.screen() if widget is not None else None) or QApplication.primaryScreen()
            if scr is not None:
                rate = float(scr.refreshRate() or 0.0)
                if rate >= 50.0:
                    hz = min(240.0, rate)
        except Exception:
            pass
        return hz

    def _stop_if_idle(self):
        if not self._states:
            if self._timer.isActive():
                self._timer.stop()
            self._set_win_timer(False)

    def _tick(self):
        now = time.perf_counter()
        dt = now - self._last_tick if self._last_tick > 0.0 else 0.008
        self._last_tick = now
        if dt > 0.05:
            dt = 0.05
        elif dt < 0.001:
            dt = 0.001
        alpha = 1.0 - math.exp(-18.0 * dt)
        done = []
        for sb, state in list(self._states.items()):
            try:
                cur_sb = sb.value()
                lo, hi = sb.minimum(), sb.maximum()
                if hi <= lo:
                    done.append(sb)
                    continue
                cur_f, target_f = state[0], state[1]
                if abs(cur_sb - round(cur_f)) > 3:
                    done.append(sb)
                    continue
                target_f = max(float(lo), min(float(hi), target_f))
                cur_f += (target_f - cur_f) * alpha
                if abs(target_f - cur_f) < 0.35:
                    final_v = int(round(target_f))
                    if cur_sb != final_v:
                        sb.setValue(final_v)
                    done.append(sb)
                else:
                    state[0] = cur_f
                    state[1] = target_f
                    next_v = int(round(cur_f))
                    if cur_sb != next_v:
                        sb.setValue(next_v)
            except RuntimeError:
                done.append(sb)
        for sb in done:
            self._states.pop(sb, None)
        self._stop_if_idle()

    def eventFilter(self, obj, event):
        if event.type() == QEvent.Type.Wheel and not _motion_state.get("low"):
            if event.modifiers() & Qt.KeyboardModifier.ControlModifier:
                return super().eventFilter(obj, event)
            if event.pixelDelta().isNull() and not event.angleDelta().isNull():
                parent = obj.parent() if hasattr(obj, "parent") else None
                if isinstance(parent, QScrollArea) and obj is parent.viewport():
                    delta_y = event.angleDelta().y()
                    delta_x = event.angleDelta().x()
                    if delta_y != 0:
                        sb = parent.verticalScrollBar()
                        delta = delta_y
                    elif delta_x != 0:
                        sb = parent.horizontalScrollBar()
                        delta = delta_x
                    else:
                        return super().eventFilter(obj, event)
                    if sb and sb.maximum() > sb.minimum():
                        step = -float(delta) * 0.72
                        cur_sb = float(sb.value())
                        prev = self._states.get(sb)
                        if prev is not None and abs(cur_sb - round(prev[0])) <= 3:
                            base_target = prev[1]
                            cur_f = prev[0]
                        else:
                            base_target = cur_sb
                            cur_f = cur_sb
                        target = max(float(sb.minimum()), min(float(sb.maximum()), base_target + step))
                        cancel_tween(sb, "scroll_reveal")
                        self._states[sb] = [cur_f, target]
                        hz = self._screen_refresh_hz(parent)
                        interval = max(4, int(round(1000.0 / hz)))
                        if hz > 75.0:
                            self._set_win_timer(True)
                        if not self._timer.isActive() or self._timer.interval() != interval:
                            self._last_tick = time.perf_counter()
                            self._timer.start(interval)
                        event.accept()
                        return True
        return super().eventFilter(obj, event)


class SmoothSliderFilter(QObject):
    def __init__(self, parent=None):
        super().__init__(parent)
        self._active_ref = None
        self._mouse_down = False
        self._glide_active = False

    def _value_for_pos(self, slider, pos):
        from PyQt6.QtWidgets import QStyleOptionSlider
        opt = QStyleOptionSlider()
        slider.initStyleOption(opt)
        handle_rect = slider.style().subControlRect(
            QStyle.ComplexControl.CC_Slider, opt, QStyle.SubControl.SC_SliderHandle, slider
        )
        groove_rect = slider.style().subControlRect(
            QStyle.ComplexControl.CC_Slider, opt, QStyle.SubControl.SC_SliderGroove, slider
        )
        span = max(1, groove_rect.width() - handle_rect.width())
        rel = pos.x() - groove_rect.x() - handle_rect.width() / 2.0
        ratio = max(0.0, min(1.0, rel / float(span)))
        lo, hi = slider.minimum(), slider.maximum()
        return int(round(lo + (hi - lo) * ratio)), handle_rect

    def eventFilter(self, obj, event):
        etype = event.type()
        active = self._active_ref() if self._active_ref is not None else None
        if active is obj:
            if etype == QEvent.Type.MouseMove and (event.buttons() & Qt.MouseButton.LeftButton):
                if self._glide_active:
                    cancel_tween(obj, "slider_glide")
                    self._glide_active = False
                target, _ = self._value_for_pos(obj, event.position().toPoint())
                obj.setValue(target)
                event.accept()
                return True
            if etype == QEvent.Type.MouseButtonRelease and event.button() == Qt.MouseButton.LeftButton:
                self._mouse_down = False
                if not self._glide_active:
                    self._active_ref = None
                    try:
                        obj.sliderReleased.emit()
                    except RuntimeError:
                        pass
                event.accept()
                return True
        if (
            etype == QEvent.Type.MouseButtonPress
            and not _motion_state.get("low")
            and not _motion_state.get("instant")
        ):
            from PyQt6.QtWidgets import QSlider
            if (
                isinstance(obj, QSlider)
                and obj.orientation() == Qt.Orientation.Horizontal
                and event.button() == Qt.MouseButton.LeftButton
            ):
                pos = event.position().toPoint()
                target, handle_rect = self._value_for_pos(obj, pos)
                if not handle_rect.contains(pos):
                    start = obj.value()
                    self._active_ref = weakref.ref(obj)
                    self._mouse_down = True
                    if target != start:
                        delta = target - start
                        self._glide_active = True

                        def _on_glide_done(sl=obj):
                            self._glide_active = False
                            if not self._mouse_down:
                                if self._active_ref is not None and self._active_ref() is sl:
                                    self._active_ref = None
                                try:
                                    sl.sliderReleased.emit()
                                except RuntimeError:
                                    pass

                        run_tween(
                            obj,
                            "slider_glide",
                            140,
                            _ease_out_cubic,
                            lambda v, s=start, d=delta, sl=obj: sl.setValue(int(round(s + d * v))),
                            on_done=_on_glide_done,
                            widget=obj,
                        )
                    else:
                        self._glide_active = False
                    event.accept()
                    return True
        return super().eventFilter(obj, event)


def _ease_out_cubic(t):
    inv = 1.0 - t
    return 1.0 - inv * inv * inv


def _ease_in_out_sine(t):
    return 0.5 - 0.5 * math.cos(math.pi * t)


def _ease_in_out_quad(t):
    return 2.0 * t * t if t < 0.5 else 1.0 - ((-2.0 * t + 2.0) ** 2) / 2.0


class _HighHzTweenEngine(QObject):
    def __init__(self, parent=None):
        super().__init__(parent)
        self._tweens = {}
        self._win_hi_res = False
        self._timer = QTimer(self)
        self._timer.setTimerType(Qt.TimerType.PreciseTimer)
        self._timer.timeout.connect(self._tick)
        app = QApplication.instance()
        if app is not None:
            app.aboutToQuit.connect(self._release)
        self.destroyed.connect(self._release)

    def _set_win_timer(self, enable):
        if sys.platform != "win32":
            return
        if enable and not self._win_hi_res:
            try:
                if ctypes.windll.winmm.timeBeginPeriod(1) == 0:
                    self._win_hi_res = True
            except Exception:
                pass
        elif not enable and self._win_hi_res:
            self._win_hi_res = False
            try:
                ctypes.windll.winmm.timeEndPeriod(1)
            except Exception:
                pass

    def _release(self, *_args):
        if self._timer.isActive():
            self._timer.stop()
        self._tweens.clear()
        self._set_win_timer(False)

    def _refresh_hz(self, widget):
        if _motion_state.get("low"):
            return 30.0
        hz = 60.0
        try:
            win = widget.window() if widget is not None else None
            scr = (win.screen() if win is not None else None) or (widget.screen() if widget is not None else None) or QApplication.primaryScreen()
            if scr is not None:
                rate = float(scr.refreshRate() or 0.0)
                if rate >= 50.0:
                    hz = min(240.0, rate)
        except Exception:
            pass
        return hz

    def cancel(self, owner, key):
        tid = (id(owner), key)
        self._tweens.pop(tid, None)
        if not self._tweens:
            if self._timer.isActive():
                self._timer.stop()
            self._set_win_timer(False)

    def start(self, owner, key, duration_ms, easing_fn, on_step, on_done=None, widget=None, respect_low_cap=True):
        tid = (id(owner), key)
        self._tweens.pop(tid, None)
        dur = max(1, int(duration_ms))
        if _motion_state.get("instant"):
            dur = 1
        elif respect_low_cap and _motion_state.get("low"):
            dur = max(60, min(140, int(dur * 0.6)))
        if dur <= 1:
            try:
                on_step(1.0)
            except RuntimeError:
                return
            if on_done is not None:
                try:
                    on_done()
                except RuntimeError:
                    pass
            return
        owner_ref = None
        try:
            owner_ref = weakref.ref(owner)
        except TypeError:
            owner_ref = None
        now = time.perf_counter()
        self._tweens[tid] = (owner_ref, now, dur / 1000.0, easing_fn, on_step, on_done)
        hz = self._refresh_hz(widget if widget is not None else owner)
        interval = max(4, int(1000.0 / hz))
        if _motion_state.get("low"):
            self._timer.setTimerType(Qt.TimerType.CoarseTimer)
            self._set_win_timer(False)
        else:
            self._timer.setTimerType(Qt.TimerType.PreciseTimer)
            if hz > 75.0:
                self._set_win_timer(True)
        if not self._timer.isActive() or interval < self._timer.interval():
            self._timer.start(interval)

    def _tick(self):
        now = time.perf_counter()
        finished = []
        for tid, data in list(self._tweens.items()):
            owner_ref, start_t, dur_s, easing_fn, on_step, on_done = data
            if owner_ref is not None and owner_ref() is None:
                finished.append((tid, None))
                continue
            raw_t = (now - start_t) / dur_s if dur_s > 0.0 else 1.0
            if raw_t >= 1.0:
                try:
                    on_step(1.0)
                except RuntimeError:
                    pass
                finished.append((tid, on_done))
            else:
                if raw_t < 0.0:
                    raw_t = 0.0
                try:
                    on_step(easing_fn(raw_t))
                except RuntimeError:
                    finished.append((tid, None))
        for tid, on_done in finished:
            self._tweens.pop(tid, None)
            if on_done is not None:
                try:
                    on_done()
                except RuntimeError:
                    pass
        if not self._tweens:
            if self._timer.isActive():
                self._timer.stop()
            self._set_win_timer(False)


_tween_engine = None


def _get_tween_engine():
    global _tween_engine
    app = QApplication.instance()
    if app is None:
        return None
    if _tween_engine is None:
        _tween_engine = _HighHzTweenEngine(app)
    return _tween_engine


def run_tween(owner, key, duration_ms, easing_fn, on_step, on_done=None, widget=None, respect_low_cap=True):
    eng = _get_tween_engine()
    if eng is None:
        try:
            on_step(1.0)
            if on_done is not None:
                on_done()
        except RuntimeError:
            pass
        return
    eng.start(owner, key, duration_ms, easing_fn, on_step, on_done=on_done, widget=widget, respect_low_cap=respect_low_cap)


def cancel_tween(owner, key):
    if _tween_engine is not None:
        _tween_engine.cancel(owner, key)


_DRAWER_ITEM_MS = 320
_DRAWER_STAGGER_MS = 55
_DRAWER_HEIGHT_SPAN = 0.8
_GLIDE_MS = 420
_GLIDE_DELAY_MS = 150
_REVEAL_MS = 600
_QWIDGETSIZE_MAX = 16777215


def _split_radio_indicator(pix):
    dpr = max(1.0, float(pix.devicePixelRatio()))
    w = pix.width() / dpr
    h = pix.height() / dpr
    cut = min(w, h) / 2.0 - 2.5
    disc = QPainterPath()
    disc.addEllipse(QPointF(w / 2.0, h / 2.0), cut, cut)
    frame = QPainterPath()
    frame.addRect(QRectF(0, 0, w, h))
    parts = []
    for region in (frame.subtracted(disc), disc):
        out = QPixmap(pix.size())
        out.setDevicePixelRatio(dpr)
        out.fill(Qt.GlobalColor.transparent)
        painter = QPainter(out)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setClipPath(region)
        painter.drawPixmap(0, 0, pix)
        painter.end()
        parts.append(out)
    return parts[0], parts[1]


class _PopOverlay(QWidget):
    def __init__(self, parent, bg, pix, zone_center, checked, ring=None):
        super().__init__(parent)
        self._ring = ring
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground, True)
        self._bg = bg
        self._pix = pix
        self._center = zone_center
        self._checked = bool(checked)
        self._p = 0.0

    def setProgress(self, value):
        value = max(0.0, min(1.0, float(value)))
        if value != self._p:
            self._p = value
            self.update()

    def _scale(self):
        p = self._p
        if self._checked:
            c1 = 1.70158
            c3 = c1 + 1.0
            q = p - 1.0
            return 0.7 + 0.3 * (1.0 + c3 * q * q * q + c1 * q * q)
        return 1.0 - 0.16 * math.sin(math.pi * p)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
        painter.drawImage(0, 0, self._bg)
        dpr = max(1.0, float(self._pix.devicePixelRatio()))
        lw = self._pix.width() / dpr
        lh = self._pix.height() / dpr
        if self._ring is not None:
            painter.drawPixmap(QPointF(self._center.x() - lw / 2.0, self._center.y() - lh / 2.0), self._ring)
            p = self._p
            c1 = 1.70158
            q = p - 1.0
            sc = max(0.0, 1.0 + (c1 + 1.0) * q * q * q + c1 * q * q)
            tw = lw * sc
            th = lh * sc
            painter.drawPixmap(QRectF(self._center.x() - tw / 2.0, self._center.y() - th / 2.0, tw, th), self._pix, QRectF(self._pix.rect()))
            painter.end()
            return
        sc = self._scale()
        tw = lw * sc
        th = lh * sc
        painter.drawPixmap(QRectF(self._center.x() - tw / 2.0, self._center.y() - th / 2.0, tw, th), self._pix, QRectF(self._pix.rect()))
        painter.end()


def _ancestor_background(widget, rect):
    dpr = max(1.0, float(widget.devicePixelRatioF()))
    win = widget.window()
    top_left = widget.mapTo(win, rect.topLeft())
    shot = win.grab(QRect(top_left, rect.size())).toImage()
    img = QImage(int(math.ceil(rect.width() * dpr)), int(math.ceil(rect.height() * dpr)), QImage.Format.Format_ARGB32_Premultiplied)
    img.setDevicePixelRatio(dpr)
    last_x = shot.width() - 1
    last_y = shot.height() - 1
    corners = [shot.pixelColor(0, 0), shot.pixelColor(last_x, 0), shot.pixelColor(0, last_y), shot.pixelColor(last_x, last_y)]
    r = sum(c.red() for c in corners) // 4
    g = sum(c.green() for c in corners) // 4
    b = sum(c.blue() for c in corners) // 4
    img.fill(QColor(r, g, b))
    return img


def _render_transparent(widget):
    dpr = max(1.0, float(widget.devicePixelRatioF()))
    img = QImage(int(math.ceil(widget.width() * dpr)), int(math.ceil(widget.height() * dpr)), QImage.Format.Format_ARGB32_Premultiplied)
    img.setDevicePixelRatio(dpr)
    img.fill(0)
    widget.render(img, QPoint(0, 0), QRegion(), QWidget.RenderFlag.DrawChildren)
    return img


def _visible_indicator_rect(widget, rect):
    try:
        img = _render_transparent(widget)
        dpr = max(1.0, float(img.devicePixelRatio()))
        limit = min(img.width(), int((rect.x() + rect.width() + 3) * dpr))
        x0 = y0 = 10 ** 6
        x1 = y1 = -1
        for y in range(img.height()):
            for x in range(limit):
                if (img.pixel(x, y) >> 24) > 10:
                    x0 = min(x0, x)
                    x1 = max(x1, x)
                    y0 = min(y0, y)
                    y1 = max(y1, y)
        if x1 < 0:
            return QRectF(rect), (0, 0, 0, 0), dpr
        return QRectF(x0 / dpr, y0 / dpr, (x1 - x0 + 1) / dpr, (y1 - y0 + 1) / dpr), (x0, y0, x1 - x0 + 1, y1 - y0 + 1), dpr
    except Exception:
        return QRectF(rect), (0, 0, 0, 0), 1.0


def _pop_overlay_alive(widget):
    ov = getattr(widget, "_tcd_pop_overlay", None)
    if ov is None:
        return False
    try:
        return ov.isVisible()
    except RuntimeError:
        return False


def _toggle_pop(widget, checked):
    try:
        if (
            _motion_state.get("instant")
            or _motion_state.get("low")
            or not widget.isVisible()
            or _pop_overlay_alive(widget)
            or (not checked and isinstance(widget, QRadioButton))
            or not widget.isEnabled()
        ):
            return
        win = widget.window()
        if getattr(win, "_is_loading_ui", False):
            return
        opt = QStyleOptionButton()
        opt.initFrom(widget)
        sub = QStyle.SubElement.SE_RadioButtonIndicator if isinstance(widget, QRadioButton) else QStyle.SubElement.SE_CheckBoxIndicator
        rect = widget.style().subElementRect(sub, opt, widget)
        if not rect.isValid() or rect.width() <= 0:
            rect = widget.rect()
        exact, dev, dpr = _visible_indicator_rect(widget, rect)
        if dev[2] <= 0:
            return
        margin = 3
        parent = widget.parentWidget()
        if parent is None:
            return
        ax = int(math.floor(exact.x())) - margin
        ay = int(math.floor(exact.y())) - margin
        aw = int(math.ceil(exact.right())) + margin - ax
        ah = int(math.ceil(exact.bottom())) + margin - ay
        area = QRect(ax, ay, aw, ah)
        bg = _ancestor_background(widget, area)
        src_img = _render_transparent(widget)
        pix = QPixmap.fromImage(src_img.copy(QRect(dev[0], dev[1], dev[2], dev[3])))
        pix.setDevicePixelRatio(dpr)
        center = QPointF(exact.center().x() - ax, exact.center().y() - ay)
        ring = None
        if isinstance(widget, QRadioButton):
            ring, pix = _split_radio_indicator(pix)
        ov = _PopOverlay(parent, bg, pix, center, checked, ring)
        ov.setGeometry(QRect(widget.mapTo(parent, area.topLeft()), area.size()))
        ov.show()
        ov.raise_()
        widget._tcd_pop_overlay = ov

        def _done():
            try:
                ov.hide()
                ov.deleteLater()
                if getattr(widget, "_tcd_pop_overlay", None) is ov:
                    widget._tcd_pop_overlay = None
            except RuntimeError:
                pass

        dur = 190 if checked else 150
        run_tween(widget, "toggle_pop", dur, lambda t: t, ov.setProgress, on_done=_done, widget=widget)
        QTimer.singleShot(dur + 250, _done)
    except RuntimeError:
        pass


class _TogglePopFilter(QObject):
    def __init__(self, parent=None):
        super().__init__(parent)

    def _schedule(self, ctrl):
        ref = weakref.ref(ctrl)

        def _go():
            c = ref()
            if c is None:
                return
            try:
                _toggle_pop(c, True if isinstance(c, QRadioButton) else c.isChecked())
            except RuntimeError:
                pass

        QTimer.singleShot(0, _go)

    def eventFilter(self, obj, event):
        etype = event.type()
        try:
            buddy = getattr(obj, "_tcd_buddy", None)
            if buddy is not None:
                if etype == QEvent.Type.MouseButtonPress and event.button() == Qt.MouseButton.LeftButton and buddy.isEnabled():
                    self._schedule(buddy)
                return False
            if etype == QEvent.Type.MouseButtonRelease:
                if event.button() == Qt.MouseButton.LeftButton and obj.isEnabled() and obj.isDown() and obj.rect().contains(event.position().toPoint()):
                    self._schedule(obj)
            elif etype == QEvent.Type.KeyRelease:
                if event.key() == Qt.Key.Key_Space and not event.isAutoRepeat() and obj.isEnabled() and obj.isDown():
                    self._schedule(obj)
        except RuntimeError:
            pass
        return False


_toggle_pop_filter = None


def install_toggle_pop(root):
    global _toggle_pop_filter
    if _toggle_pop_filter is None:
        _toggle_pop_filter = _TogglePopFilter(QApplication.instance())
    for ctrl in root.findChildren(QCheckBox) + root.findChildren(QRadioButton):
        if ctrl.property("tcdPopInstalled"):
            continue
        ctrl.setProperty("tcdPopInstalled", True)
        ctrl.installEventFilter(_toggle_pop_filter)
        lbl = getattr(ctrl, "_wrapped_label", None)
        if lbl is not None:
            lbl._tcd_buddy = ctrl
            lbl.installEventFilter(_toggle_pop_filter)


def _drawer_free(drawer):
    drawer.setMinimumHeight(0)
    drawer.setMaximumHeight(_QWIDGETSIZE_MAX)


def _drawer_finish(drawer):
    state = getattr(drawer, "_tcd_drawer_state", None)
    drawer._tcd_drawer_state = None
    if not state:
        return
    closing = state["target"] == 0
    for it, parts in state["bases"]:
        try:
            for child, bx, by, _ in parts:
                child.move(bx, by)
            it.setGraphicsEffect(None)
            it.setProperty("tcdKeepVisible", False)
            if closing:
                it.setVisible(False)
        except RuntimeError:
            pass
    try:
        inner = state["inner"]
        if inner is not None:
            inner.setMinimumHeight(0)
            inner.setMaximumHeight(_QWIDGETSIZE_MAX)
        _drawer_free(drawer)
        drawer._tcd_closing = False
        if closing:
            drawer.setVisible(False)
    except RuntimeError:
        pass


def _option_finish(item):
    state = getattr(item, "_tcd_option_state", None)
    item._tcd_option_state = None
    if not state:
        return
    cancel_tween(item, "option_slide")
    try:
        for child, bx, by, _ in state["parts"] or ():
            child.move(bx, by)
        item.setGraphicsEffect(None)
        item.setProperty("tcdKeepVisible", False)
        if state["target"] == 0:
            item.setVisible(False)
    except RuntimeError:
        pass


def _wave_apply(item, parts, progress):
    eased = _ease_in_out_sine(max(0.0, min(1.0, progress)))
    for child, bx, by, start in parts:
        child.move(bx, by + int(round(start * (1.0 - eased))))
    effect = item.graphicsEffect()
    if effect is not None:
        effect.setOpacity(eased)


def animate_option(item, show, delay=0):
    state = getattr(item, "_tcd_option_state", None)
    if _motion_state.get("instant") or _motion_state.get("low"):
        _option_finish(item)
        return
    if state is None:
        if show:
            item.setVisible(True)
        elif not item.isVisible():
            return
        state = {"p": 0.0 if show else 1.0, "parts": None}
        item._tcd_option_state = state
        effect = QGraphicsOpacityEffect(item)
        effect.setOpacity(state["p"])
        item.setGraphicsEffect(effect)
    state["target"] = 1 if show else 0
    item.setProperty("tcdKeepVisible", not show)

    def _begin():
        try:
            if getattr(item, "_tcd_option_state", None) is not state:
                return
            if state["parts"] is None:
                for widget in (item.parentWidget(), item):
                    if widget is not None and widget.layout() is not None:
                        widget.layout().activate()
                state["parts"] = [
                    (child, child.x(), child.y(), -(child.y() + child.height()))
                    for child in item.findChildren(QWidget, options=Qt.FindChildOption.FindDirectChildrenOnly)
                    if child.isVisibleTo(item)
                ]
            start, target = state["p"], state["target"]

            def _step(value):
                try:
                    state["p"] = start + (target - start) * value
                    _wave_apply(item, state["parts"], state["p"])
                except RuntimeError:
                    pass

            _step(0.0)
            run_tween(item, "option_slide", max(1.0, _DRAWER_ITEM_MS * abs(target - start)), lambda t: t, _step, on_done=lambda: _option_finish(item), widget=item, respect_low_cap=False)
        except RuntimeError:
            pass

    if state["parts"] is None:
        QTimer.singleShot(delay, _begin)
    else:
        _begin()


class _GlideOverlay(QWidget):
    def __init__(self, parent, before, after):
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self._before = before
        self._after = after
        self._mix = 0.0
        size = before.deviceIndependentSize().expandedTo(after.deviceIndependentSize())
        self.resize(int(math.ceil(size.width())), int(math.ceil(size.height())))

    def set_mix(self, value):
        self._mix = max(0.0, min(1.0, float(value)))
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.drawPixmap(0, 0, self._before if self._mix < 0.5 else self._after)
        painter.end()


def _widget_shot(widget):
    dpr = max(1.0, float(widget.devicePixelRatioF()))
    shot = QPixmap(widget.size() * dpr)
    shot.setDevicePixelRatio(dpr)
    shot.fill(Qt.GlobalColor.transparent)
    widget.render(shot, QPoint(), QRegion(), QWidget.RenderFlag.DrawChildren)
    return shot


def _glide_finish(item):
    state = getattr(item, "_tcd_glide_state", None)
    item._tcd_glide_state = None
    if not state:
        return
    cancel_tween(item, "item_glide")
    try:
        state["overlay"].hide()
        state["overlay"].deleteLater()
        item.setGraphicsEffect(None)
        _drawer_free(state["inner"])
        _drawer_free(state["drawer"])
    except RuntimeError:
        pass


def glide_item(item, drawer, inner, change, delay=0):
    state = getattr(item, "_tcd_glide_state", None)
    host = drawer.parentWidget()
    if _motion_state.get("instant") or _motion_state.get("low") or host is None or not item.isVisible():
        _glide_finish(item)
        change()
        return
    start_pos = state["overlay"].pos() if state else item.mapTo(host, QPoint(0, 0))
    start_h = drawer.height()
    _glide_finish(item)
    before = _widget_shot(item)
    change()
    grid = inner.layout()
    grid.invalidate()
    inner_h = grid.sizeHint().height()
    inner.setFixedHeight(inner_h)
    outer = drawer.layout()
    outer.invalidate()
    margins = outer.contentsMargins()
    end_h = margins.top() + inner_h + margins.bottom()
    drawer.setFixedHeight(max(start_h, end_h))
    outer.activate()
    grid.activate()
    end_pos = item.mapTo(host, QPoint(0, 0))
    overlay = _GlideOverlay(host, before, _widget_shot(item))
    overlay.move(start_pos)
    overlay.show()
    overlay.raise_()
    effect = QGraphicsOpacityEffect(item)
    effect.setOpacity(0.0)
    item.setGraphicsEffect(effect)
    drawer.setFixedHeight(start_h)
    item._tcd_glide_state = {"overlay": overlay, "drawer": drawer, "inner": inner}
    total = delay + _GLIDE_MS

    def _step(value):
        progress = _ease_in_out_sine(max(0.0, min(1.0, (value * total - delay) / _GLIDE_MS)))
        try:
            overlay.move(
                start_pos.x() + int(round((end_pos.x() - start_pos.x()) * progress)),
                start_pos.y() + int(round((end_pos.y() - start_pos.y()) * progress)),
            )
            overlay.set_mix(progress)
            drawer.setFixedHeight(start_h + int(round((end_h - start_h) * progress)))
        except RuntimeError:
            pass

    run_tween(item, "item_glide", total, lambda t: t, _step, on_done=lambda: _glide_finish(item), widget=item, respect_low_cap=False)
    if end_h > start_h:
        scroll_reveal(drawer)


def scroll_reveal(panel):
    scroll = panel.parentWidget()
    while scroll is not None and not isinstance(scroll, QScrollArea):
        scroll = scroll.parentWidget()
    if scroll is None or _motion_state.get("instant") or _motion_state.get("low"):
        return
    content = scroll.widget()
    bar = scroll.verticalScrollBar()
    start = bar.value()
    last = [start]

    def _step(value):
        try:
            if abs(bar.value() - last[0]) > 3:
                cancel_tween(bar, "scroll_reveal")
                return
            QApplication.sendPostedEvents(None, QEvent.Type.LayoutRequest)
            goal = min(bar.maximum(), panel.mapTo(content, QPoint(0, 0)).y() - 16)
            bar.setValue(start + int(round(max(0, goal - start) * value)))
            last[0] = bar.value()
        except RuntimeError:
            pass

    run_tween(bar, "scroll_reveal", _REVEAL_MS, _ease_in_out_sine, _step, widget=scroll, respect_low_cap=False)


def scroll_to_top(scroll, delay=0):
    bar = scroll.verticalScrollBar()

    def _start():
        try:
            start = bar.value()
            if start <= bar.minimum():
                return
            if _motion_state.get("instant") or _motion_state.get("low"):
                bar.setValue(bar.minimum())
                return
        except RuntimeError:
            return
        last = [start]

        def _step(value):
            try:
                if abs(bar.value() - last[0]) > 3:
                    cancel_tween(bar, "scroll_reveal")
                    return
                bar.setValue(int(round(start + (bar.minimum() - start) * value)))
                last[0] = bar.value()
            except RuntimeError:
                pass

        run_tween(bar, "scroll_reveal", _REVEAL_MS, _ease_in_out_sine, _step, widget=scroll, respect_low_cap=False)

    QTimer.singleShot(delay, _start)


def _drawer_prepare(drawer, items):
    for item in items:
        _option_finish(item)
        _glide_finish(item)
    chain = []
    w = items[0].parentWidget() if items else None
    while w is not None and w is not drawer:
        chain.append(w)
        w = w.parentWidget()
    chain.append(drawer)
    hint = drawer.sizeHint()
    if drawer.height() < hint.height():
        drawer.setGeometry(drawer.x(), drawer.y(), drawer.width(), hint.height())
    for w in chain:
        lay = w.layout()
        if lay is not None:
            lay.invalidate()
    for w in reversed(chain):
        lay = w.layout()
        if lay is not None:
            lay.activate()
            lay.setGeometry(w.rect())
    shown = [it for it in items if it.isVisibleTo(drawer) and it.width() > 0 and it.height() > 0]
    shown.sort(key=lambda it: (it.mapTo(drawer, QPoint(0, 0)).y(), it.mapTo(drawer, QPoint(0, 0)).x()))
    return shown


def _drawer_apply(drawer, state):
    full_h = state["full_h"]
    drawer.setFixedHeight(max(0, int(round(full_h * _ease_in_out_sine(state["q"])))))
    for idx, (item, parts) in enumerate(state["bases"]):
        _wave_apply(item, parts, state["p"][idx])


def _drawer_tween(drawer, state, target):
    cancel_tween(drawer, "drawer_cascade")
    state["target"] = target
    n = max(1, len(state["bases"]))
    q0 = state["q"]
    p0 = list(state["p"])
    plan = []
    total = 1.0
    for idx in range(len(p0)):
        rank = idx if target == 1 else (n - 1 - idx)
        dur = max(1.0, _DRAWER_ITEM_MS * abs(target - p0[idx]))
        delay = rank * _DRAWER_STAGGER_MS
        plan.append((delay, dur))
        total = max(total, delay + dur)
    q_dur = max(1.0, total * _DRAWER_HEIGHT_SPAN * abs(target - q0))
    q_wait = total - q_dur if target == 0 and q0 >= 1.0 else 0.0
    scroll = drawer.parentWidget()
    while scroll is not None and not isinstance(scroll, QScrollArea):
        scroll = scroll.parentWidget()
    viewport = scroll.viewport() if scroll is not None else drawer.window()

    def _step(v):
        t_ms = v * total
        try:
            viewport.setUpdatesEnabled(False)
            state["q"] = q0 + (target - q0) * max(0.0, min(1.0, (t_ms - q_wait) / q_dur))
            for idx, (delay, dur) in enumerate(plan):
                local = max(0.0, min(1.0, (t_ms - delay) / dur))
                state["p"][idx] = p0[idx] + (target - p0[idx]) * local
            _drawer_apply(drawer, state)
            for _ in range(3):
                QApplication.sendPostedEvents(None, QEvent.Type.LayoutRequest)
        except RuntimeError:
            pass
        finally:
            try:
                viewport.setUpdatesEnabled(True)
            except RuntimeError:
                pass

    run_tween(drawer, "drawer_cascade", total, lambda t: t, _step, on_done=lambda: _drawer_finish(drawer), widget=drawer, respect_low_cap=False)


def _drawer_build(drawer, shown, full_h, opening, inner):
    bases = []
    for it in shown:
        parts = []
        for child in it.findChildren(QWidget, options=Qt.FindChildOption.FindDirectChildrenOnly):
            if child.isVisibleTo(it):
                parts.append((child, child.x(), child.y(), -(child.y() + child.height())))
        bases.append((it, parts))
        it.setProperty("tcdKeepVisible", not opening)
        effect = QGraphicsOpacityEffect(it)
        effect.setOpacity(0.0 if opening else 1.0)
        it.setGraphicsEffect(effect)
    if inner is not None:
        inner.setFixedHeight(max(1, inner.height()))
    start = 0.0 if opening else 1.0
    state = {
        "bases": bases,
        "inner": inner,
        "full_h": full_h,
        "p": [start] * len(bases),
        "q": start,
        "target": 1 if opening else 0,
    }
    drawer._tcd_drawer_state = state
    _drawer_apply(drawer, state)
    return state


def _drawer_release(drawer, items, hide_items):
    drawer.setProperty("tcdKeepVisible", False)
    for it in items:
        try:
            it.setProperty("tcdKeepVisible", False)
            if hide_items:
                it.setVisible(False)
        except RuntimeError:
            pass


def animate_drawer(drawer, items, show, inner=None):
    drawer.setProperty("tcdKeepVisible", False)
    win = drawer.window()
    instant = (
        _motion_state.get("instant")
        or _motion_state.get("low")
        or win is None
        or not win.isVisible()
        or not (drawer.parentWidget() is not None and drawer.parentWidget().isVisible())
    )
    state = getattr(drawer, "_tcd_drawer_state", None)
    if instant:
        cancel_tween(drawer, "drawer_cascade")
        if state:
            state["target"] = 1 if show else 0
            _drawer_finish(drawer)
        _drawer_free(drawer)
        if not show:
            _drawer_release(drawer, items, True)
        drawer.setVisible(show)
        return
    if state:
        drawer._tcd_closing = not show
        for it, _ in state["bases"]:
            it.setProperty("tcdKeepVisible", not show)
        if show:
            drawer.setVisible(True)
        _drawer_tween(drawer, state, 1 if show else 0)
        if show:
            scroll_reveal(drawer)
        return
    drawer._tcd_closing = False
    if show:
        drawer.setFixedHeight(0)
        drawer.setVisible(True)
        token = object()
        drawer._tcd_token = token

        def _begin():
            try:
                if getattr(drawer, "_tcd_token", None) is not token or getattr(drawer, "_tcd_drawer_state", None):
                    return
                if not drawer.isVisible():
                    _drawer_free(drawer)
                    return
                _drawer_free(drawer)
                shown = _drawer_prepare(drawer, items)
                full_h = drawer.sizeHint().height()
                if not shown or full_h <= 0:
                    return
                st = _drawer_build(drawer, shown, full_h, True, inner)
                _drawer_tween(drawer, st, 1)
                scroll_reveal(drawer)
            except RuntimeError:
                pass

        QTimer.singleShot(0, _begin)
        return
    drawer._tcd_token = None
    if not drawer.isVisible():
        _drawer_free(drawer)
        _drawer_release(drawer, items, True)
        drawer.setVisible(False)
        return
    shown = _drawer_prepare(drawer, items)
    full_h = drawer.height()
    if not shown or full_h <= 0:
        _drawer_free(drawer)
        _drawer_release(drawer, items, True)
        drawer.setVisible(False)
        return
    for it in items:
        if it not in shown:
            it.setProperty("tcdKeepVisible", False)
            it.setVisible(False)
    drawer._tcd_closing = True
    st = _drawer_build(drawer, shown, full_h, False, inner)
    _drawer_tween(drawer, st, 0)


def _settle_widget_tree(root):
    try:
        for child in root.findChildren(QWidget):
            if child.isVisibleTo(root):
                child.ensurePolished()
        for layout in root.findChildren(QLayout):
            layout.activate()
        QApplication.sendPostedEvents(None, QEvent.Type.LayoutRequest)
    except Exception:
        pass


def crossfade(target, change, duration=220, zones=(), hole=None):
    if _motion_state.get("instant") or _motion_state.get("low"):
        change()
        return
    overlay = None
    if target is not None and target.isVisible() and target.width() > 1 and target.height() > 1:
        top = target.window()
        area = QRect(target.mapTo(top, QPoint(0, 0)), target.size())
        snapshot = top.grab(area)
        previous = getattr(target, "_crossfade_overlay", None)
        if previous is not None:
            cancel_tween(previous, "crossfade")
            target._crossfade_overlay = None
            previous.hide()
            previous.deleteLater()
        overlay = (_ZoneFadeOverlay if zones else PixmapFadeOverlay)(target, snapshot)
        overlay.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        overlay.setGeometry(target.rect())
        holes = hole if isinstance(hole, (list, tuple)) else (hole,)
        visible = QRegion(overlay.rect())
        for item in holes:
            if isinstance(item, QRect):
                visible = visible.subtracted(QRegion(item))
            elif item is not None and item.isVisible():
                visible = visible.subtracted(QRegion(QRect(item.mapTo(target, QPoint(0, 0)), item.size())))
        if visible != QRegion(overlay.rect()):
            overlay.setMask(visible)
        overlay.show()
        overlay.raise_()
        target._crossfade_overlay = overlay
    try:
        change()
    finally:
        if overlay is not None:
            overlay.hide()
            QApplication.sendPostedEvents(None, QEvent.Type.LayoutRequest)
            _settle_widget_tree(target)
            overlay.setUnderlay(top.grab(area))
            if zones:
                overlay.set_zones([QRect(z.mapTo(target, QPoint(0, 0)), z.size()) for z in zones if z.isVisible()])
            overlay.show()
            overlay.raise_()
            overlay.repaint()
            _fade_out(target, overlay, duration)


def run_off_ui_thread(func, *args):
    if QApplication.instance() is None:
        return func(*args)
    outcome = {}

    def work():
        try:
            outcome["value"] = func(*args)
        except BaseException as exc:
            outcome["error"] = exc

    thread = threading.Thread(target=work, daemon=True)
    thread.start()
    while thread.is_alive():
        QApplication.processEvents(QEventLoop.ProcessEventsFlag.ExcludeUserInputEvents)
        thread.join(0.008)
    if "error" in outcome:
        raise outcome["error"]
    return outcome.get("value")


def refresh_cursor_at_mouse():
    app = QApplication.instance()
    if app is None or app.overrideCursor() is not None:
        return
    try:
        app.setOverrideCursor(Qt.CursorShape.ArrowCursor)
        app.restoreOverrideCursor()
    except Exception:
        pass


def _fade_out(target, overlay, duration):
    overlay.raise_()
    if hasattr(overlay, "setOpacity"):
        effect = overlay
    else:
        effect = QGraphicsOpacityEffect(overlay)
        effect.setOpacity(1.0)
        overlay.setGraphicsEffect(effect)

    def step(v):
        effect.setOpacity(max(0.0, 1.0 - v))

    def done():
        if getattr(target, "_crossfade_overlay", None) is overlay:
            target._crossfade_overlay = None
        overlay.hide()
        overlay.deleteLater()
        QTimer.singleShot(0, refresh_cursor_at_mouse)

    run_tween(overlay, "crossfade", duration, _ease_in_out_quad, step, on_done=done, widget=target)


def fade_in_window(window, duration=110):
    if _motion_state.get("instant") or sys.platform.startswith("linux"):
        if not sys.platform.startswith("linux") and window.windowOpacity() < 1.0:
            window.setWindowOpacity(1.0)
        return
    end_pos = window.pos()
    slide_px = 0 if _motion_state.get("low") else 10
    start_y = end_pos.y() + slide_px
    window.setWindowOpacity(0.0)
    if slide_px:
        window.move(end_pos.x(), start_y)
    try:
        window.repaint()
        for child in window.findChildren(QWidget):
            if child.isVisible() and child.isWindow() is False and child.autoFillBackground():
                child.repaint()
    except Exception:
        pass

    def _step(v):
        window.setWindowOpacity(max(0.0, min(1.0, v)))
        if slide_px:
            window.move(end_pos.x(), int(round(start_y - slide_px * v)))

    run_tween(
        window,
        "window_fade",
        duration,
        _ease_out_cubic,
        _step,
        widget=window,
    )


def install_motion(config=None):
    if _motion_state["installed"]:
        return _motion_state["low"]
    low = is_low_power(config)
    _motion_state["low"] = low
    _motion_state["instant"] = _forced(config) is True
    _motion_state["installed"] = True
    if low:
        original = QPropertyAnimation.setDuration

        def set_duration(self, msecs, _orig=original):
            try:
                if 0 < int(msecs) <= UI_MAX_MS:
                    msecs = 1 if _motion_state.get("instant") else max(70, min(160, int(msecs * 0.6)))
            except Exception:
                pass
            return _orig(self, msecs)

        try:
            QPropertyAnimation.setDuration = set_duration
        except Exception:
            pass
    return low



ASK_TIMEOUT_SECONDS = 600

_tls_state = {"insecure": False, "declined": False, "prompter": None, "context": None}


def verified_context():
    if _tls_state["context"] is None:
        context = ssl.create_default_context()
        try:
            import certifi
            context.load_verify_locations(cafile=certifi.where())
        except Exception:
            pass
        _tls_state["context"] = context
    return _tls_state["context"]


def is_certificate_error(error):
    return isinstance(getattr(error, "reason", error), ssl.SSLCertVerificationError)


def verification_disabled():
    return _tls_state["insecure"]


class _Prompter(QObject):
    requested = pyqtSignal(object)

    def __init__(self, translate):
        super().__init__()
        self._translate = translate
        self._waiting = None
        self.requested.connect(self._handle, Qt.ConnectionType.QueuedConnection)

    def ask(self, host, user_initiated):
        request = {"host": host, "force": user_initiated, "done": threading.Event()}
        if QThread.currentThread() == self.thread():
            self._handle(request)
        else:
            self.requested.emit(request)
            request["done"].wait(ASK_TIMEOUT_SECONDS)
        return _tls_state["insecure"]

    def _handle(self, request):
        if self._waiting is not None:
            self._waiting.append(request)
            return
        if _tls_state["insecure"] or (_tls_state["declined"] and not request["force"]):
            request["done"].set()
            return
        self._waiting = [request]
        try:
            accepted = self._show_dialog(request["host"])
            _tls_state["insecure"] = accepted
            _tls_state["declined"] = not accepted
        finally:
            waiting, self._waiting = self._waiting, None
            for item in waiting:
                item["done"].set()

    def _show_dialog(self, host):
        QApplication.setOverrideCursor(Qt.CursorShape.ArrowCursor)
        try:
            box = QMessageBox(QApplication.activeWindow())
            box.setIcon(QMessageBox.Icon.Warning)
            box.setWindowTitle(self._translate("tls_fail_title"))
            box.setText(self._translate("tls_fail_msg").format(host))
            disable = box.addButton(self._translate("tls_btn_disable"), QMessageBox.ButtonRole.DestructiveRole)
            keep = box.addButton(self._translate("tls_btn_keep"), QMessageBox.ButtonRole.RejectRole)
            box.setDefaultButton(keep)
            box.setEscapeButton(keep)
            box.exec()
            return box.clickedButton() == disable
        finally:
            QApplication.restoreOverrideCursor()


def install_prompt(translate):
    _tls_state["prompter"] = _Prompter(translate)


def allow_unverified(host):
    if _tls_state["insecure"]:
        return True
    prompter = _tls_state["prompter"]
    return prompter is not None and prompter.ask(host, True)


def urlopen(request, timeout=10, user_initiated=False):
    if not _tls_state["insecure"]:
        try:
            return urllib.request.urlopen(request, timeout=timeout, context=verified_context())
        except urllib.error.HTTPError:
            raise
        except (urllib.error.URLError, ssl.SSLError) as error:
            prompter = _tls_state["prompter"]
            if prompter is None or not is_certificate_error(error):
                raise
            url = getattr(request, "full_url", request)
            if not prompter.ask(urllib.parse.urlsplit(url).hostname or url, user_initiated):
                raise
    return urllib.request.urlopen(request, timeout=timeout, context=ssl._create_unverified_context())



def wait_before_retry(attempt, is_stopped=None):
    deadline = time.monotonic() + min(8.0, 0.25 * 2 ** attempt)
    while time.monotonic() < deadline:
        if is_stopped and is_stopped():
            return
        time.sleep(0.05)


STREAM_READ_SIZE = 128 * 1024
SLOW_WINDOW = 2.0
SLOW_MIN_RATE = 1024 * 1024
SLOW_MIN_REMAINING = 1024 * 1024
SLOW_MAX_RESTARTS = 2
SLOW_TAIL_TRANSFERS = 4
_transfer_lock = threading.Lock()
_transfers = {"active": 0}


class counted_transfer:
    def __enter__(self):
        with _transfer_lock:
            _transfers["active"] += 1
        return self

    def __exit__(self, *args):
        with _transfer_lock:
            _transfers["active"] -= 1
        return False


_stats_lock = threading.Lock()
_stats = {"done": 0, "total": 0, "ext_done": 0, "ext_total": 0, "ext_start": 0.0, "phase": ""}


def reset_transfer_stats(total=0, extract_total=0):
    with _stats_lock:
        _stats["done"] = 0
        _stats["total"] = max(0, int(total))
        _stats["ext_done"] = 0
        _stats["ext_total"] = max(0, int(extract_total))
        _stats["ext_start"] = 0.0
        _stats["phase"] = ""


def set_transfer_phase(phase):
    with _stats_lock:
        _stats["phase"] = phase


def transfer_phase():
    with _stats_lock:
        return _stats["phase"]


def begin_extract_phase(total=None):
    with _stats_lock:
        _stats["phase"] = "extract"
        if total is not None:
            _stats["ext_total"] = max(0, int(total))
        if not _stats["ext_start"]:
            _stats["ext_start"] = time.monotonic()


def add_extract_bytes(count):
    with _stats_lock:
        _stats["ext_done"] += count


def extract_snapshot():
    with _stats_lock:
        return _stats["ext_done"], _stats["ext_total"], _stats["ext_start"]


def add_transfer_bytes(count):
    with _stats_lock:
        _stats["done"] += count


class GrowthCounter:
    def __init__(self, measure, interval=0.25):
        self._measure = measure
        self._interval = interval
        self._next = 0.0
        self.counted = 0

    def poll(self):
        now = time.monotonic()
        if now < self._next:
            return
        self._next = now + self._interval
        self.settle(None)

    def settle(self, final):
        try:
            current = int(self._measure() if final is None else final)
        except OSError:
            return
        if current != self.counted:
            add_transfer_bytes(current - self.counted)
            self.counted = current

    def rollback(self):
        if self.counted:
            add_transfer_bytes(-self.counted)
            self.counted = 0


def transfer_snapshot():
    with _stats_lock:
        return _stats["done"], _stats["total"]


class SlowWatch:
    def __init__(self):
        self.restarts = 0
        self.start()

    def start(self):
        self.since = time.monotonic()
        self.received = 0

    def disable(self):
        self.restarts = SLOW_MAX_RESTARTS

    def should_restart(self, count: int, remaining: int) -> bool:
        self.received += count
        elapsed = time.monotonic() - self.since
        if elapsed < SLOW_WINDOW:
            return False
        slow = (
            self.received < SLOW_MIN_RATE * elapsed
            and remaining > SLOW_MIN_REMAINING
            and _transfers["active"] <= SLOW_TAIL_TRANSFERS
            and self.restarts < SLOW_MAX_RESTARTS
        )
        self.start()
        if slow:
            self.restarts += 1
        return slow


class SocketAborter:
    def __init__(self):
        self._sockets = weakref.WeakSet()
        self._sessions = weakref.WeakSet()
        self._lock = threading.Lock()
        self._aborted = False
        aborter = self

        class TrackedHTTPConnection(HTTPConnection):
            def connect(self):
                aborter.ensure_open()
                super().connect()
                aborter._register(self.sock)

        class TrackedHTTPSConnection(HTTPSConnection):
            def connect(self):
                aborter.ensure_open()
                super().connect()
                aborter._register(self.sock)

        class TrackedHTTPPool(HTTPConnectionPool):
            ConnectionCls = TrackedHTTPConnection

        class TrackedHTTPSPool(HTTPSConnectionPool):
            ConnectionCls = TrackedHTTPSConnection

        self._pool_classes = {"http": TrackedHTTPPool, "https": TrackedHTTPSPool}

    def track(self, session):
        self._sessions.add(session)
        for adapter in session.adapters.values():
            adapter.poolmanager.pool_classes_by_scheme = self._pool_classes

    def ensure_open(self):
        with self._lock:
            if self._aborted:
                raise RuntimeError("STOPPED")

    def _register(self, sock):
        with self._lock:
            if not self._aborted:
                self._sockets.add(sock)
                return
        sock.close()
        raise RuntimeError("STOPPED")

    def abort(self):
        with self._lock:
            self._aborted = True
            sockets = list(self._sockets)
        for sock in sockets:
            try:
                socket.socket.shutdown(sock, socket.SHUT_RDWR)
            except OSError:
                pass
            if os.name == "nt":
                try:
                    socket.close(sock.detach())
                except OSError:
                    pass

    def reset(self):
        with self._lock:
            was_aborted, self._aborted = self._aborted, False
        if not was_aborted:
            return
        for session in list(self._sessions):
            for adapter in session.adapters.values():
                adapter.poolmanager.clear()
                for proxy in list(adapter.proxy_manager.values()):
                    proxy.clear()


ISSUES_URL = "https://github.com/JeremKOYTB/TriCoreDownloader/issues"
FREEZE_MARKER = "TCD-FREEZE"
FATAL_MARKERS = (FREEZE_MARKER, "Fatal Python error", "access violation", "stack overflow", "divide by zero")
FREEZE_SECONDS = 15

_log = logging.getLogger("TriCore")
_state = {"native": None, "tracer": None, "handler": None, "watchdog": None}


def _appdata_file(name):
    return os.path.join(str(APPDATA_DIR), name)


def session_log_path():
    return _appdata_file("session.log")


def open_issues_page():
    QDesktopServices.openUrl(QUrl(ISSUES_URL))


def begin_crash_recording():
    previous = ""
    try:
        os.makedirs(str(APPDATA_DIR), exist_ok=True)
        path = _appdata_file("native_crash.log")
        if os.path.isfile(path):
            with open(path, "r", encoding="utf-8", errors="replace") as handle:
                previous = handle.read()[-65536:]
        _state["native"] = open(path, "a", encoding="utf-8")
        faulthandler.enable(file=_state["native"], all_threads=True)
    except Exception:
        _log.exception("faulthandler")
    return previous


def _clear_native_log():
    handle = _state["native"]
    if handle is not None:
        try:
            handle.seek(0)
            handle.truncate()
        except Exception:
            pass


def end_crash_recording():
    watchdog = _state["watchdog"]
    if watchdog is not None:
        watchdog.stop()
    faulthandler.disable()
    _clear_native_log()


class _Tracer(QObject):
    def __init__(self, parent, translate):
        super().__init__(parent)
        self._translate = translate

    def eventFilter(self, obj, event):
        try:
            kind = event.type()
            if kind in (QEvent.Type.Show, QEvent.Type.Hide) and isinstance(obj, QWidget) and obj.isWindow():
                key = "trace_window_shown" if kind == QEvent.Type.Show else "trace_window_closed"
                _log.info(self._translate(key).format(f"{type(obj).__name__} '{obj.windowTitle()}'"))
            elif kind == QEvent.Type.MouseButtonRelease and isinstance(obj, QAbstractButton):
                _log.info(self._translate("trace_click").format(f"{obj.objectName() or type(obj).__name__} '{obj.text()}'"))
        except Exception:
            pass
        return False


def set_tracing(enabled, window):
    app = QApplication.instance()
    if app is None:
        return
    root = logging.getLogger()
    _log.setLevel(logging.INFO)
    if enabled and _state["tracer"] is None:
        try:
            path = session_log_path()
            if os.path.isfile(path):
                os.replace(path, _appdata_file("session.previous.log"))
            handler = logging.FileHandler(path, mode="w", encoding="utf-8")
            handler.setFormatter(logging.Formatter("%(asctime)s [%(levelname)s] %(threadName)s %(name)s: %(message)s"))
            root.addHandler(handler)
            _state["handler"] = handler
        except OSError:
            _log.exception("session.log")
        _state["tracer"] = _Tracer(app, window.T)
        app.installEventFilter(_state["tracer"])
        _log.info(window.T("trace_session_start").format(window.app_version, sys.platform, sys.version.split()[0], session_log_path()))
    elif not enabled and _state["tracer"] is not None:
        app.removeEventFilter(_state["tracer"])
        _state["tracer"] = None
        if _state["handler"] is not None:
            root.removeHandler(_state["handler"])
            _state["handler"].close()
            _state["handler"] = None


def _wrap_app_log(window):
    original = window.append_log

    def append_log(*args, **kwargs):
        if _state["tracer"] is not None and args:
            _log.info(str(args[0]).strip())
        return original(*args, **kwargs)

    window.append_log = append_log


def _install_thread_hooks():
    def thread_hook(args):
        _log.error("".join(traceback.format_exception(args.exc_type, args.exc_value, args.exc_traceback)))

    def unraisable_hook(args):
        _log.error("".join(traceback.format_exception(args.exc_type, args.exc_value, args.exc_traceback)))

    threading.excepthook = thread_hook
    sys.unraisablehook = unraisable_hook


def _ask_force_quit(title, message):
    try:
        if sys.platform == "win32":
            import ctypes
            flags = 0x4 | 0x30 | 0x1000 | 0x10000 | 0x40000
            return ctypes.windll.user32.MessageBoxW(None, message, title, flags) == 6
        if sys.platform == "darwin":
            script = (
                "on run argv\n"
                "button returned of (display alert (item 1 of argv) message (item 2 of argv) "
                "buttons {item 3 of argv, item 4 of argv})\n"
                "end run"
            )
            yes, no = _state["watchdog"].answers
            result = subprocess.run(["osascript", "-e", script, title, message, no, yes], capture_output=True, text=True, env=build_clean_subprocess_env())
            return result.stdout.strip() == yes
        for command in (
            ["zenity", "--question", "--no-markup", f"--title={title}", f"--text={message}"],
            ["kdialog", "--title", title, "--yesno", message],
        ):
            try:
                code = subprocess.run(command, env=build_clean_subprocess_env()).returncode
                if code in (0, 1):
                    return code == 0
            except FileNotFoundError:
                continue
    except Exception:
        _log.exception("_ask_force_quit")
    return False


class _Watchdog(QObject):
    def __init__(self, parent, window):
        super().__init__(parent)
        self._window = window
        self._beats = 0
        self._hidden_beats = 0
        self._stopped = threading.Event()
        self._lang = None
        self.title = ""
        self.message = ""
        self.answers = ("", "")
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._beat)
        self._timer.start(1000)
        self._refresh_texts()
        threading.Thread(target=self._watch, name="watchdog", daemon=True).start()

    def stop(self):
        self._stopped.set()
        self._timer.stop()

    def _refresh_texts(self):
        lang = self._window.config.get("lang")
        if lang != self._lang:
            self._lang = lang
            translate = self._window.T
            self.title = translate("freeze_title")
            self.message = translate("freeze_msg").format(_appdata_file("native_crash.log"))
            self.answers = (translate("btn_yes"), translate("btn_no"))

    def _beat(self):
        self._beats += 1
        try:
            self._refresh_texts()
            modal = QApplication.activeModalWidget()
            if modal is not None and modal.isVisible() and modal.windowOpacity() < 0.05 and not sys.platform.startswith("linux"):
                self._hidden_beats += 1
                if self._hidden_beats >= 2:
                    modal.setWindowOpacity(1.0)
                    modal.raise_()
                    modal.activateWindow()
                    _log.warning(self._window.T("log_window_unhidden").format(f"{type(modal).__name__} '{modal.windowTitle()}'"))
            else:
                self._hidden_beats = 0
        except Exception:
            _log.exception("watchdog")

    def _watch(self):
        seen, stale, limit = 0, 0, FREEZE_SECONDS
        while not self._stopped.wait(1.0):
            if self._beats == 0 or self._beats != seen:
                seen, stale = self._beats, 0
                continue
            stale += 1
            if stale < limit:
                continue
            handle = _state["native"]
            if handle is not None:
                handle.write(f"\n{FREEZE_MARKER} {time.strftime('%Y-%m-%d %H:%M:%S')}\n")
                handle.flush()
                faulthandler.dump_traceback(file=handle, all_threads=True)
            _log.error(self.title)
            faulthandler.dump_traceback(all_threads=True) if sys.stderr is not None else None
            if _ask_force_quit(self.title, self.message) and self._beats == seen:
                os._exit(1)
            stale, limit = 0, limit * 2


def _report_previous(window, previous):
    if not any(marker in previous for marker in FATAL_MARKERS):
        return
    _clear_native_log()
    ErrorDialog(
        window.T("fatal_error_title"),
        window.T("previous_crash_msg"),
        previous,
        window.T("btn_copy"),
        window.T("btn_close"),
        parent=window,
        copied_label=window.T("btn_copied"),
    ).exec()


def attach_crash_monitor(app, window, previous):
    _install_thread_hooks()
    _wrap_app_log(window)
    set_tracing(bool(window.config.get("advanced_logs", False)), window)
    _state["watchdog"] = _Watchdog(app, window)
    app.aboutToQuit.connect(_state["watchdog"].stop)
    QTimer.singleShot(1500, lambda: _report_previous(window, previous))
