from pathlib import Path

import unreal


TARGET_MAP = "/Game/NewMap2"
ACTOR_CLASS_PATH = "/Script/ccc.MetaTeacherGazeController"
ACTOR_LABEL = "MetaTeacherGazeController"
OUT_PATH = Path(r"D:\ue_proj\ccc\Saved\MetaTeacher\cleanup_gaze_controllers_result.txt")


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

    kept = controllers[0]
    kept.set_actor_label(ACTOR_LABEL, mark_dirty=True)
    kept.set_editor_property("TargetActorNameContains", "BP_teacher_1")
    kept.set_editor_property("bShowDebugMessages", False)

    removed = []
    for actor in controllers[1:]:
        removed.append(actor.get_name())
        unreal.EditorLevelLibrary.destroy_actor(actor)

    unreal.EditorLevelLibrary.save_current_level()

    lines = [
        f"map={TARGET_MAP}",
        f"before_count={len(controllers)}",
        "after_count=1",
        f"kept_actor={kept.get_name()}",
        f"kept_label={kept.get_actor_label()}",
        "TargetActorNameContains=BP_teacher_1",
        f"removed_count={len(removed)}",
    ]
    lines.extend(f"removed={name}" for name in removed)
    OUT_PATH.write_text("\n".join(lines), encoding="utf-8")
    print("\n".join(lines))


if __name__ == "__main__":
    main()
