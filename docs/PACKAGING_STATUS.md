# Packaging Status

Generated package:

```text
D:\github_proj\metateacher_public_release.zip
```

Paper package:

```text
C:\Users\Admin\Downloads\metateacher_CAC2026_stylesync_v5_english_overleaf__3_fixed.zip
```

## Paper changes

- `label_bases` and `metadata` are formatted as `\texttt{label\_bases}` and `\texttt{metadata}` in pseudocode.
- They are data object names, not mathematical variables, so they should not be italic.
- Table V uses `Controller Count` instead of `Controls` to avoid ambiguity.

## UE copy status

Target project:

```text
D:\ue_proj\ccc - 副本
```

The setup script was written to:

```text
D:\ue_proj\ccc - 副本\Saved\MetaTeacher\scripts\prepare_public_release_replace_teacher.py
```

The first commandlet run executed the cleanup script, but `BP_teacher_1.uasset` was locked because the same UE copy project was open in Unreal Editor. As a result, deleting old character assets partly succeeded, but duplicating `/Game/MetaHumans/NewMetaHumanCharacter/BP_NewMetaHumanCharacter` to `/Game/MetaHumans/teacher/BP_teacher_1` did not complete.

After closing Unreal Editor for `D:\ue_proj\ccc - 副本`, rerun:

```powershell
& "D:\software\UE_5.6\Engine\Binaries\Win64\UnrealEditor-Cmd.exe" "D:\ue_proj\ccc - 副本\ccc.uproject" -run=pythonscript -script="D:/ue_proj/ccc - 副本/Saved/MetaTeacher/scripts/prepare_public_release_replace_teacher.py" -unattended -nop4 -nosplash
```

## Public release contents

Included:

- UE C++ source.
- UE config.
- selected UE Python scripts.
- Python backend source.
- paper source and figures.
- setup and asset notices.

Excluded:

- `.uasset` and `.umap` files.
- MetaHuman assets.
- custom character meshes, textures, materials, clothing, and grooms.
- generated audio, video, JSON, datasets, weights, logs, caches, and build folders.

