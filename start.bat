@echo off
setlocal enableDelayedExpansion

chcp 65001 >nul

if /i "%~1"=="--updatepython" (
    set "PARENT_PID=%~2"
    set "APP_DIR=%~3"
    set "UPG_MODE=%~4"
    set "OLD_VER=%~5"
    goto :do_upgrade_python
)

set "thisDir=%~dp0"
set "app_name=TriCoreDownloader"
set "script_name=run_TriCoreDownloader.py"
set "app_args=--id=!app_name!"
if /i "%~1"=="--updater" set "app_args=--updater"
set "modules=PyQt6 requests urllib3 certifi pyctr cryptography darkdetect"
set "tried=0"
set "offered=0"
set "flag_file=!thisDir!.env_ok"

set "syspath=%SYSTEMROOT%\system32\"
set "pspath=%SYSTEMROOT%\system32\WindowsPowerShell\v1.0\powershell.exe"
set "curlpath=%SYSTEMROOT%\system32\curl.exe"

set "ADVANCED_LOGS=False"
set "IGNORE_UPGRADE=False"
set "CONFIG_FILE=%APPDATA%\TriCoreDownloader\config.json"
if exist "!CONFIG_FILE!" (
    "!pspath!" -NoProfile -Command "try{$j=Get-Content '!CONFIG_FILE!' -Raw|ConvertFrom-Json; exit ([int]($j.advanced_logs -eq $true) + 2*[int]($j.ignore_python_upgrade_start -eq $true))}catch{exit 0}" >nul 2>&1
    set "CFG_BITS=!ERRORLEVEL!"
    if !CFG_BITS! EQU 1 set "ADVANCED_LOGS=True"
    if !CFG_BITS! EQU 2 set "IGNORE_UPGRADE=True"
    if !CFG_BITS! EQU 3 set "ADVANCED_LOGS=True"
    if !CFG_BITS! EQU 3 set "IGNORE_UPGRADE=True"
)

if "!ADVANCED_LOGS!"=="True" (
    echo [%DATE% %TIME%] ----- BOOTSTRAP START -----
)

set "arch=amd64"

title Setup : !app_name!

set "OS_LOCALE="
for /f "tokens=*" %%a in ('"!pspath!" -NoProfile -Command "(Get-UICulture).TwoLetterISOLanguageName" 2^>nul') do set "OS_LOCALE=%%a"

if "!OS_LOCALE!"=="" (
    for /f "tokens=3" %%a in ('!syspath!reg.exe query "HKCU\Control Panel\Desktop" /v PreferredUILanguages 2^>nul') do set "OS_LOCALE=%%a"
)
if "!OS_LOCALE!"=="" (
    for /f "tokens=3" %%a in ('!syspath!reg.exe query "HKCU\Control Panel\International" /v LocaleName 2^>nul') do set "OS_LOCALE=%%a"
)

set "LANG_CODE=EN"
if defined OS_LOCALE (
    set "TMP_LOC=!OS_LOCALE:~0,2!"
    if /i "!TMP_LOC!"=="fr" set "LANG_CODE=FR"
)

