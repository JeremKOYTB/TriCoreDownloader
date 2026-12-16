import ctypes
import os
import platform
import shutil
import socket
import stat
import subprocess
import sys
import json
import re
import threading
import time
from pathlib import Path
from typing import Tuple, Dict, Any, Optional

HACTOOL_SHA256 = {
    "hactool-Windowsx-64.exe": "e86cb305f5d13a4ea5ab6403beb2d6f8fa387fbf1a2492cd06de8e3a9f01e48e",
    "hactool-Linux-x64": "01f8f94a4cb38e5d0fcca64d681901141de0b23cd107c2541febbebfde0a4197",
    "hactool-macOS-Silicon": "0fbd4054b9f3d3e35573d3b260a709212d72bf24430e5af7feb71c88b9441ca6",
    "hactool-macOS-intel": "b3088586f57f5c628e0b46fa7bcc383a39ec5677dfde662e09f4c3c6c800826a",
}

_APPLE_SILICON_CACHE = None


def is_macos_apple_silicon() -> bool:
    global _APPLE_SILICON_CACHE
    if _APPLE_SILICON_CACHE is not None:
        return _APPLE_SILICON_CACHE
    if sys.platform != "darwin":
        _APPLE_SILICON_CACHE = False
        return False
    mach = (platform.machine() or "").strip().lower()
    if mach.startswith("arm64") or mach.startswith("aarch64"):
        _APPLE_SILICON_CACHE = True
        return True
    if hasattr(os, "uname"):
        try:
            u_mach = (os.uname().machine or "").strip().lower()
            if u_mach.startswith("arm64") or u_mach.startswith("aarch64"):
                _APPLE_SILICON_CACHE = True
                return True
        except Exception:
            pass
    for key in ("hw.optional.arm64", "sysctl.proc_translated"):
        try:
            res = subprocess.run(
                ["sysctl", "-n", key],
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                text=True,
                timeout=1.5,
            )
            if res.stdout.strip() == "1":
                _APPLE_SILICON_CACHE = True
                return True
        except Exception:
            pass
    _APPLE_SILICON_CACHE = False
    return False


def get_user_downloads_dir() -> Path:
    home = Path.home()
    if sys.platform.startswith("linux"):
        cfg_root = Path(os.environ.get("XDG_CONFIG_HOME") or (home / ".config"))
        user_dirs = cfg_root / "user-dirs.dirs"
        try:
            if user_dirs.is_file():
                for raw_line in user_dirs.read_text(encoding="utf-8", errors="ignore").splitlines():
                    line = raw_line.strip()
                    if line.startswith("XDG_DOWNLOAD_DIR="):
                        val = line.split("=", 1)[1].strip().strip('"').strip("'")
                        if val.startswith("$HOME/"):
                            cand = home / val[6:]
                        elif val == "$HOME":
                            cand = home
                        else:
                            cand = Path(os.path.expandvars(val)).expanduser()
                        if str(cand).strip():
                            return cand
        except OSError:
            pass
        try:
            out = subprocess.run(
                ["xdg-user-dir", "DOWNLOAD"],
                capture_output=True,
                text=True,
                timeout=2,
            ).stdout.strip()
            if out:
                return Path(out)
        except Exception:
            pass
    try:
        from PyQt6.QtCore import QStandardPaths
        loc = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.DownloadLocation)
        if loc:
            return Path(loc)
    except Exception:
        pass
    return home / "Downloads"


def get_mac_app_bundle_path(path: str) -> str:
    abs_path = os.path.abspath(path)
    parts = abs_path.split(os.sep)
    for i, part in enumerate(parts):
        if part.endswith(".app"):
            return os.sep.join(parts[: i + 1])
    return abs_path


def detect_hactool_target():
    system = sys.platform
    machine = (platform.machine() or "").strip().lower()
    if system == "win32":
        if "64" in machine or "arm" in machine or platform.architecture()[0] == "64bit":
            return "hactool-Windowsx-64.exe", "hactool.exe"
    elif system == "darwin":
        if is_macos_apple_silicon():
            return "hactool-macOS-Silicon", "hactool"
        return "hactool-macOS-intel", "hactool"
    elif system.startswith("linux"):
        if machine in ("x86_64", "amd64"):
            return "hactool-Linux-x64", "hactool"
    return None, None


def build_clean_subprocess_env(set_appimage_extract: bool = False) -> dict:
    clean_env = os.environ.copy()
    for var in ("_MEIPASS2", "_MEIPASS", "APPDIR"):
        clean_env.pop(var, None)
    for var in [k for k in clean_env if k.startswith("_PYI_")]:
        clean_env.pop(var, None)
    mei = getattr(sys, "_MEIPASS", None)
    if mei and "PATH" in clean_env:
        mei_norm = os.path.normcase(os.path.abspath(mei))
        filtered_path = [
            p
            for p in clean_env["PATH"].split(os.pathsep)
            if p and os.path.normcase(os.path.abspath(p)) != mei_norm
        ]
        clean_env["PATH"] = os.pathsep.join(filtered_path)
    if sys.platform.startswith("linux"):
        for var in (
            "OWD",
            "ARGV0",
            "LD_LIBRARY_PATH",
            "LD_LIBRARY_PATH_ORIG",
            "LD_PRELOAD",
            "QT_PLUGIN_PATH",
            "QML2_IMPORT_PATH",
            "PYTHONPATH",
            "PYTHONHOME",
            "PYINSTALLER_RESET_ENVIRONMENT",
        ):
            clean_env.pop(var, None)
        for env_key in ("PATH", "XDG_DATA_DIRS", "GI_TYPELIB_PATH", "GST_PLUGIN_SYSTEM_PATH", "GST_PLUGIN_PATH"):
            if env_key in clean_env:
                filtered = [
                    p
                    for p in clean_env[env_key].split(os.pathsep)
                    if p and not p.startswith(("/tmp/.mount_", "/tmp/_MEI", "/tmp/appimage_extracted_"))
                ]
                if filtered:
                    clean_env[env_key] = os.pathsep.join(filtered)
                else:
                    clean_env.pop(env_key, None)
        if set_appimage_extract:
            clean_env["APPIMAGE_EXTRACT_AND_RUN"] = "1"
    if getattr(sys, "frozen", False):
        clean_env["PYINSTALLER_RESET_ENVIRONMENT"] = "1"
    return clean_env


def _default_rm_readonly(func, path, exc):
    try:
        os.chmod(path, stat.S_IWRITE | stat.S_IREAD)
        func(path)
    except Exception:
        pass


