@echo off
setlocal
chcp 65001 >nul
call "%~dp0..\configuracao\discos.cmd"
pushd "%~dp0..\aplicacao"
title Mesa V8 - Dados locais
if exist "%ProgramFiles%\Python314\python.exe" (
    "%ProgramFiles%\Python314\python.exe" -B -X utf8 -m armazenamento.banco painel
) else (
    python -B -X utf8 -m armazenamento.banco painel
)
if errorlevel 1 pause
popd
endlocal