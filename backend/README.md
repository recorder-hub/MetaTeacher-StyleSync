# Backend

This folder contains the local dialogue backend used by the MetaTeacher-StyleSync prototype.

## Role

The backend receives chat requests from Unreal Engine, selects the current teacher style, calls the local language model, generates speech with CosyVoice, and returns runtime information that the UE side can use for speech and facial playback.
The V3 backend also includes an automatic style router that segments generated teacher replies and assigns classroom-expression styles with agreement-based weak supervision. A trained lightweight TF-IDF/logistic-regression router can be built from pseudo-labeled local data.

## Main Components

- **LLM**: local Ollama interface, with `qwen2.5:32b` used as the default development model.
- **TTS**: CosyVoice3 for Chinese teacher speech generation.
- **Facial motion**: MEDTalk-derived controller motion and StyleSync residual motion are prepared for UE playback through SafeValue Control Rig JSON.
- **Teacher text source**: EduChat-style teacher utterances are used during pseudo-supervised data construction.
- **Style routing**: `style_planner.py`, `build_style_router_dataset.py`, and `train_style_router.py` provide the pseudo-labeling and lightweight text-router workflow.

## Run

```bat
start_backend_v3_style_sync.bat
```

The UE dialogue actor sends requests to:

```text
http://127.0.0.1:8000/chat
```

Local paths for CosyVoice, MEDTalk, model weights, and generated outputs should be configured on the user's machine before running the full pipeline.
