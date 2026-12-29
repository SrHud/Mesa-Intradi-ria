@echo off
setlocal
chcp 65001 >nul
call "%~dp0..\configuracao\discos.cmd"
pushd "%~dp0..\aplicacao"
title Mesa V8 - Verificar Apify
if exist "%ProgramFiles%\Python314\python.exe" (
    "%ProgramFiles%\Python314\python.exe" -B -X utf8 verificar_apify.py
) else (
    python -B -X utf8 verificar_apify.py
)
set "resultado=%errorlevel%"
popd
pause
exit /b %resultado%
