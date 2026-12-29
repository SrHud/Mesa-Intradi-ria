@echo off
setlocal
chcp 65001 >nul
call "%~dp0..\configuracao\discos.cmd"
pushd "%~dp0..\aplicacao"
title Mesa V8 - Diagnostico XP
set "MESA_MT5=1"
if exist "%ProgramFiles%\Python314\python.exe" (
    "%ProgramFiles%\Python314\python.exe" -B -X utf8 diagnostico7.py
) else (
    python -B -X utf8 diagnostico7.py
)
set "resultado=%errorlevel%"
pause
popd
endlocal & exit /b %resultado%
