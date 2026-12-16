#!/usr/bin/env bash

SOURCE="${BASH_SOURCE[0]}"
while [ -L "$SOURCE" ]; do
    LINK_DIR="$(cd -P "$(dirname "$SOURCE")" && pwd)"
    SOURCE="$(readlink "$SOURCE")"
    [[ "$SOURCE" != /* ]] && SOURCE="$LINK_DIR/$SOURCE"
done
THIS_DIR="$(cd -P "$(dirname "$SOURCE")" && pwd)"
cd "$THIS_DIR" || exit 1
export PATH="$HOME/.local/bin:$PATH"

is_315() {
    "$1" -c 'import sys, struct; sys.exit(0 if sys.version_info[:2] == (3, 15) and sys.version_info.releaselevel == "final" and struct.calcsize("P") == 8 else 1)' >/dev/null 2>&1
}

find_python315() {
    local cmd p uv_bin
    for cmd in python3.15 python315 "$HOME/.local/bin/python3.15"; do
        p="$(command -v "$cmd" 2>/dev/null)" && [ -n "$p" ] && is_315 "$p" && { echo "$p"; return 0; }
    done
    for uv_bin in "$(command -v uv 2>/dev/null)" "$HOME/.local/share/TriCoreDownloader/uv/bin/uv"; do
        if [ -n "$uv_bin" ] && [ -x "$uv_bin" ]; then
            p="$("$uv_bin" python find 3.15 2>/dev/null)" && [ -n "$p" ] && is_315 "$p" && { echo "$p"; return 0; }
        fi
    done
    if command -v pyenv >/dev/null 2>&1; then
        while IFS= read -r p; do
            [ -n "$p" ] && is_315 "$p" && { echo "$p"; return 0; }
        done <<< "$(ls -d "$(pyenv root)"/versions/3.15.*/bin/python3.15 2>/dev/null | sort -Vr)"
    fi
    return 1
}

ensure_in_path() {
    local py="$1" dir="$HOME/.local/bin" line='export PATH="$HOME/.local/bin:$PATH"' profile
    [ -n "$py" ] || return 0
    mkdir -p "$dir" || return 0
    if [ "$py" != "$dir/python3.15" ]; then
        ln -sf "$py" "$dir/python3.15"
    fi
    case ":$PATH:" in
        *":$dir:"*) ;;
        *) export PATH="$dir:$PATH" ;;
    esac
    for profile in "$HOME/.profile" "$HOME/.bashrc" "$HOME/.bash_profile" "$HOME/.zprofile"; do
        { [ -f "$profile" ] || [ "$profile" = "$HOME/.profile" ]; } || continue
        grep -qF "$line" "$profile" 2>/dev/null || printf '\n%s\n' "$line" >> "$profile"
    done
}

install_with_uv() {
    local base="" cand tool="$HOME/.local/share/TriCoreDownloader/uv"
    for cand in python3.14 python3.13 python3.12 python3; do
        if command -v "$cand" >/dev/null 2>&1; then
            base="$cand"
            break
        fi
    done
    [ -n "$base" ] || return 1
    "$base" -m venv "$tool" >/dev/null 2>&1 || return 1
    "$tool/bin/python" -m pip install --quiet --upgrade uv && "$tool/bin/uv" python install 3.15
}

install_latest315() {
    local v
    echo "$MSG_DL_INST"
    if command -v uv >/dev/null 2>&1; then
        uv python install 3.15
    fi
    if ! find_python315 >/dev/null && command -v pyenv >/dev/null 2>&1; then
        v="$(pyenv latest -k 3.15 2>/dev/null)"
        [ -n "$v" ] && pyenv install -s "$v"
    fi
    if ! find_python315 >/dev/null && command -v apt-get >/dev/null 2>&1; then
        sudo apt-get update -qq && sudo apt-get install -y -qq python3.15 python3.15-venv
    fi
    if ! find_python315 >/dev/null && command -v dnf >/dev/null 2>&1; then
        sudo dnf install -y python3.15
    fi
    if ! find_python315 >/dev/null; then
        install_with_uv
    fi
    if find_python315 >/dev/null; then
        ensure_in_path "$(find_python315)"
        echo "$MSG_INST_OK"
        return 0
    fi
    command -v pacman >/dev/null 2>&1 && echo "$MSG_PACMAN"
    echo "$MSG_ERR"
    export TCD_PY_PROMPTED=1
    return 1
}