def safe_rmtree(target_path, on_error=None) -> None:
    if not target_path or not os.path.exists(target_path):
        return
    handler = on_error if callable(on_error) else _default_rm_readonly
    shutil.rmtree(target_path, onexc=handler)

APP_NAME = "TriCoreDownloader"
APP_VERSION = "3.0.0"
TESTED_PYTHON = (3, 15)
IS_STORE_PYTHON = False
_HARD_RESET_LOCK = False

RE_DIGITS = re.compile(r"\d+")

if os.name == "nt" and sys.executable and (
    "WindowsApps" in sys.executable or "PythonSoftwareFoundation" in sys.executable
):
    IS_STORE_PYTHON = True


def _resolve_appdata_dir() -> Path:
    if os.name == "nt":
        appdata_env = os.environ.get("APPDATA")
        if appdata_env:
            primary = Path(appdata_env) / APP_NAME
        else:
            user_profile = os.environ.get("USERPROFILE", str(Path.home()))
            primary = Path(user_profile) / "AppData" / "Roaming" / APP_NAME

        if primary.exists():
            return primary
        if IS_STORE_PYTHON:
            legacy_store = Path.home() / f".{APP_NAME}"
            if legacy_store.exists():
                return legacy_store
        return primary

    if sys.platform == "darwin":
        legacy_mac_dir = Path.home() / ".config" / APP_NAME
        std_mac_dir = Path.home() / "Library" / "Application Support" / APP_NAME
        if legacy_mac_dir.exists() and not std_mac_dir.exists():
            return legacy_mac_dir
        return std_mac_dir

    xdg_config = os.environ.get("XDG_CONFIG_HOME", str(Path.home() / ".config"))
    return Path(xdg_config) / APP_NAME


APPDATA_DIR = _resolve_appdata_dir()
CONFIG_FILE = APPDATA_DIR / "config.json"


def _save_folders():
    folders = [APPDATA_DIR]
    if sys.platform == "darwin":
        folders.append(Path.home() / "Library" / "Application Support" / APP_NAME)
        folders.append(Path.home() / ".config" / APP_NAME)
    if IS_STORE_PYTHON:
        folders.append(Path.home() / f".{APP_NAME}")
    return list(dict.fromkeys(folders))


def _is_safe_to_wipe(folder):
    if not folder.is_absolute() or folder.name not in (APP_NAME, f".{APP_NAME}"):
        return False
    if os.path.islink(folder) or os.path.isjunction(folder):
        return False
    target = folder.resolve()
    for running in (sys.executable, sys.argv[0], __file__):
        if running and Path(running).resolve().is_relative_to(target):
            return False
    return True


def wipe_save_data():
    remaining = []
    for folder in _save_folders():
        if not os.path.lexists(folder):
            continue
        if _is_safe_to_wipe(folder):
            safe_rmtree(folder)
        if os.path.lexists(folder):
            remaining.append(str(folder))
    return remaining

EULA_FILE = APPDATA_DIR / "terms.json"

ORDERED_KEYS = (
    "version",
    "first_launch",
    "console_mode",
    "volume",
    "hactool",
    "prod_keys",
    "prodinfo",
    "output_dir",
    "output_dir_nx",
    "output_dir_cafe",
    "output_dir_ctr",
    "cert_pem",
    "boot9_path",
    "decrypt_cia",
    "extract_ctr",
    "ctr_model",
    "ctr_region",
    "otp_path",
    "cafe_extract",
    "cafe_partitions",
    "lang",
    "theme",
    "accent_color",
    "rainbow_mode",
    "rainbow_speed",
    "custom_colors",
    "allow_resize",
    "advanced_mode",
    "advanced_logs",
    "exclude_exfat",
    "build_nsp",
    "nx_extract",
    "auto_save",
    "ask_open_folder_nx",
    "auto_open_folder_nx",
    "ask_open_folder_cafe",
    "auto_open_folder_cafe",
    "ask_open_folder_ctr",
    "auto_open_folder_ctr",
    "hide_privacy_warning",
    "redact_privacy_info",
    "use_aria2c",
    "aria2c_path",
    "cafe_cemu_layout",
    "cafe_dolphin_layout",
    "cafe_wad_layout",
    "cafe_show_pre",
    "cafe_dangerous",
    "ctr_show_other_regions",
    "unlimited_console",
    "rainbow_targets",
    "cafe_region",
    "otp_key",
    "ignore_python_upgrade_start",
    "ignore_python_upgrade_notice",
)

DEFAULT_RAINBOW_TARGETS: Dict[str, bool] = {
    "title": True,
    "tabs": True,
    "buttons": True,
    "progress": True,
    "indicators": True,
    "text": False,
    "inputs": False,
    "console": False,
}

DEFAULT_CONFIG: Dict[str, Any] = {
    "version": APP_VERSION,
    "first_launch": True,
    "console_mode": "NX",
    "volume": 50,
    "hactool": "",
    "prod_keys": "",
    "prodinfo": "",
    "output_dir": "",
    "output_dir_nx": "",
    "output_dir_cafe": "",
    "output_dir_ctr": "",
    "cert_pem": "",
    "otp_path": "",
    "cafe_extract": False,
    "cafe_partitions": ["MLC"],
    "lang": None,
    "theme": "auto",
    "accent_color": "",
    "rainbow_mode": False,
    "rainbow_speed": 2,
    "custom_colors": [],
    "allow_resize": False,
    "advanced_mode": False,
    "advanced_logs": False,
    "exclude_exfat": False,
    "build_nsp": False,
    "nx_extract": False,
    "auto_save": False,
    "ask_open_folder_nx": True,
    "auto_open_folder_nx": False,
    "ask_open_folder_cafe": True,
    "auto_open_folder_cafe": False,
    "ask_open_folder_ctr": True,
    "auto_open_folder_ctr": False,
    "hide_privacy_warning": False,
    "redact_privacy_info": False,
    "use_aria2c": False,
    "aria2c_path": "",
    "cafe_cemu_layout": False,
    "cafe_dolphin_layout": False,
    "cafe_wad_layout": False,
    "cafe_show_pre": False,
    "cafe_dangerous": False,
    "ctr_show_other_regions": False,
    "unlimited_console": False,
    "rainbow_targets": DEFAULT_RAINBOW_TARGETS.copy(),
    "cafe_region": "EUR",
    "otp_key": "",
    "boot9_path": "",
    "decrypt_cia": False,
    "extract_ctr": False,
    "ctr_model": "OLD",
    "ctr_region": "EUR",
    "ignore_python_upgrade_start": False,
    "ignore_python_upgrade_notice": False,
}

