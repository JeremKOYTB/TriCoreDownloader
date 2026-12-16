import sys
import os
import shutil
import stat
from pathlib import Path

safe_cwd = os.environ.get("OWD")
if not safe_cwd or "/.mount_" in safe_cwd or not os.path.isdir(safe_cwd):
    safe_cwd = os.path.expanduser("~")

try:
    cur_cwd = os.getcwd()
    if "/.mount_" in cur_cwd or not os.path.exists(cur_cwd):
        os.chdir(safe_cwd)
except OSError:
    try:
        os.chdir(safe_cwd)
    except Exception:
        pass

os.environ.pop("_MEIPASS2", None)
if "OWD" in os.environ and "/.mount_" in os.environ["OWD"]:
    os.environ["OWD"] = safe_cwd

if getattr(sys, "frozen", False):
    real_exe_dir = os.path.dirname(os.path.abspath(sys.executable))
    base_dir = getattr(sys, "_MEIPASS", real_exe_dir)
else:
    real_exe_dir = os.path.dirname(os.path.abspath(__file__))
    base_dir = real_exe_dir

appimage_path = os.environ.get("APPIMAGE")
if appimage_path and os.path.exists(appimage_path):
    sys.executable = appimage_path

os.environ["GIO_MODULE_DIR"] = ""
os.environ["GIO_EXTRA_MODULES"] = ""
os.environ["QT_LOGGING_RULES"] = "*.debug=false;qt.*=false;qt.qpa.*=false"

if getattr(sys, "frozen", False):
    exe_dir = os.path.dirname(os.path.abspath(sys.executable))
    if exe_dir not in sys.path:
        sys.path.insert(0, exe_dir)
    if real_exe_dir not in sys.path:
        sys.path.insert(0, real_exe_dir)

if base_dir not in sys.path:
    sys.path.insert(0, base_dir)

try:
    os.chdir(base_dir)
except Exception:
    pass

if sys.platform == "win32":
    win_dll_dirs = [
        base_dir,
        real_exe_dir,
        os.path.join(base_dir, "cryptography", "hazmat", "bindings"),
        os.path.join(base_dir, "abi3t-compat"),
        os.path.join(real_exe_dir, "abi3t-compat"),
    ]
    if hasattr(os, "add_dll_directory"):
        for d in win_dll_dirs:
            if os.path.isdir(d):
                try:
                    os.add_dll_directory(d)
                except Exception:
                    pass
    existing_win_path = os.environ.get("PATH", "")
    valid_win_dirs = [d for d in win_dll_dirs if os.path.isdir(d)]
    if valid_win_dirs:
        os.environ["PATH"] = ";".join(valid_win_dirs) + ";" + existing_win_path


def _pyqt6_usable():
    try:
        import PyQt6.QtWidgets
        return True
    except ImportError:
        for name in [m for m in sys.modules if m == "PyQt6" or m.startswith("PyQt6.")]:
            del sys.modules[name]
        return False


def _resolve_pyqt6_environment():
    if getattr(sys, "frozen", False):
        return True

    if _pyqt6_usable():
        return True

    search_dirs = [base_dir, os.path.dirname(base_dir)]
    venv_names = [".venv", "venv", "env", "ENV", ".env"]
    current_py_tag = f"python{sys.version_info.major}.{sys.version_info.minor}"

    for s_dir in search_dirs:
        for v_name in venv_names:
            v_path = os.path.join(s_dir, v_name)
            if os.path.isdir(v_path):
                if os.name == "nt":
                    sp_win = os.path.join(v_path, "Lib", "site-packages")
                    if os.path.isdir(sp_win) and sp_win not in sys.path:
                        sys.path.insert(0, sp_win)
                else:
                    sp_unix = os.path.join(v_path, "lib", current_py_tag, "site-packages")
                    if os.path.isdir(sp_unix) and sp_unix not in sys.path:
                        sys.path.insert(0, sp_unix)

    if _pyqt6_usable():
        return True

    if not os.environ.get("_TCD_REEXEC"):
        candidate_pythons = []
        for s_dir in search_dirs:
            for v_name in venv_names:
                if os.name == "nt":
                    candidate_pythons.append(os.path.join(s_dir, v_name, "Scripts", "python.exe"))
                else:
                    candidate_pythons.append(os.path.join(s_dir, v_name, "bin", "python"))
                    candidate_pythons.append(os.path.join(s_dir, v_name, "bin", "python3"))

        for py_exe in candidate_pythons:
            if os.path.isfile(py_exe) and os.path.abspath(py_exe) != os.path.abspath(sys.executable):
                import subprocess
                env = os.environ.copy()
                env["_TCD_REEXEC"] = "1"
                res = subprocess.run([py_exe] + sys.argv, env=env)
                os._exit(res.returncode)

    return False


