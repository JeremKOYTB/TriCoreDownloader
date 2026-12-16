import time
from PyQt6.QtWidgets import (
    QApplication, QColorDialog, QToolTip, QCheckBox,
    QRadioButton, QMessageBox, QLineEdit, QSlider, QPushButton, QToolButton
)
from PyQt6.QtGui import QColor, QCursor, QPalette
from PyQt6.QtCore import Qt, QObject, QEvent, QTimer
from .app_utils_dialogs import crossfade
from .styles import update_app_theme, MONO_FONT, FS_MONO, DEFAULT_ACCENT_COLORS, _get_contrast_text_color
from .config import save_config
from .app_utils_dialogs import frame_interval, animations_active


def _rb_set(widget, css):
    if widget.styleSheet() != css:
        widget.setStyleSheet(css)
    widget.setProperty("_rb_applied", css)


def _rb_clear(widget):
    applied = widget.property("_rb_applied")
    if applied is None:
        return
    if widget.styleSheet() == applied:
        widget.setStyleSheet("")
    widget.setProperty("_rb_applied", None)


def _check_svg(color):
    return (
        "url(\"data:image/svg+xml;charset=utf-8,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24' "
        f"fill='none' stroke='{color.replace('#', '%23')}' stroke-width='3' stroke-linecap='round' "
        "stroke-linejoin='round'%3E%3Cpolyline points='20 6 9 17 4 12'/%3E%3C/svg%3E\")"
    )


def _rb_buttons_enabled(window):
    if not window.config.get("rainbow_mode"):
        return False
    targets = window.config.get("rainbow_targets")
    if isinstance(targets, dict):
        return bool(targets.get("buttons", True))
    return True


def _rb_accent_button_css(hex_color, text_color):
    return (
        f"QPushButton, QPushButton:hover {{ background-color: {hex_color}; color: {text_color}; border: none; }}"
    )


def _rb_apply_dialog_buttons(window, hex_color, text_color):
    css = _rb_accent_button_css(hex_color, text_color)
    for top in QApplication.topLevelWidgets():
        if top is window or not top.isVisible():
            continue
        for btn in top.findChildren(QPushButton, "btnEulaOk"):
            if btn.isEnabled():
                _rb_set(btn, css)


_RB_FLAT_BUTTONS = ("NavTab", "BtnCredits")


class RainbowPressFilter(QObject):
    _KINDS = (QPushButton, QToolButton)

    def __init__(self, window):
        super().__init__(window)
        self._window = window

    def _build_css(self, btn, own, hex_color, txt):
        kind = "QToolButton" if isinstance(btn, QToolButton) else "QPushButton"
        if btn.objectName() in _RB_FLAT_BUTTONS:
            rule = f"{kind}:pressed {{ background-color: transparent; color: {hex_color}; }}"
        else:
            rule = f"{kind}:pressed {{ background-color: {hex_color}; color: {txt}; border: 1px solid {hex_color}; }}"
        base = own if "{" in own or not own else f"{kind} {{ {own} }}"
        return f"{base} {rule}" if base else rule

    def _press(self, btn):
        win = self._window
        hex_color = getattr(win, "last_rainbow_hex", None)
        if not hex_color or not btn.isEnabled() or not _rb_buttons_enabled(win):
            return
        if btn.property("_rb_pressed_css") is not None or getattr(btn, "_is_rainbow_animation_eligible", lambda: False)():
            return
        own = btn.styleSheet()
        txt = "#2B2B30" if win.get_effective_is_dark() else "#FFFFFF"
        css = self._build_css(btn, own, hex_color, txt)
        btn.setProperty("_rb_pressed_css", css)
        btn.setProperty("_rb_pressed_orig", own)
        btn.setStyleSheet(css)

    def _release(self, btn):
        try:
            css = btn.property("_rb_pressed_css")
            if css is None:
                return
            orig = btn.property("_rb_pressed_orig") or ""
            if btn.styleSheet() == css:
                btn.setStyleSheet(orig)
            btn.setProperty("_rb_pressed_css", None)
            btn.setProperty("_rb_pressed_orig", None)
            if btn.isVisible() and btn.hasFocus():
                self._press(btn)
        except RuntimeError:
            pass

    def refresh_focused(self, hex_color, txt):
        fw = QApplication.focusWidget()
        if not isinstance(fw, self._KINDS):
            return
        css_old = fw.property("_rb_pressed_css")
        if css_old is None or fw.styleSheet() != css_old:
            return
        css = self._build_css(fw, fw.property("_rb_pressed_orig") or "", hex_color, txt)
        if css != css_old:
            fw.setProperty("_rb_pressed_css", css)
            fw.setStyleSheet(css)

    def eventFilter(self, obj, event):
        try:
            if isinstance(obj, self._KINDS):
                etype = event.type()
                if etype in (QEvent.Type.MouseButtonPress, QEvent.Type.FocusIn):
                    self._press(obj)
                elif etype == QEvent.Type.MouseButtonRelease:
                    if obj.property("_rb_pressed_css") is not None:
                        QTimer.singleShot(0, lambda b=obj: self._release(b))
                elif etype in (QEvent.Type.FocusOut, QEvent.Type.Hide):
                    if obj.property("_rb_pressed_css") is not None:
                        QTimer.singleShot(0, lambda b=obj: self._release(b))
        except RuntimeError:
            pass
        return False


