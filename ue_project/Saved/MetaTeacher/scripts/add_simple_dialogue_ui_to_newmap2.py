import sys

import unreal


TARGET_MAP = "/Game/NewMap2"
NEW_ACTOR_LABEL = "MetaTeacherSimpleDialogueUI"
OLD_ACTOR_LABEL = "MetaTeacherDialogueUI"


def log(message):
    unreal.log("[MetaTeacherSimpleDialogueUI] " + message)
    print("[MetaTeacherSimpleDialogueUI] " + message)


def main():
    subsystem = unreal.get_editor_subsystem(unreal.LevelEditorSubsystem)
    if not subsystem.load_level(TARGET_MAP):
        raise RuntimeError(f"Failed to load {TARGET_MAP}")

    actor_class = unreal.load_class(None, "/Script/ccc.MetaTeacherSimpleDialogueUIActor")
    if not actor_class:
        raise RuntimeError(
            "Could not load /Script/ccc.MetaTeacherSimpleDialogueUIActor. "
            "Compile the C++ project first."
        )

    old_class = unreal.load_class(None, "/Script/ccc.MetaTeacherDialogueUIActor")
    for actor in unreal.EditorLevelLibrary.get_all_level_actors():
        if actor.get_actor_label() == OLD_ACTOR_LABEL or (old_class and actor.get_class() == old_class):
            try:
                actor.set_editor_property("bShowOnBeginPlay", False)
                log(f"Disabled old UI actor on BeginPlay: {actor.get_actor_label()}")
            except Exception:
                pass

    matching = [
        actor
        for actor in unreal.EditorLevelLibrary.get_all_level_actors()
        if actor.get_actor_label() == NEW_ACTOR_LABEL or actor.get_class() == actor_class
    ]

    if matching:
        actor = matching[0]
        for duplicate in matching[1:]:
            unreal.EditorLevelLibrary.destroy_actor(duplicate)
        log(f"Updating existing simple UI actor; removed {len(matching) - 1} duplicate(s)")
    else:
        actor = unreal.EditorLevelLibrary.spawn_actor_from_class(
            actor_class,
            unreal.Vector(0.0, 0.0, 0.0),
            unreal.Rotator(0.0, 0.0, 0.0),
        )
        if not actor:
            raise RuntimeError("Failed to spawn MetaTeacherSimpleDialogueUIActor")
        log("Spawned simple UI actor")

    actor.set_actor_label(NEW_ACTOR_LABEL, mark_dirty=True)
    try:
        actor.set_editor_property("is_spatially_loaded", False)
        log("Set simple UI actor is_spatially_loaded=False")
    except Exception as exc:
        log(f"Could not set is_spatially_loaded=False: {exc}")
    actor.set_editor_property("bShowOnBeginPlay", True)
    actor.set_editor_property("BackendUrl", "http://127.0.0.1:8000/chat")
    actor.set_editor_property("StyleSelectUrl", "http://127.0.0.1:8000/style/select")
    actor.set_editor_property("SessionId", "default")
    actor.set_editor_property("SelectedTeacherStyle", "calm_explain")
    actor.set_editor_property("bPlayReturnedWav", True)
    actor.set_editor_property("bPlayReturnedSafeValue", True)
    actor.set_editor_property("bSpawnSafeValuePlayerIfMissing", True)
    actor.set_editor_property("TargetTeacherActorNameContains", "BP_teacher")

    unreal.EditorLevelLibrary.save_current_level()
    log(f"Saved {TARGET_MAP} with {NEW_ACTOR_LABEL}")


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        unreal.log_error("[MetaTeacherSimpleDialogueUI] Failed: " + str(exc))
        print("[MetaTeacherSimpleDialogueUI] Failed: " + str(exc))
        sys.exit(1)
