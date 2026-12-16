import ast
import importlib
import locale
import os
import pkgutil
import re
import subprocess
import sys
from pathlib import Path

DEFAULT_LANG = "en"
REFERENCE_LANG = "en"
MODULE_PREFIX = "locales_"
NAME_KEY = "LanguageName"

STRINGS = {}
LOAD_ERRORS = []
_MERGED_CACHE = {}
_PLACEHOLDER_RE = re.compile(r"\{[^{}]*\}")


def _language_dirs():
    dirs = [Path(__file__).resolve().parent]
    if getattr(sys, "frozen", False):
        mei = getattr(sys, "_MEIPASS", None)
        if mei:
            dirs.append(Path(mei) / "TriCoreDownloader" / "Languages")
        try:
            dirs.append(Path(sys.executable).resolve().parent / "TriCoreDownloader" / "Languages")
        except Exception:
            pass
    return [d for d in dirs if d.is_dir()]


def _module_names():
    names = set()
    for directory in _language_dirs():
        for file_path in directory.glob(MODULE_PREFIX + "*.py"):
            names.add(file_path.stem)
    try:
        package = importlib.import_module(__package__)
        for info in pkgutil.iter_modules(getattr(package, "__path__", [])):
            if info.name.startswith(MODULE_PREFIX):
                names.add(info.name)
    except Exception:
        pass
    return sorted(names)


def _load():
    STRINGS.clear()
    LOAD_ERRORS.clear()
    _MERGED_CACHE.clear()
    found = {}
    for name in _module_names():
        code = name[len(MODULE_PREFIX):].lower()
        if not code:
            continue
        dict_name = "STRINGS_" + code.upper()
        try:
            module = importlib.import_module("." + name, package=__package__)
        except Exception as exc:
            LOAD_ERRORS.append((name, repr(exc)))
            continue
        data = getattr(module, dict_name, None)
        if isinstance(data, dict) and data:
            found[code] = data
        else:
            LOAD_ERRORS.append((name, "missing or empty " + dict_name))
    for code in sorted(found, key=lambda c: (c != DEFAULT_LANG, c)):
        STRINGS[code] = found[code]


_load()


def normalize_lang(code):
    if not code:
        return None
    raw = str(code).strip().replace("-", "_").lower()
    if not raw or raw in ("c", "posix"):
        return None
    if raw in STRINGS:
        return raw
    primary = raw.split("_")[0]
    if primary in STRINGS:
        return primary
    for candidate in STRINGS:
        if candidate.split("_")[0] == primary:
            return candidate
    return None


def default_language():
    if DEFAULT_LANG in STRINGS:
        return DEFAULT_LANG
    return next(iter(STRINGS), DEFAULT_LANG)


def config_code(code):
    return (normalize_lang(code) or default_language()).upper()


def get_locale_dict(lang=None):
    code = normalize_lang(lang) or default_language()
    cached = _MERGED_CACHE.get(code)
    if cached is not None:
        return cached
    base = STRINGS.get(REFERENCE_LANG) or STRINGS.get(default_language()) or {}
    chosen = STRINGS.get(code) or {}
    merged = dict(base)
    merged.update(chosen)
    _MERGED_CACHE[code] = merged
    return merged


def available_languages():
    return [
        (code.upper(), str(data.get(NAME_KEY, code.upper())))
        for code, data in STRINGS.items()
    ]


def system_language_candidates():
    candidates = []
    try:
        if sys.platform == "darwin":
            out = subprocess.check_output(
                ["defaults", "read", "-g", "AppleLanguages"],
                text=True,
                timeout=1,
                stderr=subprocess.DEVNULL,
            )
            for line in out.splitlines():
                clean = line.strip().strip('",();')
                if clean:
                    candidates.append(clean)
        elif os.name == "nt":
            import ctypes

            lang_id = ctypes.windll.kernel32.GetUserDefaultUILanguage()
            raw = locale.windows_locale.get(lang_id, "")
            if raw:
                candidates.append(raw)
        else:
            for var in ("LC_ALL", "LC_MESSAGES", "LANGUAGE", "LANG"):
                value = os.environ.get(var)
                if value:
                    candidates.extend(part for part in value.split(":") if part)
            current, _ = locale.getlocale()
            if current:
                candidates.append(current)
    except Exception:
        pass
    return candidates


