from pathlib import Path

import unreal


TARGET_MAP = "/Game/NewMap2"
ACTOR_LABEL = "MetaTeacherControlRigTransformJsonPlayer"
OUT_PATH = Path(r"D:\ue_proj\ccc\Saved\MetaTeacher\controlrig_transform_json_player_setup.txt")


def log(message):
    text = "[MetaTeacherControlRigTransformSetup] " + message
    unreal.log(text)
    print(text)


def main():
    subsystem = unreal.get_editor_subsystem(unreal.LevelEditorSubsystem)
    if not subsystem.load_level(TARGET_MAP):
        raise RuntimeError(f"Failed to load {TARGET_MAP}")

    actor_class = unreal.load_class(None, "/Script/ccc.MetaTeacherControlRigTransformJsonPlayer")
    if not actor_class:
        raise RuntimeError("Could not load /Script/ccc.MetaTeacherControlRigTransformJsonPlayer. Compile the project first.")

    existing = []
    for actor in unreal.EditorLevelLibrary.get_all_level_actors():
        if actor.get_actor_label() == ACTOR_LABEL or actor.get_class() == actor_class:
            existing.append(actor)

    if existing:
        actor = existing[0]
        for duplicate in existing[1:]:
            unreal.EditorLevelLibrary.destroy_actor(duplicate)
        log(f"Updating existing actor; removed {max(0, len(existing) - 1)} duplicate(s)")
    else:
        actor = unreal.EditorLevelLibrary.spawn_actor_from_class(
            actor_class,
            unreal.Vector(0.0, 0.0, 120.0),
            unreal.Rotator(0.0, 0.0, 0.0),
        )
        if not actor:
            raise RuntimeError("Failed to spawn MetaTeacherControlRigTransformJsonPlayer")
        log("Spawned ControlRig Transform JSON player")

    actor.set_actor_label(ACTOR_LABEL, mark_dirty=True)
    actor.set_editor_property("JsonPath", "D:/ue_proj/ccc/Saved/MetaTeacher/controlrig_transform_probe.json")
    actor.set_editor_property("TargetActorNameContains", "BP_teacher")
    actor.set_editor_property("ControlRigComponentName", "FaceRuntimeControlRig")
    actor.set_editor_property("bAutoLoadAndPlayOnBeginPlay", True)
    actor.set_editor_property("bLoop", True)
    actor.set_editor_property("bUseWorldSpace", True)
    actor.set_editor_property("bShowDebugMessages", True)
    actor.set_editor_property("bInterpolateFrames", True)
    actor.set_editor_property("bEnableOutputSmoothing", True)
    actor.set_editor_property("OutputSmoothingSpeed", 18.0)

    unreal.EditorLevelLibrary.save_current_level()
    OUT_PATH.write_text(
        "\n".join(
            [
                f"map={TARGET_MAP}",
                f"actor_label={ACTOR_LABEL}",
                "JsonPath=D:/ue_proj/ccc/Saved/MetaTeacher/controlrig_transform_probe.json",
                "TargetActorNameContains=BP_teacher",
                "ControlRigComponentName=FaceRuntimeControlRig",
                "bAutoLoadAndPlayOnBeginPlay=True",
                "bLoop=True",
                "bUseWorldSpace=True",
                "bShowDebugMessages=True",
                "bInterpolateFrames=True",
                "bEnableOutputSmoothing=True",
                "OutputSmoothingSpeed=18.0",
            ]
        ),
        encoding="utf-8",
    )
    log(f"Saved {TARGET_MAP}; wrote {OUT_PATH}")


main()