_resolve_pyqt6_environment()

import json
import warnings
import traceback
import logging
import platform
import subprocess
import time


def _get_appdata_directory():
    try:
        from TriCoreDownloader.config import APPDATA_DIR
        return str(APPDATA_DIR)
    except Exception:
        pass

    if os.name == "nt":
        base = os.environ.get("APPDATA")
        if not base:
            user_prof = os.environ.get("USERPROFILE", os.path.expanduser("~"))
            base = os.path.join(user_prof, "AppData", "Roaming")
        primary = os.path.join(base, "TriCoreDownloader")
        if os.path.exists(primary):
            return primary
        if sys.executable and (
            "WindowsApps" in sys.executable or "PythonSoftwareFoundation" in sys.executable
        ):
            legacy_store = os.path.join(os.path.expanduser("~"), ".TriCoreDownloader")
            if os.path.exists(legacy_store):
                return legacy_store
        return primary
    elif sys.platform == "darwin":
        legacy_mac = os.path.expanduser("~/.config/TriCoreDownloader")
        std_mac = os.path.expanduser("~/Library/Application Support/TriCoreDownloader")
        if os.path.exists(legacy_mac) and not os.path.exists(std_mac):
            return legacy_mac
        return std_mac
    else:
        base = os.environ.get("XDG_CONFIG_HOME", os.path.expanduser("~/.config"))
        return os.path.join(base, "TriCoreDownloader")


def _setup_logging_mode():
    if sys.stdout is None:
        try:
            sys.stdout = open(os.devnull, "w", encoding="utf-8")
        except Exception:
            pass
    if sys.stderr is None:
        try:
            sys.stderr = open(os.devnull, "w", encoding="utf-8")
        except Exception:
            pass

    is_maintenance_or_updater = any(
        arg in sys.argv for arg in [
            "--clean-cache", "--clean-pycache", "--clean-save", "--clean-data",
            "--updater", "--relocated"
        ]
    ) or os.environ.get("TCD_UPDATER_RELOCATED") == "1"

    if is_maintenance_or_updater:
        return

    advanced_logs = False
    appdata_dir = _get_appdata_directory()
    config_path = os.path.join(appdata_dir, "config.json")

    if os.path.exists(config_path):
        try:
            with open(config_path, "r", encoding="utf-8") as f:
                config = json.load(f)
                advanced_logs = config.get("advanced_logs", False)
        except Exception:
            pass

    if not advanced_logs:
        try:
            sys.stdout = open(os.devnull, "w", encoding="utf-8")
        except Exception:
            pass
        warnings.filterwarnings("ignore")


_setup_logging_mode()

class _LauncherTexts(dict):
    def __missing__(self, key):
        return key

    def get(self, key, default=None):
        return self[key]


try:
    from TriCoreDownloader.Languages.locales import LOAD_ERRORS, detect_system_language, get_locale_dict
    lang_dict = _LauncherTexts(get_locale_dict(detect_system_language()))
except Exception:
    LOAD_ERRORS = []
    lang_dict = _LauncherTexts()

log_stream = sys.__stderr__ if sys.__stderr__ is not None else sys.stderr
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    handlers=[logging.StreamHandler(log_stream)] if log_stream else [],
)
logger = logging.getLogger("TriCoreBoot")
for _name, _error in LOAD_ERRORS:
    logger.warning("%s %s %s", lang_dict.get("log_lang_load_failed"), _name, _error)


def check_macos_compatibility():
    if sys.platform != "darwin":
        return

    try:
        mac_ver = platform.mac_ver()[0]
        major = None
        if mac_ver:
            try:
                major = int(mac_ver.split(".")[0])
            except (ValueError, IndexError):
                major = None

        if major is None:
            try:
                darwin_major = int(platform.release().split(".")[0])
                major = 12 if darwin_major < 22 else 13
            except Exception:
                pass

        if major is not None and major < 13:
            title = lang_dict.get("MACOS_OLD_TITLE")
            desc = lang_dict.get("MACOS_OLD_DESC")
            btn = lang_dict.get("MACOS_QUIT")

            script = (
                f'display dialog "{desc}" '
                f'with title "{title}" buttons {{"{btn}"}} default button "{btn}" with icon stop'
            )
            subprocess.run(["osascript", "-e", script], check=False)
            os._exit(1)
    except Exception as e:
        logger.debug(f"macOS check: {e}")