PATH_CONFIG_KEYS = (
    "hactool",
    "prod_keys",
    "prodinfo",
    "output_dir",
    "output_dir_nx",
    "output_dir_cafe",
    "output_dir_ctr",
    "cert_pem",
    "otp_path",
    "aria2c_path",
    "boot9_path",
)


def _clean_path(value: Any) -> str:
    if not isinstance(value, str) or any(ord(char) < 32 for char in value.strip()):
        return ""
    return value.strip().strip('"').strip()


CHOICE_CONFIG_KEYS = {
    "theme": ("auto", "light", "dark", "oled"),
    "ctr_model": ("OLD", "NEW"),
    "ctr_region": ("EUR", "USA", "JPN", "AUS", "KOR", "CHN", "TWN"),
    "cafe_region": ("EUR", "USA", "JPN"),
}

RE_HEX_COLOR = re.compile(r"#(?:[0-9a-fA-F]{6}|[0-9a-fA-F]{8})")


def _is_color(value: Any) -> bool:
    return isinstance(value, str) and RE_HEX_COLOR.fullmatch(value) is not None


def _sanitize_value(key: str, value: Any) -> Any:
    default = DEFAULT_CONFIG[key]
    if key in CHOICE_CONFIG_KEYS:
        return value if value in CHOICE_CONFIG_KEYS[key] else default
    if key == "lang":
        return value if isinstance(value, str) else None
    if key == "accent_color":
        return value if _is_color(value) else ""
    if key == "custom_colors":
        return [item for item in value if _is_color(item)] if isinstance(value, list) else []
    if key == "cafe_partitions":
        parts = [item for item in value if item in ("MLC", "SLC", "vWii")] if isinstance(value, list) else []
        return parts or list(default)
    if isinstance(default, bool):
        return value if isinstance(value, bool) else default
    if isinstance(default, str):
        return value if isinstance(value, str) else default
    return value


def _clone_default_config() -> Dict[str, Any]:
    cfg = DEFAULT_CONFIG.copy()
    cfg["cafe_partitions"] = list(DEFAULT_CONFIG["cafe_partitions"])
    cfg["custom_colors"] = list(DEFAULT_CONFIG["custom_colors"])
    cfg["rainbow_targets"] = DEFAULT_RAINBOW_TARGETS.copy()
    return cfg


def _T(key: str, lang: str = "en") -> str:
    try:
        from .Languages.locales import get_locale_dict
        return get_locale_dict(lang).get(key, key)
    except Exception:
        return key


def parse_version(v_str) -> Tuple[int, int, int, int]:
    try:
        parts = RE_DIGITS.findall(str(v_str))
        if not parts:
            return (0, 0, 0, 0)
        t = [int(p) for p in parts[:4]]
        while len(t) < 4:
            t.append(0)
        return (t[0], t[1], t[2], t[3])
    except Exception:
        return (0, 0, 0, 0)


_LAST_SAVED_CONFIG_JSON: Optional[str] = None


_WRITE_LOCK = threading.Lock()
_STATE_LOCK = threading.Lock()
_PENDING_PAYLOAD: Optional[Tuple[str, str]] = None
_WRITER_RUNNING = False


def _serialize_config(config_data: Dict[str, Any]) -> Tuple[str, str]:
    lang = config_data.get("lang", "en")
    ordered_config = {k: config_data[k] for k in ORDERED_KEYS if k in config_data}
    for k, v in config_data.items():
        if k not in ordered_config and not k.startswith("_"):
            ordered_config[k] = v
    return json.dumps(ordered_config, indent=4), lang


def _write_payload(payload: str, lang: str) -> None:
    global _LAST_SAVED_CONFIG_JSON
    temp_file = CONFIG_FILE.with_suffix(".json.tmp")
    try:
        APPDATA_DIR.mkdir(parents=True, exist_ok=True)
        if _LAST_SAVED_CONFIG_JSON == payload and CONFIG_FILE.exists():
            return
        with open(temp_file, "w", encoding="utf-8") as f:
            f.write(payload)

        for attempt in range(3):
            try:
                temp_file.replace(CONFIG_FILE)
                _LAST_SAVED_CONFIG_JSON = payload
                break
            except PermissionError:
                if attempt == 2:
                    raise
                time.sleep(0.05)
    except PermissionError as e:
        print(f"[CONFIG FATAL] {_T('err_perm_denied', lang)} : {e}")
    except Exception as e:
        print(f"[CONFIG FATAL] {_T('err_save_failed', lang)} : {e}")
    finally:
        if temp_file.exists():
            try:
                temp_file.unlink()
            except OSError:
                pass


def save_config(config_data: Dict[str, Any]) -> None:
    global _PENDING_PAYLOAD
    if _HARD_RESET_LOCK:
        return
    try:
        payload, lang = _serialize_config(config_data)
    except Exception as e:
        print(f"[CONFIG FATAL] {_T('err_save_failed', config_data.get('lang', 'en'))} : {e}")
        return
    with _STATE_LOCK:
        _PENDING_PAYLOAD = None
    with _WRITE_LOCK:
        _write_payload(payload, lang)


def _background_writer() -> None:
    global _PENDING_PAYLOAD, _WRITER_RUNNING
    while True:
        with _STATE_LOCK:
            item = _PENDING_PAYLOAD
            _PENDING_PAYLOAD = None
            if item is None or _HARD_RESET_LOCK:
                _WRITER_RUNNING = False
                return
        with _WRITE_LOCK:
            _write_payload(item[0], item[1])


def save_config_async(config_data: Dict[str, Any]) -> None:
    global _PENDING_PAYLOAD, _WRITER_RUNNING
    if _HARD_RESET_LOCK:
        return
    try:
        payload, lang = _serialize_config(config_data)
    except Exception:
        save_config(config_data)
        return
    start = False
    with _STATE_LOCK:
        _PENDING_PAYLOAD = (payload, lang)
        if not _WRITER_RUNNING:
            _WRITER_RUNNING = True
            start = True
    if start:
        threading.Thread(target=_background_writer, name="ConfigWriter").start()


