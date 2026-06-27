# Backend

This folder contains the local dialogue backend used by the MetaTeacher-StyleSync prototype.

## Role

The backend receives chat requests from Unreal Engine, selects the current teacher style, calls the local language model, generates speech with CosyVoice, and returns runtime information that the UE side can use for speech and facial playback.

## Main Components

- **LLM**: local Ollama interface, with `qwen2.5:32b` used as the default development model.
- **TTS**: CosyVoice3 for Chinese teacher speech generation.
- **Facial motion**: MEDTalk-derived controller motion and StyleSync residual motion are prepared for UE playback through SafeValue Control Rig JSON.
- **Teacher text source**: EduChat-style teacher utterances are used during pseudo-supervised data construction.

## Run

```bat
start_backend_v3_style_sync.bat
```

The UE dialogue actor sends requests to:

```text
http://127.0.0.1:8000/chat
```

Local paths for CosyVoice, MEDTalk, model weights, and generated outputs should be configured on the user's machine before running the full pipeline.