def set_console_visibility(show=False):
    if os.name == "nt":
        try:
            import ctypes
            user32 = ctypes.windll.user32
            user32.ShowWindow.argtypes = [ctypes.c_void_p, ctypes.c_int]
            user32.ShowWindow.restype = ctypes.c_bool
            kernel32 = ctypes.windll.kernel32
            kernel32.GetConsoleWindow.restype = ctypes.c_void_p
            hwnd = kernel32.GetConsoleWindow()
            if hwnd:
                user32.ShowWindow(hwnd, 5 if show else 7)
        except Exception:
            pass


def _attach_console_for_cli():
    if os.name == "nt":
        try:
            import ctypes
            k32 = ctypes.windll.kernel32
            if not k32.GetConsoleWindow():
                if not k32.AttachConsole(-1):
                    k32.AllocConsole()
            sys.stdin = open("CONIN$", "r", encoding="utf-8", errors="replace")
            sys.stdout = open("CONOUT$", "w", encoding="utf-8", errors="replace")
            sys.stderr = open("CONOUT$", "w", encoding="utf-8", errors="replace")
        except Exception:
            pass
    else:
        if sys.__stdout__ is not None:
            sys.stdout = sys.__stdout__
        if sys.__stderr__ is not None:
            sys.stderr = sys.__stderr__


def _force_rm_readonly(action, name, exc):
    try:
        os.chmod(name, stat.S_IWRITE | 0o700)
        if os.path.isdir(name):
            os.rmdir(name)
        else:
            os.remove(name)
    except Exception:
        pass


def _safe_rmtree(target_path):
    shutil.rmtree(target_path, onexc=_force_rm_readonly)


def execute_clean_pycache_cli():
    _attach_console_for_cli()
    set_console_visibility(show=True)

    t = lang_dict
    print("\n" + "=" * 60)
    print(f"    {t.get('CACHE_TITLE')}")
    print("=" * 60 + "\n")
    print(t.get("CACHE_DESC"))
    print(t.get("CACHE_USE_CASE") + "\n")

    if getattr(sys, "frozen", False):
        print(t.get("CACHE_FROZEN_INFO") + "\n")

    print(t.get("CACHE_SEARCHING") + "\n")

    root_search = os.path.dirname(os.path.abspath(sys.executable)) if getattr(sys, "frozen", False) else base_dir
    found_dirs = []
    for dirpath, dirnames, _ in os.walk(root_search, topdown=False):
        for d in dirnames:
            if d == "__pycache__":
                full_path = os.path.join(dirpath, d)
                found_dirs.append(full_path)
                print(f"{t.get('CACHE_FOUND')} {full_path}")

    if not found_dirs:
        print("\n" + t.get("CACHE_NOT_FOUND"))
        try:
            input(f"\n{t.get('PRESS_ENTER')}")
        except Exception:
            pass
        os._exit(0)

    print(f"\n{t.get('CACHE_TOTAL')} {len(found_dirs)}\n")
    try:
        confirm = input(t.get("CACHE_CONFIRM")).strip().upper()
    except Exception:
        confirm = "N"

    if confirm not in ["O", "Y"]:
        print("\n" + t.get("CACHE_CANCELLED"))
        try:
            input(f"\n{t.get('PRESS_ENTER')}")
        except Exception:
            pass
        os._exit(0)

    print("\n" + t.get("CACHE_DELETING") + "\n")
    deleted = 0
    failed = 0

    for path in found_dirs:
        if os.path.exists(path):
            print(f"{t.get('CACHE_DELETE_ITEM')} {path}")
            try:
                _safe_rmtree(path)
                if os.path.exists(path):
                    print(f"{t.get('CACHE_ERR_DELETE')} {path}")
                    failed += 1
                else:
                    deleted += 1
            except Exception as e:
                print(f"{t.get('CACHE_ERR_DELETE')} {path} ({e})")
                failed += 1

    print("\n" + "=" * 60)
    print(t.get("CACHE_SUMMARY"))
    print(f"    {t.get('CACHE_DELETED')} {deleted}")
    print(f"    {t.get('CACHE_FAILED')} {failed}")
    print("=" * 60 + "\n")

    try:
        input(t.get("PRESS_ENTER"))
    except Exception:
        pass
    os._exit(0)


