@echo off
cd /d "%~dp0"
title CLC Photo Tagger
python photo_tagger.py
if errorlevel 1 pause