if "!LANG_CODE!"=="FR" (
    set "MSG_FILE_MISSING=[ERREUR] Le fichier est introuvable :"
    set "MSG_ALREADY_RUNNING=[INFO] L'application est déjà en cours d'exécution."
    set "MSG_SHIFT_INFO=[INFO] Maintenez SHIFT enfoncé (3s) pour purger le cache et l'environnement."
    set "MSG_SHIFT_DETECTED=[*] Touche SHIFT détectée. Purge en cours..."
    set "MSG_PURGE_SUCCESS=[OK] Cache et configuration purgés avec succès."
    set "MSG_CHK_PY=[1/3] Vérification de l'installation de Python (3.15 recommandé, 3.12+ compatible)..."
    set "MSG_REQ_PY=[ERREUR] Python 3.12 ou supérieur est requis (Python 3.15 recommandé)."
    set "MSG_OLD_PY=[INFO] Le programme fonctionne avec cette version, mais Python 3.15 est préférable. Version détectée : 3."
    set "MSG_UNTESTED=[ATTENTION] TriCoreDownloader n'a pas été testé avec cette version de Python. Version détectée : 3."
    set "MSG_UPG_ASK=Installer la dernière version de Python 3.15 ? [O] Oui  [N] Non  [J] Ne plus demander (N par défaut dans 20 s) "
    set "CHOICE_KEYS=ONJ"
    set "MSG_INSTALL_TITLE=INSTALLATION DE PYTHON"
    set "MSG_INSTALL_DESC=Python 3.15 (ou 3.12+) est requis pour exécuter ce programme."
    set "MSG_PROMPT_INSTALL=Voulez-vous l'installer maintenant ? [y/n]: "
    set "MSG_FIND_PY=[INFO] Recherche de la dernière version de Python (3.15)..."
    set "MSG_GATHERING=[INFO] Collecte des données depuis https://www.python.org/ftp/python/..."
    set "MSG_UAC_NOTICE=[INFO] Une invite Windows (UAC) peut s'afficher pour autoriser l'opération."
    set "MSG_INST_OK=[OK] Python 3.15 installé avec succès."
    set "MSG_INST_FAIL=[INFO] Python 3.15 non installé."
    set "MSG_PY_FOUND=[INFO] Version trouvée. Téléchargement :"
    set "MSG_PY_NO_WEB=[ATTENTION] Impossible de trouver la dernière version 3.15 sur python.org. Vérifiez la connexion Internet."
    set "MSG_DL_FAIL=[ERREUR] Échec du téléchargement."
    set "MSG_BAD_SIG=[ERREUR] La signature de l'installateur Python est invalide."
    set "MSG_INSTALLING=[INFO] Installation en cours..."
    set "MSG_SETUP_MOD=[3/3] Configuration des modules..."
    set "MSG_CLEAN_PIP=[INFO] Nettoyage des distributions corrompues (s'il y en a)..."
    set "MSG_CLEAN_NONE=OK. Aucune n'est corrompue."
    set "MSG_CLEAN_DONE=OK. Les distributions corrompues ont été supprimées."
    set "MSG_CLEAN_LEFT=[ATTENTION] Certaines distributions corrompues n'ont pas pu être supprimées."
    set "MSG_PIP_SAME=OK. PIP est déjà à jour."
    set "MSG_PIP_DONE=OK. PIP a été mis à jour."
    set "MSG_PIP_KEPT=[ATTENTION] Mise à jour de PIP impossible, la version actuelle est conservée."
    set "MSG_PIP_NONE=[ATTENTION] PIP est indisponible ou endommagé sur ce Python."
    set "MSG_COMP_SAME=OK. (Tous déjà installés)"
    set "MSG_COMP_DONE=OK. (Composants installés ou mis à jour)"
    set "MSG_COMP_FAIL=[ATTENTION] Certains composants n'ont pas pu être installés."
    set "MSG_VENV=[2/3] Préparation de l'environnement isolé (.venv)..."
    set "MSG_VENV_FAIL=[ATTENTION] Environnement isolé impossible à créer, le Python du système sera utilisé."
    set "MSG_UP_PIP=[INFO] Mise à jour de PIP..."
    set "MSG_INS_COMP=[INFO] Installation des composants principaux..."
    set "MSG_ERR_MOD=[ATTENTION] Une erreur est survenue lors de l'installation des modules."
    set "MSG_LAUNCH=[INFO] LANCEMENT :"
    set "MSG_PY_EXE=[INFO] Exécutable Python :"
    set "MSG_ERR_EXIT=[ERREUR] Le script Python s'est fermé avec le code :"
    set "MSG_STARTING=[INFO] Démarrage en cours..."
) else (
    set "MSG_FILE_MISSING=[ERROR] File not found :"
    set "MSG_ALREADY_RUNNING=[INFO] Application is already running."
    set "MSG_SHIFT_INFO=[INFO] Hold down SHIFT (3s) to clear the cache and environment."
    set "MSG_SHIFT_DETECTED=[*] SHIFT key detected. Purging..."
    set "MSG_PURGE_SUCCESS=[OK] Cache and config purged successfully."
    set "MSG_CHK_PY=[1/3] Checking for Python installation (3.15 recommended, 3.12+ compatible)..."
    set "MSG_REQ_PY=[ERROR] Python 3.12 or higher is required (Python 3.15 recommended)."
    set "MSG_OLD_PY=[INFO] The program runs on this version, but Python 3.15 is preferred. Detected version: 3."
    set "MSG_UNTESTED=[WARNING] TriCoreDownloader has not been tested with this Python version. Detected version: 3."
    set "MSG_UPG_ASK=Install the latest Python 3.15 release? [Y] Yes  [N] No  [D] Don't ask again (N by default in 20 s) "
    set "CHOICE_KEYS=YND"
    set "MSG_INSTALL_TITLE=PYTHON SETUP"
    set "MSG_INSTALL_DESC=Python 3.15 (or 3.12+) is required to run this program."
    set "MSG_PROMPT_INSTALL=Install now? [y/n]: "
    set "MSG_FIND_PY=[INFO] Searching for the latest Python version (3.15)..."
    set "MSG_GATHERING=[INFO] Gathering info from https://www.python.org/ftp/python/..."
    set "MSG_UAC_NOTICE=[INFO] A Windows authorization prompt (UAC) may appear for this operation."
    set "MSG_INST_OK=[OK] Python 3.15 installed successfully."
    set "MSG_INST_FAIL=[INFO] Python 3.15 was not installed."
    set "MSG_PY_FOUND=[INFO] Version found. Downloading :"
    set "MSG_PY_NO_WEB=[WARNING] Could not find the latest 3.15 release on python.org. Check the Internet connection."
    set "MSG_DL_FAIL=[ERROR] Download failed."
    set "MSG_BAD_SIG=[ERROR] The Python installer signature is invalid."
    set "MSG_INSTALLING=[INFO] Installing..."
    set "MSG_SETUP_MOD=[3/3] Module setup..."
    set "MSG_CLEAN_PIP=[INFO] Cleaning corrupted distributions (if any)..."
    set "MSG_CLEAN_NONE=OK. None are corrupted."
    set "MSG_CLEAN_DONE=OK. Corrupted distributions were removed."
    set "MSG_CLEAN_LEFT=[WARNING] Some corrupted distributions could not be removed."
    set "MSG_PIP_SAME=OK. PIP is already up to date."
    set "MSG_PIP_DONE=OK. PIP has been updated."
    set "MSG_PIP_KEPT=[WARNING] PIP could not be updated, the current version is kept."
    set "MSG_PIP_NONE=[WARNING] PIP is missing or damaged in this Python."
    set "MSG_COMP_SAME=OK. (All already installed)"
    set "MSG_COMP_DONE=OK. (Components installed or updated)"
    set "MSG_COMP_FAIL=[WARNING] Some components could not be installed."
    set "MSG_VENV=[2/3] Preparing the isolated environment (.venv)..."
    set "MSG_VENV_FAIL=[WARNING] The isolated environment could not be created, the system Python will be used."
    set "MSG_UP_PIP=[INFO] Updating PIP..."
    set "MSG_INS_COMP=[INFO] Installing main components..."
    set "MSG_ERR_MOD=[WARNING] An error occurred while installing modules."
    set "MSG_LAUNCH=[INFO] LAUNCHING :"
    set "MSG_PY_EXE=[INFO] Python Executable :"
    set "MSG_ERR_EXIT=[ERROR] Python script exited with code :"
    set "MSG_STARTING=[INFO] Starting application..."
)