def execute_clean_save_cli():
    _attach_console_for_cli()
    set_console_visibility(show=True)

    t = lang_dict
    target_dir = _get_appdata_directory()

    print("\n" + "=" * 60)
    print(f"    {t.get('SAVE_TITLE')}")
    print("=" * 60 + "\n")
    print(t.get("SAVE_INTRO") + "\n")
    print(t.get("SAVE_DESC"))
    print("    " + t.get("log_path_label", "{0}").format(target_dir) + "\n")
    print(t.get("SAVE_WARN"))

    if not os.path.exists(target_dir):
        print("\n" + t.get("SAVE_NOT_FOUND"))
        try:
            input(f"\n{t.get('PRESS_ENTER')}")
        except Exception:
            pass
        os._exit(0)

    print()
    try:
        confirm = input(t.get("SAVE_CONFIRM")).strip().upper()
    except Exception:
        confirm = "N"

    if confirm not in ["O", "Y"]:
        print("\n" + t.get("SAVE_CANCELLED"))
        try:
            input(f"\n{t.get('PRESS_ENTER')}")
        except Exception:
            pass
        os._exit(0)

    print("\n" + t.get("SAVE_DELETING"))
    try:
        from TriCoreDownloader.config import wipe_save_data
        remaining = wipe_save_data()
        if not remaining:
            print("\n" + t.get("SAVE_SUCCESS"))
        else:
            print("\n" + t.get("SAVE_ERROR") + f" {', '.join(remaining)}")
    except Exception as e:
        print("\n" + t.get("SAVE_ERROR") + f" {e}")

    try:
        input(f"\n{t.get('PRESS_ENTER')}")
    except Exception:
        pass
    os._exit(0)


def crash_handler(exc_type, exc_value, exc_tb):
    if issubclass(exc_type, (KeyboardInterrupt, SystemExit)):
        sys.__excepthook__(exc_type, exc_value, exc_tb)
        return

    tb_text = "".join(traceback.format_exception(exc_type, exc_value, exc_tb))

    try:
        appdata_dir = _get_appdata_directory()
        os.makedirs(appdata_dir, exist_ok=True)
        with open(os.path.join(appdata_dir, "crash.log"), "w", encoding="utf-8") as cf:
            cf.write(tb_text)
    except Exception:
        pass

    if not getattr(sys, "frozen", False):
        _attach_console_for_cli()
        set_console_visibility(show=True)

    err_out = sys.__stderr__ if sys.__stderr__ is not None else sys.stderr
    if err_out:
        try:
            print("\n" + "=" * 70, file=err_out)
            print(lang_dict.get("CRASH_TITLE"), file=err_out)
            print("=" * 70, file=err_out)
            print(tb_text, file=err_out)
            print("=" * 70, file=err_out)
        except Exception:
            pass

    gui_shown = False
    try:
        from PyQt6.QtWidgets import QApplication, QMessageBox
        app = QApplication.instance()
        if not app:
            app = QApplication(sys.argv)

        title = lang_dict.get("CRASH_TITLE")
        try:
            from TriCoreDownloader.app_utils_dialogs import ErrorDialog, _early_text
            text = _early_text("fatal_error_msg", "")
            msg = ErrorDialog(
                title, text, tb_text,
                _early_text("btn_copy", ""), _early_text("btn_close", ""),
                critical=True,
                copied_label=_early_text("btn_copied", ""),
            )
        except Exception:
            text = lang_dict.get("CRASH_TITLE", "")
            msg = QMessageBox()
            msg.setIcon(QMessageBox.Icon.Critical)
            msg.setWindowTitle(title)
            msg.setText(text)
            msg.setDetailedText(tb_text)
            msg.addButton(lang_dict.get("btn_ok", ""), QMessageBox.ButtonRole.AcceptRole)
        msg.exec()
        gui_shown = True
    except Exception as e:
        if not getattr(sys, "frozen", False):
            _attach_console_for_cli()
            set_console_visibility(show=True)
        err_out = sys.stderr if sys.stderr is not None else sys.__stderr__
        err_msg = lang_dict.get("GUI_ERR_FAIL").format(err=e)
        if err_out:
            try:
                print(f"{err_msg}", file=err_out)
            except Exception:
                pass

        if issubclass(exc_type, ImportError) and "PyQt6" in str(exc_value):
            is_win = os.name == "nt"
            is_source = not getattr(sys, "frozen", False)

            if is_win and is_source:
                advice = lang_dict.get("ADVICE_DOUBLE_CLICK")
            else:
                advice = lang_dict.get("ADVICE_GENERAL")

            if advice and err_out:
                try:
                    print(f"\n{advice}", file=err_out)
                except Exception:
                    pass

    if not gui_shown or not getattr(sys, "frozen", False):
        pause_msg = lang_dict.get("CRASH_PAUSE")
        try:
            input(f"\n{pause_msg}")
        except Exception:
            pass

    os._exit(1)


