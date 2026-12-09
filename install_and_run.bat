@echo off
setlocal EnableDelayedExpansion
cd /d "%~dp0"

set "PATH=%LOCALAPPDATA%\Programs\Ollama;%LOCALAPPDATA%\Programs\Python\Python312;%LOCALAPPDATA%\Programs\Python\Python312\Scripts;%LOCALAPPDATA%\Programs\Python\Python311;%LOCALAPPDATA%\Programs\Python\Python311\Scripts;C:\Program Files\Python312;C:\Program Files\Python312\Scripts;%PATH%"

set "MODEL_DIR=models"
set "FILE_4B=PRISMA-Core-Qwen3.5-4B-HauhauCS-Q4_K_M.gguf"
set "FILE_9B=PRISMA-Core-Qwen3.5-9B-HauhauCS-Q4_K_M.gguf"
set "URL_4B=https://huggingface.co/vicstern/PRISMA-Models/resolve/main/%FILE_4B%"
set "URL_9B=https://huggingface.co/vicstern/PRISMA-Models/resolve/main/%FILE_9B%"
set "BASE_4B=prisma-engine-4b"
set "BASE_9B=prisma-engine-9b"

echo ============================================================
echo   Aula Viva(R) -- PRISMA(TM) (Offline Edge-AI Installer)
echo ============================================================

call :detect_python
if not defined PYTHON_CMD (
    echo.
    echo Python 3.9+ was not found on this device ^(free, open-source^).
    echo No se encontro Python 3.9+ en este equipo ^(libre y gratuito^).
    set "ANS_PY="
    set /p "ANS_PY=Install Python 3 now? / Instalar Python 3 ahora? [y/n]: "
    if /i "!ANS_PY!"=="y" call :install_python
    if /i "!ANS_PY!"=="s" call :install_python
    call :detect_python
)

if not defined PYTHON_CMD (
    echo.
    echo [ERROR] Python 3.9+ is required. Install it from https://www.python.org/downloads/
    echo         ^(check "Add Python to PATH"^) and double-click install_and_run.bat again.
    pause
    exit /b 1
)
echo [OK] Python detected ^(!PYTHON_CMD!^).

call :detect_ollama
if not defined OLLAMA_OK (
    echo.
    echo Ollama was not found on this device ^(free, open-source local AI engine^).
    echo No se encontro Ollama en este equipo ^(motor local de IA libre y gratuito^).
    set "ANS_OL="
    set /p "ANS_OL=Install Ollama now? / Instalar Ollama ahora? [y/n]: "
    if /i "!ANS_OL!"=="y" call :install_ollama
    if /i "!ANS_OL!"=="s" call :install_ollama
    call :detect_ollama
)

if not defined OLLAMA_OK (
    echo.
    echo [ERROR] Ollama is required. Install it from https://ollama.com/download
    echo         and double-click install_and_run.bat again.
    pause
    exit /b 1
)
echo [OK] Ollama detected.

curl -sf http://localhost:11434/api/tags >nul 2>&1
if errorlevel 1 (
    echo Starting local Ollama server...
    start "" /b ollama serve >nul 2>&1
    for /l %%I in (1,1,15) do (
        curl -sf http://localhost:11434/api/tags >nul 2>&1 && goto :ollama_ready
        timeout /t 1 /nobreak >nul
    )
)
:ollama_ready

if not exist ".venv\Scripts\python.exe" (
    echo Creating isolated Python environment ^(.venv^)...
    %PYTHON_CMD% -m venv .venv
    echo Installing Python dependencies ^(including .docx export^)...
    .venv\Scripts\pip install --upgrade pip >nul 2>&1
    .venv\Scripts\pip install -r requirements.txt
) else (
    .venv\Scripts\python -c "import docx" >nul 2>&1
    if errorlevel 1 (
        echo Updating Python dependencies...
        .venv\Scripts\pip install -r requirements.txt
    )
)

set "FORCE_MENU=0"
if /i "%~1"=="--models" set "FORCE_MENU=1"

set "HAS_4B=0"
ollama list 2>nul | findstr /b /c:"%BASE_4B%-es:" >nul && ollama list 2>nul | findstr /b /c:"%BASE_4B%-en:" >nul && set "HAS_4B=1"
set "HAS_9B=0"
ollama list 2>nul | findstr /b /c:"%BASE_9B%-es:" >nul && ollama list 2>nul | findstr /b /c:"%BASE_9B%-en:" >nul && set "HAS_9B=1"

if "%FORCE_MENU%"=="1" goto :choose_model
if "%HAS_4B%"=="0" if "%HAS_9B%"=="0" goto :choose_model
goto :launch_app

:choose_model
set "RAM_GB=8"
for /f "usebackq delims=" %%R in (`powershell -NoProfile -Command "[math]::Round((Get-CimInstance Win32_ComputerSystem).TotalPhysicalMemory / 1GB)"`) do set "RAM_GB=%%R"