def load_config() -> Tuple[Dict[str, Any], bool, bool]:
    default_config = _clone_default_config()
    is_corrupted = False
    tampered_rainbow = False

    if CONFIG_FILE.exists():
        try:
            if CONFIG_FILE.stat().st_size > 1024 * 1024:
                raise ValueError(_T("err_cfg_size_limit"))
            with open(CONFIG_FILE, "r", encoding="utf-8") as f:
                saved = json.load(f)

            if not isinstance(saved, dict):
                raise ValueError(_T("err_cfg_not_dict"))

            merged_config = _clone_default_config()
            merged_config.update(saved)
            force_rewrite = (len(saved) != len(merged_config)) or any(
                k not in saved for k in DEFAULT_CONFIG
            )

            raw_rt = saved.get("rainbow_targets")
            if isinstance(raw_rt, dict):
                clean_rt = DEFAULT_RAINBOW_TARGETS.copy()
                for k in clean_rt:
                    if k in raw_rt:
                        clean_rt[k] = bool(raw_rt[k])
                    else:
                        force_rewrite = True
                merged_config["rainbow_targets"] = clean_rt
            else:
                merged_config["rainbow_targets"] = DEFAULT_RAINBOW_TARGETS.copy()
                force_rewrite = True

            saved_version = str(saved.get("version", "0.0.0")).strip()

            if saved_version != "0.0.0" and saved_version != APP_VERSION:
                curr_t = parse_version(APP_VERSION)
                saved_t = parse_version(saved_version)

                if curr_t > saved_t:
                    merged_config["_version_status"] = "upgrade"
                    merged_config["_old_version"] = saved_version
                elif curr_t < saved_t:
                    merged_config["_version_status"] = "downgrade"
                    merged_config["_old_version"] = saved_version

                merged_config["version"] = APP_VERSION
                force_rewrite = True

            for key in PATH_CONFIG_KEYS:
                cleaned = _clean_path(merged_config.get(key, ""))
                if cleaned != merged_config.get(key, ""):
                    merged_config[key] = cleaned
                    force_rewrite = True

            for key in DEFAULT_CONFIG:
                if key in ("version", "console_mode", "volume", "rainbow_speed", "rainbow_targets"):
                    continue
                valid = _sanitize_value(key, merged_config.get(key))
                if valid != merged_config.get(key):
                    merged_config[key] = valid
                    force_rewrite = True

            if merged_config.get("console_mode") not in ("NX", "CTR", "CAFE", "WELCOME"):
                merged_config["console_mode"] = "NX"
                force_rewrite = True

            try:
                vol = int(float(merged_config.get("volume", 50)))
                clamped_vol = max(0, min(100, vol))
                if clamped_vol != merged_config.get("volume"):
                    merged_config["volume"] = clamped_vol
                    force_rewrite = True
            except (ValueError, TypeError, OverflowError):
                merged_config["volume"] = 50
                force_rewrite = True

            if not merged_config.get("advanced_mode", False):
                merged_config["advanced_logs"] = False
                merged_config["use_aria2c"] = False
                merged_config["hide_privacy_warning"] = False
                merged_config["redact_privacy_info"] = False
            else:
                if not merged_config.get("advanced_logs", False):
                    merged_config["hide_privacy_warning"] = False
                    merged_config["redact_privacy_info"] = False
                elif not merged_config.get("hide_privacy_warning", False):
                    merged_config["redact_privacy_info"] = False

            if "rainbow_speed" in merged_config:
                try:
                    speed = int(merged_config["rainbow_speed"])
                except (ValueError, TypeError, OverflowError):
                    speed = 2
                    force_rewrite = True

                if speed > 6:
                    merged_config["rainbow_speed"] = 6
                    tampered_rainbow = True
                    force_rewrite = True
                elif speed < 1:
                    merged_config["rainbow_speed"] = 1
                    tampered_rainbow = True
                    force_rewrite = True
                else:
                    merged_config["rainbow_speed"] = speed

            if force_rewrite:
                save_config(merged_config)

            return merged_config, is_corrupted, tampered_rainbow

        except (ValueError, OSError, RecursionError):
            is_corrupted = True

    return default_config, is_corrupted, tampered_rainbow



APP_ID = "JeremKO.TriCoreDownloader.Desktop" if getattr(sys, "frozen", False) else "JeremKO.TriCoreDownloader.Source"

_VT_LPWSTR = 31
_STORE_IID = "{886D8EEB-8CF2-4446-8D02-CDBA1DBDCF99}"
_APP_FMTID = "{9F4C2855-9F79-4B39-A8D0-E1D42DE1D5F3}"
_PID_RELAUNCH_COMMAND = 2
_PID_RELAUNCH_ICON = 3
_PID_RELAUNCH_NAME = 4
_PID_ID = 5

_identified_windows = set()


class _Guid(ctypes.Structure):
    _fields_ = [
        ("data1", ctypes.c_uint32),
        ("data2", ctypes.c_uint16),
        ("data3", ctypes.c_uint16),
        ("data4", ctypes.c_ubyte * 8),
    ]


class _PropertyKey(ctypes.Structure):
    _fields_ = [("fmtid", _Guid), ("pid", ctypes.c_uint32)]


class _PropVariant(ctypes.Structure):
    _fields_ = [
        ("vt", ctypes.c_uint16),
        ("reserved1", ctypes.c_uint16),
        ("reserved2", ctypes.c_uint16),
        ("reserved3", ctypes.c_uint16),
        ("text", ctypes.c_wchar_p),
        ("padding", ctypes.c_void_p),
    ]


def find_icon_file():
    base_dirs = []
    if getattr(sys, "frozen", False):
        exe_dir = Path(sys.executable).resolve().parent
        base_dirs += [Path(getattr(sys, "_MEIPASS", exe_dir)), exe_dir, exe_dir / "_internal"]
    package_dir = Path(__file__).resolve().parent
    base_dirs += [package_dir.parent, package_dir]
    for base in base_dirs:
        for candidate in (base / "icons" / "TriCoreDownloader.ico", base / "TriCoreDownloader.ico"):
            if candidate.is_file():
                return str(candidate)
    return ""


_ICON_REFRESHED = False


def _is_genuine_copy(path, original):
    try:
        if os.path.islink(path) or os.path.isjunction(path) or not path.is_file():
            return False
        return path.read_bytes() == original
    except OSError:
        return False


def get_persistent_icon_file():
    global _ICON_REFRESHED
    src = find_icon_file()
    if sys.platform != "win32" or not src:
        return src
    try:
        APPDATA_DIR.mkdir(parents=True, exist_ok=True)
        dst = APPDATA_DIR / "TriCoreDownloader.ico"
        if Path(src).resolve() == dst.resolve():
            return src
        original = Path(src).read_bytes()
        if not _ICON_REFRESHED or not _is_genuine_copy(dst, original):
            if os.path.lexists(dst):
                if not os.path.islink(dst):
                    os.chmod(dst, stat.S_IWRITE)
                dst.unlink()
            dst.write_bytes(original)
            _ICON_REFRESHED = True
        if _is_genuine_copy(dst, original):
            return str(dst)
    except OSError:
        pass
    return src