sys.excepthook = crash_handler


def cleanup_temp_updater():
    if "--updater" in sys.argv or "--relocated" in sys.argv or os.environ.get("TCD_UPDATER_RELOCATED") == "1":
        return

    appdata = _get_appdata_directory()
    targets = [
        os.path.join(appdata, "TempUpdater.app"),
        os.path.join(appdata, "TempUpdater.exe"),
        os.path.join(appdata, "TempUpdater.exe.tmp"),
        os.path.join(appdata, "TempUpdater"),
        os.path.join(appdata, "TempUpdater.tmp"),
        os.path.join(appdata, "TempUpdater.py"),
        os.path.join(appdata, "TempUpdater.py.tmp"),
        os.path.join(appdata, "TCD_Download_Temp.bin"),
        os.path.join(appdata, "TCD_Extract_Temp"),
    ]
    for t in targets:
        if os.path.exists(t):
            for _ in range(3):
                try:
                    if os.path.isdir(t):
                        _safe_rmtree(t)
                    else:
                        os.remove(t)
                    break
                except PermissionError:
                    time.sleep(0.15)
                except Exception:
                    break


def _svg_bytes_to_qpixmap(svg_bytes, width=256, height=256, scale_ratio=1.0):
    from PyQt6.QtGui import QPixmap, QPainter
    from PyQt6.QtCore import QByteArray, Qt, QRectF

    pix = QPixmap(width, height)
    pix.fill(Qt.GlobalColor.transparent)

    scale_ratio = max(0.1, min(1.0, float(scale_ratio)))
    target_w = width * scale_ratio
    target_h = height * scale_ratio
    offset_x = (width - target_w) / 2.0
    offset_y = (height - target_h) / 2.0
    render_rect = QRectF(offset_x, offset_y, target_w, target_h)

    try:
        from PyQt6.QtSvg import QSvgRenderer
        renderer = QSvgRenderer(QByteArray(svg_bytes))
        if renderer.isValid():
            painter = QPainter(pix)
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
            renderer.render(painter, render_rect)
            painter.end()
            return pix
    except Exception:
        pass

    raw_pix = QPixmap()
    if raw_pix.loadFromData(QByteArray(svg_bytes), "SVG") or raw_pix.loadFromData(QByteArray(svg_bytes)):
        scaled_raw = raw_pix.scaled(
            int(target_w), int(target_h),
            Qt.AspectRatioMode.KeepAspectRatio,
            Qt.TransformationMode.SmoothTransformation
        )
        painter = QPainter(pix)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        draw_x = int((width - scaled_raw.width()) / 2)
        draw_y = int((height - scaled_raw.height()) / 2)
        painter.drawPixmap(draw_x, draw_y, scaled_raw)
        painter.end()
        return pix

    return pix


def _png_bytes(pixmap):
    from PyQt6.QtCore import QBuffer, QByteArray, QIODevice

    data = QByteArray()
    buffer = QBuffer(data)
    buffer.open(QIODevice.OpenModeFlag.WriteOnly)
    pixmap.save(buffer, "PNG")
    buffer.close()
    return bytes(data)


def _rewrite_file(target, data, mode=0o644):
    try:
        changed = target.is_symlink() or target.read_bytes() != data
    except OSError:
        changed = True
    if target.is_symlink() or target.is_file():
        target.unlink()
    target.write_bytes(data)
    target.chmod(mode)
    return changed