set_upgrade_messages() {
    if [ "$1" = "FR" ]; then
        MSG_OLD_PY="[INFO] Le programme fonctionne avec cette version, mais Python 3.15 est préférable. Version détectée : 3."
        MSG_UNTESTED="[ATTENTION] TriCoreDownloader n'a pas été testé avec cette version de Python. Version détectée : 3."
        MSG_UPG_ASK="Installer la dernière version de Python 3.15 ? [o] Oui  [n] Non  [j] Ne plus demander (n par défaut dans 20 s) "
        MSG_DL_INST="Installation de la dernière version de Python 3.15..."
        MSG_INST_OK="[OK] Python 3.15 installé avec succès."
        MSG_ERR="[INFO] Python 3.15 non installé. Poursuite avec l'environnement existant..."
        MSG_PACMAN="[INFO] Sur Arch Linux, mettez à jour tout le système avec : sudo pacman -Syu"
    else
        MSG_OLD_PY="[INFO] The program runs on this version, but Python 3.15 is preferred. Detected version: 3."
        MSG_UNTESTED="[WARNING] TriCoreDownloader has not been tested with this Python version. Detected version: 3."
        MSG_UPG_ASK="Install the latest Python 3.15 release? [y] Yes  [n] No  [d] Don't ask again (n by default in 20 s) "
        MSG_DL_INST="Installing the latest Python 3.15 release..."
        MSG_INST_OK="[OK] Python 3.15 installed successfully."
        MSG_ERR="[INFO] Python 3.15 was not installed. Continuing with the existing environment..."
        MSG_PACMAN="[INFO] On Arch Linux, upgrade the whole system with: sudo pacman -Syu"
    fi
}

py_minor() {
    "$1" -c 'import sys; print(sys.version_info[1])' 2>/dev/null
}

version_notice() {
    local minor ans
    minor="$(py_minor "$1")"
    [ -n "$minor" ] || return 1
    if [ "$minor" -gt 15 ]; then
        echo "$MSG_UNTESTED$minor"
        return 1
    fi
    [ "$minor" -eq 15 ] && return 1
    echo "$MSG_OLD_PY$minor"
    [ "$IGNORE_UPGRADE" = "True" ] && return 1
    [ -n "$TCD_PY_PROMPTED" ] && return 1
    [ -t 0 ] || return 1
    export TCD_PY_PROMPTED=1
    ans=""
    read -r -t 20 -n 1 -p "$MSG_UPG_ASK" ans
    echo ""
    if [[ "$ans" == [jJdD] ]]; then
        "$1" -c "import json,os,sys;p=sys.argv[1];d=json.load(open(p,encoding='utf-8')) if os.path.exists(p) else {};d['ignore_python_upgrade_start']=True;os.makedirs(os.path.dirname(p),exist_ok=True);open(p+'.tmp','w',encoding='utf-8').write(json.dumps(d,indent=4));os.replace(p+'.tmp',p)" "$CONFIG_FILE" >/dev/null 2>&1
        return 1
    fi
    [[ "$ans" == [yYoO] ]] || return 1
    install_latest315
}

