import sys
from pathlib import Path

import unreal


SOURCE_MAP = "/Game/NewMap2"
TARGET_MAP = "/Game/MetaTeacher/MEDTalkPreviewFull"
DRIVER_CLASS_PATH = "/Script/ccc.MetaTeacherMorphDriver"
DRIVER_LABEL = "MEDTalkPreviewDriver"
AUDIO_LABEL = "MEDTalkPreviewAudio"
CSV_PATH = "D:/ue_proj/ccc/Saved/MetaTeacher/medtalk_angry_preview.csv"
AUDIO_ASSET = "/Game/MetaTeacher/MEDTalkPreviewAssets/MEDTalk_Angry_Test"
RESULT_PATH = Path(
    r"D:\ue_proj\ccc\Saved\MetaTeacher\medtalk_preview_full_setup_result.txt"
)


def log(message):
    text = "[MEDTalkPreviewFull] " + message
    unreal.log(text)
    print(text)


def fail(message):
    unreal.log_error("[MEDTalkPreviewFull] " + message)
    raise RuntimeError(message)


def find_actor(label, actor_class=None):
    for actor in unreal.EditorLevelLibrary.get_all_level_actors():
        if actor.get_actor_label() == label:
            return actor
        if actor_class and actor.get_class() == actor_class:
            return actor
    return None


def create_full_preview_level():
    if not unreal.EditorAssetLibrary.does_asset_exist(SOURCE_MAP):
        fail(f"Source map not found: {SOURCE_MAP}")
    if unreal.EditorAssetLibrary.does_asset_exist(TARGET_MAP):
        fail(f"Target map already exists: {TARGET_MAP}")

    subsystem = unreal.get_editor_subsystem(unreal.LevelEditorSubsystem)
    if not subsystem.new_level_from_template(TARGET_MAP, SOURCE_MAP):
        fail(f"Could not create {TARGET_MAP} from {SOURCE_MAP}")
    log(f"Created full map from template: {TARGET_MAP}")


def configure_driver():
    driver_class = unreal.load_class(None, DRIVER_CLASS_PATH)
    if not driver_class:
        fail(f"Could not load driver class: {DRIVER_CLASS_PATH}")

    actor = find_actor(DRIVER_LABEL, driver_class)
    if not actor:
        actor = unreal.EditorLevelLibrary.spawn_actor_from_class(
            driver_class,
            unreal.Vector(1500.0, -600.0, -200.0),
            unreal.Rotator(0.0, 0.0, 0.0),
        )
    if not actor:
        fail("Could not spawn MEDTalk MorphDriver")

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


def configure_audio():
    sound = unreal.load_asset(AUDIO_ASSET)
    if not sound:
        log(f"Audio asset unavailable; continuing without preview audio: {AUDIO_ASSET}")
        return None

    actor = find_actor(AUDIO_LABEL)
    if not actor:
        actor = unreal.EditorLevelLibrary.spawn_actor_from_class(
            unreal.AmbientSound,
            unreal.Vector(1500.0, -500.0, -155.0),
            unreal.Rotator(0.0, 0.0, 0.0),
        )
    if not actor:
        fail("Could not spawn preview audio actor")

    actor.set_actor_label(AUDIO_LABEL, mark_dirty=True)
    component = actor.get_component_by_class(unreal.AudioComponent)
    if not component:
        fail("Preview audio actor has no AudioComponent")
    component.set_editor_property("sound", sound)
    component.set_editor_property("auto_activate", True)
    log("Configured preview audio")
    return actor


def main():
    if not Path(CSV_PATH).is_file():
        fail(f"MEDTalk preview CSV not found: {CSV_PATH}")

    create_full_preview_level()
    driver = configure_driver()
    audio = configure_audio()

    unreal.EditorLevelLibrary.save_current_level()

    actor_labels = [
        actor.get_actor_label()
        for actor in unreal.EditorLevelLibrary.get_all_level_actors()
    ]
    teacher_matches = [
        label for label in actor_labels if label.startswith("BP_teacher_1")
    ]
    if not teacher_matches:
        fail("Full preview map does not contain BP_teacher_1")

    result = [
        f"map={TARGET_MAP}",
        f"loaded_actor_count={len(actor_labels)}",
        f"teacher={teacher_matches[0]}",
        f"driver={driver.get_actor_label()}",
        f"audio={audio.get_actor_label() if audio else 'not_configured'}",
        f"csv={CSV_PATH}",
    ]
    RESULT_PATH.write_text("\n".join(result), encoding="utf-8")
    log("Full MEDTalk UE preview setup completed")


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        unreal.log_error("[MEDTalkPreviewFull] Failed: " + str(exc))
        print("[MEDTalkPreviewFull] Failed: " + str(exc))
        sys.exit(1)
