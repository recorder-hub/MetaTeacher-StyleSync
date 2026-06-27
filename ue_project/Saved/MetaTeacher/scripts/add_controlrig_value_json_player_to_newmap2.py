from pathlib import Path

import unreal


TARGET_MAP = "/Game/NewMap2"
ACTOR_LABEL = "MetaTeacherControlRigValueJsonPlayer"
OUT_PATH = Path(r"D:\ue_proj\ccc\Saved\MetaTeacher\controlrig_value_json_player_setup.txt")


def log(message):
    text = "[MetaTeacherControlRigValueSetup] " + message
    unreal.log(text)
    print(text)


def set_if_exists(actor, prop, value):
    try:
        actor.set_editor_property(prop, value)
        return True
    except Exception as exc:
        log(f"Could not set {prop}: {exc}")
        return False


def main():
    subsystem = unreal.get_editor_subsystem(unreal.LevelEditorSubsystem)
    if not subsystem.load_level(TARGET_MAP):
        raise RuntimeError(f"Failed to load {TARGET_MAP}")

    actor_class = unreal.load_class(None, "/Script/ccc.MetaTeacherControlRigValueJsonPlayer")
    if not actor_class:
        raise RuntimeError("Could not load /Script/ccc.MetaTeacherControlRigValueJsonPlayer. Compile the project first.")
    transform_actor_class = unreal.load_class(None, "/Script/ccc.MetaTeacherControlRigTransformJsonPlayer")

    existing = []
    transform_disabled = 0
    for actor in unreal.EditorLevelLibrary.get_all_level_actors():
        if actor.get_actor_label() == ACTOR_LABEL or actor.get_class() == actor_class:
            existing.append(actor)
        if transform_actor_class and actor.get_class() == transform_actor_class:
            set_if_exists(actor, "bAutoLoadAndPlayOnBeginPlay", False)
            set_if_exists(actor, "bLoop", False)
            set_if_exists(actor, "bShowDebugMessages", False)
            transform_disabled += 1

    if existing:
        actor = existing[0]
        for duplicate in existing[1:]:
            unreal.EditorLevelLibrary.destroy_actor(duplicate)
        log(f"Updating existing value player; removed {max(0, len(existing) - 1)} duplicate(s)")
    else:
        actor = unreal.EditorLevelLibrary.spawn_actor_from_class(
            actor_class,
            unreal.Vector(0.0, 0.0, 150.0),
            unreal.Rotator(0.0, 0.0, 0.0),
        )
        if not actor:
            raise RuntimeError("Failed to spawn MetaTeacherControlRigValueJsonPlayer")
        log("Spawned ControlRig Value JSON player")

    actor.set_actor_label(ACTOR_LABEL, mark_dirty=True)
    set_if_exists(actor, "JsonPath", "D:/ue_proj/ccc/Saved/MetaTeacher/controlrig_value_probe.json")
    set_if_exists(actor, "TargetActorNameContains", "BP_teacher")
    set_if_exists(actor, "ControlRigComponentName", "FaceRuntimeControlRig")
    set_if_exists(actor, "bAutoLoadAndPlayOnBeginPlay", True)
    set_if_exists(actor, "bLoop", True)
    set_if_exists(actor, "bShowDebugMessages", True)
    set_if_exists(actor, "GlobalValueScale", 1.0)

    unreal.EditorLevelLibrary.save_current_level()
    OUT_PATH.write_text(
        "\n".join(
            [
                f"map={TARGET_MAP}",
                f"actor_label={ACTOR_LABEL}",
                f"disabled_transform_players={transform_disabled}",
                "JsonPath=D:/ue_proj/ccc/Saved/MetaTeacher/controlrig_value_probe.json",
                "TargetActorNameContains=BP_teacher",
                "ControlRigComponentName=FaceRuntimeControlRig",
                "bAutoLoadAndPlayOnBeginPlay=True",
                "bLoop=True",
                "bShowDebugMessages=True",
                "GlobalValueScale=1.0",
            ]
        ),
        encoding="utf-8",
    )
    log(f"Disabled {transform_disabled} Transform JSON player(s)")
    log(f"Saved {TARGET_MAP}; wrote {OUT_PATH}")


main()
