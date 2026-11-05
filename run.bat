@echo off
rem ============================================================
rem  SAP-MCP - khoi dong MCP server + web admin
rem
rem  Cach dung:
rem      run.bat                 cong 8766, che do focused (75 tool)
rem      run.bat 8767            doi cong
rem      run.bat 8767 expert     doi cong + bat het 88 tool
rem
rem  Bien moi truong ghi de duoc: SAP_MCP_PORT, SAP_MCP_MODE,
rem  SAP_MCP_SYSTEMS, SAP_MCP_DISABLED_GROUPS,
rem  SAP_MCP_HOST + SAP_MCP_TOKEN (mo cho may khac trong LAN)
rem ============================================================
setlocal

rem UTF-8 la bat buoc: log va thong bao loi cua server co tieng Viet,
rem console cp1252 se lam Python chet khi in ra.
chcp 65001 >nul
set PYTHONIOENCODING=utf-8
set PYTHONUTF8=1

cd /d "%~dp0"

rem ---- tham so dong lenh ghi de bien moi truong ----
if not "%~1"=="" set SAP_MCP_PORT=%~1
if not "%~2"=="" set SAP_MCP_MODE=%~2
if not defined SAP_MCP_PORT set SAP_MCP_PORT=8766
if not defined SAP_MCP_MODE set SAP_MCP_MODE=focused

rem ---- chon Python: uu tien venv cua du an ----
set PY=python
if exist ".venv\Scripts\python.exe" set PY=.venv\Scripts\python.exe
if exist "venv\Scripts\python.exe"  set PY=venv\Scripts\python.exe

"%PY%" --version >nul 2>&1
if errorlevel 1 (
    echo [LOI] Khong tim thay Python. Cai Python 3.10+ roi chay lai.
    goto :fail
)

rem ---- kiem tra da cai package chua ----
"%PY%" -c "import sap_mcp" >nul 2>&1
if errorlevel 1 (
    echo [LOI] Chua cai sap_mcp. Chay lenh sau roi thu lai:
    echo.
    echo     %PY% -m pip install -e .[dev]
    echo.
    goto :fail
)

rem ---- systems.json phai ton tai truoc khi chay ----
if not defined SAP_MCP_SYSTEMS set SAP_MCP_SYSTEMS=%~dp0systems.json
if not exist "%SAP_MCP_SYSTEMS%" (
    echo [LOI] Khong thay file cau hinh: %SAP_MCP_SYSTEMS%
    if exist "systems.example.json" (
        copy /y "systems.example.json" "%SAP_MCP_SYSTEMS%" >nul
        echo        Da tao tu systems.example.json.
        echo        Mo file do, dien url / client / username / password that,
        echo        roi chay lai run.bat
        echo.
        echo        File nay chua mat khau SAP va da nam trong .gitignore.
    )
    goto :fail
)

rem ---- canh bao neu cong dang bi chiem ----
set BUSY=
for /f "tokens=5" %%P in ('netstat -ano -p TCP ^| findstr /r /c:":%SAP_MCP_PORT% .*LISTENING"') do set BUSY=%%P
if defined BUSY (
    echo [LOI] Cong %SAP_MCP_PORT% dang bi tien trinh PID %BUSY% chiem.
    echo.
    echo        Xem do la gi:     tasklist /fi "PID eq %BUSY%"
    echo        Dung no:          taskkill /PID %BUSY% /F
    echo        Hoac dung cong khac:   run.bat 8767
    echo.
    goto :fail
)

echo ============================================================
echo  SAP-MCP
echo    Web admin : http://127.0.0.1:%SAP_MCP_PORT%/
echo    MCP       : http://127.0.0.1:%SAP_MCP_PORT%/mcp
echo    Che do    : %SAP_MCP_MODE%
echo    Cau hinh  : %SAP_MCP_SYSTEMS%
echo.
echo  Ctrl+C de dung.
echo ============================================================
echo.

"%PY%" -m sap_mcp
set RC=%ERRORLEVEL%

rem Ctrl+C tra ve ma loi - do la dung cach, khong phai su co.
if not "%RC%"=="0" if not "%RC%"=="130" if not "%RC%"=="-1073741510" (
    echo.
    echo [LOI] Server thoat voi ma %RC%.
    goto :fail
)
endlocal
exit /b 0

:fail
echo.
pause
endlocal
exit /b 1