if exist "!thisDir!!script_name!" goto skip_missing
echo !MSG_FILE_MISSING! !script_name!
pause
exit /b 1
:skip_missing

if "!app_args!"=="--updater" goto skip_running
"!pspath!" -NoProfile -Command "$p = Get-CimInstance Win32_Process -Filter \"CommandLine LIKE '%%--id=!app_name!%%' AND Name LIKE '%%python%%'\" -ErrorAction SilentlyContinue; if ($p) { exit 1 } else { exit 0 }" >nul 2>&1
if !ERRORLEVEL! EQU 1 (
    echo !MSG_ALREADY_RUNNING!
    "!syspath!ping.exe" -n 3 127.0.0.1 >nul
    exit /b 0
)
:skip_running

echo !MSG_SHIFT_INFO!
"!pspath!" -NoProfile -Command "Add-Type -AssemblyName System.Windows.Forms; $end=(Get-Date).AddSeconds(3); while((Get-Date) -lt $end){ if([System.Windows.Forms.Control]::ModifierKeys -match 'Shift'){exit 1}; Start-Sleep -Milliseconds 100 }; exit 0" >nul 2>&1
if !ERRORLEVEL! NEQ 1 (
    if "!ADVANCED_LOGS!"=="False" cls
    goto read_flag
)

echo.
echo !MSG_SHIFT_DETECTED!
if exist "!thisDir!.venv" rd /s /q "!thisDir!.venv" >nul 2>&1
if exist "!flag_file!" del /f /a /q "!flag_file!" >nul 2>&1
if exist "!thisDir!tmp" rd /s /q "!thisDir!tmp" >nul 2>&1
pushd "!thisDir!" >nul 2>&1 && (
    for /d /r %%d in (__pycache__) do if exist "%%d" rd /s /q "%%d" >nul 2>&1
    popd
)
del /f /a /q "!thisDir!*.tmp" "!thisDir!*.part" >nul 2>&1
del /s /f /a /q "!thisDir!*.pyc" >nul 2>&1
if exist "%APPDATA%\TriCoreDownloader" (
    del /f /a /q "%APPDATA%\TriCoreDownloader\crash.log" "%APPDATA%\TriCoreDownloader\updater_debug.log" "%APPDATA%\TriCoreDownloader\TriCoreDownloader.lock" "%APPDATA%\TriCoreDownloader\*.tmp" "%APPDATA%\TriCoreDownloader\*.part" >nul 2>&1
)
echo !MSG_PURGE_SUCCESS!
"!syspath!ping.exe" -n 2 127.0.0.1 >nul
if "!ADVANCED_LOGS!"=="False" cls

:read_flag
if not exist "!flag_file!" goto checkpy

set "flag_data="
set "saved_mode="
set "saved_py="
set /p flag_data= < "!flag_file!"
if "!flag_data!"=="" (
    del /f /a /q "!flag_file!" >nul 2>&1
    goto checkpy
)

for /f "tokens=1,2 delims=|" %%A in ("!flag_data!") do (
    set "saved_mode=%%A"
    set "saved_py=%%B"
)
if "!saved_mode:~-1!"==" " set "saved_mode=!saved_mode:~0,-1!"
if "!saved_mode!"=="venv" set "saved_py=!thisDir!.venv\Scripts\python.exe"
if not "!saved_mode!"=="venv" if not "!saved_mode!"=="system" goto drop_cache
if not defined saved_py goto drop_cache
if "!saved_py:~-1!"==" " set "saved_py=!saved_py:~0,-1!"

if not exist "!saved_py!" goto drop_cache
"!saved_py!" -c "pass" >nul 2>&1
if !ERRORLEVEL! NEQ 0 goto drop_cache_and_venv

call :getminor "!saved_py!"
if !cur_minor! EQU 15 goto runscript_fast
if !cur_minor! LSS 12 goto drop_cache
call :find315
if defined py315 goto drop_cache_and_venv
set "notice_py=!saved_py!"
call :version_notice
if defined py315 goto drop_cache_and_venv
goto runscript_fast

:drop_cache_and_venv
if exist "!thisDir!.venv" rd /s /q "!thisDir!.venv" >nul 2>&1
:drop_cache
del /f /a /q "!flag_file!" >nul 2>&1

:checkpy
call :updatepath
echo !MSG_CHK_PY!
set "pypath="
set "pydir="

call :find315
if not defined py315 goto scan_older
if not exist "!thisDir!.venv\Scripts\python.exe" goto use315
call :getminor "!thisDir!.venv\Scripts\python.exe"
if !cur_minor! EQU 15 (
    set "py315=!thisDir!.venv\Scripts\python.exe"
) else (
    rd /s /q "!thisDir!.venv" >nul 2>&1
)
:use315
set "pypath=!py315!"
for %%F in ("!py315!") do set "pydir=%%~dpF"
goto checkdeps

:scan_older
if exist "!thisDir!.venv\Scripts\python.exe" (
    call :checkpyversion "!thisDir!.venv\Scripts\python.exe"
    if defined pypath goto found_older
)

for %%V in (Python314 Python313 Python312) do (
    if not defined pypath (
        if exist "%LocalAppData%\Programs\Python\%%V\python.exe" call :checkpyversion "%LocalAppData%\Programs\Python\%%V\python.exe"
    )
    if not defined pypath (
        if exist "%ProgramFiles%\Python\%%V\python.exe" call :checkpyversion "%ProgramFiles%\Python\%%V\python.exe"
    )
    if not defined pypath (
        if exist "%ProgramFiles%\%%V\python.exe" call :checkpyversion "%ProgramFiles%\%%V\python.exe"
    )
)
if defined pypath goto found_older