if [ "$1" = "--updatepython" ]; then
    PARENT_PID="$2"
    APP_DIR="$3"
    UPG_MODE="${4:-keep}"
    OLD_VER="${5:-3.12}"

    if [ -z "$APP_DIR" ]; then
        APP_DIR="$THIS_DIR"
    fi
    cd "$APP_DIR" || exit 1
    [ -f "$APP_DIR/run_TriCoreDownloader.py" ] || exit 1

    OS_LOCALE="${LC_ALL:-${LC_MESSAGES:-${LANG:-EN}}}"
    if [ "$OS_LOCALE" = "EN" ] && command -v locale >/dev/null 2>&1; then
        OS_LOCALE="$(locale | grep -i LANG= | cut -d= -f2)"
    fi

    OS_LOCALE_LOWER=$(echo "$OS_LOCALE" | tr '[:upper:]' '[:lower:]')
    if [[ "$OS_LOCALE_LOWER" == fr* ]]; then
        LANG_CODE="FR"
    else
        LANG_CODE="EN"
    fi

    if [ "$LANG_CODE" = "FR" ]; then
        TITLE_UPG="MISE À NIVEAU VERS PYTHON 3.15"
        MSG_PERM_CHK="[0/4] Vérification des autorisations d'accès et permissions..."
        MSG_PERM_OK="[OK] Permissions validées avec succès."
        MSG_PERM_ERR="[ERREUR] Permissions insuffisantes pour modifier le dossier :"
        MSG_PERM_HINT="Veuillez vérifier les droits d'écriture ou exécuter avec des privilèges appropriés."
        MSG_WAIT="[1/4] Attente de la fermeture de TriCoreDownloader..."
        MSG_MODE_KEEP="[3/4] Option activée : conservation de Python $OLD_VER."
        MSG_UNINST="[3/4] Purge de l'environnement virtuel Python précédent..."
        MSG_UNINST_OK="[OK] Environnement précédent nettoyé avec succès."
        MSG_RELAUNCH="[4/4] Finalisation et relance automatique de TriCoreDownloader..."
    else
        TITLE_UPG="UPGRADING TO PYTHON 3.15"
        MSG_PERM_CHK="[0/4] Checking file access permissions..."
        MSG_PERM_OK="[OK] Permissions validated successfully."
        MSG_PERM_ERR="[ERROR] Insufficient permissions to modify folder:"
        MSG_PERM_HINT="Please check folder write permissions or run with appropriate privileges."
        MSG_WAIT="[1/4] Waiting for TriCoreDownloader to close..."
        MSG_MODE_KEEP="[3/4] Option enabled: keeping Python $OLD_VER."
        MSG_UNINST="[3/4] Purging previous Python virtual environment..."
        MSG_UNINST_OK="[OK] Previous environment cleaned successfully."
        MSG_RELAUNCH="[4/4] Finalizing and relaunching TriCoreDownloader..."
    fi
    set_upgrade_messages "$LANG_CODE"

    echo ""
    echo "============================================================"
    echo "  $TITLE_UPG"
    echo "============================================================"
    echo ""

    echo "$MSG_PERM_CHK"

    if [ ! -w "$APP_DIR" ]; then
        echo ""
        echo "$MSG_PERM_ERR"
        echo "  $APP_DIR"
        echo "$MSG_PERM_HINT"
        echo ""
        exit 1
    fi

    if [ -f "$APP_DIR/start.sh" ]; then
        chmod +x "$APP_DIR/start.sh" 2>/dev/null
    fi

    echo "$MSG_PERM_OK"

    if [ -n "$PARENT_PID" ]; then
        echo ""
        echo "$MSG_WAIT"
        while kill -0 "$PARENT_PID" 2>/dev/null; do
            sleep 0.2
        done
    fi

    sleep 1

    echo ""
    if find_python315 >/dev/null || install_latest315; then
        ensure_in_path "$(find_python315)"
        echo ""
        if [ "$UPG_MODE" = "keep" ]; then
            echo "$MSG_MODE_KEEP"
        else
            echo "$MSG_UNINST"
        fi
        rm -rf "$APP_DIR/.venv" "$APP_DIR/.env_ok"
        find "$APP_DIR" -type d -name "__pycache__" -exec rm -rf {} + 2>/dev/null
        find "$APP_DIR" -type f -name "*.pyc" -delete 2>/dev/null
        [ "$UPG_MODE" = "keep" ] || echo "$MSG_UNINST_OK"
    fi

    echo ""
    echo "$MSG_RELAUNCH"
    sleep 1

    if [ -f "$APP_DIR/start.sh" ]; then
        chmod +x "$APP_DIR/start.sh"
        exec "$APP_DIR/start.sh"
    else
        exec "$(find_python315 || echo python3)" "$APP_DIR/run_TriCoreDownloader.py"
    fi

    exit 0
fi

APP_NAME="TriCoreDownloader"
SCRIPT_NAME="run_TriCoreDownloader.py"
APP_ARGS=(--id="$APP_NAME")
if [ "$1" = "--updater" ]; then
    APP_ARGS=(--updater)
