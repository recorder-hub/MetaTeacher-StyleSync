@echo off
setlocal
cd /d %~dp0

REM Set PYTHON_EXE to the Python environment that can import the local TTS/runtime dependencies.
if "%PYTHON_EXE%"=="" set PYTHON_EXE=python

"%PYTHON_EXE%" run_server_v3.py --host 127.0.0.1 --port 8000 --llm-provider ollama --ollama-model qwen2.5:32b
pause