set "local_root=%LocalAppData%\Programs\Python"
if exist "!local_root!" (
    for /f "delims=" %%d in ('dir /b /ad /o-n "!local_root!\Python3*" 2^>nul') do (
        if not defined pypath if exist "!local_root!\%%d\python.exe" call :checkpyversion "!local_root!\%%d\python.exe"
    )
)
if defined pypath goto found_older

for %%C in (py python3 python) do (
    for /f "tokens=*" %%x in ('"!syspath!where.exe" %%C 2^>nul') do (
        echo "%%x" | "!syspath!findstr.exe" /i "WindowsApps" >nul 2>&1
        if !ERRORLEVEL! NEQ 0 if not defined pypath call :checkpyversion "%%x"
    )
)
if defined pypath goto found_older

if !tried! lss 1 goto askinstall

echo.
echo !MSG_REQ_PY!
pause
exit /b 1

:found_older
call :getminor "!pypath!"
set "notice_py=!pypath!"
call :version_notice
if defined py315 goto checkpy
goto checkdeps

:checkpyversion
set "v_raw="
for /f "tokens=2" %%a in ('"%~1" -V 2^>^&1') do set "v_raw=%%a"
if not defined v_raw goto :EOF

for /f "tokens=1,2 delims=." %%i in ("!v_raw!") do (
    set "major=%%i"
    set "minor=%%j"
)

"%~1" -c "import struct,sys; sys.exit(0 if struct.calcsize('P')==8 else 1)" >nul 2>&1
if !ERRORLEVEL! NEQ 0 goto :EOF
if "!major!"=="3" (
    if !minor! GEQ 12 (
        set "pypath=%~1"
        set "pydir=%~dp1"
    )
)
goto :EOF

:getminor
"%~1" -c "import sys; sys.exit(sys.version_info[1])" >nul 2>&1
set "cur_minor=!ERRORLEVEL!"
goto :EOF

:find315
set "py315="
for %%P in ("%LocalAppData%\Programs\Python\Python315\python.exe" "%ProgramFiles%\Python315\python.exe" "%ProgramFiles%\Python\Python315\python.exe") do (
    if not defined py315 if exist %%P call :is315 %%P
)
if defined py315 goto :EOF
for /f "delims=" %%x in ('py -3.15 -c "import sys; print(sys.executable)" 2^>nul') do call :is315 "%%x"
if defined py315 goto :EOF
for /f "delims=" %%x in ('"!syspath!where.exe" python3.15 2^>nul') do (
    echo "%%x" | "!syspath!findstr.exe" /i "WindowsApps" >nul 2>&1
    if !ERRORLEVEL! NEQ 0 if not defined py315 call :is315 "%%x"
)
if defined py315 goto :EOF
for /f "delims=" %%x in ('"!syspath!where.exe" python 2^>nul') do (
    echo "%%x" | "!syspath!findstr.exe" /i "WindowsApps" >nul 2>&1
    if !ERRORLEVEL! NEQ 0 if not defined py315 call :is315 "%%x"
)
if defined py315 goto :EOF
for /f "delims=" %%x in ('"!syspath!where.exe" python3 2^>nul') do (
    echo "%%x" | "!syspath!findstr.exe" /i "WindowsApps" >nul 2>&1
    if !ERRORLEVEL! NEQ 0 if not defined py315 call :is315 "%%x"
)
goto :EOF

:is315
"%~1" -c "import struct,sys; sys.exit(0 if sys.version_info[:2]==(3,15) and sys.version_info.releaselevel=='final' and struct.calcsize('P')==8 else 1)" >nul 2>&1
if !ERRORLEVEL! EQU 0 set "py315=%~1"
goto :EOF

:persist_path
set "TCD_PY_EXE=!py315!"
"!pspath!" -NoProfile -Command "$d = (Split-Path -Parent $env:TCD_PY_EXE).TrimEnd('\'); $s = Join-Path $d 'Scripts'; $k = [Microsoft.Win32.Registry]::CurrentUser.OpenSubKey('Environment', $true); $p = [string]$k.GetValue('Path', '', 'DoNotExpandEnvironmentNames'); $rest = @($p -split ';' | Where-Object { $_ -and ([Environment]::ExpandEnvironmentVariables($_).TrimEnd('\') -ine $d) -and ([Environment]::ExpandEnvironmentVariables($_).TrimEnd('\') -ine $s) }); $k.SetValue('Path', (@($d, $s) + $rest) -join ';', 'ExpandString'); [Environment]::SetEnvironmentVariable('TCD_PATH_REFRESH', $null, 'User'); $k.Close()" >nul 2>&1
for %%F in ("!py315!") do set "PATH=%%~dpF;%%~dpFScripts;!PATH!"
goto :EOF

:version_notice
set "py315="
if !cur_minor! GTR 15 (
    echo !MSG_UNTESTED!!cur_minor!
    goto :EOF
)
echo !MSG_OLD_PY!!cur_minor!
if "!IGNORE_UPGRADE!"=="True" goto :EOF
if defined TCD_PY_PROMPTED goto :EOF
if "!offered!"=="1" goto :EOF
set "offered=1"
set "TCD_PY_PROMPTED=1"
"!syspath!choice.exe" /c !CHOICE_KEYS! /n /t 20 /d N /m "!MSG_UPG_ASK!"
if !ERRORLEVEL! EQU 3 (
    "!notice_py!" -c "import json,os,sys;p=sys.argv[1];d=json.load(open(p,encoding='utf-8')) if os.path.exists(p) else {};d['ignore_python_upgrade_start']=True;os.makedirs(os.path.dirname(p),exist_ok=True);open(p+'.tmp','w',encoding='utf-8').write(json.dumps(d,indent=4));os.replace(p+'.tmp',p)" "!CONFIG_FILE!" >nul 2>&1
    goto :EOF
)
if !ERRORLEVEL! NEQ 1 goto :EOF
call :install_latest315
goto :EOF

