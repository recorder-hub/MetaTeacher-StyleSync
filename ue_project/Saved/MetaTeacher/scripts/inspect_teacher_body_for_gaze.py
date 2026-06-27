from pathlib import Path

import unreal


TARGET_MAP = "/Game/NewMap2"
TARGET_NAME = "BP_teacher"
OUT_PATH = Path(r"D:\ue_proj\ccc\Saved\MetaTeacher\teacher_body_for_gaze.txt")


def log_line(lines, text):
    lines.append(text)
    print(text)


def main():
    lines = []
    subsystem = unreal.get_editor_subsystem(unreal.LevelEditorSubsystem)
    if not subsystem.load_level(TARGET_MAP):
        raise RuntimeError(f"Failed to load {TARGET_MAP}")

    actors = unreal.EditorLevelLibrary.get_all_level_actors()
    target = None
    for actor in actors:
        label = actor.get_actor_label()
        name = actor.get_name()
        class_name = actor.get_class().get_name()
        if TARGET_NAME in label or TARGET_NAME in name or TARGET_NAME in class_name:
            target = actor
            break

    if not target:
        raise RuntimeError("BP_teacher actor not found in NewMap2")

    log_line(lines, f"actor_label={target.get_actor_label()}")
    log_line(lines, f"actor_name={target.get_name()}")
    log_line(lines, f"actor_class={target.get_class().get_path_name()}")

    comps = target.get_components_by_class(unreal.SkeletalMeshComponent)
    log_line(lines, f"skeletal_component_count={len(comps)}")
    for comp in comps:
        log_line(lines, "")
        log_line(lines, f"component={comp.get_name()}")
        try:
            log_line(lines, f"component_path={comp.get_path_name()}")
        except Exception as exc:
            log_line(lines, f"component_path_error={exc}")
        mesh = comp.get_editor_property("skeletal_mesh")
        log_line(lines, f"mesh={mesh.get_path_name() if mesh else None}")
        anim_class = comp.get_editor_property("anim_class")
        log_line(lines, f"anim_class={anim_class.get_path_name() if anim_class else None}")
        skeleton = mesh.get_editor_property("skeleton") if mesh else None
        log_line(lines, f"skeleton={skeleton.get_path_name() if skeleton else None}")
        bone_names = []
        try:
            for candidate in ["neck_01", "neck_02", "head", "FACIAL_C_FacialRoot", "spine_04", "spine_05"]:
                idx = comp.get_bone_index(candidate)
                bone_names.append(f"{candidate}:{idx}")
        except Exception as exc:
            bone_names.append(f"bone_index_error={exc}")
        log_line(lines, "candidate_bones=" + ", ".join(bone_names))

    OUT_PATH.write_text("\n".join(lines), encoding="utf-8")


if __name__ == "__main__":
    main()
