import os
import re
import sys
import stat
import shutil
import math
import time
import subprocess
from PyQt6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QProgressBar,
    QComboBox, QLineEdit, QMenu, QMessageBox, QWidget,
    QGraphicsOpacityEffect, QApplication, QScrollArea, QFrame, QWidgetAction, QSizePolicy
)
from PyQt6.QtCore import (
    QTimer, pyqtSignal, Qt, QPoint, QSize, QRectF, QEvent, QRect, QVariantAnimation, QEasingCurve
)
from PyQt6.QtGui import QRegion, QIcon, QAction, QBrush, QColor, QLinearGradient, QPainter, QPainterPath, QPen, QPixmap
from .config import APPDATA_DIR, save_config, _T, get_mac_app_bundle_path, build_clean_subprocess_env
from .Languages.locales import available_languages, config_code, detect_system_language

if sys.platform.startswith("linux") and os.environ.get("APPIMAGE") and not os.environ.get("ORIGINAL_APPIMAGE"):
    os.environ["ORIGINAL_APPIMAGE"] = os.path.abspath(os.environ["APPIMAGE"])

if sys.platform == "darwin":
    CW_TRANS_FONT_SIZE = "13pt"
    CW_TRANS_WEIGHT = "600"
elif sys.platform == "win32":
    CW_TRANS_FONT_SIZE = "11pt"
    CW_TRANS_WEIGHT = "600"
else:
    CW_TRANS_FONT_SIZE = "10pt"
    CW_TRANS_WEIGHT = "500"


class RoundedProgressBar(QProgressBar):
    _RE_TRACK = re.compile(r"QProgressBar\s*\{[^}]*background-color\s*:\s*(#[0-9A-Fa-f]{6})", re.S)
    _RE_CHUNK = re.compile(r"QProgressBar::chunk\s*\{[^}]*background-color\s*:\s*(#[0-9A-Fa-f]{6})", re.S)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._busy_phase = 0.0
        self._busy_last_ts = 0.0
        self._busy_timer = QTimer(self)
        self._busy_timer.setInterval(33)
        self._busy_timer.timeout.connect(self._advance_busy)
        self._css_cache_key = None
        self._css_colors = (QColor("#32323A"), QColor("#C4A1FF"))

    def _advance_busy(self):
        if not self.isVisible() or not (self.minimum() == 0 and self.maximum() == 0):
            self._busy_timer.stop()
            return
        win = self.window()
        if win is not None and win.isMinimized():
            return
        now = time.perf_counter()
        dt = 0.033 if self._busy_last_ts <= 0.0 else min(0.1, max(0.001, now - self._busy_last_ts))
        self._busy_last_ts = now
        self._busy_phase = (self._busy_phase + 1.125 * dt) % 1.0
        self.update()

    def _start_busy_timer(self):
        try:
            from .app_utils_dialogs import _motion_state, frame_interval
            low = bool(_motion_state.get("low"))
            interval = frame_interval(normal=16, low=50)
        except Exception:
            low = False
            interval = 33
        self._busy_timer.setTimerType(Qt.TimerType.CoarseTimer if low else Qt.TimerType.PreciseTimer)
        self._busy_timer.setInterval(interval)
        self._busy_last_ts = time.perf_counter()
        self._busy_timer.start()

    def setRange(self, minimum, maximum):
        super().setRange(minimum, maximum)
        if minimum == 0 and maximum == 0:
            if not self._busy_timer.isActive():
                self._start_busy_timer()
        else:
            if self._busy_timer.isActive():
                self._busy_timer.stop()

    def _resolve_colors(self):
        app = QApplication.instance()
        app_ss = app.styleSheet() if app is not None else ""
        win = self.window()
        win_ss = win.styleSheet() if win is not None and win is not self else ""
        own_ss = self.styleSheet() or ""
        key = (own_ss, win_ss, app_ss)
        if key == self._css_cache_key:
            return self._css_colors
        combined = f"{app_ss}\n{win_ss}\n{own_ss}"
        tracks = self._RE_TRACK.findall(combined)
        chunks = self._RE_CHUNK.findall(combined)
        track_col = QColor(tracks[-1]) if tracks else QColor("#32323A")
        chunk_col = QColor(chunks[-1]) if chunks else QColor("#C4A1FF")
        self._css_cache_key = key
        self._css_colors = (track_col, chunk_col)
        return self._css_colors

    def paintEvent(self, event):
        rect = QRectF(self.rect())
        if rect.width() <= 0 or rect.height() <= 0:
            return
        track_col, chunk_col = self._resolve_colors()
        r = rect.height() / 2.0
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        track_path = QPainterPath()
        track_path.addRoundedRect(rect, r, r)
        p.fillPath(track_path, track_col)
        p.setClipPath(track_path)
        lo, hi = self.minimum(), self.maximum()
        if lo == 0 and hi == 0:
            if not self._busy_timer.isActive():
                self._start_busy_timer()
            seg_w = max(rect.height() * 2.0, rect.width() * 0.28)
            x = -seg_w + (rect.width() + seg_w) * self._busy_phase
            chunk_path = QPainterPath()
            chunk_path.addRoundedRect(QRectF(x, 0.0, seg_w, rect.height()), r, r)
            p.fillPath(chunk_path, chunk_col)
        elif hi > lo:
            ratio = max(0.0, min(1.0, (self.value() - lo) / float(hi - lo)))
            if ratio > 0.0:
                fill_w = max(rect.height() * 0.5, rect.width() * ratio)
                fill_w = min(rect.width(), fill_w)
                chunk_path = QPainterPath()
                chunk_path.addRoundedRect(QRectF(0.0, 0.0, fill_w, rect.height()), r, r)
                p.fillPath(chunk_path, chunk_col)
        p.end()


class _BounceOverlay(QWidget):
    def __init__(self, parent, pixmap, logical_size):
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground, True)
        self._pixmap = pixmap
        self._logical_size = logical_size
        self._scale = 1.0
        self._angle = 0.0
        self._offset_x = 0.0
        self._offset_y = 0.0
        self._fill_bg = None
        self._fill_fg = None
        self._fill_text = ""
        self._fill_font = None

    def set_vector_fill(self, bg_color, fg_color, text, font):
        self._fill_bg = bg_color
        self._fill_fg = fg_color
        self._fill_text = text or ""
        self._fill_font = font
        self.update()

    def set_frame(self, scale, pixmap=None, logical_size=None, angle=0.0, offset_x=0.0, offset_y=0.0):
        self._scale = scale
        self._angle = angle
        self._offset_x = offset_x
        self._offset_y = offset_y
        if pixmap is not None:
            self._pixmap = pixmap
        if logical_size is not None:
            self._logical_size = logical_size
        self.update()

    def paintEvent(self, event):
        if self._fill_bg is not None:
            p = QPainter(self)
            p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
            p.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)
            cx = self.width() * 0.5 + self._offset_x
            cy = self.height() * 0.5 + self._offset_y
            w = float(self._logical_size.width())
            h = float(self._logical_size.height())
            p.translate(cx, cy)
            if self._angle:
                p.rotate(self._angle)
            if abs(self._scale - 1.0) >= 1e-4:
                p.scale(self._scale, self._scale)
            r = QRectF(-w * 0.5, -h * 0.5, w, h)
            path = QPainterPath()
            path.addRoundedRect(r, 8.0, 8.0)
            p.fillPath(path, self._fill_bg)
            if self._fill_text:
                if self._fill_font is not None:
                    p.setFont(self._fill_font)
                if self._fill_fg is not None:
                    p.setPen(self._fill_fg)
                p.drawText(r, Qt.AlignmentFlag.AlignCenter, self._fill_text)
            p.end()
            return
        if self._pixmap is None or self._pixmap.isNull():
            return
        try:
            from .app_utils_dialogs import _motion_state
            low = bool(_motion_state.get("low"))
        except Exception:
            low = False
        p = QPainter(self)
        if not low:
            p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
            p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
        elif abs(self._angle) >= 0.01:
            p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
        cx = self.width() * 0.5 + self._offset_x
        cy = self.height() * 0.5 + self._offset_y
        w = self._logical_size.width()
        h = self._logical_size.height()
        if not self._angle and abs(self._scale - 1.0) < 1e-4:
            p.drawPixmap(int(round(cx - w * 0.5)), int(round(cy - h * 0.5)), self._pixmap)
        else:
            p.translate(cx, cy)
            if self._angle:
                p.rotate(self._angle)
            p.scale(self._scale, self._scale)
            p.drawPixmap(int(round(-w * 0.5)), int(round(-h * 0.5)), self._pixmap)
        p.end()