:resolve_latest315
set "latest_py="
for /f "delims=" %%v in ('!pspath! -NoProfile -Command "try { [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12; $base = 'https://www.python.org/ftp/python/'; $html = (Invoke-WebRequest -Uri $base -UseBasicParsing -TimeoutSec 20).Content; $all = @(); foreach ($m in [regex]::Matches($html, 'href=.(3\.15\.\d+)/')) { $all += [version]$m.Groups[1].Value }; [array]::Sort($all); [array]::Reverse($all); foreach ($v in $all) { try { $u = $base + $v + '/python-' + $v + '-!arch!.exe'; $null = Invoke-WebRequest -Uri $u -Method Head -UseBasicParsing -TimeoutSec 20; Write-Output $v.ToString(); break } catch {} } } catch {}" 2^>nul') do (
    set "latest_py=%%v"
)
goto :EOF

:install_latest315
set "py315="
echo.
echo !MSG_FIND_PY!
echo !MSG_GATHERING!
call :resolve_latest315
if not defined latest_py (
    echo !MSG_PY_NO_WEB!
    exit /b 1
)
echo !MSG_PY_FOUND! !latest_py!

set "url=https://www.python.org/ftp/python/!latest_py!/python-!latest_py!-!arch!.exe"
set "py_exe=%TEMP%\tcd_python_setup_!RANDOM!.exe"
if exist "!py_exe!" del /f /q "!py_exe!" >nul 2>&1

if exist "!curlpath!" (
    "!curlpath!" --proto =https --tlsv1.2 --connect-timeout 20 -fsSL -o "!py_exe!" "!url!"
) else (
    "!pspath!" -NoProfile -Command "try { [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12; (New-Object System.Net.WebClient).DownloadFile('!url!','!py_exe!') } catch {}"
)

if not exist "!py_exe!" (
    echo !MSG_DL_FAIL!
    exit /b 1
)

set "TCD_INSTALLER=!py_exe!"
"!pspath!" -NoProfile -Command "$s = Get-AuthenticodeSignature -LiteralPath $env:TCD_INSTALLER; if ($s.Status -eq 'Valid' -and $s.SignerCertificate.Subject -like '*Python Software Foundation*') { exit 0 } else { exit 1 }" >nul 2>&1
if !ERRORLEVEL! NEQ 0 (
    del /f /q "!py_exe!" >nul 2>&1
    echo !MSG_BAD_SIG!
    exit /b 1
)

echo !MSG_UAC_NOTICE!
echo !MSG_INSTALLING!
start /wait "" "!py_exe!" /quiet InstallAllUsers=0 InstallLauncherAllUsers=0 PrependPath=1 Include_test=0 Include_pip=1 Include_launcher=1
set "INST_EXIT=!ERRORLEVEL!"
del /f /q "!py_exe!" >nul 2>&1

call :updatepath
call :find315
if defined py315 (
    call :persist_path
    echo !MSG_INST_OK!
    exit /b 0
)
echo !MSG_INST_FAIL!
exit /b 1

:askinstall
echo.
echo ============================================================
echo   !MSG_INSTALL_TITLE!
echo ============================================================
echo.
echo !MSG_INSTALL_DESC!
echo.

:prompt_loop
set "menu="
set /p "menu=!MSG_PROMPT_INSTALL!"
if /i "!menu!"=="y" goto installpy
if /i "!menu!"=="yes" goto installpy
if /i "!menu!"=="o" goto installpy
if /i "!menu!"=="oui" goto installpy
if /i "!menu!"=="n" exit /b 0
if /i "!menu!"=="no" exit /b 0
if /i "!menu!"=="non" exit /b 0
goto prompt_loop

:installpy
set /a tried+=1
call :install_latest315
goto checkpy

:ensure_pip
set "PIP_OK=0"
"!pypath!" -c "import pip, pip._vendor.distlib.resources as r; assert r.finder('pip._vendor.distlib').find('t64.exe') is not None" >nul 2>&1
if !ERRORLEVEL! EQU 0 (
    set "PIP_OK=1"
    goto :EOF
)
"!pypath!" -m ensurepip --upgrade --default-pip >nul 2>&1
"!pypath!" -c "import pip, pip._vendor.distlib.resources as r; assert r.finder('pip._vendor.distlib').find('t64.exe') is not None" >nul 2>&1
if !ERRORLEVEL! EQU 0 (
    set "PIP_OK=1"
    goto :EOF
)
set "GETPIP_PY=%TEMP%\tcd_get_pip_!RANDOM!.py"
if exist "!curlpath!" (
    "!curlpath!" --proto =https --tlsv1.2 --connect-timeout 20 -fsSL -o "!GETPIP_PY!" "https://bootstrap.pypa.io/get-pip.py" >nul 2>&1
) else (
    "!pspath!" -NoProfile -Command "try { [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12; (New-Object System.Net.WebClient).DownloadFile('https://bootstrap.pypa.io/get-pip.py','!GETPIP_PY!') } catch {}" >nul 2>&1
)
if exist "!GETPIP_PY!" (
    "!pypath!" "!GETPIP_PY!" --force-reinstall --no-warn-script-location --disable-pip-version-check >nul 2>&1
    del /f /q "!GETPIP_PY!" >nul 2>&1
)
"!pypath!" -c "import pip, pip._vendor.distlib.resources as r; assert r.finder('pip._vendor.distlib').find('t64.exe') is not None" >nul 2>&1
if !ERRORLEVEL! EQU 0 set "PIP_OK=1"
goto :EOF

