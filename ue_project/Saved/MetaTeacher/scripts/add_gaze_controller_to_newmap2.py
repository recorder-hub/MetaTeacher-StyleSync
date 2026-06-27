import sys
from pathlib import Path

import unreal


TARGET_MAP = "/Game/NewMap2"
ACTOR_LABEL = "MetaTeacherGazeController"
OUT_PATH = Path(r"D:\ue_proj\ccc\Saved\MetaTeacher\gaze_controller_result.txt")


def log(message):
    unreal.log("[MetaTeacherGazeControllerSetup] " + message)
    print("[MetaTeacherGazeControllerSetup] " + message)


def main():
    subsystem = unreal.get_editor_subsystem(unreal.LevelEditorSubsystem)
    if not subsystem.load_level(TARGET_MAP):
        raise RuntimeError(f"Failed to load {TARGET_MAP}")

    actor_class = unreal.load_class(None, "/Script/ccc.MetaTeacherGazeController")
    if not actor_class:
        raise RuntimeError("Could not load /Script/ccc.MetaTeacherGazeController")

    existing = []
    for actor in unreal.EditorLevelLibrary.get_all_level_actors():
        if actor.get_actor_label() == ACTOR_LABEL or actor.get_class() == actor_class:
            existing.append(actor)

    if existing:
        actors = [existing[0]]
        for duplicate_actor in existing[1:]:
            unreal.EditorLevelLibrary.destroy_actor(duplicate_actor)
        log(f"Updating one gaze controller actor; removed {max(0, len(existing) - 1)} duplicate actor(s)")
    else:
        actor = unreal.EditorLevelLibrary.spawn_actor_from_class(
            actor_class,
            unreal.Vector(0.0, 0.0, 80.0),
            unreal.Rotator(0.0, 0.0, 0.0),
        )
        if not actor:
            raise RuntimeError("Failed to spawn MetaTeacherGazeController")
        actors = [actor]
        log(f"Spawned {ACTOR_LABEL}")

    for actor in actors:
        actor.set_actor_label(ACTOR_LABEL, mark_dirty=True)
        actor.set_editor_property("TargetActorNameContains", "BP_teacher")
        actor.set_editor_property("FaceComponentName", "Face")
        actor.set_editor_property("BodyComponentName", "Body")
        actor.set_editor_property("CameraActorNameContains", "MetaTeacher_EyeContactCamera")
        actor.set_editor_property("bUsePlayerCameraFirst", False)
        actor.set_editor_property("bDriveEyeMorphTargets", False)
        actor.set_editor_property("bDriveModifyCurveNode", False)
        actor.set_editor_property("bDriveAnimInstanceVariables", False)
        actor.set_editor_property("bDebugForceEyePulse", False)
        actor.set_editor_property("bShowDebugMessages", False)
        actor.set_editor_property("bDriveFaceComponentRotation", False)
        actor.set_editor_property("bDriveActorYawTowardViewer", True)
        actor.set_editor_property("bDriveVerticalEyeCurves", False)
        actor.set_editor_property("bDriveBodyAnimInstanceHeadVariables", True)
        actor.set_editor_property("GazeStrength", 1.0)
        actor.set_editor_property("EyeLookDownBias", 0.0)
        actor.set_editor_property("EyeLookUpBias", 0.0)
        actor.set_editor_property("EyeConvergence", 0.018)
        actor.set_editor_property("MicroSaccadeAmount", 0.0)
        actor.set_editor_property("bCalibrateCurrentViewAsNeutral", True)
        actor.set_editor_property("NeutralDeadZoneDeg", 1.0)
        actor.set_editor_property("MicroSaccadeIntervalMin", 0.7)
        actor.set_editor_property("MicroSaccadeIntervalMax", 1.8)
        actor.set_editor_property("HeadPitchBiasDeg", 0.0)
        actor.set_editor_property("bAddProceduralHeadMotion", False)
        actor.set_editor_property("HeadIdleYawDeg", 2.0)
        actor.set_editor_property("HeadIdlePitchDeg", 1.2)
        actor.set_editor_property("HeadIdleRollDeg", 0.4)
        actor.set_editor_property("HeadIdleSpeed", 0.65)
        actor.set_editor_property("BodyHeadYawAmplitudeDeg", 4.0)
        actor.set_editor_property("BodyHeadPitchAmplitudeDeg", 0.6)
        actor.set_editor_property("BodyHeadRollAmplitudeDeg", 0.0)
        actor.set_editor_property("BodyHeadMotionSpeed", 0.45)
        actor.set_editor_property("bUseHeadMotionPlan", True)
        actor.set_editor_property("HeadMotionPlanPath", "D:/ue_proj/ccc/Saved/MetaTeacher/teacher_behavior_plan.json")
        actor.set_editor_property("bLoopHeadMotionPlan", False)
        actor.set_editor_property("HeadMotionPlanBlend", 1.0)
        actor.set_editor_property("IdleHeadMotionScaleWhenPlanLoaded", 0.35)
        actor.set_editor_property("MaxHeadYawDeg", 8.0)
        actor.set_editor_property("MaxHeadPitchDeg", 7.0)
        actor.set_editor_property("MaxActorYawDeg", 8.0)
        actor.set_editor_property("MaxEyeYawAmount", 0.12)
        actor.set_editor_property("MaxEyePitchAmount", 0.08)
        actor.set_editor_property("InterpSpeed", 6.0)

    unreal.EditorLevelLibrary.save_current_level()
    OUT_PATH.write_text(
        "\n".join(
            [
                f"map={TARGET_MAP}",
                f"actor_count={len(actors)}",
                f"actor_label={ACTOR_LABEL}",
                "TargetActorNameContains=BP_teacher",
                "FaceComponentName=Face",
                "BodyComponentName=Body",
                "CameraActorNameContains=MetaTeacher_EyeContactCamera",
                "bDriveFaceComponentRotation=False",
                "bDriveEyeMorphTargets=False",
                "bDriveModifyCurveNode=False",
                "bDriveAnimInstanceVariables=False",
                "bDebugForceEyePulse=False",
                "bShowDebugMessages=False",
                "bDriveActorYawTowardViewer=True",
                "bDriveVerticalEyeCurves=False",
                "bDriveBodyAnimInstanceHeadVariables=True",
                "GazeStrength=1.0",
                "EyeLookDownBias=0.0",
                "EyeLookUpBias=0.0",
                "EyeConvergence=0.018",
                "MicroSaccadeAmount=0.0",
                "bCalibrateCurrentViewAsNeutral=True",
                "NeutralDeadZoneDeg=1.0",
                "MaxActorYawDeg=8.0",
                "HeadPitchBiasDeg=0.0",
                "bAddProceduralHeadMotion=False",
                "HeadIdleYawDeg=2.0",
                "HeadIdlePitchDeg=1.2",
                "HeadIdleRollDeg=0.4",
                "HeadIdleSpeed=0.65",
                "BodyHeadYawAmplitudeDeg=4.0",
                "BodyHeadPitchAmplitudeDeg=0.6",
                "BodyHeadRollAmplitudeDeg=0.0",
                "BodyHeadMotionSpeed=0.45",
                "bUseHeadMotionPlan=True",
                "HeadMotionPlanPath=D:/ue_proj/ccc/Saved/MetaTeacher/teacher_behavior_plan.json",
                "bLoopHeadMotionPlan=False",
                "HeadMotionPlanBlend=1.0",
                "IdleHeadMotionScaleWhenPlanLoaded=0.35",
            ]
        ),
        encoding="utf-8",
    )
    log(f"Saved {TARGET_MAP}")


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        unreal.log_error("[MetaTeacherGazeControllerSetup] Failed: " + str(exc))
        print("[MetaTeacherGazeControllerSetup] Failed: " + str(exc))
        sys.exit(1)
