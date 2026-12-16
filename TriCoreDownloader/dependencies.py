import sys
import os
import site
import subprocess
import platform
import importlib
import importlib.util

REQUIREMENTS: dict[str, str] = {
    "PyQt6": "PyQt6>=6.9.0",
    "requests": "requests>=2.34.2",
    "urllib3": "urllib3>=2.8.0",
    "certifi": "certifi>=2026.11.20",
    "cryptography": "cryptography>=51.0.1",
    "pyctr": "pyctr>=0.7.6",
    "darkdetect": "darkdetect>=0.8.0",
}

_LOCALE_CACHE: dict[str, dict[str, str]] = {}


def _T(key: str, lang: str = "EN") -> str:
    lang_up = str(lang).upper()
    if lang_up not in _LOCALE_CACHE:
        try:
            from .Languages.locales import get_locale_dict
            _LOCALE_CACHE[lang_up] = get_locale_dict(lang_up)
        except Exception:
            _LOCALE_CACHE[lang_up] = {}

    return _LOCALE_CACHE[lang_up].get(key, key)


def get_language() -> str:
    try:
        from .Languages.locales import detect_system_language
        return detect_system_language()
    except Exception:
        return "EN"


def _in_virtualenv() -> bool:
    return (
        hasattr(sys, "real_prefix")
        or (hasattr(sys, "base_prefix") and sys.base_prefix != sys.prefix)
        or bool(os.environ.get("VIRTUAL_ENV"))
    )


def _refresh_import_environment() -> None:
    for name in [m for m in sys.modules if m == "PyQt6" or m.startswith("PyQt6.")]:
        del sys.modules[name]
    importlib.invalidate_caches()
    candidate_Raw = []
    try:
        candidate_Raw.extend(site.getsitepackages())
    except Exception:
        pass
    try:
        user_site = site.getusersitepackages()
        if isinstance(user_site, str):
            candidate_Raw.append(user_site)
    except Exception:
        pass

    for p in candidate_Raw:
        if p and os.path.isdir(p):
            site.addsitedir(p)
            if p not in sys.path:
                sys.path.insert(0, p)

    importlib.invalidate_caches()



def pause_exit(code=1, lang="EN"):
    if sys.stdin and sys.stdin.isatty():
        try:
            input(f"\n{_T('dep_pause', lang)}")
        except Exception:
            pass
    sys.exit(code)


IMPORT_PROBES = {"PyQt6": "PyQt6.QtWidgets"}


def _check_module_spec(import_name: str) -> bool:
    return importlib.util.find_spec(IMPORT_PROBES.get(import_name, import_name)) is not None


def _pip_env(in_venv: bool) -> dict[str, str]:
    env = os.environ.copy()
    if in_venv or sys.platform == "win32":
        env["PYTHONNOUSERSITE"] = "1"
    return env


def _is_pip_healthy(env: dict[str, str]) -> bool:
    try:
        probe = (
            "import pip, sys, pip._vendor.distlib.resources as r; "
            "assert (sys.platform != 'win32') or (r.finder('pip._vendor.distlib').find('t64.exe') is not None)"
        )
        res = subprocess.run(
            [sys.executable, "-c", probe],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            env=env,
        )
        return res.returncode == 0
    except Exception:
        return False