_WIN_HICON_CACHE = {"small": None, "big": None, "path": None}


def apply_win32_hwnd_icon(hwnd):
    if sys.platform != "win32" or not hwnd:
        return False
    try:
        icon_path = get_persistent_icon_file()
        if not icon_path or not os.path.isfile(icon_path):
            return False
        user32 = ctypes.windll.user32
        if _WIN_HICON_CACHE["path"] != icon_path or not _WIN_HICON_CACHE["big"]:
            user32.LoadImageW.argtypes = [
                ctypes.c_void_p, ctypes.c_wchar_p, ctypes.c_uint,
                ctypes.c_int, ctypes.c_int, ctypes.c_uint,
            ]
            user32.LoadImageW.restype = ctypes.c_void_p
            sm_cx = int(user32.GetSystemMetrics(11) or 32)
            sm_cy = int(user32.GetSystemMetrics(12) or 32)
            sm_cxsm = int(user32.GetSystemMetrics(49) or 16)
            sm_cysm = int(user32.GetSystemMetrics(50) or 16)
            h_big = user32.LoadImageW(None, icon_path, 1, max(48, sm_cx), max(48, sm_cy), 0x00000010)
            if not h_big:
                h_big = user32.LoadImageW(None, icon_path, 1, 0, 0, 0x00000010 | 0x00000040)
            h_small = user32.LoadImageW(None, icon_path, 1, sm_cxsm, sm_cysm, 0x00000010)
            if not h_small:
                h_small = h_big
            if h_big:
                _WIN_HICON_CACHE["big"] = h_big
                _WIN_HICON_CACHE["small"] = h_small
                _WIN_HICON_CACHE["path"] = icon_path
        send_msg = user32.SendMessageW
        send_msg.argtypes = [ctypes.c_void_p, ctypes.c_uint, ctypes.c_void_p, ctypes.c_void_p]
        send_msg.restype = ctypes.c_void_p
        if _WIN_HICON_CACHE["big"]:
            send_msg(hwnd, 0x0080, 1, _WIN_HICON_CACHE["big"])
        if _WIN_HICON_CACHE["small"]:
            send_msg(hwnd, 0x0080, 0, _WIN_HICON_CACHE["small"])
        try:
            set_class = user32.SetClassLongPtrW
            set_class.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_void_p]
            set_class.restype = ctypes.c_void_p
            if _WIN_HICON_CACHE["big"]:
                set_class(hwnd, -14, _WIN_HICON_CACHE["big"])
            if _WIN_HICON_CACHE["small"]:
                set_class(hwnd, -34, _WIN_HICON_CACHE["small"])
        except (OSError, AttributeError):
            pass
        return bool(_WIN_HICON_CACHE["big"])
    except Exception:
        return False


def windowless_python():
    executable = os.path.abspath(sys.executable)
    if os.path.basename(executable).lower() == "pythonw.exe":
        return executable
    candidate = os.path.join(os.path.dirname(executable), "pythonw.exe")
    return candidate if os.path.isfile(candidate) else ""


def _relaunch_command():
    if getattr(sys, "frozen", False):
        return f'"{os.path.abspath(sys.executable)}"'
    script = Path(__file__).resolve().parent.parent / "run_TriCoreDownloader.py"
    return f'"{windowless_python() or sys.executable}" "{script}"'


def disable_power_throttling():
    if sys.platform != "win32":
        return False
    try:
        class _PowerThrottlingState(ctypes.Structure):
            _fields_ = [("Version", ctypes.c_ulong), ("ControlMask", ctypes.c_ulong), ("StateMask", ctypes.c_ulong)]

        kernel32 = ctypes.windll.kernel32
        kernel32.GetCurrentProcess.restype = ctypes.c_void_p
        kernel32.SetProcessInformation.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_void_p, ctypes.c_ulong]
        state = _PowerThrottlingState(1, 0x1 | 0x4, 0)
        return bool(kernel32.SetProcessInformation(kernel32.GetCurrentProcess(), 4, ctypes.byref(state), ctypes.sizeof(state)))
    except Exception:
        return False


def protect_working_set():
    if sys.platform != "win32":
        return False
    try:
        class _MemCounters(ctypes.Structure):
            _fields_ = [
                ("cb", ctypes.c_ulong), ("PageFaultCount", ctypes.c_ulong),
                ("PeakWorkingSetSize", ctypes.c_size_t), ("WorkingSetSize", ctypes.c_size_t),
                ("QuotaPeakPagedPoolUsage", ctypes.c_size_t), ("QuotaPagedPoolUsage", ctypes.c_size_t),
                ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t), ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
                ("PagefileUsage", ctypes.c_size_t), ("PeakPagefileUsage", ctypes.c_size_t),
            ]

        kernel32 = ctypes.windll.kernel32
        psapi = ctypes.windll.psapi
        kernel32.GetCurrentProcess.restype = ctypes.c_void_p
        psapi.GetProcessMemoryInfo.argtypes = [ctypes.c_void_p, ctypes.POINTER(_MemCounters), ctypes.c_ulong]
        kernel32.SetProcessWorkingSetSizeEx.argtypes = [ctypes.c_void_p, ctypes.c_size_t, ctypes.c_size_t, ctypes.c_ulong]
        handle = kernel32.GetCurrentProcess()
        counters = _MemCounters()
        counters.cb = ctypes.sizeof(counters)
        if not psapi.GetProcessMemoryInfo(handle, ctypes.byref(counters), counters.cb):
            return False
        current = int(counters.WorkingSetSize)
        minimum = max(32 * 1024 * 1024, int(current * 0.85))
        maximum = max(minimum * 4, 1024 * 1024 * 1024)
        return bool(kernel32.SetProcessWorkingSetSizeEx(handle, minimum, maximum, 0x1 | 0x8))
    except Exception:
        return False


def register_app_id():
    if sys.platform != "win32":
        return
    try:
        import winreg
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(APP_ID)
        try:
            winreg.DeleteKey(winreg.HKEY_CURRENT_USER, r"Software\Classes\AppUserModelId\TriCoreDownloader.App")
        except OSError:
            pass
        if getattr(sys, "frozen", False):
            try:
                winreg.DeleteKey(winreg.HKEY_CURRENT_USER, rf"Software\Classes\AppUserModelId\{APP_ID}")
            except OSError:
                pass
            return
        icon = get_persistent_icon_file()
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, rf"Software\Classes\AppUserModelId\{APP_ID}") as key:
            winreg.SetValueEx(key, "DisplayName", 0, winreg.REG_SZ, APP_NAME)
            if icon:
                winreg.SetValueEx(key, "IconUri", 0, winreg.REG_SZ, icon)
    except OSError:
        pass


