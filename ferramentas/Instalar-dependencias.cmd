@echo off
setlocal
chcp 65001 >nul
call "%~dp0..\configuracao\discos.cmd"
pushd "%~dp0..\aplicacao" || exit /b 1
title Mesa V8 - Dependencias locais
set "py=python"
if exist "%ProgramFiles%\Python314\python.exe" set "py=%ProgramFiles%\Python314\python.exe"
echo Instalacao de NumPy, MetaTrader5 e DuckDB em dependencias.
echo O instalador usa a internet para baixar os pacotes. Feche a Mesa antes de atualizar.
"%py%" -I -B -X utf8 -c "import sys, sysconfig; sys.exit(0 if sys.implementation.name=='cpython' and sys.version_info[:2]==(3,14) and sysconfig.get_platform()=='win-amd64' and not sysconfig.get_config_var('Py_GIL_DISABLED') else 1)"
if errorlevel 1 (
    echo Instale o Python 3.14 padrao de 64 bits para Windows x64 e tente novamente.
    goto falha
)
"%py%" -I -B -X utf8 -m pip --isolated --disable-pip-version-check install --only-binary=:all: --no-cache-dir --no-compile --upgrade --target ".\dependencias" --requirement ".\requirements.txt"
if errorlevel 1 goto falha
"%py%" -I -B -X utf8 -c "import sys, pathlib; d=pathlib.Path('dependencias').resolve(); sys.path.insert(0,str(d)); import numpy,MetaTrader5,duckdb; from importlib.metadata import version; mods=(numpy,MetaTrader5,duckdb); pins=[s.split('==') for s in pathlib.Path('requirements.txt').read_text(encoding='utf8').splitlines() if '==' in s]; sys.exit(0 if all(pathlib.Path(m.__file__).resolve().is_relative_to(d) for m in mods) and all(version(k)==v for k,v in pins) else 1)"
if errorlevel 1 goto falha
echo Pacotes locais conferidos. O terminal da XP permanece independente.
set "resultado=0"
goto fim
:falha
echo Nao foi possivel concluir a instalacao. Confira as mensagens acima.
set "resultado=1"
:fim
if /I not "%~1"=="--sem-pausa" pause
popd
endlocal & exit /b %resultado%