class BouncePushButton(QPushButton):
    _last_clicked_ref = None
    _last_clicked_ts = 0.0

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._scale = 1.0
        self._overlay = None
        self._suppress_paint = False
        self._snap_key = None
        self._snap_pm = None
        self._busy_motion = False
        self._busy_t0 = 0.0
        self._busy_paused = False
        self._waiting_state = False
        self._tween_active = False
        self._hop_restore_text = None
        self._rainbow_bg = None
        self._rainbow_fg = None
        self._busy_timer = QTimer(self)
        self._busy_timer.setInterval(16)
        self._busy_timer.timeout.connect(self._tick_busy_motion)

    def _capture_pixmap(self):
        w, h = self.width(), self.height()
        if w <= 0 or h <= 0:
            return None
        dpr = max(1.0, float(self.devicePixelRatioF()))
        pm = QPixmap(max(1, int(round(w * dpr))), max(1, int(round(h * dpr))))
        pm.setDevicePixelRatio(dpr)
        pm.fill(Qt.GlobalColor.transparent)
        prev = self._suppress_paint
        self._suppress_paint = False
        try:
            self.render(pm, flags=QWidget.RenderFlag.DrawChildren)
        finally:
            self._suppress_paint = prev
        return pm

    def _is_rainbow_animation_eligible(self):
        return (
            self.objectName() == "btnDownload"
            and self.isEnabled()
            and not self._waiting_state
            and not self._busy_motion
        )

    def _resolve_rainbow_colors(self):
        if not self._is_rainbow_animation_eligible():
            return None, None
        if self._rainbow_bg and self._rainbow_fg:
            return self._rainbow_bg, self._rainbow_fg
        win = self.window()
        if win is not None and hasattr(win, "config"):
            cfg = win.config
            if cfg.get("rainbow_mode", False):
                targets = cfg.get("rainbow_targets", {})
                if targets.get("buttons", True):
                    hx = getattr(win, "last_rainbow_hex", None)
                    if hx:
                        is_dark = bool(win.get_effective_is_dark()) if hasattr(win, "get_effective_is_dark") else True
                        fg = "#2B2B30" if is_dark else "#FFFFFF"
                        return hx, fg
        return None, None

    def set_rainbow_colors(self, bg_hex, fg_hex):
        self._rainbow_bg = bg_hex
        self._rainbow_fg = fg_hex
        ov = self._overlay
        if ov is not None:
            if bg_hex and fg_hex and self._is_rainbow_animation_eligible():
                ov.set_vector_fill(QColor(bg_hex), QColor(fg_hex), self.text(), self.font())
                return True
            ov.set_vector_fill(None, None, "", None)
        return False

    def _ensure_overlay(self):
        parent = self.parentWidget()
        if parent is None:
            return None
        rb_bg, rb_fg = self._resolve_rainbow_colors()
        if not (rb_bg and rb_fg):
            key = (self.text(), self.objectName(), self.width(), self.height(), self.isDown(), self.isEnabled())
            if self._snap_pm is None or self._snap_key != key:
                self._snap_pm = self._capture_pixmap()
                self._snap_key = key
            if self._snap_pm is None:
                return None
        pad_x, pad_y = 18, 22
        rect = self.geometry().adjusted(-pad_x, -pad_y, pad_x, pad_y)
        created = False
        if self._overlay is None or self._overlay.parentWidget() is not parent:
            old_ov = self._overlay
            if old_ov is not None:
                try:
                    old_ov.hide()
                    old_ov.deleteLater()
                except RuntimeError:
                    pass
            self._overlay = _BounceOverlay(parent, self._snap_pm, self.size())
            created = True
        if rb_bg and rb_fg:
            self._overlay.set_vector_fill(QColor(rb_bg), QColor(rb_fg), self.text(), self.font())
        elif self._overlay._fill_bg is not None:
            self._overlay.set_vector_fill(None, None, "", None)
        if created or self._overlay.geometry() != rect:
            self._overlay.setGeometry(rect)
        if created or not self._overlay.isVisible():
            self._overlay.raise_()
            self._overlay.show()
        return self._overlay

    def _clear_overlay(self):
        ov = self._overlay
        self._overlay = None
        self._snap_pm = None
        self._snap_key = None
        self._suppress_paint = False
        self._scale = 1.0
        if ov is not None:
            try:
                ov.hide()
                ov.deleteLater()
            except RuntimeError:
                pass
        try:
            rb_bg, rb_fg = self._resolve_rainbow_colors()
            if rb_bg and rb_fg:
                css = f"QPushButton {{ background-color: {rb_bg}; color: {rb_fg}; border: none; border-radius: 8px; }}"
                if self.styleSheet() != css:
                    self.setStyleSheet(css)
            self.update()
        except RuntimeError:
            pass

    def _apply_scale(self, scale, angle=0.0, offset_x=0.0, offset_y=0.0):
        self._scale = scale
        ov = self._ensure_overlay()
        if ov is None:
            return
        if not self._suppress_paint:
            self._suppress_paint = True
            self.update()
        ov.set_frame(scale, self._snap_pm, self.size(), angle=angle, offset_x=offset_x, offset_y=offset_y)

    def _restore_hop_text(self):
        restore = self._hop_restore_text
        if restore is not None:
            self._hop_restore_text = None
            try:
                self.setText(restore)
            except RuntimeError:
                pass

    def _start_busy_timer(self):
        try:
            from .app_utils_dialogs import _motion_state, frame_interval
            if _motion_state.get("instant"):
                return
            low = bool(_motion_state.get("low"))
            interval = frame_interval(normal=16, low=50)
        except Exception:
            low = False
            interval = 33
        self._busy_timer.setTimerType(Qt.TimerType.CoarseTimer if low else Qt.TimerType.PreciseTimer)
        self._busy_timer.setInterval(interval)
        self._busy_t0 = time.perf_counter()
        self._last_low_y = None
        if not self._busy_timer.isActive():
            self._busy_timer.start()

    def _finish_tween(self):
        self._tween_active = False
        self._restore_hop_text()
        allow_busy = False
        if self._busy_motion and not self._waiting_state and self.isVisible():
            try:
                from .app_utils_dialogs import _motion_state
                allow_busy = not _motion_state.get("instant")
            except Exception:
                allow_busy = True
        if allow_busy:
            self._start_busy_timer()
        else:
            if self._busy_timer.isActive():
                self._busy_timer.stop()
            self._clear_overlay()

    def set_waiting_state(self, waiting, text=None):
        waiting = bool(waiting)
        self._waiting_state = waiting
        if waiting:
            if self._busy_timer.isActive():
                self._busy_timer.stop()
            try:
                from .app_utils_dialogs import cancel_tween
                cancel_tween(self, "bounce_3d")
            except Exception:
                pass
            self._tween_active = False
            self._hop_restore_text = None
            self._clear_overlay()
            if text is not None:
                self.setText(text)
        else:
            if text is not None:
                self.setText(text)
            if self._busy_motion and self.isVisible() and not self._tween_active:
                self._snap_key = None
                self._start_busy_timer()

    def set_busy_motion(self, active):
        active = bool(active)
        self._busy_motion = active
        if active:
            if self._waiting_state:
                return
            try:
                from .app_utils_dialogs import _motion_state
                if _motion_state.get("instant"):
                    return
            except Exception:
                pass
            self._snap_key = None
            if self.isVisible() and not self._tween_active:
                self._start_busy_timer()
        else:
            if self._busy_timer.isActive():
                self._busy_timer.stop()
            if not self._tween_active:
                self._clear_overlay()

    def _tick_busy_motion(self):
        low = False
        try:
            from .app_utils_dialogs import _motion_state
            if _motion_state.get("instant"):
                if self._busy_timer.isActive():
                    self._busy_timer.stop()
                if not self._tween_active:
                    self._clear_overlay()
                return
            low = bool(_motion_state.get("low"))
        except Exception:
            pass
        if not self._busy_motion or self._waiting_state or not self.isVisible():
            if self._busy_timer.isActive():
                self._busy_timer.stop()
            if not self._tween_active:
                self._clear_overlay()
            return
        if self._tween_active:
            return
        win = self.window()
        if (win is not None and win.isMinimized()) or QApplication.activeModalWidget() is not None:
            if not self._busy_paused:
                self._busy_paused = True
                self._clear_overlay()
            return
        if self._busy_paused:
            self._busy_paused = False
            self._busy_t0 = time.perf_counter()
            self._last_low_y = None
        import math
        elapsed = max(0.0, time.perf_counter() - self._busy_t0)
        ramp = min(1.0, elapsed / 0.5)
        phase = elapsed * (2.0 * math.pi / 3.6)
        wave = math.sin(phase) * ramp
        if low:
            oy = float(round(-2.0 * wave))
            if getattr(self, "_last_low_y", None) == oy and self._overlay is not None:
                return
            self._last_low_y = oy
            self._apply_scale(1.0, offset_y=oy)
        else:
            self._apply_scale(1.0 + 0.005 * wave, offset_y=-1.5 * wave)

    def play_success_hop(self, temp_text=None, restore_text=None):
        if self._waiting_state:
            return
        try:
            import math
            from .app_utils_dialogs import run_tween, cancel_tween, _motion_state
            if _motion_state.get("instant") or not self.isVisible():
                self._restore_hop_text()
                self._clear_overlay()
                return
            cancel_tween(self, "bounce_3d")
            self._tween_active = True
            if temp_text:
                if self._hop_restore_text is None:
                    self._hop_restore_text = restore_text if restore_text is not None else self.text()
                elif restore_text is not None:
                    self._hop_restore_text = restore_text
                self.setText(temp_text)
            self._snap_key = None

            def _step(t):
                if t < 0.09:
                    u = t / 0.09
                    s = math.sin(u * math.pi)
                    self._apply_scale(1.0 - 0.04 * s, offset_y=2.0 * s)
                elif t < 0.38:
                    u = (t - 0.09) / 0.29
                    s = math.sin(u * math.pi)
                    tilt = math.sin(u * math.pi * 2.0) * 1.8
                    self._apply_scale(1.0 + 0.045 * s, angle=tilt, offset_y=-10.5 * s)
                elif t < 0.56:
                    u = (t - 0.38) / 0.18
                    s = math.sin(u * math.pi)
                    self._apply_scale(1.0 + 0.02 * s, offset_y=-4.5 * s)
                else:
                    self._apply_scale(1.0, angle=0.0, offset_y=0.0)

            run_tween(
                self,
                "bounce_3d",
                1350,
                lambda t: t,
                _step,
                on_done=self._finish_tween,
                widget=self,
                respect_low_cap=False,
            )
        except Exception:
            self._tween_active = False
            self._restore_hop_text()
            self._clear_overlay()

    def play_error_shake(self, temp_text=None, restore_text=None):
        if self._waiting_state:
            return
        try:
            import math
            from .app_utils_dialogs import run_tween, cancel_tween, _motion_state
            if _motion_state.get("instant") or not self.isVisible():
                self._restore_hop_text()
                self._clear_overlay()
                return
            cancel_tween(self, "bounce_3d")
            self._tween_active = True
            if temp_text:
                if self._hop_restore_text is None:
                    self._hop_restore_text = restore_text if restore_text is not None else self.text()
                elif restore_text is not None:
                    self._hop_restore_text = restore_text
                self.setText(temp_text)
            self._snap_key = None

            def _step(t):
                if temp_text:
                    if t < 0.48:
                        u = t / 0.48
                        wave = math.sin(u * math.pi * 4.0) * math.exp(-3.2 * u)
                        self._apply_scale(1.0, angle=wave * 3.6, offset_x=wave * 5.0)
                    else:
                        self._apply_scale(1.0, angle=0.0, offset_x=0.0)
                else:
                    wave = math.sin(t * math.pi * 4.0) * math.exp(-3.2 * t)
                    self._apply_scale(1.0, angle=wave * 3.6, offset_x=wave * 5.0)

            run_tween(
                self,
                "bounce_3d",
                1150 if temp_text else 420,
                lambda t: t,
                _step,
                on_done=self._finish_tween,
                widget=self,
                respect_low_cap=False,
            )
        except Exception:
            self._tween_active = False
            self._restore_hop_text()
            self._clear_overlay()

    def paintEvent(self, event):
        if self._suppress_paint:
            return
        super().paintEvent(event)

    def mousePressEvent(self, event):
        super().mousePressEvent(event)
        if event.button() == Qt.MouseButton.LeftButton and self.isEnabled() and not self._waiting_state:
            try:
                from .app_utils_dialogs import run_tween, cancel_tween, _ease_out_cubic, _motion_state
                if _motion_state.get("instant"):
                    return
                cancel_tween(self, "bounce_3d")
                self._tween_active = True
                start_s = self._scale
                target_s = 0.91
                self._snap_key = None
                run_tween(
                    self,
                    "bounce_3d",
                    85,
                    _ease_out_cubic,
                    lambda t, s0=start_s, s1=target_s: self._apply_scale(s0 + (s1 - s0) * t),
                    widget=self,
                )
            except Exception:
                self._tween_active = False
                self._clear_overlay()

    def mouseReleaseEvent(self, event):
        import weakref
        was_left = event.button() == Qt.MouseButton.LeftButton
        if was_left and self.isEnabled() and not self._waiting_state:
            BouncePushButton._last_clicked_ref = weakref.ref(self)
            BouncePushButton._last_clicked_ts = time.monotonic()
            try:
                import math
                from .app_utils_dialogs import run_tween, cancel_tween, _motion_state
                if _motion_state.get("instant"):
                    self._tween_active = False
                    self._clear_overlay()
                else:
                    cancel_tween(self, "bounce_3d")
                    self._tween_active = True
                    start_s = self._scale
                    self._snap_key = None
                    low = bool(_motion_state.get("low"))
                    fast_tap = start_s > 0.955

                    def _step(t):
                        if low:
                            s = start_s + (1.0 - start_s) * (1.0 - (1.0 - t) ** 3)
                        elif fast_tap:
                            if t < 0.24:
                                u = t / 0.24
                                s = start_s + (0.905 - start_s) * (1.0 - (1.0 - u) ** 2)
                            else:
                                u = (t - 0.24) / 0.76
                                s = 1.0 + (-0.095) * math.exp(-3.4 * u) * math.cos(u * math.pi * 2.5)
                        else:
                            amp = min(start_s - 1.0, -0.075)
                            s = 1.0 + amp * math.exp(-3.4 * t) * math.cos(t * math.pi * 2.5)
                        self._apply_scale(s)

                    run_tween(
                        self,
                        "bounce_3d",
                        120 if low else (320 if fast_tap else 280),
                        lambda t: t,
                        _step,
                        on_done=self._finish_tween,
                        widget=self,
                    )
            except Exception:
                self._tween_active = False
                self._clear_overlay()
        super().mouseReleaseEvent(event)

    def showEvent(self, event):
        super().showEvent(event)
        if self._busy_motion and not self._waiting_state and not self._tween_active and not self._busy_timer.isActive():
            self._start_busy_timer()

    def hideEvent(self, event):
        if self._busy_timer.isActive():
            self._busy_timer.stop()
        try:
            from .app_utils_dialogs import cancel_tween
            cancel_tween(self, "bounce_3d")
        except Exception:
            pass
        self._tween_active = False
        self._restore_hop_text()
        self._clear_overlay()
        super().hideEvent(event)

    def changeEvent(self, event):
        super().changeEvent(event)
        if event.type() == QEvent.Type.EnabledChange:
            self.setCursor(Qt.CursorShape.PointingHandCursor if self.isEnabled() else Qt.CursorShape.ArrowCursor)