def _guid(text):
    guid = _Guid()
    ctypes.windll.ole32.CLSIDFromString(text, ctypes.byref(guid))
    return guid


def _method(store, index, *argtypes):
    vtable = ctypes.cast(store, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))).contents
    return ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, *argtypes)(vtable[index])


def set_window_identity(hwnd):
    if sys.platform != "win32" or not hwnd:
        return False
    apply_win32_hwnd_icon(hwnd)
    if getattr(sys, "frozen", False):
        _identified_windows.add(hwnd)
        return True
    if hwnd in _identified_windows:
        return True
    try:
        get_store = ctypes.windll.shell32.SHGetPropertyStoreForWindow
        get_store.argtypes = [ctypes.c_void_p, ctypes.POINTER(_Guid), ctypes.POINTER(ctypes.c_void_p)]
        get_store.restype = ctypes.c_long
        store = ctypes.c_void_p()
        if get_store(hwnd, ctypes.byref(_guid(_STORE_IID)), ctypes.byref(store)) != 0:
            return False

        values = [
            (_PID_ID, APP_ID),
            (_PID_RELAUNCH_COMMAND, _relaunch_command()),
            (_PID_RELAUNCH_NAME, APP_NAME),
        ]
        icon = get_persistent_icon_file()
        if icon:
            values.append((_PID_RELAUNCH_ICON, f"{icon},0"))

        set_value = _method(store, 6, ctypes.POINTER(_PropertyKey), ctypes.POINTER(_PropVariant))
        fmtid = _guid(_APP_FMTID)
        succeeded = True
        for pid, text in values:
            key = _PropertyKey(fmtid, pid)
            variant = _PropVariant(_VT_LPWSTR, 0, 0, 0, text, None)
            succeeded = set_value(store, ctypes.byref(key), ctypes.byref(variant)) == 0 and succeeded
        succeeded = _method(store, 7)(store) == 0 and succeeded
        _method(store, 2)(store)
        _identified_windows.add(hwnd)
        return succeeded
    except (OSError, AttributeError, ValueError):
        return False


CTR_NAME_GROUPS = (
    ("00040010", "System Settings", "00020000 00021000 00022000 00026000 00027000 00028000"),
    ("00040010", "Download Play", "00020100 00021100 00022100 00026100 00027100 00028100"),
    ("00040010", "Activity Log", "00020200 00021200 00022200 00026200 00027200 00028200"),
    ("00040010", "Health and Safety Information", "00020300 00021300 00022300 00026300 00027300 00028300 20020300 20021300 20022300 20027300"),
    ("00040010", "Nintendo 3DS Camera", "00020400 00021400 00022400 00026400 00027400 00028400"),
    ("00040010", "Nintendo 3DS Sound", "00020500 00021500 00022500 00026500 00027500 00028500"),
    ("00040010", "Mii Maker", "00020700 00021700 00022700 00026700 00027700 00028700"),
    ("00040010", "StreetPass Mii Plaza", "00020800 00021800 00022800 00026800 00027800 00028800"),
    ("00040010", "Nintendo eShop", "00020900 00021900 00022900 00027900 00028900"),
    ("00040010", "System Transfer", "00020a00 00021a00 00022a00 00027a00 00028a00"),
    ("00040010", "Nintendo Zone", "00020b00 00021b00 00022b00"),
    ("00040010", "Face Raiders", "00020d00 00021d00 00022d00 00026d00 00027d00 00028d00 20020d00 20021d00 20022d00 20027d00"),
    ("00040010", "AR Games", "00020e00 00021e00 00022e00 00026e00 00027e00 00028e00"),
    ("00040010", "SAFE_MODE System Updater", "00020f00 00021f00 00022f00 00026f00 00027f00 00028f00"),
    ("00040010", "Promotional Video", "00023000 00024000 00025000"),
    ("00040010", "Nintendo Network ID Settings", "0002bf00 0002c000 0002c100"),
    ("00040010", "microSD Management", "20023100 20024100 20025100"),
    ("00040010", "HOME Menu Manual", "2002c800 2002cf00 2002d000 2002d700"),
    ("00040010", "Friend List Manual", "2002c900 2002d100 2002d200 2002d800"),
    ("00040010", "Notifications Manual", "2002ca00 2002d300 2002d400 2002d900"),
    ("00040010", "Game Notes Manual", "2002cb00 2002d500 2002d600 2002da00"),
    ("0004001b", "ClCertA", "00010002"),
    ("0004001b", "NS CFA", "00010702"),
    ("0004001b", "Dummy Data", "00010802 00018002"),
    ("0004001b", "Miiverse Offline Data", "00018102"),
    ("0004001b", "Miiverse WebKit Libraries", "00018202"),
    ("0004001b", "Fangate Updater", "00019002"),
    ("00040030", "Test Menu", "00008102"),
    ("00040030", "HOME Menu", "00008202 00008f02 00009802 0000a102 0000a902 0000b102"),
    ("00040030", "Camera Applet", "00008402 00009002 00009902 0000a202 0000aa02 0000b202"),
    ("00040030", "Instruction Manual", "00008602 00009202 00009b02 0000a402 0000ac02 0000b402"),
    ("00040030", "Game Notes", "00008702 00009302 00009c02 0000a502 0000ad02 0000b502"),
    ("00040030", "Internet Browser", "00008802 00009402 00009d02 0000a602 0000ae02 0000b602 20008802 20009402 20009d02 2000ae02"),
    ("00040030", "Error Display", "00008a02"),
    ("00040030", "SAFE_MODE Error Display", "00008a03 20008a03"),
    ("00040030", "Friend List", "00008d02 00009602 00009f02 0000a702 0000af02 0000b702"),
    ("00040030", "Notifications", "00008e02 00009702 0000a002 0000a802 0000b002 0000b802"),
    ("00040030", "Software Keyboard", "0000c002 0000c802 0000d002 0000d802 0000de02 0000e402"),
    ("00040030", "SAFE_MODE Software Keyboard", "0000c003 0000c803 0000d003 0000d803 0000de03 0000e403 2000c003 2000c803 2000d003 2000de03"),
    ("00040030", "Mii Picker", "0000c102 0000c902 0000d102 0000d902 0000df02 0000e502"),
    ("00040030", "Picture Picker", "0000c302 0000cb02 0000d302 0000db02 0000e102 0000e702"),
    ("00040030", "Voice Memo Picker", "0000c402 0000cc02 0000d402 0000dc02 0000e202 0000e802"),
    ("00040030", "Error Applet", "0000c502 0000cf02"),
    ("00040030", "SAFE_MODE Error Applet", "0000c503 0000cf03 2000c503 2000cf03"),
    ("00040030", "Circle Pad Pro Calibration", "0000cd02 0000d502"),
    ("00040030", "eShop Applet", "0000c602 0000ce02 0000d602 0000e302 0000e902"),
    ("00040030", "Miiverse", "0000bc02 0000bd02 0000be02"),
    ("00040030", "Miiverse Library", "0000f602"),
    ("00040030", "Miiverse Posting Applet", "00008302 00008b02 0000ba02"),
    ("00040030", "amiibo Settings", "00009502 00009e02 0000b902 00008c02 0000bf02"),
    ("0004009b", "Mii Data", "00010202"),
    ("0004009b", "Region Manifest", "00010402"),
    ("0004009b", "TLS Root Certificates", "00010602"),
    ("0004009b", "Dictionary (Chinese)", "00011002"),
    ("0004009b", "Dictionary (Taiwanese)", "00011102"),
    ("0004009b", "Dictionary (Dutch)", "00011202"),
    ("0004009b", "Dictionary (English UK)", "00011302"),
    ("0004009b", "Dictionary (English US)", "00011402"),
    ("0004009b", "Dictionary (French)", "00011502"),
    ("0004009b", "Dictionary (French Canada)", "00011602"),
    ("0004009b", "Dictionary (German)", "00011702"),
    ("0004009b", "Dictionary (Italian)", "00011802"),
    ("0004009b", "Dictionary (Japanese)", "00011902"),
    ("0004009b", "Dictionary (Korean)", "00011a02"),
    ("0004009b", "Dictionary (Portuguese)", "00011b02"),
    ("0004009b", "Dictionary (Russian)", "00011c02"),
    ("0004009b", "Dictionary (Spanish)", "00011d02"),
    ("0004009b", "Dictionary (Portuguese Brazil)", "00011e02"),
    ("0004009b", "Error Strings", "00012102 00012202 00012302 00012402 00012502 00012602"),
    ("0004009b", "EULA", "00013102 00013202 00013302 00013402 00013502 00013602"),
    ("0004009b", "System Font (JPN-EUR-USA)", "00014002"),
    ("0004009b", "System Font (CHN)", "00014102"),
    ("0004009b", "System Font (KOR)", "00014202"),
    ("0004009b", "System Font (TWN)", "00014302"),
    ("0004009b", "Rating Data", "00015102 00015202 00015302 00015502 00015602"),
    ("000400db", "Bad Word List", "00010302"),
    ("000400db", "Nintendo Zone Hotspot List", "00010502"),
    ("000400db", "NVer", "00016102 00016202 00016302 00016402 00016502 00016602 20016102 20016202 20016302 20016502"),
    ("000400db", "CVer", "00017102 00017202 00017302 00017402 00017502 00017602"),
    ("00040138", "NATIVE_FIRM", "00000002 20000002"),
    ("00040138", "SAFE_MODE_FIRM", "00000003 20000003"),
    ("00040138", "TWL_FIRM", "00000102 20000102"),
    ("00040138", "AGB_FIRM", "00000202 20000202"),
    ("00048005", "DS Internet", "42383841"),
    ("00048005", "DS Download Play", "484e4441 484e4443 484e444b"),
    ("0004800f", "DS Cartridge Whitelist", "484e4841"),
    ("0004800f", "DS Version Data", "484e4c41"),
)

