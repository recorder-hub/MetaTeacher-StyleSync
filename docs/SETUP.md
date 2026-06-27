# Setup Notes

## Unreal Engine

1. Create or open an Unreal Engine 5.6 C++ project.
2. Copy `ue_project/Source` and `ue_project/Config` into the project.
3. Import or keep a local MetaHuman-compatible character at `/Game/MetaHumans/NewMetaHumanCharacter`.
4. Compile the project.
5. Run the setup script in the Unreal Python console:

```python
exec(open(r"<PROJECT_DIR>\Saved\MetaTeacher\scripts\prepare_public_release_replace_teacher.py", encoding="utf-8").read())
```

If the project is already open and an asset is locked, close the editor and run the script again after reopening.

## Backend

1. Install the Python dependencies used by your local CosyVoice/MEDTalk environment.
2. Set `PYTHON_EXE` to the Python environment used by your local CosyVoice/MEDTalk setup if the default `python` command is not suitable.
3. Start the backend:

```bat
backend\start_backend_v3_style_sync.bat
```

4. In UE, use the dialogue UI endpoint:

```text
http://127.0.0.1:8000/chat
```

## Style labels

The runtime UI uses five classroom-oriented style labels:

- `calm_explain`
- `encouraging_smile`
- `questioning_prompt`
- `correction_serious`
- `thinking_pause`

The backend synchronizes the selected label with dialogue prompt style, speech prompt style, and facial-motion generation.