def _ensure_pip_available() -> bool:
    env = _pip_env(_in_virtualenv())
    if _is_pip_healthy(env):
        return True

    try:
        subprocess.run(
            [sys.executable, "-m", "ensurepip", "--upgrade", "--default-pip"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            check=False,
            env=env,
        )
    except Exception:
        pass

    if _is_pip_healthy(env):
        return True

    try:
        import tempfile
        import urllib.request
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            script = os.path.join(tmp, "get-pip.py")
            with urllib.request.urlopen("https://bootstrap.pypa.io/get-pip.py", timeout=20) as resp:
                with open(script, "wb") as fh:
                    fh.write(resp.read())
            subprocess.run(
                [sys.executable, script, "--force-reinstall", "--no-warn-script-location", "--disable-pip-version-check"],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                check=False,
                env=env,
            )
    except Exception:
        pass

    return _is_pip_healthy(env)


def check_dependencies(auto_install: bool = False) -> None:
    if getattr(sys, "frozen", False):
        return

    missing = []

    for import_name, requirement in REQUIREMENTS.items():
        try:
            if not _check_module_spec(import_name):
                missing.append(requirement)
        except Exception:
            try:
                __import__(IMPORT_PROBES.get(import_name, import_name))
            except ImportError:
                missing.append(requirement)

    if not missing:
        return

    damaged = [
        requirement for name, requirement in REQUIREMENTS.items()
        if name in IMPORT_PROBES and requirement in missing and importlib.util.find_spec(name) is not None
    ]

    prev_stdout = sys.stdout
    if sys.__stdout__ is not None:
        sys.stdout = sys.__stdout__

    try:
        lang = get_language()
        missing_str = " ".join(missing)
        is_interactive = bool(sys.stdin and sys.stdin.isatty())

        if not auto_install and is_interactive:
            print("\n" + "=" * 50)
            print(f"{_T('dep_title', lang):^50}")
            print("=" * 50)
            print(_T("dep_modules", lang).format(missing_str))
            print(f" {_T('dep_prompt', lang)}")

            try:
                ans = input("\n > ").strip().lower()
            except (EOFError, KeyboardInterrupt):
                ans = "n"

            if ans not in ("", "o", "oui", "y", "yes"):
                print(f"\n{_T('dep_cancel', lang)}")
                pause_exit(1, lang)

        print(f"\n{_T('dep_installing', lang)}")

        pip_ok = _ensure_pip_available()
        in_venv = _in_virtualenv()
        pip_env = _pip_env(in_venv)

        if not pip_ok:
            if is_interactive:
                print("\n" + "=" * 50)
                print(f"{_T('dep_fail_title', lang):^50}")
                print("=" * 50)
                print(f" {_T('dep_fail_msg', lang).format(missing_str)}")
                pause_exit(1, lang)
            else:
                raise RuntimeError(_T("dep_fail_msg", lang).format(missing_str))

        pip_base_cmd = [
            sys.executable,
            "-m",
            "pip",
            "install",
            "--prefer-binary",
            "--no-warn-script-location",
            "--disable-pip-version-check",
        ]

        if platform.system() == "Darwin":
            pip_base_cmd.extend(["--only-binary", "cryptography"])

        def run_pip_install(pkg_args):
            cmd_primary = pip_base_cmd + pkg_args
            try:
                subprocess.run(cmd_primary, check=True, env=pip_env)
                return
            except subprocess.CalledProcessError:
                if in_venv:
                    raise

            if platform.system() != "Windows":
                try:
                    subprocess.run(
                        pip_base_cmd + ["--user", "--break-system-packages"] + pkg_args,
                        check=True,
                        env=pip_env,
                    )
                    return
                except subprocess.CalledProcessError:
                    pass

                try:
                    subprocess.run(
                        pip_base_cmd + ["--break-system-packages"] + pkg_args,
                        check=True,
                        env=pip_env,
                    )
                    return
                except subprocess.CalledProcessError:
                    pass

            subprocess.run(pip_base_cmd + ["--user"] + pkg_args, check=True, env=pip_env)

        try:
            if damaged:
                repair_pkgs = list(damaged)
                if any(p.startswith("PyQt6") for p in repair_pkgs):
                    repair_pkgs.extend(["PyQt6-Qt6", "PyQt6-sip"])
                run_pip_install(["--force-reinstall", "--no-cache-dir"] + repair_pkgs)
            others = [requirement for requirement in missing if requirement not in damaged]
            if others:
                run_pip_install(others)

            _refresh_import_environment()
            print(f"\n{_T('dep_success', lang)}")

        except subprocess.CalledProcessError as e:
            if is_interactive:
                print("\n" + "=" * 50)
                print(f"{_T('dep_fail_title', lang):^50}")
                print("=" * 50)
                print(f" {_T('dep_fail_msg', lang).format(missing_str)}")
                pause_exit(1, lang)
            else:
                raise RuntimeError(_T("dep_fail_msg", lang).format(missing_str)) from e
    finally:
        sys.stdout = prev_stdout