:checkdeps
set "env_mode="
set "venv_py=!thisDir!.venv\Scripts\python.exe"
echo.
echo !MSG_VENV!
if /i "!pypath!"=="!venv_py!" goto venv_ready
if exist "!thisDir!.venv" rd /s /q "!thisDir!.venv" >nul 2>&1
"!pypath!" -m venv "!thisDir!.venv" >nul 2>&1
if not exist "!venv_py!" goto venv_failed
set "pypath=!venv_py!"
goto venv_ready

:venv_failed
set "env_mode=system"
echo !MSG_VENV_FAIL!

:venv_ready
echo.
echo !MSG_SETUP_MOD!
set "DEPS_FAILED=0"
set "PYTHONNOUSERSITE=1"
set "PIPLOG=%TEMP%\tcd_pip_!RANDOM!.log"

echo.
echo !MSG_CLEAN_PIP!
"!pypath!" -c "import site, os, shutil, sys; f=[os.path.join(p, d) for p in site.getsitepackages() + [site.getusersitepackages()] if p and os.path.isdir(p) for d in os.listdir(p) if d.startswith('~') and os.path.isdir(os.path.join(p, d))]; [shutil.rmtree(x, ignore_errors=True) for x in f]; sys.exit(0 if not f else (11 if any(os.path.exists(x) for x in f) else 10))" >nul 2>&1
set "CLEAN_ERR=!ERRORLEVEL!"
if "!CLEAN_ERR!"=="0" echo !MSG_CLEAN_NONE!
if "!CLEAN_ERR!"=="10" echo !MSG_CLEAN_DONE!
if "!CLEAN_ERR!"=="11" echo !MSG_CLEAN_LEFT!

echo.
echo !MSG_UP_PIP!
call :ensure_pip
if "!PIP_OK!"=="1" (
    "!pypath!" -m pip install --upgrade pip --no-warn-script-location --disable-pip-version-check >"!PIPLOG!" 2>&1
    if !ERRORLEVEL! EQU 0 (
        findstr /c:"Successfully installed" "!PIPLOG!" >nul 2>&1
        if !ERRORLEVEL! EQU 0 (echo !MSG_PIP_DONE!) else (echo !MSG_PIP_SAME!)
    ) else (
        echo !MSG_PIP_KEPT!
    )
) else (
    echo !MSG_PIP_NONE!
    set "DEPS_FAILED=1"
)

if "!PIP_OK!"=="1" (
    echo.
    echo !MSG_INS_COMP!
    "!pypath!" -m pip install --prefer-binary !modules! --no-warn-script-location --disable-pip-version-check >"!PIPLOG!" 2>&1
    if !ERRORLEVEL! NEQ 0 (
        for %%M in (!modules!) do "!pypath!" -m pip install --prefer-binary %%M --no-warn-script-location --disable-pip-version-check >>"!PIPLOG!" 2>&1
    )

    "!pypath!" -c "import PyQt6.QtWidgets" >nul 2>&1
    if !ERRORLEVEL! NEQ 0 (
        "!pypath!" -m pip install --force-reinstall --no-cache-dir --prefer-binary PyQt6 PyQt6-Qt6 PyQt6-sip --no-warn-script-location --disable-pip-version-check >>"!PIPLOG!" 2>&1
    )

    "!pypath!" -c "import PyQt6.QtWidgets, requests, urllib3, certifi, cryptography, pyctr, darkdetect" >nul 2>&1
    if !ERRORLEVEL! EQU 0 (
        findstr /c:"Successfully installed" "!PIPLOG!" >nul 2>&1
        if !ERRORLEVEL! EQU 0 (echo !MSG_COMP_DONE!) else (echo !MSG_COMP_SAME!)
    ) else (
        echo !MSG_COMP_FAIL!
        set "DEPS_FAILED=1"
    )
)
if exist "!PIPLOG!" del /f /q "!PIPLOG!" >nul 2>&1

if "!DEPS_FAILED!"=="0" goto deps_ok

:deps_failed
echo.
echo !MSG_ERR_MOD!
pause
goto runscript

:deps_ok
if exist "!flag_file!" attrib -h "!flag_file!" >nul 2>&1
if defined env_mode echo system^|!pypath!> "!flag_file!"
if not defined env_mode echo venv> "!flag_file!"
attrib +h "!flag_file!"

:runscript
if "!ADVANCED_LOGS!"=="True" (
    echo.
    echo ============================================================
    echo    !MSG_LAUNCH! !script_name!
    echo ============================================================
    echo.
    echo !MSG_PY_EXE! !pypath!
    echo.
) else (
    echo.
    echo !MSG_STARTING!
    echo OK.
    echo.
)

"!pypath!" "!thisDir!!script_name!" !app_args!
set "PY_ERR=!ERRORLEVEL!"

if !PY_ERR! EQU 0 goto end_runscript
if exist "!flag_file!" del /f /a /q "!flag_file!" >nul 2>&1
echo.
echo !MSG_ERR_EXIT! !PY_ERR!
pause
exit /b !PY_ERR!

:end_runscript
goto cleanup

:runscript_fast
if "!ADVANCED_LOGS!"=="True" (
    echo [%DATE% %TIME%] Fast launching with cached path: !saved_py!
    echo.
) else (
    echo.
    echo !MSG_STARTING!
    echo OK.
    echo.
)

