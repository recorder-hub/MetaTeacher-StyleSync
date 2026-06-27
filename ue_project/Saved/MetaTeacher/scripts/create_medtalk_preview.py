import sys
from pathlib import Path

import unreal


SOURCE_MAP = "/Game/NewMap2"
TARGET_MAP = "/Game/MetaTeacher/MEDTalkPreview"
DRIVER_CLASS_PATH = "/Script/ccc.MetaTeacherMorphDriver"
DRIVER_LABEL = "MEDTalkPreviewDriver"
AUDIO_LABEL = "MEDTalkPreviewAudio"
CSV_PATH = "D:/ue_proj/ccc/Saved/MetaTeacher/medtalk_angry_preview.csv"
AUDIO_SOURCE = r"D:\MEDTalk\assets\audio\angry_gd01_001_006.wav"
AUDIO_DESTINATION = "/Game/MetaTeacher/MEDTalkPreviewAssets"
AUDIO_ASSET = AUDIO_DESTINATION + "/MEDTalk_Angry_Test"
RESULT_PATH = Path(r"D:\ue_proj\ccc\Saved\MetaTeacher\medtalk_preview_setup_result.txt")


def log(message):
    text = "[MEDTalkPreviewSetup] " + message
    unreal.log(text)
    print(text)


def fail(message):
    unreal.log_error("[MEDTalkPreviewSetup] " + message)
    raise RuntimeError(message)


def ensure_preview_map():
    if not unreal.EditorAssetLibrary.does_asset_exist(SOURCE_MAP):
        fail(f"Source map not found: {SOURCE_MAP}")

    if unreal.EditorAssetLibrary.does_asset_exist(TARGET_MAP):
        log(f"Reusing preview map: {TARGET_MAP}")
        return

    duplicated = unreal.EditorAssetLibrary.duplicate_asset(SOURCE_MAP, TARGET_MAP)
    if not duplicated:
        fail(f"Failed to duplicate {SOURCE_MAP} to {TARGET_MAP}")
    unreal.EditorAssetLibrary.save_asset(TARGET_MAP, only_if_is_dirty=False)
    log(f"Duplicated map: {SOURCE_MAP} -> {TARGET_MAP}")


def ensure_audio_asset():
    existing = unreal.load_asset(AUDIO_ASSET)
    if existing:
        log(f"Reusing audio asset: {AUDIO_ASSET}")
        return existing

    source = Path(AUDIO_SOURCE)
    if not source.is_file():
        fail(f"Audio source not found: {source}")

    task = unreal.AssetImportTask()
    task.set_editor_property("filename", str(source))
    task.set_editor_property("destination_path", AUDIO_DESTINATION)
    task.set_editor_property("destination_name", "MEDTalk_Angry_Test")
    task.set_editor_property("automated", True)
    task.set_editor_property("replace_existing", False)
    task.set_editor_property("save", True)

    unreal.AssetToolsHelpers.get_asset_tools().import_asset_tasks([task])
    imported = unreal.load_asset(AUDIO_ASSET)
    if not imported:
        fail(f"Audio import failed: {AUDIO_ASSET}")
    log(f"Imported audio: {AUDIO_ASSET}")
    return imported


def find_actor(label, actor_class=None):
    for actor in unreal.EditorLevelLibrary.get_all_level_actors():
        if actor.get_actor_label() == label:
            return actor
        if actor_class and actor.get_class() == actor_class:
            return actor
    return None


def configure_driver():
    driver_class = unreal.load_class(None, DRIVER_CLASS_PATH)
    if not driver_class:
        fail(f"Could not load class: {DRIVER_CLASS_PATH}")

    actor = find_actor(DRIVER_LABEL, driver_class)
    if not actor:
        actor = unreal.EditorLevelLibrary.spawn_actor_from_class(
            driver_class,
            unreal.Vector(0.0, 0.0, 100.0),
            unreal.Rotator(0.0, 0.0, 0.0),
        )
        if not actor:
            fail("Failed to spawn MEDTalk preview driver")
        log("Spawned MEDTalk preview driver")

    actor.set_actor_label(DRIVER_LABEL, mark_dirty=True)
    actor.set_editor_property("TargetActorLabelPrefix", "BP_teacher_1")
    actor.set_editor_property("CsvAbsolutePath", CSV_PATH)
    actor.set_editor_property("bLoop", True)
    actor.set_editor_property("bAutoPlay", True)
    actor.set_editor_property("ValueScale", 1.0)
    actor.set_editor_property("BlinkScale", 1.0)
    actor.set_editor_property("JawScale", 1.0)
    log("Configured MorphDriver for BP_teacher_1")
    return actor


def configure_audio(sound):
    actor = find_actor(AUDIO_LABEL)
    if not actor:
        actor = unreal.EditorLevelLibrary.spawn_actor_from_class(
            unreal.AmbientSound,
            unreal.Vector(1500.0, -500.0, -120.0),
            unreal.Rotator(0.0, 0.0, 0.0),
        )
        if not actor:
            fail("Failed to spawn MEDTalk preview audio actor")
        log("Spawned MEDTalk preview audio actor")

    actor.set_actor_label(AUDIO_LABEL, mark_dirty=True)
    audio_component = actor.get_component_by_class(unreal.AudioComponent)
    if not audio_component:
        fail("AmbientSound has no AudioComponent")
    audio_component.set_editor_property("sound", sound)
    audio_component.set_editor_property("auto_activate", True)
    log("Configured preview audio to auto play")
    return actor


def main():
    csv_file = Path(CSV_PATH)
    if not csv_file.is_file():
        fail(f"Converted MEDTalk CSV not found: {csv_file}")

    ensure_preview_map()
    sound = ensure_audio_asset()

    subsystem = unreal.get_editor_subsystem(unreal.LevelEditorSubsystem)
    if not subsystem.load_level(TARGET_MAP):
        fail(f"Failed to load preview map: {TARGET_MAP}")

    driver = configure_driver()
    audio_actor = configure_audio(sound)
    unreal.EditorLevelLibrary.save_current_level()

    result = [
        f"map={TARGET_MAP}",
        f"driver={driver.get_actor_label()}",
        f"csv={CSV_PATH}",
        "target_actor_prefix=BP_teacher_1",
        f"audio_actor={audio_actor.get_actor_label()}",
        f"audio_asset={AUDIO_ASSET}",
        "loop=true",
        "autoplay=true",
    ]
    RESULT_PATH.write_text("\n".join(result), encoding="utf-8")
    log("MEDTalk UE preview setup completed")


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        unreal.log_error("[MEDTalkPreviewSetup] Failed: " + str(exc))
        print("[MEDTalkPreviewSetup] Failed: " + str(exc))
        sys.exit(1)
