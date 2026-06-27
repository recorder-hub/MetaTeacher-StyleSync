@echo off
cd /d F:\MetaTeacherDialogueBackend
F:\CosyVoice3\env_gpu\python.exe run_server_v3.py --host 127.0.0.1 --port 8000 --llm-provider ollama --ollama-model qwen2.5:32b