fi
VENV_DIR="$THIS_DIR/.venv"
FLAG_FILE="$THIS_DIR/.env_ok"
MODULES=(PyQt6 requests urllib3 certifi pyctr cryptography darkdetect)

CONFIG_DIR="${XDG_CONFIG_HOME:-$HOME/.config}/TriCoreDownloader"
CONFIG_FILE="$CONFIG_DIR/config.json"

ADVANCED_LOGS="False"
IGNORE_UPGRADE="False"
if [ -f "$CONFIG_FILE" ]; then
    if grep -Eq '"advanced_logs"[[:space:]]*:[[:space:]]*true' "$CONFIG_FILE" 2>/dev/null; then
        ADVANCED_LOGS="True"
    fi
    if grep -Eq '"ignore_python_upgrade_start"[[:space:]]*:[[:space:]]*true' "$CONFIG_FILE" 2>/dev/null; then
        IGNORE_UPGRADE="True"
    fi
fi

OS_LOCALE="${LC_ALL:-${LC_MESSAGES:-${LANG:-EN}}}"
if [ "$OS_LOCALE" = "EN" ] && command -v locale >/dev/null 2>&1; then
    OS_LOCALE="$(locale | grep -i LANG= | cut -d= -f2)"
fi

OS_LOCALE_LOWER=$(echo "$OS_LOCALE" | tr '[:upper:]' '[:lower:]')
if [[ "$OS_LOCALE_LOWER" == fr* ]]; then
    LANG_CODE="FR"
else
    LANG_CODE="EN"
fi

if [ "$LANG_CODE" = "FR" ]; then
    MSG_FILE_MISSING="[ERREUR] Le fichier est introuvable :"
    MSG_ALREADY_RUNNING="[INFO] L'application est déjà en cours d'exécution."
    MSG_PURGE_HINT="[INFO] Appuyez sur la touche [P] dans les 3 secondes pour purger le cache et l'environnement."
    MSG_PURGE_DETECTED="[!] Touche de purge détectée. Nettoyage en cours..."
    MSG_PURGE_SUCCESS="[OK] Cache et environnement purgés avec succès."
    MSG_CHK_PY="[1/3] Vérification de l'installation de Python (3.15 recommandé, 3.12+ compatible)..."
    MSG_REQ_PY="[ERREUR] Python 3.12 ou supérieur est requis (Python 3.15 recommandé)."
    MSG_VENV="[2/3] Préparation de l'environnement isolé (.venv)..."
    MSG_VENV_FAIL="[ATTENTION] Environnement isolé impossible à créer, le Python du système sera utilisé."
    MSG_SETUP_MOD="[3/3] Configuration des modules..."
    MSG_UP_PIP="[INFO] Installation / Mise à jour de PIP..."
    MSG_PIP_SAME="OK. PIP est déjà à jour."
    MSG_PIP_DONE="OK. PIP a été mis à jour."
    MSG_PIP_KEPT="[ATTENTION] Mise à jour de PIP impossible, la version actuelle est conservée."
    MSG_COMP_SAME="OK. (Tous déjà installés)"
    MSG_COMP_DONE="OK. (Composants installés ou mis à jour)"
    MSG_COMP_FAIL="[ATTENTION] Certains composants n'ont pas pu être installés."
    MSG_INS_COMP="[INFO] Installation des composants principaux..."
    MSG_ERR_MOD="[ERREUR] Échec de l'installation des modules Python."
    MSG_LAUNCH="[INFO] LANCEMENT :"
    MSG_PY_EXE="[INFO] Exécutable Python :"
    MSG_ERR_EXIT="[ERREUR] Le script Python s'est fermé avec le code :"
    MSG_STARTING="[INFO] Démarrage en cours..."
    MSG_PRESS_KEY="Appuyez sur une touche pour quitter..."