"!saved_py!" "!thisDir!!script_name!" !app_args!
set "PY_ERR=!ERRORLEVEL!"

if !PY_ERR! EQU 0 goto end_runscript_fast
if exist "!flag_file!" del /f /a /q "!flag_file!" >nul 2>&1
echo.
echo !MSG_ERR_EXIT! !PY_ERR!
pause
exit /b !PY_ERR!

:end_runscript_fast
goto cleanup

:updatepath
set "NEWPATH="
for /f "tokens=2*" %%i in ('!syspath!reg.exe query "HKCU\Environment" /v Path 2^>nul') do set "NEWPATH=%%j"
for /f "tokens=2*" %%i in ('!syspath!reg.exe query "HKLM\SYSTEM\CurrentControlSet\Control\Session Manager\Environment" /v Path 2^>nul') do call :concat_path_safe "%%j"
goto apply_path

:concat_path_safe
if "!NEWPATH!"=="" goto set_first_path
set "NEWPATH=!NEWPATH!;%~1"
goto :EOF
:set_first_path
set "NEWPATH=%~1"
goto :EOF

:apply_path
if "!NEWPATH!"=="" goto :EOF
call set "NEWPATH=!NEWPATH!"
set "PATH=!PATH!;!NEWPATH!"
if defined pydir (
    set "PATH=!PATH!;!pydir!;!pydir!Scripts"
)
goto :EOF

:cleanup
exit /b 0

:do_upgrade_python
if "!UPG_MODE!"=="" set "UPG_MODE=keep"
if "!APP_DIR!"=="" set "APP_DIR=%~dp0"
if "!OLD_VER!"=="" set "OLD_VER=3.12"
cd /d "!APP_DIR!" || exit /b 1
set "APP_DIR=%CD%"
if not exist "!APP_DIR!\run_TriCoreDownloader.py" exit /b 1

set "syspath=%SYSTEMROOT%\system32\"
set "pspath=%SYSTEMROOT%\system32\WindowsPowerShell\v1.0\powershell.exe"
set "curlpath=%SYSTEMROOT%\system32\curl.exe"

set "arch=amd64"

set "LANG_CODE=EN"
for /f "tokens=*" %%a in ('"!pspath!" -NoProfile -Command "(Get-UICulture).TwoLetterISOLanguageName" 2^>nul') do (
    if /i "%%a"=="fr" set "LANG_CODE=FR"
)

if "!LANG_CODE!"=="FR" (
    title TriCoreDownloader : mise a niveau vers Python 3.15
    set "TITLE_UPG=MISE A NIVEAU VERS PYTHON 3.15"
    set "MSG_PERM_CHK=[0/4] Verification des autorisations d'acces et permissions..."
    set "MSG_PERM_OK=[OK] Permissions validees avec succes."
    set "MSG_PERM_ERR=[ERREUR] Permissions insuffisantes pour modifier le dossier :"
    set "MSG_PERM_HINT=Veuillez relancer le script en tant qu'administrateur ou verifier les droits d'ecriture."
    set "MSG_WAIT=[1/4] Attente de la fermeture de TriCoreDownloader..."
    set "MSG_DL_INST=[2/4] Installation de la derniere version de Python 3.15..."
    set "MSG_MODE_KEEP=[3/4] Option activee : conservation de Python !OLD_VER!."
    set "MSG_UNINST=[3/4] Desinstallation de Python !OLD_VER! en cours..."
    set "MSG_UNINST_OK=[OK] Ancienne version de Python desinstallee."
    set "MSG_UNINST_SKIP=[INFO] Desinstallation annulee ou droits refuses (UAC). L'ancienne version a ete conservee."
    set "MSG_UAC_NOTICE=[INFO] Une invite Windows (UAC) peut s'afficher pour autoriser l'operation."
    set "MSG_FIND_PY=Recherche de la derniere version de Python 3.15..."
    set "MSG_GATHERING=[INFO] Collecte des donnees depuis https://www.python.org/ftp/python/..."
    set "MSG_PY_FOUND=[INFO] Version trouvee. Telechargement :"
    set "MSG_PY_NO_WEB=[ATTENTION] Impossible de trouver la derniere version 3.15 sur python.org."
    set "MSG_DL_FAIL=[ERREUR] Echec du telechargement de Python 3.15."
    set "MSG_INSTALLING=[INFO] Installation en cours..."
    set "MSG_INST_OK=[OK] Python 3.15 installe avec succes."
    set "MSG_INST_FAIL=[INFO] Python 3.15 non installe. Poursuite avec l'environnement existant..."
    set "MSG_RELAUNCH=[4/4] Finalisation et relance automatique de TriCoreDownloader..."
    set "MSG_BAD_SIG=[ERREUR] La signature de l'installateur Python est invalide."
) else (
    title TriCoreDownloader : upgrading to Python 3.15
    set "TITLE_UPG=UPGRADING TO PYTHON 3.15"
    set "MSG_PERM_CHK=[0/4] Checking file access permissions..."
    set "MSG_PERM_OK=[OK] Permissions validated successfully."
    set "MSG_PERM_ERR=[ERROR] Insufficient permissions to modify folder:"
    set "MSG_PERM_HINT=Please run the script as Administrator or check folder write permissions."
    set "MSG_WAIT=[1/4] Waiting for TriCoreDownloader to close..."
    set "MSG_DL_INST=[2/4] Installing the latest Python 3.15 release..."
    set "MSG_MODE_KEEP=[3/4] Option enabled: keeping Python !OLD_VER!."
    set "MSG_UNINST=[3/4] Uninstalling Python !OLD_VER!..."
    set "MSG_UNINST_OK=[OK] Previous Python version uninstalled."
    set "MSG_UNINST_SKIP=[INFO] Uninstallation cancelled or rights denied (UAC). The previous version was kept."
    set "MSG_UAC_NOTICE=[INFO] A Windows authorization prompt (UAC) may appear for this operation."
    set "MSG_FIND_PY=Searching for the latest Python 3.15 release..."
    set "MSG_GATHERING=[INFO] Gathering info from https://www.python.org/ftp/python/..."
    set "MSG_PY_FOUND=[INFO] Version found. Downloading :"
    set "MSG_PY_NO_WEB=[WARNING] Could not find the latest 3.15 release on python.org."
    set "MSG_DL_FAIL=[ERROR] Failed to download Python 3.15."
    set "MSG_INSTALLING=[INFO] Installing..."
    set "MSG_INST_OK=[OK] Python 3.15 installed successfully."
    set "MSG_INST_FAIL=[INFO] Python 3.15 not installed. Continuing with existing environment..."
    set "MSG_RELAUNCH=[4/4] Finalizing and relaunching TriCoreDownloader..."
    set "MSG_BAD_SIG=[ERROR] The Python installer signature is invalid."
)

