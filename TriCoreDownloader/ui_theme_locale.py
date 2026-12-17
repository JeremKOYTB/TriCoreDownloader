import ctypes
import sys
from PyQt6.QtWidgets import QApplication
from PyQt6.QtCore import QByteArray, Qt, QRectF
from PyQt6.QtGui import QIcon, QPixmap, QPainter, QColor

from .config import save_config
from .styles import default_accent, DEFAULT_ACCENT_COLORS
from .logos import (
    CTR_LOGO_BLACK_SVG, CTR_LOGO_WHITE_SVG, CTR_LOGO_CLEAN_SVG,
    NX_LOGO_SVG, CAFE_LOGO_SVG, RESTART_SVG
)

_ICON_CACHE = {}
_INFO_SVG = b'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24"><path fill="#888888" d="M12 2C6.48 2 2 6.48 2 12s4.48 10 10 10 10-4.48 10-10S17.52 2 12 2zm1 15h-2v-6h2v6zm0-8h-2V7h2v2z"/></svg>'

if sys.platform == "darwin":
    TITLE_FONT_STACK = "'.AppleSystemUIFont', 'Helvetica Neue', sans-serif"
elif sys.platform == "win32":
    TITLE_FONT_STACK = "'Segoe UI Variable', 'Segoe UI', sans-serif"
else:
    TITLE_FONT_STACK = "'Noto Sans', 'Ubuntu', 'DejaVu Sans', sans-serif"


