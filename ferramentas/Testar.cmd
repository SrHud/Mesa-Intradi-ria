@echo off
setlocal
chcp 65001 >nul
rem Testes em pastas descartáveis sem ordens ou consumo do Codex.
set "MESA_ARQUIVO_FRIO="
set "MESA_MT5=0"
pushd "%~dp0..\aplicacao" || exit /b 1
python -B -X utf8 -m unittest discover -s testes || goto erro
python -B -X utf8 -m unittest discover -s armazenamento || goto erro
popd
exit /b 0
:erro
popd
pause
exit /b 1
