@echo off
REM Legacy backend entry. The V3 StyleSync + CosyVoice path is start_backend_v3_style_sync.bat.
cd /d %~dp0
if "%PYTHON_EXE%"=="" set PYTHON_EXE=python
"%PYTHON_EXE%" run_server_profiled.py --host 127.0.0.1 --port 8000 --llm-provider ollama --ollama-model qwen2.5:32b
pause
