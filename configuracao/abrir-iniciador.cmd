@echo off
setlocal
call "%~dp0discos.cmd"
pushd "%~dp0..\aplicacao" || exit /b 1
set "mesa_pythonw=%ProgramFiles%\Python314\pythonw.exe"
if not exist "%mesa_pythonw%" (
    where pythonw.exe >nul 2>&1 || goto sem_python
    set "mesa_pythonw=pythonw.exe"
)
start "" "%mesa_pythonw%" -B -X utf8 "%CD%\iniciador.py" --modo "%~1"
set "mesa_resultado=%errorlevel%"
popd
exit /b %mesa_resultado%

:sem_python
echo Para abrir o iniciador, instale Python 3.14 para Windows com Tcl/Tk.
pause
popd
exit /b 1