CTR_EXACT_NAMES = {category + low: name for category, name, lows in CTR_NAME_GROUPS for low in lows.split()}

CTR_MODULE_NAMES = {
    "10": "sm",
    "11": "fs",
    "12": "pm",
    "13": "loader",
    "14": "pxi",
    "15": "am",
    "16": "camera",
    "17": "cfg",
    "18": "codec",
    "1a": "dsp",
    "1b": "gpio",
    "1c": "gsp",
    "1d": "hid",
    "1e": "i2c",
    "1f": "mcu",
    "20": "mic",
    "21": "pdn",
    "22": "ptm",
    "23": "spi",
    "24": "ac",
    "26": "cecd",
    "27": "csnd",
    "28": "dlp",
    "29": "http",
    "2a": "mp",
    "2b": "ndm",
    "2c": "nim",
    "2d": "nwm",
    "2e": "socket",
    "2f": "ssl",
    "31": "ps",
    "32": "friends",
    "33": "ir",
    "34": "boss",
    "35": "news",
    "37": "ro",
    "38": "act",
    "40": "nfc",
    "41": "mvd",
    "42": "qtm",
    "80": "ns",
}


def get_safe_tcp_rcvbuf() -> int:
    for size in (2097152, 1048576, 524288):
        sock = None
        try:
            sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, size)
            return size
        except OSError:
            continue
        finally:
            if sock is not None:
                try:
                    sock.close()
                except OSError:
                    pass
    return 0


SAFE_TCP_RCVBUF = get_safe_tcp_rcvbuf()

