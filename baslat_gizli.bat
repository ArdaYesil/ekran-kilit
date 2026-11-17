@echo off
REM Ekran Kilit'i pencere acmadan sistem tepsisinde acar (koruma kapali baslar).
cd /d "%~dp0"
start "" pythonw "%~dp0arayuz.pyw" --gizli
