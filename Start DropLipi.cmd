@echo off
setlocal
cd /d "%~dp0"
title DropLipi - file sharing
python -B app.py
if errorlevel 1 pause
