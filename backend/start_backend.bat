@echo off
cd /d %~dp0
"D:\anaconda3\python.exe" run_server_profiled.py --host 127.0.0.1 --port 8000 --llm-provider ollama --ollama-model qwen2.5:32b --tts-engine edge --edge-tts-voice zh-CN-XiaoyiNeural --edge-tts-rate=-3%% --edge-tts-pitch=+0Hz --edge-tts-sample-rate 48000
pause
