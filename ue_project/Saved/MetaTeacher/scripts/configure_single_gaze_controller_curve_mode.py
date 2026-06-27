from pathlib import Path

import unreal


TARGET_MAP = "/Game/NewMap2"
ACTOR_CLASS_PATH = "/Script/ccc.MetaTeacherGazeController"
OUT_PATH = Path(r"D:\ue_proj\ccc\Saved\MetaTeacher\configure_single_gaze_controller_curve_mode_result.txt")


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
    if len(controllers) != 1:
        raise RuntimeError(f"Expected exactly one gaze controller, found {len(controllers)}")

    actor = controllers[0]
    actor.set_actor_label("MetaTeacherGazeController", mark_dirty=True)
    actor.set_editor_property("TargetActorNameContains", "BP_teacher_1")
    actor.set_editor_property("bDriveEyeMorphTargets", False)
    actor.set_editor_property("bDriveModifyCurveNode", False)
    actor.set_editor_property("bDriveAnimInstanceVariables", True)
    actor.set_editor_property("bDriveEyeBoneVariables", False)
    actor.set_editor_property("bDriveVerticalEyeCurves", True)
    actor.set_editor_property("bCalibrateCurrentViewAsNeutral", False)
    actor.set_editor_property("NeutralDeadZoneDeg", 0.0)
    actor.set_editor_property("MicroSaccadeAmount", 0.0)
    actor.set_editor_property("bShowDebugMessages", True)

    unreal.EditorLevelLibrary.save_current_level()

    lines = [
        f"map={TARGET_MAP}",
        f"actor={actor.get_name()}",
        "TargetActorNameContains=BP_teacher_1",
        "bDriveEyeMorphTargets=False",
        "bDriveModifyCurveNode=False",
        "bDriveAnimInstanceVariables=True",
        "bDriveEyeBoneVariables=False",
        "bDriveVerticalEyeCurves=True",
        "bCalibrateCurrentViewAsNeutral=False",
        "NeutralDeadZoneDeg=0.0",
        "MicroSaccadeAmount=0.0",
        "bShowDebugMessages=True",
    ]
    OUT_PATH.write_text("\n".join(lines), encoding="utf-8")
    print("\n".join(lines))


if __name__ == "__main__":
    main()
