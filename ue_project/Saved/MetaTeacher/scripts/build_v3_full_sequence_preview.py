from __future__ import annotations

import importlib.util
import json
import time
from pathlib import Path

import unreal


BUILDER_PATH = Path(r"D:\ue_proj\ccc\Saved\MetaTeacher\scripts\create_medtalk_174d_control_rig_preview.py")
IMPORT_RESULT = Path(r"D:\ue_proj\ccc\Saved\MetaTeacher\medtalk_174d_preview_result.json")
RESULT_PATH = Path(r"D:\ue_proj\ccc\Saved\MetaTeacher\v3_sequence_preview_result.json")

STYLE_NAME = "correction_serious"
STYLE_CONFIG = {
    "calm_explain": {
        "asset": "/Game/MetaTeacher/MEDTalk/LS_MEDTalk_V3_Sample000001_CalmExplain_Full",
        "motion": r"E:\SyntheticTeacherExpressionDataset\teacher_style_residual_v3\inference\sample_000001\calm_explain\sample_000001_calm_explain_v3.txt",
    },
    "encouraging_smile": {
        "asset": "/Game/MetaTeacher/MEDTalk/LS_MEDTalk_V3_Sample000001_EncouragingSmile_Full",
        "motion": r"E:\SyntheticTeacherExpressionDataset\teacher_style_residual_v3\inference\sample_000001\encouraging_smile\sample_000001_encouraging_smile_v3.txt",
    },
    "questioning_prompt": {
        "asset": "/Game/MetaTeacher/MEDTalk/LS_MEDTalk_V3_Sample000001_QuestioningPrompt_Full",
        "motion": r"E:\SyntheticTeacherExpressionDataset\teacher_style_residual_v3\inference\sample_000001\questioning_prompt\sample_000001_questioning_prompt_v3.txt",
    },
    "correction_serious": {
        "asset": "/Game/MetaTeacher/MEDTalk/LS_MEDTalk_V3_Sample000001_CorrectionSerious_Full",
        "motion": r"E:\SyntheticTeacherExpressionDataset\teacher_style_residual_v3\inference\sample_000001\correction_serious\sample_000001_correction_serious_v3.txt",
    },
    "thinking_pause": {
        "asset": "/Game/MetaTeacher/MEDTalk/LS_MEDTalk_V3_Sample000001_ThinkingPause_Full",
        "motion": r"E:\SyntheticTeacherExpressionDataset\teacher_style_residual_v3\inference\sample_000001\thinking_pause\sample_000001_thinking_pause_v3.txt",
    },
}


def load_builder():
    spec = importlib.util.spec_from_file_location("medtalk_rebuild_preview", str(BUILDER_PATH))
    module = importlib.util.module_from_spec(spec)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"Could not load builder script: {BUILDER_PATH}")
    spec.loader.exec_module(module)
    return module


def backup_asset_if_exists(asset_path: str) -> str | None:
    if not unreal.EditorAssetLibrary.does_asset_exist(asset_path):
        return None
    backup_path = f"{asset_path}_bak_{time.strftime('%Y%m%d_%H%M%S')}"
    if not unreal.EditorAssetLibrary.duplicate_asset(asset_path, backup_path):
        raise RuntimeError(f"Failed to back up existing asset {asset_path} -> {backup_path}")
    unreal.log(f"[V3Preview] Backed up existing sequence: {backup_path}")
    return backup_path


def remove_asset_if_exists(asset_path: str) -> str | None:
    backup_path = backup_asset_if_exists(asset_path)
    if unreal.EditorAssetLibrary.does_asset_exist(asset_path):
        if not unreal.EditorAssetLibrary.delete_asset(asset_path):
            raise RuntimeError(f"Failed to delete old preview asset after backup: {asset_path}")
        unreal.log(f"[V3Preview] Removed old preview sequence before rebuild: {asset_path}")
    return backup_path


def build(style_name: str = STYLE_NAME) -> dict:
    if style_name not in STYLE_CONFIG:
        raise RuntimeError(f"Unknown V3 preview style: {style_name}")

    cfg = STYLE_CONFIG[style_name]
    motion_path = Path(cfg["motion"])
    if not motion_path.exists() or motion_path.stat().st_size <= 0:
        raise RuntimeError(f"Missing V3 motion: {motion_path}")

    sequence_path = cfg["asset"]
    backup_path = remove_asset_if_exists(sequence_path)

    builder = load_builder()
    builder.MEDTALK_DATA = motion_path
    builder.SEQUENCE_NAME = sequence_path.rsplit("/", 1)[-1]
    builder.SEQUENCE_PATH = sequence_path
    builder.RESULT_PATH = RESULT_PATH
    builder.SEQUENCE_ACTOR_LABEL = f"LSA_MEDTalk_V3_{style_name}"
    builder.AUDIO_ACTOR_LABEL = f"MEDTalkV3PreviewAudio_{style_name}"

    names, rows = builder.read_medtalk_data()
    _teacher, face = builder.find_teacher_and_face()
    sequence = builder.create_sequence(len(rows))
    unreal.log(
        f"[V3Preview] Building {style_name}: frames={len(rows)}, sequence={sequence_path}"
    )

    key_result = builder.key_control_rig(sequence, face, names, rows)

    sequence.set_playback_start(0)
    sequence.set_playback_end(len(rows))
    unreal.EditorAssetLibrary.save_asset(sequence_path, only_if_is_dirty=False)
    unreal.LevelSequenceEditorBlueprintLibrary.open_level_sequence(sequence)
    unreal.LevelSequenceEditorBlueprintLibrary.refresh_current_level_sequence()

    result = {
        "style": style_name,
        "sequence_path": sequence_path,
        "motion_path": str(motion_path),
        "backup_path": backup_path,
        "frames": len(rows),
        **key_result,
        "result_asset_hint": f"Open Level Sequence: {sequence_path}",
        "timestamp": time.strftime("%Y-%m-%d %H:%M:%S"),
    }
    RESULT_PATH.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    unreal.log(f"[V3Preview] Done: {json.dumps(result, ensure_ascii=False)}")
    return result


build()