class UiThemeLocaleMixin:
    _missing_keys_log = set()
    _active_lang_cache = None
    _active_lang_key = None

    def init_language(self):
        from .Languages.locales import detect_system_language, normalize_lang

        current = self.config.get("lang")
        if not current or normalize_lang(current) is None:
            self.config["lang"] = detect_system_language()
            save_config(self.config)

    def reload_locales(self):
        try:
            from .Languages import locales
            import importlib
            importlib.reload(locales)
            self._active_lang_cache = None
            self._active_lang_key = None
        except Exception:
            pass

    def T(self, key, default=None):
        try:
            from .Languages import locales

            target_lang = str(self.config.get("lang") or "").strip().upper()
            if self._active_lang_key != target_lang or self._active_lang_cache is None:
                self._active_lang_cache = locales.get_locale_dict(target_lang)
                self._active_lang_key = target_lang

            value = self._active_lang_cache.get(key)
            if value is not None:
                return value
            return default if default is not None else key
        except Exception:
            return default if default is not None else key

    def _accent_on_dark(self):
        theme_pref = self.config.get("theme", "auto")
        return theme_pref in ["dark", "oled"] or (theme_pref == "auto" and getattr(self, "get_effective_is_dark", lambda: False)())

    def get_current_accent_color(self):
        accent = str(self.config.get("accent_color", "")).strip()
        if accent and accent.lower() not in DEFAULT_ACCENT_COLORS:
            return accent

        return default_accent(getattr(self, "current_console", "WELCOME"), self._accent_on_dark())

    def _on_os_theme_changed(self, *args):
        if self.config.get("theme", "auto") == "auto":
            from .app_utils_dialogs import crossfade
            crossfade(self.centralWidget(), self.apply_console_theme_colors, 420)
            if hasattr(self, "apply_visual_settings"):
                self.apply_visual_settings()

    def _sync_maximize_capability(self, allow_resize):
        if sys.platform == "win32":
            try:
                hwnd = int(self.winId())
                if hwnd:
                    user32 = ctypes.windll.user32
                    user32.GetWindowLongW.argtypes = [ctypes.c_void_p, ctypes.c_int]
                    user32.GetWindowLongW.restype = ctypes.c_long
                    user32.SetWindowLongW.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_long]
                    user32.SetWindowLongW.restype = ctypes.c_long
                    user32.SetWindowPos.argtypes = [
                        ctypes.c_void_p, ctypes.c_void_p,
                        ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_uint
                    ]
                    user32.SetWindowPos.restype = ctypes.c_bool
                    GWL_STYLE = -16
                    WS_MAXIMIZEBOX = 0x00010000
                    WS_THICKFRAME = 0x00040000
                    SWP_NOSIZE = 0x0001
                    SWP_NOMOVE = 0x0002
                    SWP_NOZORDER = 0x0004
                    SWP_NOACTIVATE = 0x0010
                    SWP_FRAMECHANGED = 0x0020
                    style = user32.GetWindowLongW(hwnd, GWL_STYLE)
                    if allow_resize:
                        new_style = style | WS_MAXIMIZEBOX | WS_THICKFRAME
                    else:
                        new_style = style & ~(WS_MAXIMIZEBOX | WS_THICKFRAME)
                    if new_style != style:
                        user32.SetWindowLongW(hwnd, GWL_STYLE, new_style)
                        user32.SetWindowPos(
                            hwnd, 0, 0, 0, 0, 0,
                            SWP_NOMOVE | SWP_NOSIZE | SWP_NOZORDER | SWP_NOACTIVATE | SWP_FRAMECHANGED
                        )
            except Exception:
                pass
            return

        flags = self.windowFlags()
        target_flags = flags
        if allow_resize:
            target_flags |= Qt.WindowType.WindowMaximizeButtonHint
            if sys.platform == "darwin" and hasattr(Qt.WindowType, "WindowFullscreenButtonHint"):
                target_flags |= Qt.WindowType.WindowFullscreenButtonHint
        else:
            target_flags &= ~Qt.WindowType.WindowMaximizeButtonHint
            if sys.platform == "darwin" and hasattr(Qt.WindowType, "WindowFullscreenButtonHint"):
                target_flags &= ~Qt.WindowType.WindowFullscreenButtonHint
        if target_flags != flags:
            was_visible = self.isVisible()
            self.setWindowFlags(target_flags)
            if was_visible:
                self.show()

    def apply_window_constraints(self):
        from .app_utils_dialogs import _resolve_target_screen, _window_frame_overhead
        d_w, d_h = 1000, 800
        screen = _resolve_target_screen(self)
        avail = None
        if screen:
            avail = screen.availableGeometry()
            if avail.width() > 0 and avail.height() > 0:
                frame_w, frame_h = _window_frame_overhead(self)
                margin_x = min(48, max(24, int(avail.width() * 0.04)))
                margin_y = min(48, max(24, int(avail.height() * 0.04)))
                max_w = max(320, avail.width() - frame_w - margin_x)
                max_h = max(240, avail.height() - frame_h - margin_y)
                d_w = min(d_w, max_w)
                d_h = min(d_h, max_h)

        allow_resize = bool(self.config.get("allow_resize", False))
        resized_or_clamped = False
        first_sizing = not getattr(self, "_default_size_applied", False)
        self._default_size_applied = True
        if allow_resize:
            if self.maximumWidth() != 16777215 or self.maximumHeight() != 16777215:
                self.setMinimumSize(min(840, d_w), min(600, d_h))
                self.setMaximumSize(16777215, 16777215)
            elif self.minimumWidth() > d_w or self.minimumHeight() > d_h:
                self.setMinimumSize(min(self.minimumWidth(), d_w), min(self.minimumHeight(), d_h))
            if avail is not None and not self.isMaximized() and not self.isFullScreen():
                if self.width() > max_w or self.height() > max_h:
                    self.resize(min(self.width(), max_w), min(self.height(), max_h))
                    resized_or_clamped = True
            if first_sizing and not self.isMaximized() and not self.isFullScreen():
                self.resize(d_w, d_h)
                resized_or_clamped = True
            self._sync_maximize_capability(True)
        else:
            was_expanded = self.isFullScreen() or self.isMaximized()
            if was_expanded:
                self.showNormal()
                QApplication.processEvents()
            self._sync_maximize_capability(False)
            if (
                self.minimumWidth() != d_w or self.minimumHeight() != d_h or
                self.maximumWidth() != d_w or self.maximumHeight() != d_h
            ):
                self.setMinimumSize(d_w, d_h)
                self.setMaximumSize(d_w, d_h)
            if self.width() != d_w or self.height() != d_h:
                self.resize(d_w, d_h)
                resized_or_clamped = True
            if was_expanded or resized_or_clamped:
                self.center_on_screen()
                return
        if resized_or_clamped:
            self.center_on_screen()

    def center_on_screen(self):
        from .app_utils_dialogs import fit_and_center_window
        fit_and_center_window(self)

    def apply_console_theme_colors(self):
        theme_pref = self.config.get("theme", "auto")
        mode = getattr(self, "current_console", "WELCOME")

        raw_color = str(self.config.get("accent_color", "")).strip()
        user_accent = "" if (not raw_color or raw_color.lower() in DEFAULT_ACCENT_COLORS) else raw_color
        self.pending_color = user_accent

        try:
            from .styles import update_app_theme
            update_app_theme(QApplication.instance(), theme_pref, user_accent, mode)
        except Exception:
            pass

        if hasattr(self, "apply_visual_settings") and not getattr(self, "_in_apply_visual_settings", False):
            self.apply_visual_settings()
        elif hasattr(self, "_apply_console_widget_style"):
            self._apply_console_widget_style(None)

        self.style().unpolish(self)
        self.style().polish(self)
        self.update()

        self.refresh_title_color()

        if hasattr(self, "refresh_all_icons"):
            self.refresh_all_icons()

        if hasattr(self, "refresh_dynamic_icons"):
            self.refresh_dynamic_icons()

        if hasattr(self, "update_color_button"):
            self.update_color_button()

        if hasattr(self, "_update_nav_indicator_color"):
            self._update_nav_indicator_color()

    def get_formatted_title(self, accent_hex):
        mode = getattr(self, "current_console", "WELCOME")
        if mode == "NX":
            prefix = '<span style="color:#00c3e3">N</span><span style="color:#ff4554">X</span>'
        elif mode == "CAFE":
            prefix = f'<span style="color:{default_accent("CAFE", self._accent_on_dark())}">CAFE</span>'
        elif mode == "CTR":
            prefix = f'<span style="color:{default_accent("CTR", self._accent_on_dark())}">CTR</span>'
        else:
            prefix = f'<span style="color:{default_accent("WELCOME", self._accent_on_dark())}">TriCore</span>'
        return f'<div style="font-size: 35px; font-weight: bold; font-family: {TITLE_FONT_STACK};">{prefix} <span style="color:{accent_hex}">{self.T("firmware_downloader")}</span></div>'

    def update_dl_mode_label(self):
        if not hasattr(self, "lbl_dl_mode"):
            return
        from .app_downloader import find_aria2c
        aria_ready = bool(self.config.get("use_aria2c", False)) and bool(find_aria2c(self.config.get("aria2c_path", "")))
        self.lbl_dl_mode.setText(self.T("lbl_mode_aria") if aria_ready else self.T("lbl_mode_normal"))

    def _current_dpr(self):
        try:
            return max(1.0, float(self.devicePixelRatioF() or 1.0))
        except Exception:
            return 1.0

    def _render_svg_pixmap(self, svg_bytes, width=64, height=64, exact_size=False):
        try:
            from PyQt6.QtSvg import QSvgRenderer
            renderer = QSvgRenderer(QByteArray(svg_bytes))
            if renderer.isValid():
                default_sz = renderer.defaultSize()
                sw = float(default_sz.width()) if default_sz.width() > 0 else float(width)
                sh = float(default_sz.height()) if default_sz.height() > 0 else float(height)
                if exact_size:
                    scale = min(float(width) / sw, float(height) / sh)
                    w = max(1.0, sw * scale)
                    h = max(1.0, sh * scale)
                else:
                    w, h = sw, sh
                    if max(w, h) < 64.0:
                        scale = 64.0 / max(w, h)
                        w *= scale
                        h *= scale
                dpr = self._current_dpr()
                pw = max(1, int(round(w * dpr)))
                ph = max(1, int(round(h * dpr)))
                pm = QPixmap(pw, ph)
                pm.fill(Qt.GlobalColor.transparent)
                p = QPainter(pm)
                p.setRenderHint(QPainter.RenderHint.Antialiasing)
                p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
                renderer.render(p, QRectF(0.0, 0.0, float(pw), float(ph)))
                p.end()
                pm.setDevicePixelRatio(dpr)
                return pm, True
        except Exception:
            pass

        pm = QPixmap()
        pm.loadFromData(QByteArray(svg_bytes), "SVG")
        return pm, not pm.isNull()

    def _get_cached_icon(self, svg_data, is_dark, tint_color=None):
        dpr_key = round(self._current_dpr(), 2)
        cache_key = (svg_data, is_dark, tint_color, dpr_key)
        if cache_key in _ICON_CACHE:
            return _ICON_CACHE[cache_key]

        svg_bytes = svg_data.encode("utf-8") if isinstance(svg_data, str) else svg_data

        if tint_color is not None:
            c_bytes = tint_color.encode("utf-8") if isinstance(tint_color, str) else tint_color
            data_to_load = svg_bytes.replace(b"currentColor", c_bytes)
            pm, ok = self._render_svg_pixmap(data_to_load)
            if ok and not pm.isNull():
                dpr = pm.devicePixelRatio()
                pm.setDevicePixelRatio(1.0)
                painter = QPainter(pm)
                painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceIn)
                painter.fillRect(pm.rect(), QColor(tint_color))
                painter.end()
                pm.setDevicePixelRatio(dpr)
        else:
            color = b"#FFFFFF" if is_dark else b"#333333"
            data_to_load = svg_bytes.replace(b"currentColor", color)
            pm, _ = self._render_svg_pixmap(data_to_load)

        icon = QIcon(pm)
        _ICON_CACHE[cache_key] = (icon, pm)
        return icon, pm

    def _set_selector_item_icon(self, idx, icon):
        if not hasattr(self, "console_selector") or idx >= self.console_selector.count():
            return
        if hasattr(self.console_selector, "setItemIcon"):
            self.console_selector.setItemIcon(idx, icon)
        elif hasattr(self.console_selector, "items") and 0 <= idx < len(self.console_selector.items):
            self.console_selector.items[idx]["icon"] = icon
            if hasattr(self.console_selector, "_make_menu_icon"):
                self.console_selector.items[idx]["action"].setIcon(self.console_selector._make_menu_icon(icon))
            else:
                self.console_selector.items[idx]["action"].setIcon(icon)
            if self.console_selector.currentIndex() == idx:
                self.console_selector.setIcon(icon)

    def _set_selector_item_text(self, idx, text):
        if not hasattr(self, "console_selector") or idx >= self.console_selector.count():
            return
        if hasattr(self.console_selector, "setItemText"):
            self.console_selector.setItemText(idx, text)
        elif hasattr(self.console_selector, "items") and 0 <= idx < len(self.console_selector.items):
            self.console_selector.items[idx]["text"] = text
            self.console_selector.items[idx]["action"].setText(text)
            if self.console_selector.currentIndex() == idx:
                self.console_selector.setText(" " + text)

    def refresh_all_icons(self):
        if getattr(self, "_light_console_switch", False):
            return
        theme_pref = self.config.get("theme", "auto")
        is_dark = theme_pref in ["dark", "oled"] or (theme_pref == "auto" and getattr(self, "get_effective_is_dark", lambda: False)())

        icon_nx, _ = self._get_cached_icon(NX_LOGO_SVG, is_dark)
        self.icon_nx = icon_nx

        ctr_logo_svg = CTR_LOGO_WHITE_SVG if is_dark else CTR_LOGO_BLACK_SVG
        icon_ctr, _ = self._get_cached_icon(ctr_logo_svg, is_dark)
        self.icon_ctr = icon_ctr

        ctr_selector_svg = CTR_LOGO_WHITE_SVG if is_dark else CTR_LOGO_CLEAN_SVG
        icon_ctr_selector, _ = self._get_cached_icon(ctr_selector_svg, is_dark)
        self.icon_ctr_selector = icon_ctr_selector

        icon_cafe, _ = self._get_cached_icon(CAFE_LOGO_SVG, is_dark)
        self.icon_cafe = icon_cafe

        if hasattr(self, "console_selector") and self.console_selector.count() >= 3:
            self.console_selector.blockSignals(True)
            self._set_selector_item_icon(0, self.icon_nx)
            self._set_selector_item_icon(1, self.icon_ctr_selector)
            self._set_selector_item_icon(2, self.icon_cafe)
            self.console_selector.blockSignals(False)

        if hasattr(self, "btn_tab_restart"):
            color_restart = "#FFFFFF" if is_dark else "#333333"
            icon_restart, _ = self._get_cached_icon(RESTART_SVG, is_dark, color_restart)
            self.btn_tab_restart.setIcon(icon_restart)

        if hasattr(self, "btn_tab_credits"):
            color_info = "#FFFFFF" if is_dark else "#888888"
            icon_info, pm_info = self._get_cached_icon(_INFO_SVG, is_dark, color_info)
            if not pm_info.isNull():
                icon_info.addPixmap(pm_info, QIcon.Mode.Disabled)
            self.btn_tab_credits.setIcon(icon_info)

        if hasattr(self, "btn_welcome_ctr"):
            self.btn_welcome_ctr.setIcon(self.icon_ctr)
            self.btn_welcome_ctr.setIconSize(self.btn_welcome_ctr.iconSize())

        if hasattr(self, "btn_welcome_nx"):
            self.btn_welcome_nx.setIcon(self.icon_nx)

        if hasattr(self, "btn_welcome_cafe"):
            self.btn_welcome_cafe.setIcon(self.icon_cafe)

        if hasattr(self, "update_welcome_vol_icon"):
            try:
                self.update_welcome_vol_icon()
            except Exception:
                pass

        if hasattr(self, "_update_vol_icon"):
            try:
                if hasattr(self, "volume_slider"):
                    self._update_vol_icon(self.volume_slider.value())
                else:
                    self._update_vol_icon()
            except Exception:
                pass

        if hasattr(self, "get_app_icon"):
            self.setWindowIcon(self.get_app_icon())
