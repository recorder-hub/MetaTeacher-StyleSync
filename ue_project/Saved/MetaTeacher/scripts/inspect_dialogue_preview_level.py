import sys

import unreal


TARGET_MAP = "/Game/MetaTeacher/TeacherDialoguePreview"


def log(message):
    unreal.log("[MetaTeacherDialoguePreviewInspect] " + message)
    print("[MetaTeacherDialoguePreviewInspect] " + message)


def main():
    subsystem = unreal.get_editor_subsystem(unreal.LevelEditorSubsystem)
    if not subsystem.load_level(TARGET_MAP):
        raise RuntimeError(f"Failed to load {TARGET_MAP}")

    actors = unreal.EditorLevelLibrary.get_all_level_actors()
    log(f"Loaded map: {TARGET_MAP}")
    log(f"Actor count: {len(actors)}")
    for actor in actors:
        label = actor.get_actor_label()
        actor_class = actor.get_class().get_name()
        loc = actor.get_actor_location()
        rot = actor.get_actor_rotation()
        if "teacher" in label.lower() or "dialogue" in label.lower() or "camera" in label.lower():
            log(
                f"Actor label={label}; class={actor_class}; "
                f"location=({loc.x:.1f},{loc.y:.1f},{loc.z:.1f}); "
                f"rotation=({rot.pitch:.1f},{rot.yaw:.1f},{rot.roll:.1f})"
            )


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        unreal.log_error("[MetaTeacherDialoguePreviewInspect] Failed: " + str(exc))
        print("[MetaTeacherDialoguePreviewInspect] Failed: " + str(exc))
        sys.exit(1)
