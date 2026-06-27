# MetaTeacher Dialogue Backend

Minimal local Python backend for the UE dialogue panel.

This version does four things:

1. Receives UE chat input at `POST /chat`.
2. Calls the local Ollama model by default.
3. Returns valid JSON with `reply_text`, `wav_path`, `total_tokens`, and `last_tokens`.
4. Generates a local wav file with Edge Neural TTS by default, with Windows SAPI as fallback.

No FastAPI or third-party package is required.

Detected local model setup:

```text
Ollama API: http://127.0.0.1:11434
Default model: qwen2.5:32b
Model files: C:\Users\Admin\.ollama\models
```

## Run

For the full current flow with uploaded teacher style profiles, run:

```powershell
cd F:\MetaTeacherDialogueBackend
python run_server_profiled.py --host 127.0.0.1 --port 8000 --llm-provider ollama --ollama-model qwen2.5:32b --tts-engine edge --edge-tts-voice zh-CN-XiaoxiaoNeural --edge-tts-rate=-5% --edge-tts-pitch=+0Hz
```

The older fixed-behavior server is still available as:

```powershell
python run_server.py --host 127.0.0.1 --port 8000 --llm-provider ollama --ollama-model qwen2.5:32b --tts-engine edge
```

Or double-click:

```text
F:\MetaTeacherDialogueBackend\start_backend.bat
```

UE `NewMap2` currently posts to:

```text
http://127.0.0.1:8000/chat
```

## Test

In another terminal:

```powershell
cd F:\MetaTeacherDialogueBackend
python test_client.py
```

Expected response shape:

```json
{
  "ok": true,
  "session_id": "test",
  "reply_text": "...",
  "wav_path": "F:/MetaTeacherDialogueBackend/outputs/tts/reply_....wav",
  "total_tokens": 40,
  "last_tokens": 40,
  "llm_engine": "ollama:qwen2.5:32b",
  "tts_engine": "edge_tts:zh-CN-XiaoxiaoNeural:rate=-5%:pitch=+0Hz",
  "warnings": []
}
```

## UE Integration State

The UE dialogue panel posts to this backend, receives `reply_text` and `wav_path`,
sets `BP_teacher.PathToWav`, and calls the existing playback path so A2F/ACE can
consume the generated wav.

## Style Upload Flow

Run `run_server_profiled.py` and open:

```text
http://127.0.0.1:8000/style
```

The local web page lets a user upload a teacher video. The backend then:

1. saves the uploaded video under `outputs/style_uploads/<job_id>/input/`
2. runs `teacher_style_profile/extract_style.py`
3. writes the extracted profile under `outputs/style_uploads/<job_id>/style_profile/`
4. activates the new `style_profile.json` only when `stable_profile_reliable=true`
5. uses the active style profile for later `/chat` behavior generation
6. queues a dialogue-panel system message so the next chat turn shows that the style has changed
7. exposes a style revision on `GET /style/current` so the UE dialogue panel can show the style-change notice immediately by polling
8. writes proxy-derived `gaze_style_playback` into `Saved/MetaTeacher/head_motion_plan.json`, where UE can tune eye micro-motion strength and timing

Useful endpoints:

```text
GET  /style/current
POST /style/upload
POST /chat
```

The upload extractor currently uses:

```text
D:/anaconda3/envs/py311/python.exe
```

because that local environment already has `numpy`, `opencv-python`, and `mediapipe`.

The current upload-time reliability threshold is intentionally relaxed to:

```text
--min-stable-duration 25 --min-stable-segments 1
```

so a clean 30-second clip is not rejected just because sampled stable duration lands at `29.9s`.

## Notes

- If Ollama fails, the backend falls back to the mock template and includes the Ollama error in `warnings`.
- Edge Neural TTS is the default for a more natural voice. It writes a temporary MP3 and converts it to PCM WAV with `ffmpeg` for UE/A2F.
- If Edge TTS fails, the backend falls back to Windows SAPI. If Windows SAPI also fails, the backend writes a short fallback beep wav so `wav_path` still points to an existing file.
- The backend disables proxies for Ollama requests because local `127.0.0.1` proxy routing caused HTTP 502 on this machine.