class RainbowModeMixin:
    def install_rainbow_press_filter(self):
        if getattr(self, "_rainbow_press_filter", None) is None:
            self._rainbow_press_filter = RainbowPressFilter(self)
            QApplication.instance().installEventFilter(self._rainbow_press_filter)

    def _tick_rainbow_modal(self):
        now = time.perf_counter()
        last_t = getattr(self, "_last_rainbow_ts", None)
        self._last_rainbow_ts = now
        dt = 0.033 if last_t is None else min(0.1, max(0.001, now - last_t))
        speed = max(1, min(6, int(self.config.get("rainbow_speed", 2))))
        self.rainbow_hue = (getattr(self, "rainbow_hue", 0.0) + speed * 24.0 * dt) % 360.0
        if not _rb_buttons_enabled(self):
            return
        is_dark = self.get_effective_is_dark()
        sat_f = 200.0 / 255.0 if is_dark else 240.0 / 255.0
        val_f = 1.0 if is_dark else 180.0 / 255.0
        hex_color = QColor.fromHsvF(self.rainbow_hue / 360.0, sat_f, val_f).name()
        _rb_apply_dialog_buttons(self, hex_color, "#2B2B30" if is_dark else "#FFFFFF")
        flt = getattr(self, "_rainbow_press_filter", None)
        if flt is not None:
            flt.refresh_focused(hex_color, "#2B2B30" if is_dark else "#FFFFFF")

    def _refresh_rainbow_widget_cache(self):
        self._cached_chk = self.findChildren(QCheckBox)
        self._cached_rad = self.findChildren(QRadioButton)
        self._cached_sliders = self.findChildren(QSlider)
        self._cached_inputs = self.findChildren(QLineEdit)
        self._rainbow_cache_ts = time.perf_counter()

    def _apply_wrapped_label_colors(self, color):
        for chk in getattr(self, "_cached_chk", []):
            try:
                lbl = getattr(chk, "_wrapped_label", None)
                if lbl is None:
                    continue
                if color and chk.isChecked() and chk.isEnabled():
                    if lbl.isVisible():
                        _rb_set(lbl, f"QLabel {{ color: {color}; }}")
                else:
                    _rb_clear(lbl)
            except RuntimeError:
                pass

    def get_console_style(self, hex_color=None):
        theme = str(self.config.get("theme", "auto")).lower()
        if theme == "auto":
            theme = "dark" if self.get_effective_is_dark() else "light"

        if theme == "oled":
            bg, fg, border = "#000000", "#9E9E9E", "#212121"
        elif theme == "dark":
            bg, fg, border = "#32323A", "#D0D0D5", "#555560"
        else:
            bg, fg, border = "#FFFFFF", "#495057", "#CED4DA"

        border_css = f"2px solid {hex_color}" if hex_color else f"1px solid {border}"

        return f"""
            QPlainTextEdit, QPlainTextEdit:focus, QPlainTextEdit:read-only, QPlainTextEdit:disabled {{
                background-color: {bg};
                color: {fg};
                border: {border_css};
                font-family: {MONO_FONT};
                font-size: {FS_MONO};
                border-radius: 8px;
                padding: 8px;
            }}
        """

    def _apply_console_widget_style(self, hex_color=None):
        if not hasattr(self, "console") or self.console is None:
            return
        target_console = self.get_console_style(hex_color)
        if self.console.styleSheet() != target_console:
            self.console.setStyleSheet(target_console)

    def tick_rainbow(self, force=False):
        started = time.perf_counter()
        self._tick_rainbow_impl(force)
        timer = getattr(self, "rainbow_timer", None)
        if force or timer is None or not timer.isActive():
            self._rainbow_cost_ema = 0.0
            self._rainbow_last_end = None
            return
        end = time.perf_counter()
        interval = timer.interval()
        last_end = getattr(self, "_rainbow_last_end", None)
        overrun = 0.0 if last_end is None else max(0.0, (started - last_end) - interval / 1000.0)
        self._rainbow_last_end = end
        load = max(end - started, overrun)
        ema = getattr(self, "_rainbow_cost_ema", 0.0) * 0.7 + load * 0.3
        self._rainbow_cost_ema = ema
        base = max(33, frame_interval(normal=33, low=80))
        wanted = min(200, max(base, int(ema * 2400.0)))
        if wanted > interval or interval - wanted > 8:
            timer.setInterval(wanted)

    def _tick_rainbow_impl(self, force=False):
        if not self.isVisible() or self.isMinimized():
            return
        if not force and (getattr(self, "_is_finishing_welcome", False) or animations_active()):
            self._last_rainbow_ts = time.perf_counter()
            return
        if not force and QApplication.mouseButtons() != Qt.MouseButton.NoButton:
            return
        if not force and QApplication.activeModalWidget() is not None:
            self._tick_rainbow_modal()
            return

        now = time.perf_counter()
        last_t = getattr(self, "_last_rainbow_ts", None)
        self._last_rainbow_ts = now
        dt = 0.033 if last_t is None else min(0.1, max(0.001, now - last_t))
        speed = max(1, min(6, int(self.config.get("rainbow_speed", 2))))
        if not force:
            increment = speed * 24.0 * dt
            self.rainbow_hue = (getattr(self, "rainbow_hue", 0.0) + increment) % 360.0
        elif not hasattr(self, "rainbow_hue"):
            self.rainbow_hue = 0.0

        is_dark = self.get_effective_is_dark()
        current_theme_key = (str(self.config.get("theme", "auto")).lower(), is_dark)
        theme_changed = getattr(self, "_last_rainbow_theme_key", None) != current_theme_key
        self._last_rainbow_theme_key = current_theme_key

        if not force and not theme_changed:
            last_hue = getattr(self, "_rb_applied_hue", None)
            if last_hue is not None:
                dist = abs(self.rainbow_hue - last_hue) % 360.0
                if min(dist, 360.0 - dist) < 1.5:
                    return
        self._rb_applied_hue = self.rainbow_hue

        sat_f = 200.0 / 255.0 if is_dark else 240.0 / 255.0
        val_f = 255.0 / 255.0 if is_dark else 180.0 / 255.0

        c = QColor.fromHsvF(self.rainbow_hue / 360.0, sat_f, val_f)
        hex_color = c.name()

        if not force and getattr(self, "last_rainbow_hex", None) == hex_color and not theme_changed:
            return
        self.last_rainbow_hex = hex_color

        indicator_border = "#8A8A95" if is_dark else "#ADB5BD"
        btn_txt = "#2B2B30" if is_dark else "#FFFFFF"

        targets = self.config.get("rainbow_targets", {
            "title": True, "tabs": True, "buttons": True,
            "progress": True, "indicators": True, "text": False,
            "inputs": False, "console": False
        })

        if targets.get("title", True) and hasattr(self, "lbl_title") and self.lbl_title.isVisible():
            self.lbl_title.setText(self.get_formatted_title(hex_color))

        if targets.get("buttons", True):
            if hasattr(self, "btn_action"):
                btn_act = self.btn_action
                if (
                    btn_act.objectName() == "btnDownload"
                    and btn_act.isEnabled()
                    and not getattr(btn_act, "_waiting_state", False)
                    and not getattr(btn_act, "_busy_motion", False)
                ):
                    handled = False
                    if hasattr(btn_act, "set_rainbow_colors"):
                        handled = btn_act.set_rainbow_colors(hex_color, btn_txt)
                    if not handled:
                        css = f"QPushButton {{ background-color: {hex_color}; color: {btn_txt}; border: none; border-radius: 8px; }}"
                        if btn_act.styleSheet() != css:
                            btn_act.setStyleSheet(css)
                else:
                    if hasattr(btn_act, "set_rainbow_colors"):
                        btn_act.set_rainbow_colors(None, None)
                    if btn_act.styleSheet():
                        btn_act.setStyleSheet("")
            _rb_apply_dialog_buttons(self, hex_color, btn_txt)
            flt = getattr(self, "_rainbow_press_filter", None)
            if flt is not None:
                flt.refresh_focused(hex_color, btn_txt)
            if hasattr(self, "btn_update") and self.btn_update.isVisible():
                upd_css = f"QPushButton#btnHeader {{ background-color: {hex_color}; color: {btn_txt}; font-weight: bold; border-radius: 8px; padding: 6px 14px; border: none; }}"
                if self.btn_update.styleSheet() != upd_css:
                    self.btn_update.setStyleSheet(upd_css)
        elif hasattr(self, "btn_action") and hasattr(self.btn_action, "set_rainbow_colors"):
            self.btn_action.set_rainbow_colors(None, None)

        if targets.get("tabs", True):
            nav_tab_css = f"QPushButton:checked {{ color: {hex_color}; border-bottom: 3px solid transparent; }}"
            if hasattr(self, "nav_indicator") and self.nav_indicator.isVisible():
                self.nav_indicator.setStyleSheet(f"background-color: {hex_color}; border-radius: 1.5px; border: none;")
            if hasattr(self, "btn_tab_dl") and self.btn_tab_dl.isVisible():
                self.btn_tab_dl.setStyleSheet(nav_tab_css)
            if hasattr(self, "btn_tab_cfg") and self.btn_tab_cfg.isVisible():
                self.btn_tab_cfg.setStyleSheet(nav_tab_css)
            if hasattr(self, "btn_tab_credits") and self.btn_tab_credits.isVisible():
                self.btn_tab_credits.setStyleSheet(f"QPushButton:checked {{ color: {hex_color}; }}")

            if hasattr(self, "console_selector") and self.console_selector.isVisible():
                sel_css = f"QPushButton#ConsoleSelector:hover {{ border: 1px solid {hex_color}; }}"
                if self.console_selector.styleSheet() != sel_css:
                    self.console_selector.setStyleSheet(sel_css)

        if targets.get("progress", True) and hasattr(self, "progress_bar") and self.progress_bar.isVisible():
            pb_css = f"QProgressBar::chunk {{ background-color: {hex_color}; border-radius: 4px; }}"
            if self.progress_bar.styleSheet() != pb_css:
                self.progress_bar.setStyleSheet(pb_css)

        if targets.get("console", False):
            if hasattr(self, "console") and self.console.isVisible():
                self._apply_console_widget_style(hex_color)
            self._last_rainbow_console_styled = True
        elif getattr(self, "_last_rainbow_console_styled", False) or theme_changed:
            self._apply_console_widget_style(None)
            self._last_rainbow_console_styled = False

        do_indicators = targets.get("indicators", True)
        do_text = targets.get("text", False)

        if do_indicators or do_text:
            if not hasattr(self, "_cached_chk") or now - getattr(self, "_rainbow_cache_ts", 0.0) > 1.0:
                self._refresh_rainbow_widget_cache()

            indicator_color = hex_color if do_indicators else self.get_current_accent_color()

            check_fg = _get_contrast_text_color(indicator_color, "#2B2B30")
            chk_css = f"QCheckBox::indicator:checked {{ background-color: {indicator_color}; border: 2px solid {indicator_color}; image: {_check_svg(check_fg)}; }} QCheckBox::indicator:hover {{ border: 2px solid {indicator_color}; }} "
            rad_css = f"QRadioButton::indicator:checked {{ background-color: qradialgradient(cx:0.5, cy:0.5, radius:0.5, fx:0.5, fy:0.5, stop:0 {indicator_color}, stop:0.55 {indicator_color}, stop:0.65 transparent); border: 2px solid {indicator_border}; }} QRadioButton::indicator:hover {{ border: 2px solid {indicator_color}; }} "

            slider_bg = "#3A3A40" if is_dark else "#D1D1D6"
            slider_css = f"""
                QSlider {{
                    min-height: 24px;
                    background: transparent;
                }}
                QSlider::groove:horizontal {{
                    height: 6px;
                    background: {slider_bg};
                    border-radius: 3px;
                    border: none;
                }}
                QSlider::sub-page:horizontal {{
                    background: {indicator_color};
                    border-radius: 3px;
                }}
                QSlider::handle:horizontal {{
                    background: {indicator_color};
                    width: 16px;
                    height: 16px;
                    margin: -5px 0;
                    border-radius: 8px;
                }}
            """

            if do_text:
                chk_css += f"QCheckBox:checked, QCheckBox:hover {{ color: {hex_color}; }} "
                rad_css += f"QRadioButton:checked, QRadioButton:hover {{ color: {hex_color}; }} "
            else:
                neutral_txt = "#EAEAEF" if is_dark else "#212529"
                rad_css += f"QRadioButton:checked {{ color: {neutral_txt}; }} "

            if hasattr(self, "volume_slider") and self.volume_slider.isVisible():
                _rb_set(self.volume_slider, slider_css)
            if hasattr(self, "slider_welcome_vol") and self.slider_welcome_vol.isVisible():
                _rb_set(self.slider_welcome_vol, slider_css)

            for chk in getattr(self, "_cached_chk", []):
                try:
                    if chk.isVisible():
                        _rb_set(chk, chk_css)
                except RuntimeError:
                    pass
            for rad in getattr(self, "_cached_rad", []):
                try:
                    if rad.isVisible():
                        _rb_set(rad, rad_css)
                except RuntimeError:
                    pass
            for slider in getattr(self, "_cached_sliders", []):
                try:
                    if slider.isVisible():
                        _rb_set(slider, slider_css)
                except RuntimeError:
                    pass
            self._apply_wrapped_label_colors(hex_color if do_text else None)
            self._last_rainbow_indicators_styled = True
        elif getattr(self, "_last_rainbow_indicators_styled", False):
            for chk in getattr(self, "_cached_chk", []):
                try:
                    _rb_clear(chk)
                except RuntimeError:
                    pass
            for rad in getattr(self, "_cached_rad", []):
                try:
                    _rb_clear(rad)
                except RuntimeError:
                    pass
            for slider in getattr(self, "_cached_sliders", []):
                try:
                    _rb_clear(slider)
                except RuntimeError:
                    pass
            if hasattr(self, "volume_slider"):
                _rb_clear(self.volume_slider)
            if hasattr(self, "slider_welcome_vol"):
                _rb_clear(self.slider_welcome_vol)
            self._apply_wrapped_label_colors(None)
            self._last_rainbow_indicators_styled = False

        if targets.get("inputs", False):
            if not hasattr(self, "_cached_inputs") or now - getattr(self, "_rainbow_cache_ts", 0.0) > 1.0:
                self._refresh_rainbow_widget_cache()
            input_css = f"QLineEdit:focus {{ border: 2px solid {hex_color}; }}"
            for inp in getattr(self, "_cached_inputs", []):
                try:
                    if inp.isVisible():
                        _rb_set(inp, input_css)
                except RuntimeError:
                    pass
            self._last_rainbow_inputs_styled = True
        elif getattr(self, "_last_rainbow_inputs_styled", False):
            for inp in getattr(self, "_cached_inputs", []):
                try:
                    _rb_clear(inp)
                except RuntimeError:
                    pass
            self._last_rainbow_inputs_styled = False

    def apply_visual_settings(self):
        if getattr(self, "_in_apply_visual_settings", False):
            return
        self._in_apply_visual_settings = True
        self.setUpdatesEnabled(False)
        try:
            if hasattr(self, "centralWidget") and self.centralWidget():
                if self.centralWidget().styleSheet():
                    self.centralWidget().setStyleSheet("")
            accent = self.get_current_accent_color()

            if hasattr(self, "lbl_title"):
                self.lbl_title.setText(self.get_formatted_title(accent))

            if hasattr(self, "btn_action"):
                if hasattr(self.btn_action, "set_rainbow_colors"):
                    self.btn_action.set_rainbow_colors(None, None)
                if self.btn_action.styleSheet():
                    self.btn_action.setStyleSheet("")
                    self.btn_action.style().unpolish(self.btn_action)
                    self.btn_action.style().polish(self.btn_action)

            if hasattr(self, "btn_update") and self.btn_update.styleSheet():
                self.btn_update.setStyleSheet("")
                self.btn_update.style().unpolish(self.btn_update)
                self.btn_update.style().polish(self.btn_update)

            if hasattr(self, "btn_tab_dl") and self.btn_tab_dl.styleSheet():
                self.btn_tab_dl.setStyleSheet("")
            if hasattr(self, "_update_nav_indicator_color"):
                self._update_nav_indicator_color()
            if hasattr(self, "btn_tab_cfg") and self.btn_tab_cfg.styleSheet():
                self.btn_tab_cfg.setStyleSheet("")
            if hasattr(self, "btn_tab_credits") and self.btn_tab_credits.styleSheet():
                self.btn_tab_credits.setStyleSheet("")

            if hasattr(self, "console_selector") and self.console_selector.styleSheet():
                self.console_selector.setStyleSheet("")

            if hasattr(self, "progress_bar"):
                if self.progress_bar.styleSheet():
                    self.progress_bar.setStyleSheet("")
                self.progress_bar.style().unpolish(self.progress_bar)
                self.progress_bar.style().polish(self.progress_bar)

            if getattr(self, "_last_rainbow_indicators_styled", False) or getattr(self, "_last_rainbow_inputs_styled", False):
                for cache_attr in ("_cached_chk", "_cached_rad", "_cached_sliders", "_cached_inputs"):
                    for w in getattr(self, cache_attr, []):
                        try:
                            _rb_clear(w)
                        except RuntimeError:
                            pass
                if hasattr(self, "volume_slider"):
                    _rb_clear(self.volume_slider)
                if hasattr(self, "slider_welcome_vol"):
                    _rb_clear(self.slider_welcome_vol)
                self._apply_wrapped_label_colors(None)

            self.update_app_colors(self.config.get("accent_color", ""))
            self._apply_console_widget_style(None)

            self.last_rainbow_hex = ""
            self._last_rainbow_console_styled = False
            self._last_rainbow_indicators_styled = False
            self._last_rainbow_inputs_styled = False

            if self.config.get("rainbow_mode", False):
                if hasattr(self, "rainbow_timer") and not self.rainbow_timer.isActive():
                    self.rainbow_timer.setTimerType(Qt.TimerType.CoarseTimer)
                    self.rainbow_timer.start(max(33, frame_interval(normal=33, low=80)))
                self.tick_rainbow(force=True)
            elif hasattr(self, "rainbow_timer"):
                self.rainbow_timer.stop()
        finally:
            self.setUpdatesEnabled(True)
            self._in_apply_visual_settings = False

    def update_app_colors(self, custom_color):
        theme_pref = self.config.get("theme", "auto")
        console = self.config.get("console_mode", "NX")

        color_param = "" if (not custom_color or str(custom_color).lower() in DEFAULT_ACCENT_COLORS) else custom_color
        update_app_theme(QApplication.instance(), theme_pref, color_param, console)

        if hasattr(self, "btn_color"):
            self.update_color_button()

    def get_effective_is_dark(self):
        actual_theme = str(self.config.get("theme", "auto")).lower()
        if actual_theme == "light":
            return False
        if actual_theme in ("dark", "oled"):
            return True
        app = QApplication.instance()
        if app:
            try:
                scheme = app.styleHints().colorScheme()
                if scheme == Qt.ColorScheme.Dark:
                    return True
                if scheme == Qt.ColorScheme.Light:
                    return False
            except AttributeError:
                pass
            try:
                import darkdetect
                return bool(darkdetect.isDark())
            except Exception:
                try:
                    palette = app.palette()
                    return palette.color(QPalette.ColorRole.Window).lightness() < 128
                except Exception:
                    return True
        return True

    def refresh_title_color(self):
        if not hasattr(self, "lbl_title"):
            return
        if self.config.get("rainbow_mode", False):
            return
        self.lbl_title.setText(self.get_formatted_title(self.get_current_accent_color()))

    def on_rainbow_toggle(self, checked):
        if hasattr(self, "rainbow_options_widget"):
            self.rainbow_options_widget.setVisible(checked)

        if hasattr(self, "speed_widget"):
            self.speed_widget.setVisible(checked)

        self.config["rainbow_mode"] = checked
        if checked:
            if hasattr(self, "rainbow_timer") and not self.rainbow_timer.isActive():
                self.rainbow_timer.setTimerType(Qt.TimerType.CoarseTimer)
                self.rainbow_timer.start(max(33, frame_interval()))
            self.tick_rainbow(force=True)
        else:
            if hasattr(self, "rainbow_timer"):
                self.rainbow_timer.stop()
            self.apply_visual_settings()

        self.trigger_auto_save()

    def on_rainbow_target_toggled(self):
        if getattr(self, "_is_loading_ui", True):
            return

        any_checked = any(cb.isChecked() for cb in getattr(self, "rainbow_target_cbs", {}).values())
        if not any_checked:
            self._is_loading_ui = True

            if hasattr(self, "chk_rainbow"):
                self.chk_rainbow.setChecked(False)

            self.config["rainbow_mode"] = False

            if hasattr(self, "rainbow_target_cbs") and "indicators" in self.rainbow_target_cbs:
                self.rainbow_target_cbs["indicators"].setChecked(True)
                self.config["rainbow_targets"] = {
                    k: (k == "indicators") for k in self.rainbow_target_cbs
                }

            self._is_loading_ui = False

            if hasattr(self, "rainbow_options_widget"):
                self.rainbow_options_widget.setVisible(False)
            if hasattr(self, "speed_widget"):
                self.speed_widget.setVisible(False)

            self.apply_visual_settings()

            save_config(self.config)

            msg_title = self.T("rb_disabled_title")
            msg_desc = self.T("rb_disabled_msg")
            info_box = QMessageBox(self)
            info_box.setIcon(QMessageBox.Icon.Information)
            info_box.setWindowTitle(msg_title)
            info_box.setText(msg_desc)
            info_box.addButton(self.T("btn_ok"), QMessageBox.ButtonRole.AcceptRole)
            info_box.exec()
        else:
            self.last_rainbow_hex = ""
            if self.config.get("rainbow_mode", False):
                self.tick_rainbow(force=True)
            self.trigger_auto_save()

    def pick_color(self):
        if hasattr(self, "chk_rainbow") and self.chk_rainbow.isChecked():
            msg = f"<span style='font-size: 10pt; font-family: sans-serif;'>{self.T('tooltip_color_disabled')}</span>"
            QToolTip.showText(QCursor.pos(), msg, self.btn_color, self.btn_color.rect(), 5000)
            return

        custom_colors = self.config.get("custom_colors", [])
        for i, hex_col in enumerate(custom_colors):
            if i < QColorDialog.customCount():
                QColorDialog.setCustomColor(i, QColor(hex_col))

        current_col = QColor(self.pending_color if getattr(self, "pending_color", None) else self.get_current_accent_color())
        color = QColorDialog.getColor(current_col, self, self.T("lbl_color"))

        if color.isValid():
            new_hex = color.name().upper()
            if self.config.get("accent_color", "") == new_hex:
                return
            def apply_color():
                self.setUpdatesEnabled(False)
                try:
                    self.pending_color = new_hex
                    self.config["accent_color"] = new_hex
                    if hasattr(self, "apply_console_theme_colors"):
                        self.apply_console_theme_colors()
                    self.apply_visual_settings()
                    new_customs = [QColorDialog.customColor(i).name() for i in range(QColorDialog.customCount()) if QColorDialog.customColor(i).isValid()]
                    self.config["custom_colors"] = new_customs
                    self.trigger_auto_save()
                finally:
                    self.setUpdatesEnabled(True)

            crossfade(self.centralWidget(), apply_color, 420)

    def reset_color(self):
        if hasattr(self, "chk_rainbow") and self.chk_rainbow.isChecked():
            msg = f"<span style='font-size: 10pt; font-family: sans-serif;'>{self.T('tooltip_color_disabled')}</span>"
            QToolTip.showText(QCursor.pos(), msg, self.btn_reset_color, self.btn_reset_color.rect(), 5000)
            return

        if not self.config.get("accent_color", "") and not getattr(self, "pending_color", ""):
            return

        def apply_color():
            self.setUpdatesEnabled(False)
            try:
                self.pending_color = ""
                self.config["accent_color"] = ""
                if hasattr(self, "apply_console_theme_colors"):
                    self.apply_console_theme_colors()
                self.apply_visual_settings()
                self.trigger_auto_save()
            finally:
                self.setUpdatesEnabled(True)

        crossfade(self.centralWidget(), apply_color, 420)

    def update_color_button(self):
        if not hasattr(self, "btn_color"):
            return
        raw_color = str(getattr(self, "pending_color", self.config.get("accent_color", ""))).strip().lower()

        if not raw_color or raw_color in DEFAULT_ACCENT_COLORS:
            self.btn_color.setText(self.T("btn_color_auto"))
            self.btn_color.setStyleSheet("")
        else:
            display_hex = raw_color.upper()
            c = QColor(display_hex)
            luma = (0.299 * c.red() + 0.587 * c.green() + 0.114 * c.blue()) / 255 if c.isValid() else 0
            text_color = "#000000" if luma > 0.5 else "#FFFFFF"
            self.btn_color.setText(display_hex)
            self.btn_color.setStyleSheet(f"background-color: {display_hex}; color: {text_color}; font-weight: bold; border: 1px solid #CED4DA; border-radius: 8px; padding: 6px 16px;")