echo.
echo ============================================================
echo   !TITLE_UPG!
echo ============================================================
echo.

echo !MSG_PERM_CHK!

set "PERM_TEST=!APP_DIR!\.tcd_perm_test_!RANDOM!.tmp"
(echo perm_check > "!PERM_TEST!") >nul 2>&1
if not exist "!PERM_TEST!" (
    echo.
    echo !MSG_PERM_ERR!
    echo   !APP_DIR!
    echo !MSG_PERM_HINT!
    echo.
    pause
    exit /b 1
)
del /f /q "!PERM_TEST!" >nul 2>&1

set "TEMP_TEST=%TEMP%\.tcd_temp_test_!RANDOM!.tmp"
(echo temp_check > "!TEMP_TEST!") >nul 2>&1
if not exist "!TEMP_TEST!" (
    echo.
    echo !MSG_PERM_ERR!
    echo   %TEMP%
    echo !MSG_PERM_HINT!
    echo.
    pause
    exit /b 1
)
del /f /q "!TEMP_TEST!" >nul 2>&1

echo !MSG_PERM_OK!

if not "!PARENT_PID!"=="" (
    echo.
    echo !MSG_WAIT!
    "!pspath!" -NoProfile -Command "$id = [int]'!PARENT_PID!'; while(Get-Process -Id $id -ErrorAction SilentlyContinue){ Start-Sleep -Milliseconds 200 }" >nul 2>&1
)

"!syspath!ping.exe" -n 2 127.0.0.1 >nul

echo.
echo !MSG_DL_INST!
call :find315
if not defined py315 call :install_latest315
if defined py315 call :persist_path
set "PY315_FOUND=0"
if defined py315 set "PY315_FOUND=1"
if "!PY315_FOUND!"=="0" set "TCD_PY_PROMPTED=1"

if "!PY315_FOUND!"=="1" (
    echo.
    if /i "!UPG_MODE!"=="keep" (
        echo !MSG_MODE_KEEP!
    ) else (
        echo !MSG_UNINST!
        echo !MSG_UAC_NOTICE!
        set "TCD_OLD_VER=!OLD_VER!"
        "!pspath!" -NoProfile -ExecutionPolicy Bypass -Command "$v = $env:TCD_OLD_VER; if ($v -notmatch '^3\.1[2-4]$') { exit 2 }; $keys = @('HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\*', 'HKLM:\Software\Microsoft\Windows\CurrentVersion\Uninstall\*'); $find = { Get-ItemProperty $keys -ErrorAction SilentlyContinue | Where-Object { $_.DisplayName -like ('Python ' + $v + '*') -and ($_.UninstallString -like '*amd64.exe*' -or $_.UninstallString -like ('*python-' + $v + '*') -or $_.QuietUninstallString -like ('*python-' + $v + '*')) } }; $found = & $find; if ($found) { foreach ($t in $found) { $c = $t.QuietUninstallString; if (-not $c) { $c = ($t.UninstallString + ' /quiet') }; Start-Process -FilePath 'cmd.exe' -ArgumentList ('/c ' + $c) -Wait -NoNewWindow } } else { try { Start-Process -FilePath 'winget' -ArgumentList ('uninstall --id Python.Python.' + $v + ' --silent --accept-source-agreements') -Wait -NoNewWindow } catch {} }; if (& $find) { exit 2 } else { exit 0 }" >nul 2>&1
        if !ERRORLEVEL! EQU 0 (
            echo !MSG_UNINST_OK!
        ) else (
            echo !MSG_UNINST_SKIP!
        )
        call :updatepath
        call :find315
        if defined py315 call :persist_path
    )
) else (
    echo !MSG_INST_FAIL!
)

echo.
echo !MSG_RELAUNCH!

if "!PY315_FOUND!"=="1" (
    if exist "!APP_DIR!\.venv" rd /s /q "!APP_DIR!\.venv" >nul 2>&1
    if exist "!APP_DIR!\.env_ok" del /f /a /q "!APP_DIR!\.env_ok" >nul 2>&1
    pushd "!APP_DIR!" >nul 2>&1 && (
        for /d /r %%d in (__pycache__) do if exist "%%d" rd /s /q "%%d" >nul 2>&1
        popd
    )
    del /s /f /a /q "!APP_DIR!\*.pyc" >nul 2>&1
)

"!syspath!ping.exe" -n 2 127.0.0.1 >nul

if exist "!APP_DIR!\start.bat" (
    start "" "!APP_DIR!\start.bat"
) else (
    start "" "!APP_DIR!\run_TriCoreDownloader.py"
)

exit /b 0