NX_TITLE_NAMES = {
    "0100000000000000": "fs-sysmodule",
    "0100000000000001": "ldr-sysmodule",
    "0100000000000002": "ncm-sysmodule",
    "0100000000000003": "pm-sysmodule",
    "0100000000000004": "sm-sysmodule",
    "0100000000000005": "boot-sysmodule",
    "0100000000000006": "usb-sysmodule",
    "0100000000000007": "tma-sysmodule",
    "0100000000000008": "boot2.ProdBoot-sysmodule",
    "0100000000000009": "settings-sysmodule",
    "010000000000000a": "bus-sysmodule",
    "010000000000000b": "bluetooth-sysmodule",
    "010000000000000c": "bcat-sysmodule",
    "010000000000000e": "friends-sysmodule",
    "010000000000000f": "nifm-sysmodule",
    "0100000000000010": "ptm-sysmodule",
    "0100000000000012": "bsdsockets-sysmodule",
    "0100000000000013": "hid-sysmodule",
    "0100000000000014": "audio-sysmodule",
    "0100000000000015": "LogManager.Prod-sysmodule",
    "0100000000000016": "wlan-sysmodule",
    "0100000000000018": "ldn-sysmodule",
    "0100000000000019": "nvservices-sysmodule",
    "010000000000001a": "pcv-sysmodule",
    "010000000000001b": "ppc-sysmodule",
    "010000000000001c": "nvnflinger-sysmodule",
    "010000000000001d": "pcie.withoutHb-sysmodule",
    "010000000000001e": "account-sysmodule",
    "010000000000001f": "ns-sysmodule",
    "0100000000000020": "nfc-sysmodule",
    "0100000000000021": "psc-sysmodule",
    "0100000000000022": "capsrv-sysmodule",
    "0100000000000023": "am-sysmodule",
    "0100000000000024": "ssl-sysmodule",
    "0100000000000025": "nim-sysmodule",
    "0100000000000029": "lbl-sysmodule",
    "010000000000002a": "btm-sysmodule",
    "010000000000002b": "erpt-sysmodule",
    "010000000000002d": "vi-sysmodule",
    "010000000000002e": "pctl-sysmodule",
    "010000000000002f": "npns-sysmodule",
    "0100000000000030": "eupld-sysmodule",
    "0100000000000031": "glue-sysmodule",
    "0100000000000032": "eclct-sysmodule",
    "0100000000000033": "es-sysmodule",
    "0100000000000034": "fatal-sysmodule",
    "0100000000000035": "grc-sysmodule",
    "0100000000000036": "creport-sysmodule",
    "0100000000000037": "ro-sysmodule",
    "0100000000000039": "sdb-sysmodule",
    "010000000000003a": "migration-sysmodule",
    "010000000000003b": "jit-sysmodule",
    "010000000000003c": "jpegdec-sysmodule",
    "010000000000003d": "safemode-sysmodule",
    "010000000000003e": "olsc-sysmodule",
    "0100000000000041": "ngct-sysmodule",
    "0100000000000042": "pgl-sysmodule",
    "0100000000000045": "omm-sysmodule",
    "0100000000000046": "eth-sysmodule",
    "0100000000000050": "ngc-sysmodule",
    "0100000000000800": "CertStore",
    "0100000000000801": "ErrorMessage",
    "0100000000000802": "MiiModel",
    "0100000000000803": "BrowserDll",
    "0100000000000804": "Help",
    "0100000000000805": "ChineseKoreanDictionary",
    "0100000000000806": "NgWord",
    "0100000000000807": "SsidList",
    "0100000000000808": "Dictionary",
    "0100000000000809": "SystemVersion",
    "010000000000080a": "AvatarImage",
    "010000000000080b": "LocalNews",
    "010000000000080c": "Eula",
    "010000000000080d": "UrlBlackList",
    "010000000000080e": "TimeZoneBinary",
    "010000000000080f": "CertStoreCruiser",
    "0100000000000810": "FontNintendoExtension",
    "0100000000000811": "FontStandard",
    "0100000000000812": "FontKorean",
    "0100000000000813": "FontChineseTraditional",
    "0100000000000814": "FontChineseSimple",
    "0100000000000815": "FontBfcpx",
    "0100000000000816": "SystemUpdate",
    "0100000000000818": "FirmwareDebugSettings",
    "0100000000000819": "BootImagePackage",
    "010000000000081a": "BootImagePackageSafe",
    "010000000000081b": "BootImagePackageExFat",
    "010000000000081c": "BootImagePackageExFatSafe",
    "010000000000081d": "FatalMessage",
    "010000000000081e": "ControllerIcon",
    "010000000000081f": "PlatformConfigIcosa",
    "0100000000000820": "PlatformConfigCopper",
    "0100000000000821": "PlatformConfigHoag",
    "0100000000000822": "ControllerFirmware",
    "0100000000000823": "NgWord2",
    "0100000000000824": "PlatformConfigIcosaMariko",
    "0100000000000825": "ApplicationBlackList",
    "0100000000000826": "RebootlessSystemUpdateVersion",
    "0100000000000827": "ContentActionTable",
    "0100000000000828": "FunctionBlackList",
    "0100000000000829": "PlatformConfigCalcio",
    "0100000000000830": "NgWordT",
    "0100000000000831": "PlatformConfigAula",
    "0100000000000832": "CradleFirmware",
    "0100000000000835": "ErrorMessageUtf8",
    "0100000000000859": "ClientCertData",
    "010000000000085c": "GameCardConfigurationData",
    "0100000000001000": "qlaunch (SystemAppletMenu)",
    "0100000000001001": "auth (LibraryAppletAuth)",
    "0100000000001002": "cabinet (LibraryAppletCabinet)",
    "0100000000001003": "controller (LibraryAppletController)",
    "0100000000001004": "dataErase (LibraryAppletDataErase)",
    "0100000000001005": "error (LibraryAppletError)",
    "0100000000001006": "netConnect (LibraryAppletNetConnect)",
    "0100000000001007": "playerSelect (LibraryAppletPlayerSelect)",
    "0100000000001008": "swkbd (LibraryAppletSwkbd)",
    "0100000000001009": "miiEdit (LibraryAppletMiiEdit)",
    "010000000000100a": "web (LibraryAppletWeb)",
    "010000000000100b": "shop (LibraryAppletShop)",
    "010000000000100c": "overlayDisp (OverlayApplet)",
    "010000000000100d": "photoViewer (LibraryAppletPhotoViewer)",
    "010000000000100f": "offlineWeb (LibraryAppletOfflineWeb)",
    "0100000000001010": "loginShare (LibraryAppletLoginShare)",
    "0100000000001011": "wifiWebAuth (LibraryAppletWifiWebAuth)",
    "0100000000001012": "starter (DummyStarter)",
    "0100000000001013": "myPage (LibraryAppletMyPage)",
    "0100000000001015": "MaintenanceMenu",
    "0100000000001020": "story (LibraryAppletStory)",
    "0100000000001042": "systemWeb",
    "0100000000001043": "openWeb",
    "0100000000001048": "splay",
    "01008bb00013c000": "flog",
}


def get_title_name(console: str, tid: str) -> str:
    if not tid:
        return ""
    norm = str(tid).lower().replace("-", "").replace(" ", "").strip()
    c_up = str(console).upper()

    if c_up in ("NX", "SWITCH"):
        return NX_TITLE_NAMES.get(norm, "")

    if c_up in ("CTR", "3DS"):
        name = CTR_EXACT_NAMES.get(norm, "")
        if not name and len(norm) == 16 and norm.startswith("00040130"):
            module = CTR_MODULE_NAMES.get(norm[12:14], "")
            if module:
                name = f"{module} module"
                if norm.endswith("03"):
                    name = f"SAFE_MODE {name}"
        if name and len(norm) == 16 and norm.startswith("0004") and norm[8] == "2":
            name = f"{name} (New 3DS)"
        return name

    return ""


def format_title_label(console: str, tid: str, show_names: bool = False) -> str:
    raw_tid = str(tid).strip()
    if not show_names or not raw_tid:
        return raw_tid
    tname = get_title_name(console, raw_tid)
    if tname:
        return f"{raw_tid} [{tname}]"
    return raw_tid
