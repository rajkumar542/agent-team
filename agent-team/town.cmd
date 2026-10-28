@echo off
rem Windows launcher. Usage: town <command>   (add this folder to PATH to use it anywhere)
set "PYTHONPATH=%~dp0;%PYTHONPATH%"
where py >nul 2>nul
if %errorlevel%==0 (
  py -3 -m town %*
) else (
  python -m town %*
)