def install_desktop_integration():
    if platform.system() != "Linux":
        return

    if "--updater" in sys.argv or "--relocated" in sys.argv:
        return

    try:
        appimage_bin = os.environ.get("APPIMAGE")
        if appimage_bin and os.path.exists(appimage_bin):
            if "tempupdater" in os.path.basename(appimage_bin).lower():
                return
            exec_cmd = f'"{appimage_bin}"'
        elif getattr(sys, "frozen", False):
            exe_abs = os.path.abspath(sys.executable)
            if "tempupdater" in os.path.basename(exe_abs).lower():
                return
            exec_cmd = f'"{exe_abs}"'
        else:
            main_script = os.path.abspath(sys.argv[0])
            if "tempupdater" in os.path.basename(main_script).lower():
                return
            exec_cmd = f'"{sys.executable}" "{main_script}"'

        home = Path.home()
        apps_dir = home / ".local" / "share" / "applications"
        icons_dir = home / ".local" / "share" / "icons" / "hicolor" / "256x256" / "apps"
        scalable_dir = home / ".local" / "share" / "icons" / "hicolor" / "scalable" / "apps"
        pixmaps_dir = home / ".local" / "share" / "pixmaps"

        for d in [apps_dir, icons_dir, scalable_dir, pixmaps_dir]:
            d.mkdir(parents=True, exist_ok=True)

        from TriCoreDownloader.logos import TCD_MAIN_LOGO

        svg_target = scalable_dir / "TriCoreDownloader.svg"
        logo_updated = _rewrite_file(svg_target, TCD_MAIN_LOGO)

        pm = _svg_bytes_to_qpixmap(TCD_MAIN_LOGO, 256, 256)
        if not pm.isNull():
            png_data = _png_bytes(pm)
            for target in (icons_dir / "TriCoreDownloader.png", pixmaps_dir / "TriCoreDownloader.png"):
                logo_updated = _rewrite_file(target, png_data) or logo_updated

        desktop_target = apps_dir / "TriCoreDownloader.desktop"
        desktop_content = (
            "[Desktop Entry]\n"
            "Type=Application\n"
            "Name=TriCoreDownloader\n"
            f"Exec={exec_cmd}\n"
            "Icon=TriCoreDownloader\n"
            "Categories=Utility;\n"
            "Terminal=false\n"
            "StartupWMClass=TriCoreDownloader\n"
        )

        desktop_updated = _rewrite_file(desktop_target, desktop_content.encode("utf-8"), 0o755)

        if logo_updated or desktop_updated:
            try:
                subprocess.run(
                    ["gtk-update-icon-cache", "-f", "-t", str(home / ".local" / "share" / "icons" / "hicolor")],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    timeout=2,
                )
            except Exception:
                pass

            try:
                subprocess.run(
                    ["update-desktop-database", str(apps_dir)],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    timeout=2,
                )
            except Exception:
                pass

    except Exception as e:
        logger.warning(lang_dict.get("log_desktop_integration").format(e))


def _load_updater_module():
    try:
        import Updater
        return Updater
    except ModuleNotFoundError:
        import importlib.util
        candidates = []
        meipass = getattr(sys, "_MEIPASS", None)
        if meipass:
            candidates.append(os.path.join(meipass, "Updater.py"))
        candidates.append(os.path.join(base_dir, "Updater.py"))
        exe_dir = os.path.dirname(os.path.abspath(sys.executable))
        candidates.append(os.path.join(exe_dir, "Updater.py"))
        candidates.append(os.path.join(exe_dir, "_internal", "Updater.py"))
        candidates.append(os.path.normpath(os.path.join(exe_dir, "..", "Resources", "Updater.py")))
        for path in candidates:
            if path and os.path.isfile(path):
                spec = importlib.util.spec_from_file_location("Updater", path)
                if spec is not None and spec.loader is not None:
                    mod = importlib.util.module_from_spec(spec)
                    sys.modules["Updater"] = mod
                    spec.loader.exec_module(mod)
                    return mod
        raise


def _launch_updater_mode(app=None, app_version=None):
    if not getattr(sys, "frozen", False):
        if "--install-dir" not in sys.argv:
            sys.argv.extend(["--install-dir", base_dir])
        if "--original-target" not in sys.argv:
            sys.argv.extend(["--original-target", os.path.abspath(__file__)])

    Updater = _load_updater_module()
    Updater._relocate_and_relaunch_if_needed()
    Updater.main()


