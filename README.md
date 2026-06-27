# MetaTeacher-StyleSync

MetaTeacher-StyleSync is a prototype system for style-conditioned digital human teaching. It connects a local dialogue backend with an Unreal Engine runtime so that a digital teacher can respond to user input, switch between classroom-oriented speaking styles, and drive facial animation in real time.

## Overview

The project focuses on five teacher-style labels:

- Calm Explain
- Encouraging Smile
- Questioning Prompt
- Correction Serious
- Thinking Pause

Each style is used consistently by the dialogue backend and the Unreal Engine frontend. The current runtime includes a style selector, chat interface, speech/motion response pipeline, gaze behavior, and Control Rig based facial playback.

## System Components

The prototype is built around the following components:

- **LLM dialogue**: the backend supports a local Ollama-based LLM interface. The default local model configuration used in development is `qwen2.5:32b`.
- **Speech synthesis**: CosyVoice3 is used as the main TTS engine for generating teacher speech.
- **Facial motion generation**: MEDTalk is used to produce MetaHuman-style 174D facial-controller motion. The runtime combines MEDTalk neutral/style-anchor motion with the StyleSync residual module and converts the result into UE-playable SafeValue Control Rig data.
- **Teacher utterance source**: EduChat is used as a source of Chinese classroom-style teacher utterances for pseudo-supervised data construction.
- **Rendering/runtime**: Unreal Engine, MetaHuman-compatible characters, and Control Rig are used for interactive digital human playback.

## Repository Layout

- `backend`: local Python backend for dialogue, style selection, and runtime response orchestration.
- `ue_project/Source`: Unreal Engine C++ components for the dialogue UI, gaze control, and facial playback.
- `ue_project/Config`: Unreal Engine project configuration.
- `ue_project/Saved/MetaTeacher/scripts`: utility scripts for setting up and testing the runtime pipeline.
- `docs`: setup notes and asset usage notes.

## Quick Start

Start the backend:

```bat
backend\start_backend_v3_style_sync.bat
```

The Unreal frontend expects the local chat endpoint:

```text
http://127.0.0.1:8000/chat
```

Open the Unreal project, compile the C++ module, and add the dialogue UI actor to the target level. If you use a local MetaHuman-compatible character, run the setup script from the Unreal Python console:

```python
exec(open(r"<PROJECT_DIR>\Saved\MetaTeacher\scripts\prepare_public_release_replace_teacher.py", encoding="utf-8").read())
```

## Notes

This repository is intended to share the implementation structure of the MetaTeacher-StyleSync prototype. Runtime quality depends on the local speech synthesis, facial-motion generation, and Unreal Engine assets configured on the user's machine.