class _FlightOverlay(QWidget):
    def __init__(self, parent, pix, start, end, size):
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground)
        self.setStyleSheet("background: transparent;")
        self._pix = pix
        self._point = start
        self.setGeometry(QRect(start, size).united(QRect(end, size)))

    def set_position(self, point):
        if point != self._point:
            self._point = point
            self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.drawPixmap(self._point - self.pos(), self._pix)
        painter.end()


class CustomConsoleSelector(QPushButton):
    currentIndexChanged = pyqtSignal(int)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("ConsoleSelector")
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setIconSize(QSize(24, 24))

        self.menu = QMenu(self)
        self.menu.setObjectName("ConsoleCustomMenu")
        self.menu.setCursor(Qt.CursorShape.ArrowCursor)

        self.items = []
        self._current_index = 0
        self._signals_blocked = False
        self._centered = False
        self.commit_early = False
        self._menu_open = False
        self._last_menu_close_ts = 0.0

        self.clicked.connect(self._show_menu)

    def setCentered(self, centered: bool):
        self._centered = bool(centered)
        if self._centered:
            self.setStyleSheet("QPushButton#ConsoleSelector { text-align: center; padding-left: 12px; padding-right: 12px; }")
        else:
            self.setStyleSheet("")
        if 0 <= self._current_index < len(self.items):
            item = self.items[self._current_index]
            prefix = "" if (self._centered and (not item['icon'] or item['icon'].isNull())) else " "
            self.setText(prefix + item['text'])

    def blockSignals(self, b):
        self._signals_blocked = b
        return super().blockSignals(b)

    def changeEvent(self, event):
        super().changeEvent(event)
        if event.type() == QEvent.Type.EnabledChange:
            self.setCursor(Qt.CursorShape.PointingHandCursor if self.isEnabled() else Qt.CursorShape.ArrowCursor)

    def _update_minimum_width(self):
        if not self.items:
            return

        font_metrics = self.fontMetrics()
        max_w = max(
            (font_metrics.horizontalAdvance(" " + str(item['text'])) +
             (28 if (item['icon'] and not item['icon'].isNull()) else 0) + 56)
            for item in self.items
        )
        if max_w > 0:
            max_allowed = self.maximumWidth()
            if 0 < max_allowed < 16777215:
                self.setMinimumWidth(min(max_w, max_allowed))
            else:
                self.setMinimumWidth(min(max_w, 360))

    def addItem(self, icon_or_text, text_or_data=None, user_data=None, userData=None):
        if userData is not None and user_data is None:
            user_data = userData

        if isinstance(icon_or_text, QIcon):
            icon = icon_or_text
            text = str(text_or_data or "")
            data = user_data
        else:
            icon = QIcon()
            text = str(icon_or_text or "")
            data = text_or_data if text_or_data is not None else user_data

        idx = len(self.items)
        action = QAction(text, self.menu)
        action.setData(idx)
        action.setIconVisibleInMenu(True)

        if not icon.isNull():
            action.setIcon(icon)

        self.menu.addAction(action)
        self.items.append({'text': text, 'icon': icon, 'action': action, 'data': data})
        self._update_minimum_width()

        if len(self.items) == 1:
            self.setCurrentIndex(0)

    def insertItem(self, index, icon_or_text, text_or_data=None, user_data=None, userData=None):
        if userData is not None and user_data is None:
            user_data = userData

        if isinstance(icon_or_text, QIcon):
            icon = icon_or_text
            text = str(text_or_data or "")
            data = user_data
        else:
            icon = QIcon()
            text = str(icon_or_text or "")
            data = text_or_data if text_or_data is not None else user_data

        action = QAction(text, self.menu)
        action.setData(index)
        action.setIconVisibleInMenu(True)
        if not icon.isNull():
            action.setIcon(icon)

        if index >= len(self.items):
            self.menu.addAction(action)
            self.items.append({'text': text, 'icon': icon, 'action': action, 'data': data})
        else:
            before_action = self.items[index]['action']
            self.menu.insertAction(before_action, action)
            self.items.insert(index, {'text': text, 'icon': icon, 'action': action, 'data': data})

        for i, itm in enumerate(self.items):
            itm['action'].setData(i)

        self._update_minimum_width()

    def currentData(self, role=None):
        return self.itemData(self._current_index)

    def currentText(self):
        return self.itemText(self._current_index)

    def itemData(self, index, role=None):
        if 0 <= index < len(self.items):
            return self.items[index].get('data')
        return None

    def setItemData(self, index, data, role=None):
        if role is not None and role != Qt.ItemDataRole.UserRole:
            return
        if 0 <= index < len(self.items):
            self.items[index]['data'] = data

    def itemText(self, index):
        if 0 <= index < len(self.items):
            return self.items[index].get('text', "")
        return ""

    def findData(self, data):
        for idx, item in enumerate(self.items):
            if item.get('data') == data:
                return idx
        return -1

    def findText(self, text):
        for idx, item in enumerate(self.items):
            if item.get('text') == text:
                return idx
        return -1

    def clear(self):
        self.menu.clear()
        self.items = []
        self._current_index = 0
        self.setText("")
        self.setIcon(QIcon())

    def setCurrentIndex(self, index):
        if 0 <= index < len(self.items):
            old_idx = self._current_index
            self._current_index = index
            item = self.items[index]
            prefix = "" if (self._centered and (not item['icon'] or item['icon'].isNull())) else " "
            self.setText(prefix + item['text'])
            if item['icon'] and not item['icon'].isNull():
                self.setIcon(item['icon'])
            else:
                self.setIcon(QIcon())

            self._update_minimum_width()

            if not self._signals_blocked and old_idx != index:
                self.currentIndexChanged.emit(index)

    def currentIndex(self):
        return self._current_index

    def count(self):
        return len(self.items)

    def setItemIcon(self, index, icon):
        if 0 <= index < len(self.items):
            self.items[index]['icon'] = icon
            self.items[index]['action'].setIcon(icon)
            self.items[index]['action'].setIconVisibleInMenu(True)
            if (
                self._current_index == index
                and getattr(self, "_transition_card", None) is None
                and getattr(self, "_transition_out_card", None) is None
            ):
                self.setIcon(icon)
            self._update_minimum_width()

    def setItemText(self, index, text):
        if 0 <= index < len(self.items):
            self.items[index]['text'] = text
            self.items[index]['action'].setText(text)
            if (
                self._current_index == index
                and getattr(self, "_transition_card", None) is None
                and getattr(self, "_transition_out_card", None) is None
            ):
                item = self.items[index]
                prefix = "" if (self._centered and (not item['icon'] or item['icon'].isNull())) else " "
                self.setText(prefix + text)
            self._update_minimum_width()

    def _animate_menu_popup(self, menu_widget, target_pos):
        try:
            is_linux = sys.platform.startswith("linux")
            if is_linux:
                is_wayland = QApplication.platformName().lower().startswith("wayland")
                if not is_wayland:
                    menu_widget.move(target_pos)
                return
            from .app_utils_dialogs import run_tween, cancel_tween, _ease_out_cubic
            cancel_tween(menu_widget, "menu_popup")
            start_pos = QPoint(target_pos.x(), target_pos.y() - 8)
            menu_widget.move(start_pos)
            sx, sy = start_pos.x(), start_pos.y()
            dx, dy = target_pos.x() - sx, target_pos.y() - sy
            menu_widget.setWindowOpacity(0.0)

            def _step(v):
                clamped = max(0.0, min(1.0, v))
                menu_widget.move(int(round(sx + dx * v)), int(round(sy + dy * v)))
                menu_widget.setWindowOpacity(clamped)

            run_tween(menu_widget, "menu_popup", 140, _ease_out_cubic, _step, widget=self)
        except Exception:
            try:
                if not (sys.platform.startswith("linux") and QApplication.platformName().lower().startswith("wayland")):
                    menu_widget.move(target_pos)
                if not sys.platform.startswith("linux"):
                    menu_widget.setWindowOpacity(1.0)
            except Exception:
                pass

    def _play_transition_animation(self, new_index, on_finished=None, global_start=None, old_text=None, old_icon=None):
        try:
            top_win = self.window()
            if not top_win or not self.isVisible() or global_start is None:
                if on_finished:
                    on_finished()
                return

            self._discard_transition(flush=False)

            start_pt = top_win.mapFromGlobal(global_start)
            end_pt = self.mapTo(top_win, QPoint(0, 0))

            new_item = self.items[new_index]
            if old_text is None:
                old_text = self.text()
            if old_icon is None:
                old_icon = self.icon()

            self._transition_text = old_text
            self._transition_icon = old_icon
            self._freeze_size()
            self.setText("")
            self.setIcon(QIcon())

            from .app_utils_dialogs import run_tween, _ease_out_cubic, _ease_in_out_quad

            base_ss = self.styleSheet()
            card_ss = (
                f"{base_ss}\nQPushButton#ConsoleSelector {{ background-color: transparent; border-color: transparent; }}"
            )
            w, h = self.width(), self.height()
            start_out = None

            if old_text or (old_icon and not old_icon.isNull()):
                out_card = QPushButton(self)
                out_card.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
                out_card.setFocusPolicy(Qt.FocusPolicy.NoFocus)
                out_card.setObjectName(self.objectName())
                out_card.setFont(self.font())
                out_card.setIconSize(self.iconSize())
                out_card.setStyleSheet(card_ss)
                out_card.setText(old_text)
                if old_icon and not old_icon.isNull():
                    out_card.setIcon(old_icon)
                out_card.setGeometry(0, 0, w, h)
                out_effect = QGraphicsOpacityEffect(out_card)
                out_effect.setOpacity(1.0)
                out_card.setGraphicsEffect(out_effect)
                out_card.show()
                self._transition_out_card = out_card

                def _step_out(v):
                    out_effect.setOpacity(max(0.0, 1.0 - v))
                    out_card.move(0, int(round(-6.0 * v)))

                def _done_out():
                    if getattr(self, "_transition_out_card", None) is out_card:
                        self._transition_out_card = None
                    out_card.hide()
                    out_card.deleteLater()

                def start_out():
                    run_tween(self, "selector_out", 200, _ease_in_out_quad, _step_out, on_done=_done_out, widget=self, respect_low_cap=False)

            has_icon = bool(new_item['icon'] and not new_item['icon'].isNull())
            lead = "" if (self._centered and not has_icon) else " "
            source = QPushButton(self)
            source.setObjectName(self.objectName())
            source.setFont(self.font())
            source.setIconSize(self.iconSize())
            source.setStyleSheet(card_ss)
            source.setText(lead + new_item['text'])
            if has_icon:
                source.setIcon(new_item['icon'])
            source.resize(w, h)
            source.ensurePolished()
            dpr = self.devicePixelRatioF()
            pix = QPixmap(int(round(w * dpr)), int(round(h * dpr)))
            pix.setDevicePixelRatio(dpr)
            pix.fill(Qt.GlobalColor.transparent)
            source.render(pix, QPoint(), QRegion(), QWidget.RenderFlag.DrawChildren)
            source.setParent(None)
            source.deleteLater()

            anim_card = _FlightOverlay(top_win, pix, start_pt, end_pt, QSize(w, h))
            self._transition_card = anim_card
            if self.commit_early:
                self._flush_pending_emit()
            anim_card.show()
            anim_card.raise_()
            if start_out is not None:
                start_out()

            sx, sy = start_pt.x(), start_pt.y()
            dx, dy = end_pt.x() - sx, end_pt.y() - sy
            duration = int(min(380, 240 + math.hypot(dx, dy) * 0.45))

            def _move_card(v):
                anim_card.set_position(QPoint(int(round(sx + dx * v)), int(round(sy + dy * v))))

            def cleanup():
                self._unfreeze_size()
                self._transition_text = None
                self._transition_icon = None
                if on_finished:
                    on_finished()
                self._restore_after_transition()

            run_tween(
                self,
                "selector_card",
                duration,
                _ease_in_out_quad,
                _move_card,
                on_done=cleanup,
                widget=self,
                respect_low_cap=False,
            )
        except Exception:
            self._restore_after_transition()
            if on_finished:
                on_finished()

    def _flush_pending_emit(self):
        idx = getattr(self, "_pending_emit_idx", None)
        self._pending_emit_idx = None
        if idx is not None:
            self.currentIndexChanged.emit(idx)

    def _freeze_size(self):
        if getattr(self, "_frozen_limits", None) is not None:
            return
        self._frozen_limits = (self.minimumSize(), self.maximumSize())
        size = self.size()
        self.setFixedSize(size)

    def _unfreeze_size(self):
        limits = getattr(self, "_frozen_limits", None)
        if limits is None:
            return
        self._frozen_limits = None
        self.setMinimumSize(limits[0])
        self.setMaximumSize(limits[1])

    def _discard_transition(self, flush=True):
        from .app_utils_dialogs import cancel_tween
        cancel_tween(self, "selector_card")
        cancel_tween(self, "selector_out")
        self._restore_after_transition()
        if flush:
            self._flush_pending_emit()

    def _restore_after_transition(self):
        self._unfreeze_size()
        out_card = getattr(self, "_transition_out_card", None)
        if out_card is not None:
            self._transition_out_card = None
            out_card.hide()
            out_card.deleteLater()
        card = getattr(self, "_transition_card", None)
        if card is not None:
            self._transition_card = None
            card.hide()
            card.deleteLater()
            text = getattr(self, "_transition_text", None)
            if text is not None and not self.text():
                self.setText(text)
                icon = getattr(self, "_transition_icon", None)
                if icon is not None:
                    self.setIcon(icon)
        self._transition_text = None

    def _resolve_menu_theme_colors(self):
        top_win = self.window()
        theme_pref = "dark"
        accent = "#C4A1FF"
        if top_win and hasattr(top_win, "config"):
            theme_pref = str(top_win.config.get("theme", "auto")).lower()
            if theme_pref == "auto":
                if hasattr(top_win, "get_effective_is_dark"):
                    theme_pref = "dark" if top_win.get_effective_is_dark() else "light"
                else:
                    theme_pref = "dark"
            if hasattr(top_win, "get_current_accent_color"):
                accent = top_win.get_current_accent_color()

        if theme_pref == "light":
            return {
                "bg": "#FFFFFF",
                "border": "#CED4DA",
                "text": "#212529",
                "hover_bg": "#E9ECEF",
                "hover_text": "#212529",
                "active_border": accent,
                "sb_handle": "#CED4DA",
                "sb_hover": "#ADB5BD",
            }
        elif theme_pref == "oled":
            return {
                "bg": "#000000",
                "border": "#333333",
                "text": "#E0E0E0",
                "hover_bg": "#151518",
                "hover_text": "#FFFFFF",
                "active_border": accent,
                "sb_handle": "#333333",
                "sb_hover": "#424242",
            }
        return {
            "bg": "#32323A",
            "border": "#555560",
            "text": "#E8E8E8",
            "hover_bg": "#4A4A54",
            "hover_text": "#FFFFFF",
            "active_border": accent,
            "sb_handle": "#5A5A66",
            "sb_hover": "#70707D",
        }

    def _show_scrollable_menu(self):
        colors = self._resolve_menu_theme_colors()
        popup_menu = QMenu(self)
        popup_menu.setObjectName("ConsoleCustomMenu")
        popup_menu.setWindowFlags(
            popup_menu.windowFlags()
            | Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.NoDropShadowWindowHint
        )
        popup_menu.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)

        menu_width = max(self.width(), 120)
        popup_menu.setStyleSheet(f"""
            QMenu#ConsoleCustomMenu {{
                background-color: {colors['bg']};
                border: 1px solid {colors['border']};
                border-radius: 8px;
                padding: 4px;
            }}
        """)

        scroll_area = QScrollArea(popup_menu)
        scroll_area.setWidgetResizable(True)
        scroll_area.setFrameShape(QFrame.Shape.NoFrame)
        scroll_area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll_area.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        scroll_area.setFixedWidth(menu_width - 10)
        scroll_area.setStyleSheet(f"""
            QScrollArea {{
                border: none;
                background: transparent;
            }}
            QScrollBar:vertical {{
                border: none;
                background: transparent;
                width: 6px;
                margin: 2px 0px;
            }}
            QScrollBar::handle:vertical {{
                background: {colors['sb_handle']};
                min-height: 28px;
                border-radius: 3px;
            }}
            QScrollBar::handle:vertical:hover {{
                background: {colors['sb_hover']};
            }}
            QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical,
            QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {{
                height: 0px;
                background: transparent;
            }}
        """)

        container = QWidget()
        container.setStyleSheet("background: transparent;")
        vbox = QVBoxLayout(container)
        vbox.setContentsMargins(2, 2, 4 if len(self.items) > 7 else 2, 2)
        vbox.setSpacing(2)

        align_css = "center" if self._centered else "left"
        item_css = f"""
            QPushButton {{
                background-color: transparent;
                color: {colors['text']};
                border: 1px solid transparent;
                border-radius: 8px;
                padding: 8px 16px;
                text-align: {align_css};
                font-size: {CW_TRANS_FONT_SIZE};
                font-weight: 500;
                min-height: 24px;
            }}
            QPushButton:hover {{
                background-color: {colors['hover_bg']};
                color: {colors['hover_text']};
                border: 1px solid {colors['border']};
            }}
        """
        active_item_css = f"""
            QPushButton {{
                background-color: {colors['hover_bg']};
                color: {colors['hover_text']};
                border: 1px solid {colors['active_border']};
                border-radius: 8px;
                padding: 8px 16px;
                text-align: {align_css};
                font-size: {CW_TRANS_FONT_SIZE};
                font-weight: {CW_TRANS_WEIGHT};
                min-height: 24px;
            }}
            QPushButton:hover {{
                background-color: {colors['hover_bg']};
                color: {colors['hover_text']};
                border: 1px solid {colors['active_border']};
            }}
        """

        chosen = {"idx": None, "global_pt": None}
        active_btn = None

        for i, item in enumerate(self.items):
            has_icon = bool(item['icon'] and not item['icon'].isNull())
            btn_label = (" " + item['text']) if (has_icon and not self._centered) else item['text']
            btn = QPushButton(btn_label, container)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            if has_icon:
                btn.setIcon(item['icon'])
                btn.setIconSize(QSize(24, 24))
            btn.setStyleSheet(active_item_css if i == self._current_index else item_css)

            def on_item_clicked(checked=False, idx=i, b=btn):
                chosen["idx"] = idx
                dx = (b.width() - self.width()) // 2 if self._centered else 0
                dy = (b.height() - self.height()) // 2
                chosen["global_pt"] = b.mapToGlobal(QPoint(dx, dy))
                popup_menu.close()

            btn.clicked.connect(on_item_clicked)
            vbox.addWidget(btn)
            if i == self._current_index:
                active_btn = btn

        scroll_area.setWidget(container)
        container.adjustSize()

        total_content_h = container.sizeHint().height() + 4
        visible_h = min(300, max(44, total_content_h))
        scroll_area.setFixedHeight(visible_h)

        widget_action = QWidgetAction(popup_menu)
        widget_action.setDefaultWidget(scroll_area)
        popup_menu.addAction(widget_action)

        pos = self.mapToGlobal(QPoint(0, self.height() + 4))

        def on_popup_shown():
            self._animate_menu_popup(popup_menu, pos)
            vbar = scroll_area.verticalScrollBar()
            if active_btn is not None and vbar and vbar.maximum() > 0:
                viewport_h = scroll_area.viewport().height()
                target_val = active_btn.y() - (viewport_h // 2) + (active_btn.height() // 2)
                target_val = max(0, min(vbar.maximum(), target_val))
                start_val = max(0, target_val - 40) if target_val > 0 else 0
                vbar.setValue(start_val)
                if start_val != target_val:
                    from .app_utils_dialogs import run_tween, _ease_out_cubic
                    delta_s = target_val - start_val
                    run_tween(
                        popup_menu,
                        "popup_scroll",
                        160,
                        _ease_out_cubic,
                        lambda v, s=start_val, d=delta_s: vbar.setValue(int(round(s + d * v))),
                        widget=popup_menu,
                    )

        self._menu_open = True
        self.setDown(False)
        try:
            QTimer.singleShot(0, on_popup_shown)
            popup_menu.exec(pos)
        finally:
            self._menu_open = False
            self._last_menu_close_ts = time.monotonic()
            self.setDown(False)
            popup_menu.deleteLater()
            try:
                from .app_utils_dialogs import refresh_cursor_at_mouse
                QTimer.singleShot(0, refresh_cursor_at_mouse)
            except Exception:
                pass

        sel_idx = chosen["idx"]
        if sel_idx is not None and 0 <= sel_idx < len(self.items):
            if self._current_index != sel_idx:
                prev_text = self.text()
                prev_icon = self.icon()

                def _commit_visual():
                    if not (0 <= sel_idx < len(self.items)):
                        return
                    cur_item = self.items[sel_idx]
                    prefix = "" if (self._centered and (not cur_item['icon'] or cur_item['icon'].isNull())) else " "
                    self.setText(prefix + cur_item['text'])
                    self.setIcon(cur_item['icon'] if (cur_item['icon'] and not cur_item['icon'].isNull()) else QIcon())
                    self._update_minimum_width()
                    self._flush_pending_emit()

                self._discard_transition()
                self._current_index = sel_idx
                self._pending_emit_idx = None if self._signals_blocked else sel_idx
                self._play_transition_animation(
                    sel_idx,
                    on_finished=_commit_visual,
                    global_start=chosen["global_pt"],
                    old_text=prev_text,
                    old_icon=prev_icon,
                )

    def _show_menu(self):
        if not self.isEnabled() or not self.items:
            return
        if self._menu_open or (time.monotonic() - self._last_menu_close_ts) < 0.25:
            return
        self._show_scrollable_menu()


def launch_updater(parent_window=None, tr_func=None):
    if not callable(tr_func):
        tr_func = getattr(parent_window, "T", None) or (lambda key: _T(key, detect_system_language()))

    if parent_window:
        if getattr(parent_window, "worker", None) is not None and parent_window.worker.isRunning():
            block_box = QMessageBox(parent_window)
            if hasattr(parent_window, "get_app_icon"):
                block_box.setWindowIcon(parent_window.get_app_icon())
            block_box.setIcon(QMessageBox.Icon.Information)
            block_box.setWindowTitle(tr_func("close_blocked_title"))
            block_box.setText(tr_func("close_blocked_msg"))
            block_box.addButton(tr_func("btn_ok"), QMessageBox.ButtonRole.AcceptRole)
            block_box.exec()
            return False

        confirm_box = QMessageBox(parent_window)
        if hasattr(parent_window, "get_app_icon"):
            confirm_box.setWindowIcon(parent_window.get_app_icon())
        confirm_box.setIcon(QMessageBox.Icon.Question)
        confirm_box.setWindowTitle(tr_func("title_confirm"))
        confirm_box.setText(tr_func("upd_msg_handoff_warn"))
        btn_yes = confirm_box.addButton(tr_func("btn_yes"), QMessageBox.ButtonRole.YesRole)
        confirm_box.addButton(tr_func("btn_no"), QMessageBox.ButtonRole.NoRole)
        confirm_box.setDefaultButton(btn_yes)
        confirm_box.exec()

        if confirm_box.clickedButton() != btn_yes:
            return False

        if hasattr(parent_window, "config"):
            try:
                save_config(parent_window.config)
            except Exception:
                pass
        parent_window._is_restarting = True

    is_frozen = getattr(sys, "frozen", False)

    clean_env = build_clean_subprocess_env(set_appimage_extract=True)

    if parent_window and hasattr(parent_window, "app_lock") and parent_window.app_lock.isLocked():
        try:
            parent_window.app_lock.unlock()
        except Exception:
            pass

    if is_frozen:
        appimage_env = os.environ.get("ORIGINAL_APPIMAGE") or os.environ.get("APPIMAGE")
        if appimage_env and os.path.exists(appimage_env):
            current_exe = os.path.abspath(appimage_env)
            base_dir = os.path.dirname(current_exe)
            orig_target = current_exe
            clean_env["ORIGINAL_APPIMAGE"] = current_exe
        elif sys.platform == "darwin" and ".app" in os.path.abspath(sys.executable):
            current_exe = os.path.abspath(sys.executable)
            mac_bundle = get_mac_app_bundle_path(current_exe)
            base_dir = mac_bundle
            orig_target = mac_bundle
        else:
            current_exe = os.path.abspath(sys.executable)
            base_dir = os.path.dirname(current_exe)
            orig_target = current_exe

        if sys.platform.startswith("linux"):
            clean_env["ORIGINAL_APPIMAGE"] = orig_target
            try:
                st = os.stat(current_exe)
                os.chmod(current_exe, st.st_mode | stat.S_IEXEC | 0o755)
            except Exception:
                pass

        args = [current_exe, "--updater", "--install-dir", base_dir, "--original-target", orig_target]
        kwargs = {
            "cwd": os.path.expanduser("~"),
            "env": clean_env,
            "stdin": subprocess.DEVNULL,
            "stdout": subprocess.DEVNULL,
            "stderr": subprocess.DEVNULL,
        }
        if sys.platform == "win32":
            kwargs["creationflags"] = 0x00000008 | 0x00000200
        else:
            kwargs["start_new_session"] = True
            if sys.platform.startswith("linux"):
                kwargs["close_fds"] = True

        debug_log_path = os.path.join(str(APPDATA_DIR), "updater_debug.log")

        def _verify_spawn(cmd_args, spawn_kwargs, label):
            log_f = None
            try:
                os.makedirs(str(APPDATA_DIR), exist_ok=True)
                log_f = open(debug_log_path, "w+", encoding="utf-8", errors="replace")
            except Exception:
                log_f = None

            local_kwargs = dict(spawn_kwargs)
            if log_f is not None:
                local_kwargs["stdout"] = log_f
                local_kwargs["stderr"] = subprocess.STDOUT

            try:
                proc = subprocess.Popen(cmd_args, **local_kwargs)
                for _ in range(12):
                    QApplication.processEvents()
                    time.sleep(0.1)
                    if proc.poll() is not None:
                        break

                alive = (proc.poll() is None)
                if alive and sys.platform.startswith("linux"):
                    alive = os.path.exists(f"/proc/{proc.pid}")

                if alive:
                    if log_f is not None:
                        try:
                            log_f.close()
                        except Exception:
                            pass
                    return True, ""

                rc = proc.returncode
                if rc == 0:
                    if log_f is not None:
                        try:
                            log_f.close()
                        except Exception:
                            pass
                    return True, ""
                out_txt = ""
                if log_f is not None:
                    try:
                        log_f.flush()
                        log_f.seek(0)
                        out_txt = log_f.read().strip()
                        log_f.close()
                    except Exception:
                        pass
                return False, tr_func("launch_exit_code").format(label=label, code=rc, output=out_txt or tr_func("launch_no_output"))
            except Exception as exc:
                out_txt = ""
                if log_f is not None:
                    try:
                        log_f.flush()
                        log_f.seek(0)
                        out_txt = log_f.read().strip()
                        log_f.close()
                    except Exception:
                        pass
                return False, tr_func("launch_exception").format(label=label, error=repr(exc), output=out_txt or tr_func("launch_no_output"))

        launched_ok = False
        error_reasons = []

        if sys.platform.startswith("linux"):
            launched_ok, err_msg = _verify_spawn(args, kwargs, tr_func("launch_attempt").format(number=1))
            if not launched_ok:
                error_reasons.append(err_msg)
                fallback_env = clean_env.copy()
                fallback_env.pop("APPIMAGE_EXTRACT_AND_RUN", None)
                fallback_kwargs = dict(kwargs)
                fallback_kwargs["env"] = fallback_env
                launched_ok, err_msg_fb = _verify_spawn(args, fallback_kwargs, tr_func("launch_attempt").format(number=2))
                if not launched_ok:
                    error_reasons.append(err_msg_fb)
        else:
            launched_ok, err_msg = _verify_spawn(args, kwargs, tr_func("launch_attempt").format(number=1))
            if not launched_ok:
                error_reasons.append(err_msg)

        if not launched_ok:
            if parent_window:
                parent_window._is_restarting = False
                if hasattr(parent_window, "app_lock"):
                    try:
                        parent_window.app_lock.tryLock(100)
                    except Exception:
                        pass
                err_box = QMessageBox(parent_window)
                if hasattr(parent_window, "get_app_icon"):
                    err_box.setWindowIcon(parent_window.get_app_icon())
                err_box.setIcon(QMessageBox.Icon.Critical)
                err_box.setWindowTitle(tr_func("msg_error_title"))
                err_box.setText(tr_func("upd_err_launch"))
                err_box.setDetailedText("\n\n".join(
                    [tr_func("launch_fail_details").format(target=current_exe, command=" ".join(args))] + error_reasons
                ))
                err_box.addButton(tr_func("btn_ok"), QMessageBox.ButtonRole.AcceptRole)
                err_box.exec()
            return False

        if parent_window:
            parent_window.hide()
        QApplication.processEvents()
        time.sleep(0.15)
        if parent_window:
            parent_window.close()
        if QApplication.instance():
            QApplication.instance().quit()
        return True

    base_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    updater_path = os.path.join(base_dir, "Updater.py")

    if not os.path.exists(updater_path):
        base_dir = os.path.dirname(os.path.abspath(sys.argv[0]))
        updater_path = os.path.join(base_dir, "Updater.py")

    if not os.path.exists(updater_path):
        if parent_window:
            parent_window._is_restarting = False
            err_box = QMessageBox(parent_window)
            if hasattr(parent_window, "get_app_icon"):
                err_box.setWindowIcon(parent_window.get_app_icon())
            err_box.setIcon(QMessageBox.Icon.Critical)
            err_box.setWindowTitle(tr_func("msg_error_title"))
            err_box.setText(tr_func("upd_err_missing_script").format(updater_path))
            err_box.addButton(tr_func("btn_ok"), QMessageBox.ButtonRole.AcceptRole)
            err_box.exec()
        return False

    main_script = os.path.join(base_dir, "run_TriCoreDownloader.py")
    orig_target = main_script if os.path.exists(main_script) else os.path.abspath(sys.argv[0])

    target_script = updater_path
    try:
        appdata_dir = str(APPDATA_DIR)
        os.makedirs(appdata_dir, exist_ok=True)
        temp_updater = os.path.join(appdata_dir, "TempUpdater.py")
        shutil.copy2(updater_path, temp_updater)
        for _ in range(10):
            if os.path.exists(temp_updater) and os.path.getsize(temp_updater) > 0:
                target_script = temp_updater
                break
            time.sleep(0.05)
    except Exception:
        target_script = updater_path

    kwargs = {
        "cwd": os.path.expanduser("~"),
        "env": clean_env,
        "stdin": subprocess.DEVNULL,
        "stdout": subprocess.DEVNULL,
        "stderr": subprocess.DEVNULL,
    }
    if sys.platform == "win32":
        kwargs["creationflags"] = 0x00000008 | 0x00000200
    else:
        kwargs["start_new_session"] = True
        if sys.platform.startswith("linux"):
            kwargs["close_fds"] = True

    debug_log_path = os.path.join(str(APPDATA_DIR), "updater_debug.log")

    def _verify_script_spawn(script_file, label):
        log_f = None
        try:
            os.makedirs(str(APPDATA_DIR), exist_ok=True)
            log_f = open(debug_log_path, "w+", encoding="utf-8", errors="replace")
        except Exception:
            log_f = None

        local_kwargs = dict(kwargs)
        if log_f is not None:
            local_kwargs["stdout"] = log_f
            local_kwargs["stderr"] = subprocess.STDOUT

        cmd = [sys.executable, script_file, "--install-dir", base_dir, "--original-target", orig_target]
        try:
            proc = subprocess.Popen(cmd, **local_kwargs)
            for _ in range(12):
                QApplication.processEvents()
                time.sleep(0.1)
                if proc.poll() is not None:
                    break

            alive = (proc.poll() is None)
            if alive and sys.platform.startswith("linux"):
                alive = os.path.exists(f"/proc/{proc.pid}")

            if alive:
                if log_f is not None:
                    try:
                        log_f.close()
                    except Exception:
                        pass
                return True, ""

            rc = proc.returncode
            if rc == 0:
                if log_f is not None:
                    try:
                        log_f.close()
                    except Exception:
                        pass
                return True, ""
            out_txt = ""
            if log_f is not None:
                try:
                    log_f.flush()
                    log_f.seek(0)
                    out_txt = log_f.read().strip()
                    log_f.close()
                except Exception:
                    pass
            return False, tr_func("launch_exit_code").format(label=label, code=rc, output=out_txt or tr_func("launch_no_output"))
        except Exception as exc:
            out_txt = ""
            if log_f is not None:
                try:
                    log_f.flush()
                    log_f.seek(0)
                    out_txt = log_f.read().strip()
                    log_f.close()
                except Exception:
                    pass
            return False, tr_func("launch_exception").format(label=label, error=repr(exc), output=out_txt or tr_func("launch_no_output"))

    error_reasons = []
    launched_ok, err_msg = _verify_script_spawn(target_script, tr_func("launch_attempt").format(number=1))
    if not launched_ok:
        error_reasons.append(err_msg)
        if target_script != updater_path:
            launched_ok, err_msg_b = _verify_script_spawn(updater_path, tr_func("launch_attempt").format(number=2))
            if not launched_ok:
                error_reasons.append(err_msg_b)

    if not launched_ok:
        if parent_window:
            parent_window._is_restarting = False
            if hasattr(parent_window, "app_lock"):
                try:
                    parent_window.app_lock.tryLock(100)
                except Exception:
                    pass
            err_box = QMessageBox(parent_window)
            if hasattr(parent_window, "get_app_icon"):
                err_box.setWindowIcon(parent_window.get_app_icon())
            err_box.setIcon(QMessageBox.Icon.Critical)
            err_box.setWindowTitle(tr_func("msg_error_title"))
            err_box.setText(tr_func("upd_err_launch"))
            err_box.setDetailedText("\n\n".join(
                [tr_func("launch_fail_details").format(target=target_script, command=f"{sys.executable} {target_script}")] + error_reasons
            ))
            err_box.addButton(tr_func("btn_ok"), QMessageBox.ButtonRole.AcceptRole)
            err_box.exec()
        return False

    if parent_window:
        parent_window.hide()
    QApplication.processEvents()
    time.sleep(0.15)
    if parent_window:
        parent_window.close()
    if QApplication.instance():
        QApplication.instance().quit()

    return True


class EulaDialog(QDialog):
    def __init__(self, parent, is_first_time, translation_func):
        super().__init__(parent)
        self.parent_app = parent
        self.T = translation_func
        self.is_first_time = is_first_time
        self.dont_show_again = False

        self.setWindowTitle(self.T("eula_title"))
        self.setProperty("tcdNoHeySound", True)
        self.setModal(True)
        self.setWindowModality(Qt.WindowModality.ApplicationModal)
        self.setMinimumWidth(600)
        self.setWindowFlags(Qt.WindowType.Dialog | Qt.WindowType.WindowTitleHint | Qt.WindowType.WindowCloseButtonHint)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(32, 32, 32, 32)
        layout.setSpacing(24)

        lang_layout = QHBoxLayout()
        lang_layout.addStretch()
        self.combo_lang = QComboBox()
        for lang_code, lang_name in available_languages():
            self.combo_lang.addItem(lang_name, lang_code)

        current_idx = self.combo_lang.findData(config_code(self.parent_app.config.get("lang")))
        self.combo_lang.setCurrentIndex(current_idx if current_idx >= 0 else 0)
        self.combo_lang.currentIndexChanged.connect(self.change_language)

        lang_layout.addWidget(self.combo_lang)
        layout.addLayout(lang_layout)

        msg = self.T("eula_first") if is_first_time else self.T("eula_return")

        self.lbl_msg = QLabel(msg)
        self.lbl_msg.setWordWrap(True)
        self.lbl_msg.setObjectName("DialogText")
        layout.addWidget(self.lbl_msg)

        btn_layout = QHBoxLayout()
        btn_layout.setContentsMargins(0, 0, 0, 0)
        btn_layout.setSpacing(12)
        btn_layout.addStretch()

        if is_first_time:
            self.btn_ok = QPushButton(self.T("btn_ok_cont"))
            self.btn_ok.setObjectName("btnEulaOk")
            self.btn_ok.setCursor(Qt.CursorShape.PointingHandCursor)
            self.btn_ok.clicked.connect(self.accept)

            self.btn_no = QPushButton(self.T("btn_no_quit"))
            self.btn_no.setObjectName("btnEulaCancel")
            self.btn_no.setCursor(Qt.CursorShape.PointingHandCursor)
            self.btn_no.clicked.connect(self.reject)

            btn_layout.addWidget(self.btn_ok)
            btn_layout.addWidget(self.btn_no)
        else:
            self.btn_ok = QPushButton(self.T("btn_ok_only"))
            self.btn_ok.setObjectName("btnEulaOk")
            self.btn_ok.setCursor(Qt.CursorShape.PointingHandCursor)
            self.btn_ok.clicked.connect(self.accept)

            self.btn_never = QPushButton(self.T("btn_never_again"))
            self.btn_never.setCursor(Qt.CursorShape.PointingHandCursor)
            self.btn_never.clicked.connect(self.accept_never_again)

            btn_layout.addWidget(self.btn_ok)
            btn_layout.addWidget(self.btn_never)

        layout.addLayout(btn_layout)

    def showEvent(self, event):
        super().showEvent(event)
        QTimer.singleShot(50, self._force_foreground)

    def _force_foreground(self):
        self.raise_()
        self.activateWindow()

    def accept_never_again(self):
        self.dont_show_again = True
        self.accept()

    def change_language(self, index):
        new_lang = self.combo_lang.itemData(index) or config_code(None)
        self.parent_app.config["lang"] = new_lang
        save_config(self.parent_app.config)

        if hasattr(self.parent_app, "reload_locales"):
            self.parent_app.reload_locales()

        self.setWindowTitle(self.T("eula_title"))
        msg = self.T("eula_first") if self.is_first_time else self.T("eula_return")
        self.lbl_msg.setText(msg)

        if self.is_first_time:
            self.btn_ok.setText(self.T("btn_ok_cont"))
            self.btn_no.setText(self.T("btn_no_quit"))
        else:
            self.btn_ok.setText(self.T("btn_ok_only"))
            self.btn_never.setText(self.T("btn_never_again"))

        if hasattr(self.parent_app, "retranslate_ui"):
            self.parent_app.retranslate_ui()

        for combo_attr in ("combo_lang", "combo_welcome_lang"):
            if hasattr(self.parent_app, combo_attr):
                combo = getattr(self.parent_app, combo_attr)
                combo.blockSignals(True)
                target_idx = combo.findData(new_lang)
                if target_idx >= 0:
                    combo.setCurrentIndex(target_idx)
                combo.blockSignals(False)


class ClickableLineEdit(QLineEdit):
    clicked = pyqtSignal()

    def __init__(self, text=""):
        super().__init__(text)
        self.setReadOnly(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setMinimumHeight(36)
        self.setAcceptDrops(True)

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self.clicked.emit()
            event.accept()
            return
        super().mousePressEvent(event)

    def dragEnterEvent(self, event):
        if event.mimeData().hasUrls():
            event.acceptProposedAction()
        else:
            event.ignore()

    def dragMoveEvent(self, event):
        if event.mimeData().hasUrls():
            event.acceptProposedAction()
        else:
            event.ignore()

    def dropEvent(self, event):
        if event.mimeData().hasUrls():
            urls = event.mimeData().urls()
            if urls:
                local_path = urls[0].toLocalFile()
                if local_path:
                    norm_path = os.path.normpath(local_path)
                    self.setText(norm_path)
                    event.acceptProposedAction()
                    return
        event.ignore()


class WelcomeConsoleButton(QPushButton):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._hover_suppress_paint = False
        self._hover_overlay = None
        self._hover_scale = 1.0
        self._hover_offset_y = 0.0
        self._hover_pm = None

    def _capture_hover_pixmap(self):
        w, h = self.width(), self.height()
        if w <= 0 or h <= 0:
            return None
        dpr = max(1.0, float(self.devicePixelRatioF()))
        pm = QPixmap(max(1, int(round(w * dpr))), max(1, int(round(h * dpr))))
        pm.setDevicePixelRatio(dpr)
        pm.fill(Qt.GlobalColor.transparent)
        prev = self._hover_suppress_paint
        self._hover_suppress_paint = False
        try:
            self.render(pm, flags=QWidget.RenderFlag.DrawChildren)
        finally:
            self._hover_suppress_paint = prev
        return pm

    def _clear_hover_overlay(self):
        try:
            from .app_utils_dialogs import cancel_tween
            cancel_tween(self, "welcome_hover")
        except Exception:
            pass
        ov = self._hover_overlay
        self._hover_overlay = None
        self._hover_pm = None
        self._hover_suppress_paint = False
        self._hover_scale = 1.0
        self._hover_offset_y = 0.0
        if ov is not None:
            try:
                ov.hide()
                ov.deleteLater()
            except RuntimeError:
                pass
        try:
            self.update()
        except RuntimeError:
            pass

    def _apply_hover_frame(self, scale, offset_y):
        parent = self.parentWidget()
        if parent is None or not self.isVisible() or not self.isEnabled():
            self._clear_hover_overlay()
            return
        if self._hover_pm is None:
            self._hover_pm = self._capture_hover_pixmap()
        if self._hover_pm is None:
            return
        self._hover_scale = scale
        self._hover_offset_y = offset_y
        pad_x, pad_y = 16, 14
        rect = self.geometry().adjusted(-pad_x, -pad_y, pad_x, pad_y)
        created = False
        if self._hover_overlay is None or self._hover_overlay.parentWidget() is not parent:
            old_ov = self._hover_overlay
            if old_ov is not None:
                try:
                    old_ov.hide()
                    old_ov.deleteLater()
                except RuntimeError:
                    pass
            self._hover_overlay = _BounceOverlay(parent, self._hover_pm, self.size())
            created = True
        if created or self._hover_overlay.geometry() != rect:
            self._hover_overlay.setGeometry(rect)
        if created or not self._hover_overlay.isVisible():
            self._hover_overlay.raise_()
            self._hover_overlay.show()
        if not self._hover_suppress_paint:
            self._hover_suppress_paint = True
            self.update()
        self._hover_overlay.set_frame(scale, self._hover_pm, self.size(), offset_y=offset_y)

    def _animate_hover(self, entering):
        if not self.isEnabled() or not self.isVisible() or self.graphicsEffect() is not None:
            self._clear_hover_overlay()
            return
        try:
            from .app_utils_dialogs import run_tween, cancel_tween, _ease_out_cubic, _motion_state
            if _motion_state.get("instant"):
                self._clear_hover_overlay()
                return
            cancel_tween(self, "welcome_hover")
            self._hover_pm = None
            s0 = self._hover_scale
            y0 = self._hover_offset_y
            s1 = 1.045 if entering else 1.0
            y1 = -2.5 if entering else 0.0

            def _step(v):
                self._apply_hover_frame(s0 + (s1 - s0) * v, y0 + (y1 - y0) * v)

            def _done():
                if not entering:
                    self._clear_hover_overlay()

            run_tween(
                self,
                "welcome_hover",
                140,
                _ease_out_cubic,
                _step,
                on_done=_done,
                widget=self,
            )
        except Exception:
            self._clear_hover_overlay()

    def paintEvent(self, event):
        if self._hover_suppress_paint:
            return
        super().paintEvent(event)

    def enterEvent(self, event):
        super().enterEvent(event)
        self._animate_hover(True)

    def leaveEvent(self, event):
        super().leaveEvent(event)
        self._animate_hover(False)

    def mousePressEvent(self, event):
        self._clear_hover_overlay()
        super().mousePressEvent(event)

    def hideEvent(self, event):
        self._clear_hover_overlay()
        super().hideEvent(event)

    def changeEvent(self, event):
        super().changeEvent(event)
        if event.type() == QEvent.Type.EnabledChange:
            if not self.isEnabled():
                self._clear_hover_overlay()
                self.setCursor(Qt.CursorShape.ArrowCursor)
            else:
                self.setCursor(Qt.CursorShape.PointingHandCursor)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if self._hover_overlay is not None:
            self._hover_pm = None
            self._apply_hover_frame(self._hover_scale, self._hover_offset_y)

    def moveEvent(self, event):
        super().moveEvent(event)
        if self._hover_overlay is not None:
            pad_x, pad_y = 16, 14
            self._hover_overlay.setGeometry(self.geometry().adjusted(-pad_x, -pad_y, pad_x, pad_y))


class JoyConButton(WelcomeConsoleButton):
    LEFT = "#00C3E3"
    RIGHT = "#FF4554"
    BORDER = 2
    RADIUS = 12

    def paintEvent(self, event):
        if self._hover_suppress_paint:
            return
        super().paintEvent(event)
        if not (self.underMouse() and self.isEnabled()):
            return
        gradient = QLinearGradient(0, 0, self.width(), 0)
        gradient.setColorAt(0.0, QColor(self.LEFT))
        gradient.setColorAt(0.4999, QColor(self.LEFT))
        gradient.setColorAt(0.5, QColor(self.RIGHT))
        gradient.setColorAt(1.0, QColor(self.RIGHT))
        inset = self.BORDER / 2
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(QPen(QBrush(gradient), self.BORDER))
        painter.drawRoundedRect(
            QRectF(self.rect()).adjusted(inset, inset, -inset, -inset),
            self.RADIUS - inset,
            self.RADIUS - inset,
        )
        painter.end()


class StatusSwap(QWidget):

    DURATION_MS = 260
    MIN_HEIGHT = 30

    def __init__(self, main_label, stats_label, parent=None):
        super().__init__(parent)
        self._main = main_label
        self._stats = stats_label
        self._progress = 0.0
        self._target = False
        for lbl in (main_label, stats_label):
            lbl.setParent(self)
            lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
            lbl.show()
        self._anim = QVariantAnimation(self)
        self._anim.setDuration(self.DURATION_MS)
        self._anim.setEasingCurve(QEasingCurve.Type.InOutCubic)
        self._anim.valueChanged.connect(self._on_anim)
        self.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)
        self._layout_children()

    def _line_height(self, label):
        return max(label.sizeHint().height(), label.fontMetrics().height() + 2)

    def sizeHint(self):
        w = max(self._main.sizeHint().width(), self._stats.sizeHint().width(), 1)
        h = max(self.MIN_HEIGHT, self._line_height(self._main) + self._line_height(self._stats))
        return QSize(w, h)

    def minimumSizeHint(self):
        return self.sizeHint()

    def event(self, event):
        if event.type() == QEvent.Type.LayoutRequest:
            self._fit_width()
            self._layout_children()
        return super().event(event)

    def _fit_width(self):
        want = self._main.sizeHint().width()
        if self._target or self._progress > 0.0:
            want = max(want, self._stats.sizeHint().width(), self.minimumWidth())
        if want != self.minimumWidth():
            self.setMinimumWidth(want)

    def stats_shown(self):
        return self._target

    def set_stats_shown(self, shown):
        shown = bool(shown)
        if shown == self._target:
            return
        self._target = shown
        self._fit_width()
        self._anim.stop()
        if not self.isVisible():
            self._progress = 1.0 if shown else 0.0
            self._layout_children()
            return
        self._anim.setStartValue(self._progress)
        self._anim.setEndValue(1.0 if shown else 0.0)
        self._anim.start()

    def _on_anim(self, value):
        self._progress = float(value)
        if not self._target and self._progress == 0.0:
            self._fit_width()
        self._layout_children()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._layout_children()

    def showEvent(self, event):
        super().showEvent(event)
        self._layout_children()

    def _layout_children(self):
        w, h = self.width(), self.height()
        h_main = self._line_height(self._main)
        h_stats = self._line_height(self._stats)
        p = self._progress
        rest_y = (h - h_main) / 2.0
        pair_y = (h - (h_main + h_stats)) / 2.0
        main_y = rest_y + (pair_y - rest_y) * p
        stats_y = h + (pair_y + h_main - h) * p
        self._main.setGeometry(0, round(main_y), w, h_main)
        self._stats.setGeometry(0, round(stats_y), w, h_stats)