echo.
echo Detected RAM: %RAM_GB% GB
if %RAM_GB% LSS 16 (
    set "REC=1"
    echo Recommended: [1] PRISMA 4B ^(~2.71 GB^)
) else (
    set "REC=2"
    echo Recommended: [2] PRISMA 9B ^(~5.63 GB^)
)
echo.
echo Choose local engine ^(compiles ES + EN without duplicating disk space^):
echo   [1] PRISMA 4B  ^(^<16 GB RAM - PRISMA-Core Qwen3.5-4B - ~2.71 GB^)
echo   [2] PRISMA 9B  ^(^>=16 GB RAM - PRISMA-Core Qwen3.5-9B - ~5.63 GB^)
echo   [3] Both       ^(4B + 9B - ~8.34 GB^)
echo.
set "CHOICE="
set /p "CHOICE=Option [1/2/3] (Enter = %REC%): "
if "%CHOICE%"=="" set "CHOICE=%REC%"

if "%CHOICE%"=="1" call :compile_dual "%BASE_4B%" "%FILE_4B%" "%URL_4B%"
if "%CHOICE%"=="2" call :compile_dual "%BASE_9B%" "%FILE_9B%" "%URL_9B%"
if "%CHOICE%"=="3" (
    call :compile_dual "%BASE_4B%" "%FILE_4B%" "%URL_4B%"
    call :compile_dual "%BASE_9B%" "%FILE_9B%" "%URL_9B%"
)
goto :launch_app

:compile_dual
set "BNAME=%~1"
set "FNAME=%~2"
set "FURL=%~3"
if not exist "%MODEL_DIR%" mkdir "%MODEL_DIR%"
if not exist "%MODEL_DIR%\%FNAME%" (
    echo Downloading %FNAME% from vicstern/PRISMA-Models...
    curl -L --fail --progress-bar -o "%MODEL_DIR%\%FNAME%.part" "%FURL%"
    if errorlevel 1 (
        echo [ERROR] Download failed. Check your internet connection and try again.
        pause
        exit /b 1
    )
    move /y "%MODEL_DIR%\%FNAME%.part" "%MODEL_DIR%\%FNAME%" >nul
)
for %%L in (es en) do (
    set "MFSRC=Modelfile.%%L"
    if not exist "!MFSRC!" set "MFSRC=Modelfile"
    set "TMP_MF=.Modelfile.tmp"
    powershell -NoProfile -Command "$l = Get-Content '!MFSRC!' -Encoding UTF8; $l[0] = 'FROM ./models/%FNAME%'; Set-Content '!TMP_MF!' $l -Encoding UTF8"
    echo Compiling %BNAME%-%%L in Ollama...
    ollama create "%BNAME%-%%L" -f "!TMP_MF!"
    del /f /q "!TMP_MF!" 2>nul
)
exit /b 0

:detect_python
set "PYTHON_CMD="
py -3 -c "import sys, venv; assert sys.version_info >= (3, 9)" >nul 2>&1
if not errorlevel 1 (
    set "PYTHON_CMD=py -3"
    exit /b 0
)
python -c "import sys, venv; assert sys.version_info >= (3, 9)" >nul 2>&1
if not errorlevel 1 (
    set "PYTHON_CMD=python"
    exit /b 0
)
exit /b 0

:install_python
where winget >nul 2>&1
if not errorlevel 1 (
    echo Installing Python 3.12 via winget...
    winget install -e --id Python.Python.3.12 --accept-package-agreements --accept-source-agreements
    set "PATH=%LOCALAPPDATA%\Programs\Python\Python312;%LOCALAPPDATA%\Programs\Python\Python312\Scripts;C:\Program Files\Python312;C:\Program Files\Python312\Scripts;%PATH%"
) else (
    echo Opening official Python download page...
    start "" "https://www.python.org/downloads/"
)
exit /b 0

:detect_ollama
set "OLLAMA_OK="
where ollama >nul 2>&1
if not errorlevel 1 (
    set "OLLAMA_OK=1"
    exit /b 0
)
if exist "%LOCALAPPDATA%\Programs\Ollama\ollama.exe" (
    set "PATH=%LOCALAPPDATA%\Programs\Ollama;%PATH%"
    set "OLLAMA_OK=1"
    exit /b 0
)
exit /b 0

:install_ollama
where winget >nul 2>&1
if not errorlevel 1 (
    echo Installing Ollama via winget...
    winget install -e --id Ollama.Ollama --accept-package-agreements --accept-source-agreements
    set "PATH=%LOCALAPPDATA%\Programs\Ollama;%PATH%"
) else (
    echo Downloading official Ollama installer for Windows...
    curl -L --fail --progress-bar -o "%TEMP%\OllamaSetup.exe" "https://ollama.com/download/OllamaSetup.exe"
    if not errorlevel 1 (
        start /wait "" "%TEMP%\OllamaSetup.exe"
        set "PATH=%LOCALAPPDATA%\Programs\Ollama;%PATH%"
    ) else (
        start "" "https://ollama.com/download"
    )
)
exit /b 0

:launch_app
echo.
echo Launching PRISMA(TM) at http://localhost:8501 ...
.venv\Scripts\streamlit run app.py
