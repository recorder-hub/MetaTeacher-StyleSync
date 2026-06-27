# MetaTeacher / StyleSync

MetaTeacher is a prototype for style-conditioned conversation, speech synthesis, and 3D facial-animation playback for digital human teachers. The released code contains the Unreal Engine C++ runtime components, local dialogue backend, SafeValue facial-motion conversion scripts, and the paper source used for the StyleSync manuscript.

## What is included

- `ue_project/Source`: Unreal Engine C++ runtime code for dialogue UI, gaze control, Control Rig/SafeValue playback, and teacher behavior components.
- `ue_project/Config`: Unreal Engine project configuration.
- `ue_project/Saved/MetaTeacher/scripts`: selected UE Python setup and conversion scripts.
- `backend`: local Python backend for dialogue, style selection, speech/motion orchestration, and SafeValue conversion.
- `paper`: LaTeX source and figures for the current manuscript.
- `docs`: setup notes and asset-release policy.

## What is not included

This public package intentionally excludes MetaHuman assets, custom character meshes, grooms, clothing, materials, textures, generated audio, generated motion JSON, cache folders, logs, and binary build products. These assets are not required to understand the code and should not be uploaded to a public repository without the corresponding license and permission.

## Local asset requirement

To run the UE demo locally, import or keep a MetaHuman-compatible character at:

```text
/Game/MetaHumans/NewMetaHumanCharacter
```

Then run the setup script in Unreal Editor to bind the local character to the expected teacher blueprint path:

```python
exec(open(r"<PROJECT_DIR>\Saved\MetaTeacher\scripts\prepare_public_release_replace_teacher.py", encoding="utf-8").read())
```

For a clean public clone, copy the script from:

```text
ue_project/Saved/MetaTeacher/scripts/prepare_public_release_replace_teacher.py
```

and update the local project path in the script if necessary.

## Backend quick start

The current V3 style-sync backend entry point is:

```bat
backend\start_backend_v3_style_sync.bat
```

The UE dialogue UI expects a local backend endpoint compatible with:

```text
http://127.0.0.1:8000/chat
```

The backend may depend on local installations of CosyVoice, MEDTalk, and generated model/data files. Those heavyweight models and datasets are not included in this public package.

## Paper package

The LaTeX source is under:

```text
paper\main.tex
```

The algorithm uses `\texttt{label_bases}` and `\texttt{metadata}` because they are data object names in pseudocode, not mathematical variables.

## GitHub release note

Before publishing, verify that the repository does not contain:

- `Content/MetaHumans`
- custom character folders
- `.uasset` or `.umap` files containing private character assets
- `Binaries`, `Intermediate`, `DerivedDataCache`, `.vs`, `Saved/Logs`
- generated speech, generated motion JSON, and local model weights