def detect_system_language(default=None):
    for candidate in system_language_candidates():
        cleaned = str(candidate).split(".")[0].split("@")[0]
        match = normalize_lang(cleaned)
        if match:
            return match.upper()
    return config_code(default)


def _placeholders(text):
    return sorted(_PLACEHOLDER_RE.findall(text)) if isinstance(text, str) else None


def _source_duplicates(module_name, dict_name):
    try:
        module = sys.modules.get(__package__ + "." + module_name)
        path = getattr(module, "__file__", None)
        if not path or not os.path.isfile(path):
            return []
        with open(path, "r", encoding="utf-8") as handle:
            tree = ast.parse(handle.read())
    except Exception:
        return []
    for node in tree.body:
        if isinstance(node, ast.Assign) and any(
            isinstance(t, ast.Name) and t.id == dict_name for t in node.targets
        ) and isinstance(node.value, ast.Dict):
            seen, duplicated = set(), []
            for key in node.value.keys:
                if isinstance(key, ast.Constant) and isinstance(key.value, str):
                    if key.value in seen and key.value not in duplicated:
                        duplicated.append(key.value)
                    seen.add(key.value)
            return duplicated
    return []


def missing_keys():
    reference = set(STRINGS.get(REFERENCE_LANG, {}))
    return {
        code: sorted(reference - set(data))
        for code, data in STRINGS.items()
        if reference - set(data)
    }


def validate_locales():
    issues = []
    for name, error in LOAD_ERRORS:
        issues.append(f"[{name}] cannot be loaded: {error}")
    reference = STRINGS.get(REFERENCE_LANG)
    if reference is None:
        issues.append(f"reference language '{REFERENCE_LANG}' is missing")
        return issues
    reference_keys = set(reference)
    for code, data in STRINGS.items():
        tag = f"[{code}]"
        if not str(data.get(NAME_KEY, "")).strip():
            issues.append(f"{tag} key '{NAME_KEY}' is missing or empty")
        for key, value in data.items():
            if not isinstance(value, str):
                issues.append(f"{tag} '{key}' is not a string")
        for key in _source_duplicates(MODULE_PREFIX + code, "STRINGS_" + code.upper()):
            issues.append(f"{tag} duplicated key '{key}'")
        if code == REFERENCE_LANG:
            continue
        for key in sorted(set(data) - reference_keys):
            issues.append(f"{tag} unknown key '{key}'")
        for key in sorted(reference_keys & set(data)):
            expected, actual = _placeholders(reference[key]), _placeholders(data[key])
            if expected is not None and actual is not None and expected != actual:
                issues.append(f"{tag} placeholders differ for '{key}': {expected} != {actual}")
    return issues


def main():
    issues = validate_locales()
    in_actions = os.environ.get("GITHUB_ACTIONS") == "true"
    for code, keys in missing_keys().items():
        for key in keys:
            print(f"[{code}] missing key '{key}'")
        summary = f"[{code}] {len(keys)} missing key(s), English will be shown"
        print(f"::warning title=Incomplete translation::{summary}" if in_actions else f"WARNING: {summary}")
    for line in issues:
        print(line)
    names = ", ".join(f"{code} ({name})" for code, name in available_languages())
    print(f"{len(STRINGS)} language(s): {names}")
    print("OK" if not issues else f"{len(issues)} issue(s)")
    return 1 if issues else 0


if __name__ == "__main__":
    raise SystemExit(main())