else
    MSG_FILE_MISSING="[ERROR] File not found :"
    MSG_ALREADY_RUNNING="[INFO] Application is already running."
    MSG_PURGE_HINT="[INFO] Press [P] key within 3 seconds to purge cache and environment."
    MSG_PURGE_DETECTED="[!] Purge key detected. Cleaning up..."
    MSG_PURGE_SUCCESS="[OK] Cache and environment purged successfully."
    MSG_CHK_PY="[1/3] Checking for Python installation (3.15 recommended, 3.12+ compatible)..."
    MSG_REQ_PY="[ERROR] Python 3.12 or higher is required (Python 3.15 recommended)."
    MSG_VENV="[2/3] Preparing the isolated environment (.venv)..."
    MSG_VENV_FAIL="[WARNING] The isolated environment could not be created, the system Python will be used."
    MSG_SETUP_MOD="[3/3] Module setup..."
    MSG_UP_PIP="[INFO] Installing / Updating PIP..."
    MSG_PIP_SAME="OK. PIP is already up to date."
    MSG_PIP_DONE="OK. PIP has been updated."
    MSG_PIP_KEPT="[WARNING] PIP could not be updated, the current version is kept."
    MSG_COMP_SAME="OK. (All already installed)"
    MSG_COMP_DONE="OK. (Components installed or updated)"
    MSG_COMP_FAIL="[WARNING] Some components could not be installed."
    MSG_INS_COMP="[INFO] Installing main components..."
    MSG_ERR_MOD="[ERROR] Failed to install Python modules."
    MSG_LAUNCH="[INFO] LAUNCHING :"
    MSG_PY_EXE="[INFO] Python Executable :"
    MSG_ERR_EXIT="[ERROR] Python script exited with code :"
    MSG_STARTING="[INFO] Starting application..."
    MSG_PRESS_KEY="Press any key to exit..."
fi

set_upgrade_messages "$LANG_CODE"

if [ ! -f "$THIS_DIR/$SCRIPT_NAME" ]; then
    echo "$MSG_FILE_MISSING $SCRIPT_NAME"
    read -r -n 1 -s -p "$MSG_PRESS_KEY"
    echo ""
    exit 1
fi

if [ "$1" != "--updater" ] && pgrep -f "$SCRIPT_NAME --id=$APP_NAME" >/dev/null 2>&1; then
    echo "$MSG_ALREADY_RUNNING"
    sleep 2
    exit 0
fi

