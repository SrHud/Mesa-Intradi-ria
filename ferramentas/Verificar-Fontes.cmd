@echo off
setlocal
chcp 65001 >nul
call "%~dp0..\configuracao\discos.cmd"
pushd "%~dp0..\aplicacao"
title Mesa V8 - Verificar fontes
if exist "%ProgramFiles%\Python314\python.exe" (
    "%ProgramFiles%\Python314\python.exe" -B -X utf8 verificar_fontes.py
) else (
    python -B -X utf8 verificar_fontes.py
)
set "resultado=%errorlevel%"
popd
pause
exit /b %resultado%
