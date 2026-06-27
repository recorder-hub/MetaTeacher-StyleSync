import sys

import unreal


TARGET_MAP = "/Game/NewMap2"
ACTOR_LABEL = "MetaTeacherDialogueUI"


def log(message):
    unreal.log("[MetaTeacherDialogueUI] " + message)
    print("[MetaTeacherDialogueUI] " + message)


def main():
    subsystem = unreal.get_editor_subsystem(unreal.LevelEditorSubsystem)
    if not subsystem.load_level(TARGET_MAP):
        raise RuntimeError(f"Failed to load {TARGET_MAP}")

    actor_class = unreal.load_class(None, "/Script/ccc.MetaTeacherDialogueUIActor")
    if not actor_class:
        raise RuntimeError("Could not load /Script/ccc.MetaTeacherDialogueUIActor")

    existing_actors = []
    for actor in unreal.EditorLevelLibrary.get_all_level_actors():
        if actor.get_actor_label() == ACTOR_LABEL or actor.get_class() == actor_class:
            existing_actors.append(actor)

    if existing_actors:
        actor = existing_actors[0]
        duplicates = existing_actors[1:]
        for duplicate in duplicates:
            unreal.EditorLevelLibrary.destroy_actor(duplicate)
        actors = [actor]
        log(
            f"Updating one MetaTeacher dialogue actor and removed "
            f"{len(duplicates)} duplicate(s)"
        )
    else:
        actor = unreal.EditorLevelLibrary.spawn_actor_from_class(
            actor_class,
            unreal.Vector(0.0, 0.0, 0.0),
            unreal.Rotator(0.0, 0.0, 0.0),
        )
        if not actor:
            raise RuntimeError("Failed to spawn MetaTeacherDialogueUIActor")
        actor.set_actor_label(ACTOR_LABEL, mark_dirty=True)
        actors = [actor]
        log(f"Spawned actor: {ACTOR_LABEL}")

    for actor in actors:
        actor.set_actor_label(ACTOR_LABEL, mark_dirty=True)
        actor.set_editor_property("bShowOnBeginPlay", True)
        actor.set_editor_property("BackendUrl", "http://127.0.0.1:8000/chat")
        actor.set_editor_property("SessionId", "default")
        actor.set_editor_property("PanelWidth", 420.0)
        actor.set_editor_property("bUseMockReplyWhenBackendFails", True)
        try:
            actor.set_editor_property("bBypassProxyForLocalBackend", True)
        except Exception:
            log("bBypassProxyForLocalBackend is not available until the updated C++ class is compiled")
        try:
            actor.set_editor_property("bUseDirectSocketForLocalBackend", True)
        except Exception:
            log("bUseDirectSocketForLocalBackend is not available until the updated C++ class is compiled")
        try:
            actor.set_editor_property("StyleSelectUrl", "http://127.0.0.1:8000/style/select")
            actor.set_editor_property("bSendStyleSelectionToBackend", True)
        except Exception:
            log("Teacher style selector properties are not available until the updated C++ class is compiled")
        try:
            actor.set_editor_property("bAutoTriggerTeacherPlayback", True)
            actor.set_editor_property("bAutoTriggerTeacherBehaviorPlan", True)
            actor.set_editor_property("bUseSafeValueExpressionFromBackend", True)
            actor.set_editor_property("TeacherBehaviorPlanPath", "D:/ue_proj/ccc/Saved/MetaTeacher/teacher_behavior_plan.json")
            actor.set_editor_property("TargetTeacherActorNameContains", "BP_teacher")
            actor.set_editor_property("WavPathPropertyName", "PathToWav")
            actor.set_editor_property("PlaybackFunctionName", "TriggerSpeechReady")
        except Exception:
            log("Teacher playback auto-trigger properties are not available until the updated C++ class is compiled")
        try:
            actor.set_editor_property("bShowDemoMessagesOnBeginPlay", True)
        except Exception:
            log("bShowDemoMessagesOnBeginPlay is not available until the updated C++ class is compiled")

    unreal.EditorLevelLibrary.save_current_level()
    log(f"Saved {TARGET_MAP} with {ACTOR_LABEL}")


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        unreal.log_error("[MetaTeacherDialogueUI] Failed: " + str(exc))
        print("[MetaTeacherDialogueUI] Failed: " + str(exc))
        sys.exit(1)
