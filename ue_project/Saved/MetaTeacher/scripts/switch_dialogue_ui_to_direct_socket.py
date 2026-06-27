import sys

import unreal


TARGET_MAP = "/Game/NewMap2"
ACTOR_LABEL = "MetaTeacherDialogueUI"


def log(message):
    unreal.log("[MetaTeacherDialogueUIDirectSocket] " + message)
    print("[MetaTeacherDialogueUIDirectSocket] " + message)


def main():
    subsystem = unreal.get_editor_subsystem(unreal.LevelEditorSubsystem)
    if not subsystem.load_level(TARGET_MAP):
        raise RuntimeError(f"Failed to load {TARGET_MAP}")

    actor_class = unreal.load_class(None, "/Script/ccc.MetaTeacherDialogueUIActor")
    if not actor_class:
        raise RuntimeError("Could not load /Script/ccc.MetaTeacherDialogueUIActor")

    actors = [
        actor
        for actor in unreal.EditorLevelLibrary.get_all_level_actors()
        if actor.get_actor_label() == ACTOR_LABEL or actor.get_class() == actor_class
    ]
    if not actors:
        raise RuntimeError("MetaTeacherDialogueUIActor was not found in NewMap2")

    for actor in actors:
        actor.set_editor_property("BackendUrl", "http://127.0.0.1:8000/chat")
        actor.set_editor_property("StyleSelectUrl", "http://127.0.0.1:8000/style/select")
        actor.set_editor_property("bBypassProxyForLocalBackend", True)
        actor.set_editor_property("bUseDirectSocketForLocalBackend", True)
        actor.set_editor_property("bSendStyleSelectionToBackend", True)
        actor.set_editor_property("bAutoTriggerTeacherPlayback", True)
        actor.set_editor_property("bUseSafeValueExpressionFromBackend", True)
        actor.set_editor_property(
            "TeacherBehaviorPlanPath",
            "D:/ue_proj/ccc/Saved/MetaTeacher/teacher_behavior_plan.json",
        )
        log(f"Updated {actor.get_actor_label()}: use direct socket for local backend")

    unreal.EditorLevelLibrary.save_current_level()
    log("Saved NewMap2")


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        unreal.log_error("[MetaTeacherDialogueUIDirectSocket] Failed: " + str(exc))
        print("[MetaTeacherDialogueUIDirectSocket] Failed: " + str(exc))
        sys.exit(1)