echo "$MSG_PURGE_HINT"
KEY=""
if read -r -t 3 -n 1 KEY 2>/dev/null; then
    echo ""
    if [[ "$KEY" == [pP] ]]; then
        echo "$MSG_PURGE_DETECTED"
        rm -rf "$VENV_DIR" "$FLAG_FILE" "$THIS_DIR/tmp"
        find "$THIS_DIR" -type d -name "__pycache__" -exec rm -rf {} + 2>/dev/null
        find "$THIS_DIR" -type f -name "*.pyc" -delete 2>/dev/null
        rm -f "$THIS_DIR"/*.tmp "$THIS_DIR"/*.part 2>/dev/null
        rm -f "$CONFIG_DIR/crash.log" "$CONFIG_DIR/updater_debug.log" "$CONFIG_DIR/TriCoreDownloader.lock" "$CONFIG_DIR"/*.tmp "$CONFIG_DIR"/*.part 2>/dev/null
        echo "$MSG_PURGE_SUCCESS"
        sleep 1
    fi
else
    echo ""
fi

if [ "$ADVANCED_LOGS" = "False" ]; then
    clear
fi

find_python() {
    for cmd in python3.15 python315 python3.14 python314 python3.13 python313 python3.12 python312 python3 python; do
        if command -v "$cmd" >/dev/null 2>&1; then
            if "$cmd" -c "import sys, struct; sys.exit(0 if sys.version_info >= (3, 12) and struct.calcsize(\"P\") == 8 else 1)" 2>/dev/null; then
                command -v "$cmd"
                return 0
            fi
        fi
    done
    return 1
}

if [ -f "$FLAG_FILE" ]; then
    CACHED_PY=""
    if [ -x "$VENV_DIR/bin/python" ]; then
        CACHED_PY="$VENV_DIR/bin/python"
    else
        SAVED_PATH="$(sed -n 1p "$FLAG_FILE" 2>/dev/null)"
        if [ "$(sed -n 2p "$FLAG_FILE" 2>/dev/null)" = "system" ] && [ -x "$SAVED_PATH" ]; then
            CACHED_PY="$SAVED_PATH"
        fi
    fi

    if [ -n "$CACHED_PY" ] && ! is_315 "$CACHED_PY"; then
        if find_python315 >/dev/null || version_notice "$CACHED_PY"; then
            rm -rf "$VENV_DIR" "$FLAG_FILE"
            CACHED_PY=""
        fi
    fi

    if [ -n "$CACHED_PY" ]; then
        if [ "$ADVANCED_LOGS" = "True" ]; then
            echo "[$(date)] Fast launching with cached Python: $CACHED_PY"
            echo ""
        else
            echo ""
            echo "$MSG_STARTING"
            echo "OK."
            echo ""
        fi

        "$CACHED_PY" "$THIS_DIR/$SCRIPT_NAME" "${APP_ARGS[@]}"
        PY_ERR=$?

        if [ $PY_ERR -ne 0 ]; then
            rm -f "$FLAG_FILE"
            echo ""
            echo "$MSG_ERR_EXIT $PY_ERR"
            read -r -n 1 -s -p "$MSG_PRESS_KEY"
            echo ""
            exit $PY_ERR
        fi
        exit 0
    fi
fi

echo ""
echo "$MSG_CHK_PY"
SYSTEM_PY="$(find_python315)" || SYSTEM_PY="$(find_python)"
if [ -n "$SYSTEM_PY" ] && ! is_315 "$SYSTEM_PY" && version_notice "$SYSTEM_PY"; then
    SYSTEM_PY="$(find_python315)"
fi

if [ -z "$SYSTEM_PY" ]; then
    echo ""
    echo "$MSG_REQ_PY"
    read -r -n 1 -s -p "$MSG_PRESS_KEY"
    echo ""
    exit 1
fi

echo ""
report_pip_update() {
    if PIP_OUT="$("$PY_BIN" -m pip install "$@" --upgrade pip --disable-pip-version-check 2>&1)"; then
        case "$PIP_OUT" in
            *"Successfully installed"*) echo "$MSG_PIP_DONE" ;;
            *) echo "$MSG_PIP_SAME" ;;
        esac
        return 0
    fi
    printf '%s\n' "$PIP_OUT"
    echo "$MSG_PIP_KEPT"
    return 1
}

report_modules() {
    if PIP_OUT="$("$PY_BIN" -m pip install --prefer-binary "$@" "${MODULES[@]}" --disable-pip-version-check 2>&1)"; then
        case "$PIP_OUT" in
            *"Successfully installed"*) echo "$MSG_COMP_DONE" ;;
            *) echo "$MSG_COMP_SAME" ;;
        esac
        return 0
    fi
    printf '%s\n' "$PIP_OUT"
    for m in "${MODULES[@]}"; do "$PY_BIN" -m pip install --prefer-binary "$@" "$m" --disable-pip-version-check || true; done
    echo "$MSG_COMP_FAIL"
}

bootstrap_pip() {
    local py="$1" tmp status=1
    shift
    tmp="$(mktemp -d)" || return 1
    if command -v curl >/dev/null 2>&1; then
        curl --proto '=https' --connect-timeout 20 -fsSL https://bootstrap.pypa.io/get-pip.py -o "$tmp/get-pip.py"
    elif command -v wget >/dev/null 2>&1; then
        wget --https-only --timeout=20 -q https://bootstrap.pypa.io/get-pip.py -O "$tmp/get-pip.py"
    fi
    [ -s "$tmp/get-pip.py" ] && "$py" "$tmp/get-pip.py" "$@" --quiet 2>/dev/null && status=0
    rm -rf "$tmp"
    return $status
}

echo "$MSG_VENV"

USE_VENV=0
if [ -x "$VENV_DIR/bin/python" ] && [ "$(py_minor "$VENV_DIR/bin/python")" != "$(py_minor "$SYSTEM_PY")" ]; then
    rm -rf "$VENV_DIR"
fi
if [ -x "$VENV_DIR/bin/python" ] && "$VENV_DIR/bin/python" -m pip --version >/dev/null 2>&1; then
    USE_VENV=1
else
    rm -rf "$VENV_DIR"
    if "$SYSTEM_PY" -m venv "$VENV_DIR" >/dev/null 2>&1 && "$VENV_DIR/bin/python" -m pip --version >/dev/null 2>&1; then
        USE_VENV=1
    else
        rm -rf "$VENV_DIR"
        if "$SYSTEM_PY" -m venv --without-pip "$VENV_DIR" >/dev/null 2>&1 && bootstrap_pip "$VENV_DIR/bin/python"; then
            USE_VENV=1
        else
            rm -rf "$VENV_DIR"
            echo "$MSG_VENV_FAIL"
        fi
    fi
fi

echo ""
echo "$MSG_SETUP_MOD"

DEPS_OK=1

if [ $USE_VENV -eq 1 ]; then
    PY_BIN="$VENV_DIR/bin/python"

    echo ""
    echo "$MSG_UP_PIP"
    if ! "$PY_BIN" -m pip --version >/dev/null 2>&1; then
        "$PY_BIN" -m ensurepip --upgrade --default-pip >/dev/null 2>&1 || true
    fi
    report_pip_update || DEPS_OK=0

    echo ""
    echo "$MSG_INS_COMP"
    report_modules
else
    PY_BIN="$SYSTEM_PY"
    PIP_EXTRA_FLAGS=(--user)
    if "$PY_BIN" -m pip help install 2>/dev/null | grep -q -- "--break-system-packages"; then
        PIP_EXTRA_FLAGS+=(--break-system-packages)
    fi

    echo ""
    echo "$MSG_UP_PIP"
    if ! "$PY_BIN" -m pip --version >/dev/null 2>&1; then
        "$PY_BIN" -m ensurepip --upgrade --default-pip >/dev/null 2>&1 || true
    fi
    if ! "$PY_BIN" -m pip --version >/dev/null 2>&1; then
        bootstrap_pip "$PY_BIN" --user --break-system-packages || bootstrap_pip "$PY_BIN" --user || DEPS_OK=0
    else
        report_pip_update "${PIP_EXTRA_FLAGS[@]}" || DEPS_OK=0
    fi

    echo ""
    echo "$MSG_INS_COMP"
    report_modules "${PIP_EXTRA_FLAGS[@]}"
fi

if ! "$PY_BIN" -c "import PyQt6.QtWidgets" >/dev/null 2>&1; then
    "$PY_BIN" -m pip install --force-reinstall --no-cache-dir --prefer-binary ${PIP_EXTRA_FLAGS[@]+"${PIP_EXTRA_FLAGS[@]}"} PyQt6 PyQt6-Qt6 PyQt6-sip --disable-pip-version-check
fi

if ! "$PY_BIN" -c "import PyQt6.QtWidgets, requests, urllib3, certifi, cryptography, pyctr, darkdetect" >/dev/null 2>&1; then
    DEPS_OK=0
fi

if [ $DEPS_OK -eq 1 ]; then
    if [ $USE_VENV -eq 1 ]; then
        echo venv > "$FLAG_FILE"
    else
        printf '%s\nsystem\n' "$PY_BIN" > "$FLAG_FILE"
    fi
else
    rm -f "$FLAG_FILE"
    echo ""
    echo "$MSG_ERR_MOD"
    read -r -n 1 -s -p "$MSG_PRESS_KEY"
    echo ""
    exit 1
fi

if [ "$ADVANCED_LOGS" = "True" ]; then
    echo ""
    echo "============================================================"
    echo "  $MSG_LAUNCH $SCRIPT_NAME"
    echo "============================================================"
    echo ""
    echo "$MSG_PY_EXE $PY_BIN"
    echo ""
else
    echo ""
    echo "$MSG_STARTING"
    echo "OK."
    echo ""
fi

"$PY_BIN" "$THIS_DIR/$SCRIPT_NAME" "${APP_ARGS[@]}"
PY_ERR=$?

if [ $PY_ERR -ne 0 ]; then
    rm -f "$FLAG_FILE"
    echo ""
    echo "$MSG_ERR_EXIT $PY_ERR"
    read -r -n 1 -s -p "$MSG_PRESS_KEY"
    echo ""
    exit $PY_ERR
fi

exit 0
