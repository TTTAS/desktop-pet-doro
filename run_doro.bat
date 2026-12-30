@echo off
setlocal
REM ============================================================
REM  run_doro.bat  -  run doro inside a local venv
REM  ASCII-only, and NO parentheses inside if-blocks
REM  (unescaped ")" inside a block breaks cmd parsing).
REM
REM  Usage:
REM    double-click, or run:  run_doro.bat
REM    with web-operation debug output:  run_doro.bat debug
REM
REM  First run installs everything, so it takes a few minutes.
REM  Later runs are fast.
REM ============================================================

cd /d "%~dp0"

REM Optional feature sets to install. factory = asset factory - OpenCV, Pillow, numpy.
set "DORO_EXTRAS=web,automation,a11y,factory"
REM Installed after the above but allowed to fail: factory-ai = AI background
REM removal - rembg plus onnxruntime, a large download. Doro still starts
REM without it and the asset factory falls back to color removal.
set "DORO_OPTIONAL=factory-ai"

if /I "%~1"=="debug" set "DORO_WEB_DEBUG=1"
if defined DORO_WEB_DEBUG echo [debug] web-operation debug output is ON

REM 0) private Python 3.10.11 in .python310 - users do not need Python installed.
REM    Downloaded once from python.org and installed per-user into this folder:
REM    no admin, no PATH change, no py launcher, no file associations.
set "PY_VER=3.10.11"
set "PY_DIR=%~dp0.python310"
set "PY_EXE=%~dp0.python310\python.exe"
set "PY_URL=https://www.python.org/ftp/python/3.10.11/python-3.10.11-amd64.exe"
set "PY_SETUP=%TEMP%\doro-python-3.10.11-amd64.exe"
if exist "%PY_EXE%" goto have_python

echo [setup] downloading Python %PY_VER% - about 28 MB, only the first time ...
powershell -NoProfile -ExecutionPolicy Bypass -Command "$ProgressPreference='SilentlyContinue'; [Net.ServicePointManager]::SecurityProtocol=[Net.SecurityProtocolType]::Tls12; Invoke-WebRequest -UseBasicParsing -Uri $env:PY_URL -OutFile $env:PY_SETUP"
if errorlevel 1 goto err_pydl
if not exist "%PY_SETUP%" goto err_pydl

echo [setup] checking the download is signed by the Python Software Foundation ...
powershell -NoProfile -ExecutionPolicy Bypass -Command "$s=Get-AuthenticodeSignature -LiteralPath $env:PY_SETUP; if ($s.Status -eq 'Valid' -and $s.SignerCertificate.Subject -like '*Python Software Foundation*') {exit 0} else {exit 1}"
if errorlevel 1 goto err_pysig

echo [setup] installing Python %PY_VER% into .python310 ...
"%PY_SETUP%" /quiet InstallAllUsers=0 TargetDir="%PY_DIR%" Include_launcher=0 InstallLauncherAllUsers=0 PrependPath=0 Shortcuts=0 AssociateFiles=0 Include_doc=0 Include_test=0 Include_tcltk=0
del /q "%PY_SETUP%" >nul 2>&1
if not exist "%PY_EXE%" goto err_pyinst

:have_python
REM 1) create .venv from the private Python. An old .venv built from another
REM    Python, or a broken one, fails the version check and is rebuilt.
if not exist ".venv\Scripts\python.exe" goto make_venv
".venv\Scripts\python.exe" -c "import sys; sys.exit(0 if sys.version_info[:3] == (3, 10, 11) else 1)" >nul 2>&1
if not errorlevel 1 goto have_venv
echo [setup] existing .venv is not Python %PY_VER%, rebuilding it ...
rmdir /s /q ".venv"
if exist ".venv" goto err_venv

:make_venv
echo [setup] creating virtual environment .venv with Python %PY_VER% ...
"%PY_EXE%" -m venv .venv
if errorlevel 1 goto err_venv

:have_venv
REM 2) activate venv
call ".venv\Scripts\activate.bat"

REM 3) install deps on first run, OR whenever pyproject.toml, DORO_EXTRAS or DORO_OPTIONAL changed.
REM    The marker stores the hash of pyproject.toml plus the extras list.
REM    When either changes later - e.g. a new package like websockets, or a
REM    new extra like factory - it no longer matches and we reinstall, so
REM    old venvs pick up the new packages instead of silently missing them.
set "PYPROJECT_HASH="
for /f "skip=1 delims=" %%H in ('certutil -hashfile "pyproject.toml" SHA256') do if not defined PYPROJECT_HASH set "PYPROJECT_HASH=%%H"

set "SAVED_HASH="
if exist ".venv\.doro_setup_done" set /p SAVED_HASH=<".venv\.doro_setup_done"

if not defined PYPROJECT_HASH goto do_setup
if /I "%SAVED_HASH%"=="%PYPROJECT_HASH% %DORO_EXTRAS% %DORO_OPTIONAL%" goto run

:do_setup
echo [setup] installing dependencies, first time takes a few minutes ...
python -m pip install --upgrade pip
python -m pip install -e ".[%DORO_EXTRAS%]"
if errorlevel 1 goto err_pip

echo [setup] downloading Playwright browser Chromium ...
python -m playwright install chromium
if errorlevel 1 goto err_pw

echo [setup] installing AI background removal, optional and large ...
python -m pip install -e ".[%DORO_OPTIONAL%]"
if errorlevel 1 goto warn_ai
goto setup_done

:warn_ai
echo [warn] AI background removal could not be installed. Doro still runs;
echo [warn] the asset factory can use color removal. To retry later run:
echo [warn]   .venv\Scripts\python -m pip install -e ".[%DORO_OPTIONAL%]"

:setup_done
echo %PYPROJECT_HASH% %DORO_EXTRAS% %DORO_OPTIONAL%> ".venv\.doro_setup_done"
echo [setup] done.

:run
echo [run] starting doro ...
python doro.py
echo.
echo [exit] doro closed.
pause
goto :eof

:err_pydl
echo [ERROR] could not download Python %PY_VER%. Check the internet connection
echo [ERROR] and run run_doro.bat again. Manual download:
echo [ERROR]   %PY_URL%
del /q "%PY_SETUP%" >nul 2>&1
pause
goto :eof

:err_pysig
echo [ERROR] the downloaded Python installer failed the signature check,
echo [ERROR] so it was not run. Run run_doro.bat again to re-download.
del /q "%PY_SETUP%" >nul 2>&1
pause
goto :eof

:err_pyinst
echo [ERROR] Python %PY_VER% did not install into .python310.
echo [ERROR] If Apps and features already lists "Python 3.10.11", uninstall it,
echo [ERROR] delete the .python310 folder, then run run_doro.bat again.
pause
goto :eof

:err_venv
echo [ERROR] failed to create .venv, see messages above.
if exist ".venv" echo [ERROR] Close any running Doro, delete the .venv folder and try again.
pause
goto :eof

:err_pip
echo [ERROR] pip install failed, see messages above.
pause
goto :eof

:err_pw
echo [ERROR] playwright install failed, see messages above.
pause
goto :eof
