@echo off
rem Por padrao os backups ficam na instalacao. Para usar outro disco, defina
rem MESA_ARQUIVO_FRIO no ambiente ou no arquivo opcional discos.local.cmd.
if exist "%~dp0discos.local.cmd" call "%~dp0discos.local.cmd"
