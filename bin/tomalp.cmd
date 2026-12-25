@echo off
rem TOMALP'i her klasorden baslatir. Bu klasor (bin) kullanici PATH'ine eklidir.
rem %~dp0 = bu dosyanin bulundugu klasor (sonunda \ ile); proje klasoru onun bir ustu.
rem %* = "tomalp --manual" gibi verilen ekleri aynen main.py'ye iletir.
setlocal
set "TOMALP_HOME=%~dp0.."
set "PYTHONIOENCODING=utf-8"
rem Python 'assistant' paketini hangi klasorde olursak olalim proje klasorunde bulsun.
set "PYTHONPATH=%TOMALP_HOME%"
"%TOMALP_HOME%\.venv\Scripts\python.exe" -m assistant.main %*