def main():
    if any(arg in sys.argv for arg in ["--clean-cache", "--clean-pycache"]):
        execute_clean_pycache_cli()

    if any(arg in sys.argv for arg in ["--clean-save", "--clean-data"]):
        execute_clean_save_cli()

    check_macos_compatibility()

    if "--updater" in sys.argv:
        _launch_updater_mode()
        return

    from TriCoreDownloader import config as win_taskbar

    logger.info(lang_dict.get("STARTING"))

    warnings.filterwarnings("ignore", category=DeprecationWarning)

    try:
        from TriCoreDownloader.dependencies import check_dependencies
        check_dependencies(auto_install=platform.system() != "Windows")
        logger.info(lang_dict.get("DEP_OK"))
    except Exception as e:
        logger.error(lang_dict.get("log_deps_error", "{0}").format(e))

    from PyQt6.QtWidgets import QApplication
    from PyQt6.QtCore import Qt, QtMsgType, qInstallMessageHandler
    from PyQt6.QtGui import QIcon
    from TriCoreDownloader.config import load_config

    def _qt_msg_filter(msg_type, _context, message):
        if message and "wildcard call disconnects from destroyed signal of QFFmpeg::" in message:
            return
        if msg_type == QtMsgType.QtDebugMsg:
            return
        logging.getLogger("Qt").warning(message)

    qInstallMessageHandler(_qt_msg_filter)

    win_taskbar.register_app_id()
    win_taskbar.disable_power_throttling()

    if hasattr(QApplication, "setHighDpiScaleFactorRoundingPolicy"):
        QApplication.setHighDpiScaleFactorRoundingPolicy(
            Qt.HighDpiScaleFactorRoundingPolicy.PassThrough
        )
    app = QApplication(sys.argv)
    app.setApplicationName("TriCoreDownloader")
    if sys.platform == "win32":
        try:
            from TriCoreDownloader.app_utils_dialogs import install_win32_icon_filter
            install_win32_icon_filter(app)
        except Exception:
            pass
    try:
        from TriCoreDownloader.logos import get_application_icon
        app_icon = get_application_icon()
        if not app_icon.isNull():
            app.setWindowIcon(app_icon)
    except Exception:
        pass
    if platform.system() == "Linux":
        app.setDesktopFileName("TriCoreDownloader")

    from TriCoreDownloader.logos import TCD_MAIN_LOGO
    try:
        from TriCoreDownloader.logos import TCD_MAIN_LOGO_APPLE
    except ImportError:
        TCD_MAIN_LOGO_APPLE = TCD_MAIN_LOGO

    if sys.platform == "darwin":
        active_logo = TCD_MAIN_LOGO_APPLE
        pix = _svg_bytes_to_qpixmap(active_logo, 512, 512, scale_ratio=824.0 / 1024.0)
        if not pix.isNull():
            app.setWindowIcon(QIcon(pix))
    else:
        from TriCoreDownloader.logos import get_application_icon
        app_icon = get_application_icon()
        if not app_icon.isNull():
            app.setWindowIcon(app_icon)

    if platform.system() == "Linux":
        install_desktop_integration()

    cleanup_temp_updater()

    from TriCoreDownloader.styles import update_app_theme
    from TriCoreDownloader.app_main_logic import FirmwareApp

    initial_config, is_corrupted, tampered_rainbow = load_config()
    update_app_theme(app, initial_config.get("theme", "auto"), initial_config.get("accent_color", ""), initial_config.get("console_mode", "NX"))

    from TriCoreDownloader.app_utils_dialogs import attach_crash_monitor, begin_crash_recording, end_crash_recording
    previous_crash = begin_crash_recording()
    logger.info(lang_dict.get("WINDOW_INIT"))
    window = FirmwareApp(initial_config, is_corrupted, tampered_rainbow)
    attach_crash_monitor(app, window, previous_crash)

    if "--console" not in sys.argv:
        set_console_visibility(show=False)
    exit_code = app.exec()
    end_crash_recording()
    try:
        if not getattr(window, "_is_restarting", False) and hasattr(window, "perform_security_cleanup"):
            window.perform_security_cleanup()
        if hasattr(window, "audio") and hasattr(window.audio, "cleanup"):
            window.audio.cleanup()
        if hasattr(window, "app_lock") and window.app_lock.isLocked():
            window.app_lock.unlock()
    except Exception:
        pass
    try:
        logging.shutdown()
        if sys.stdout:
            sys.stdout.flush()
        if sys.stderr:
            sys.stderr.flush()
    except Exception:
        pass
    os._exit(exit_code)


if __name__ == "__main__":
    try:
        main()
    except Exception:
        crash_handler(*sys.exc_info())
