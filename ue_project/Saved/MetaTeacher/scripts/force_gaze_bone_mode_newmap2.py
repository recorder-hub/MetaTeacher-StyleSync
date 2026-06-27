from pathlib import Path

import unreal


TARGET_MAP = "/Game/NewMap2"
ACTOR_CLASS_PATH = "/Script/ccc.MetaTeacherGazeController"
OUT_PATH = Path(r"D:\ue_proj\ccc\Saved\MetaTeacher\force_gaze_bone_mode_newmap2_result.txt")


def main():
    subsystem = unreal.get_editor_subsystem(unreal.LevelEditorSubsystem)
    if not subsystem.load_level(TARGET_MAP):
        raise RuntimeError(f"Failed to load {TARGET_MAP}")

    actor_class = unreal.load_class(None, ACTOR_CLASS_PATH)
    if not actor_class:
        raise RuntimeError(f"Could not load {ACTOR_CLASS_PATH}")

    controllers = [
        actor
        for actor in unreal.EditorLevelLibrary.get_all_level_actors()
        if actor.get_class() == actor_class
    ]
    controllers.sort(key=lambda actor: actor.get_name())
    if not controllers:
        raise RuntimeError("No MetaTeacherGazeController actors found")

    lines = [f"map={TARGET_MAP}", f"controller_count={len(controllers)}"]
    for index, actor in enumerate(controllers):
        actor.set_actor_label("MetaTeacherGazeController" if index == 0 else f"MetaTeacherGazeController_Disabled_{index}", mark_dirty=True)
        actor.set_editor_property("TargetActorNameContains", "BP_teacher_1")
        actor.set_editor_property("bDisableDuplicateControllersForSameTarget", True)
        actor.set_editor_property("bForceEyeBoneMode", True)
        actor.set_editor_property("bDebugForceEyePulse", True)
        actor.set_editor_property("bDriveEyeBoneVariables", True)
        actor.set_editor_property("bDriveAnimInstanceVariables", False)
        actor.set_editor_property("bDriveModifyCurveNode", False)
        actor.set_editor_property("bDriveEyeMorphTargets", False)
        actor.set_editor_property("bCalibrateCurrentViewAsNeutral", True)
        actor.set_editor_property("NeutralDeadZoneDeg", 0.0)
        actor.set_editor_property("MicroSaccadeAmount", 0.0)
        actor.set_editor_property("bShowDebugMessages", True)
        lines.append(f"controller={actor.get_name()} label={actor.get_actor_label()}")

    unreal.EditorLevelLibrary.save_current_level()

    lines.extend(
        [
            "bForceEyeBoneMode=True",
            "bDebugForceEyePulse=True",
            "bDriveEyeBoneVariables=True",
            "bDriveAnimInstanceVariables=False",
            "bDriveModifyCurveNode=False",
            "bDriveEyeMorphTargets=False",
        ]
    )
    OUT_PATH.write_text("\n".join(lines), encoding="utf-8")
    print("\n".join(lines))


if __name__ == "__main__":
    main()
