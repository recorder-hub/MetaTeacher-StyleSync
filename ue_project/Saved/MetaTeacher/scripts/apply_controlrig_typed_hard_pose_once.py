import json
import time
from pathlib import Path

import unreal


STATUS_PATH = Path(r"D:\ue_proj\ccc\Saved\MetaTeacher\controlrig_typed_hard_pose_once_status.json")
TARGET_ACTOR_LABEL_PREFIX = "BP_teacher_1"
TARGET_FACE_COMPONENT_NAME = "Face"

FLOAT_POSE = {
    "CTRL_L_brow_raiseIn": 1.0,
    "CTRL_R_brow_raiseIn": 1.0,
    "CTRL_L_brow_raiseOut": 1.0,
    "CTRL_R_brow_raiseOut": 1.0,
    "CTRL_L_brow_down": 1.0,
    "CTRL_R_brow_down": 1.0,
    "CTRL_L_eye_squintInner": 1.0,
    "CTRL_R_eye_squintInner": 1.0,
    "CTRL_L_eye_cheekRaise": 1.0,
    "CTRL_R_eye_cheekRaise": 1.0,
    "CTRL_L_mouth_cornerPull": 1.0,
    "CTRL_R_mouth_cornerPull": 1.0,
}

VECTOR2D_POSE = {
    # MEDTalk has CTRL_C_jaw-translateX/Y; Sequencer import treats this as a
    # Vector2D control. Try a visible open-jaw direction first.
    "CTRL_C_jaw": [0.0, -1.0],
    "CTRL_C_mouth": [0.0, 1.0],
}


def log(message):
    text = f"[MetaTeacherControlRigTypedPose] {message}"
    unreal.log(text)
    print(text)


def label_of(actor):
    try:
        return actor.get_actor_label()
    except Exception:
        return actor.get_name() if actor else "None"


def object_path(obj):
    try:
        return obj.get_path_name()
    except Exception:
        return str(obj)


def get_world_candidates():
    worlds = []
    for obj_name, fn_name in [
        ("EditorLevelLibrary", "get_game_world"),
        ("EditorLevelLibrary", "get_editor_world"),
    ]:
        obj = getattr(unreal, obj_name, None)
        fn = getattr(obj, fn_name, None) if obj else None
        if callable(fn):
            try:
                world = fn()
                if world and world not in worlds:
                    worlds.append(world)
            except Exception:
                pass

    try:
        subsystem = unreal.get_editor_subsystem(unreal.UnrealEditorSubsystem)
        for fn_name in ("get_game_world", "get_editor_world"):
            fn = getattr(subsystem, fn_name, None)
            if callable(fn):
                world = fn()
                if world and world not in worlds:
                    worlds.append(world)
    except Exception:
        pass
    return worlds


def get_world_actors(world):
    try:
        return [actor for actor in unreal.GameplayStatics.get_all_actors_of_class(world, unreal.Actor) if actor]
    except Exception:
        return []


def get_editor_actors():
    try:
        subsystem = unreal.get_editor_subsystem(unreal.EditorActorSubsystem)
        return list(subsystem.get_all_level_actors())
    except Exception:
        try:
            return list(unreal.EditorLevelLibrary.get_all_level_actors())
        except Exception:
            return []


def collect_actor_sets():
    actor_sets = []
    for world in get_world_candidates():
        actor_sets.append((f"world:{object_path(world)}", get_world_actors(world)))
    actor_sets.append(("editor_actors", get_editor_actors()))
    return actor_sets


def find_face_component(actor):
    for component in actor.get_components_by_class(unreal.SkeletalMeshComponent):
        if component.get_name() == TARGET_FACE_COMPONENT_NAME:
            return component
    for component in actor.get_components_by_class(unreal.SkeletalMeshComponent):
        if "face" in component.get_name().lower():
            return component
    return None


def find_control_rig_components(actor):
    control_rig_class = getattr(unreal, "ControlRigComponent", None)
    if control_rig_class is not None:
        return list(actor.get_components_by_class(control_rig_class))
    components = actor.get_components_by_class(unreal.ActorComponent)
    return [component for component in components if "controlrig" in component.get_class().get_name().lower()]


def enum_value(enum_obj, names):
    if enum_obj is None:
        return None
    for name in names:
        if hasattr(enum_obj, name):
            return getattr(enum_obj, name)
    return None


def try_map_and_initialize(rig_component, face_component, result):
    try:
        result["can_execute_before"] = rig_component.can_execute()
    except Exception as exc:
        result["can_execute_before_error"] = str(exc)

    try:
        if face_component is not None and hasattr(rig_component, "add_mapped_complete_skeletal_mesh"):
            direction_enum = getattr(unreal, "ControlRigComponentMapDirection", None)
            direction = enum_value(direction_enum, ["OUTPUT", "Output"])
            if direction is not None:
                rig_component.add_mapped_complete_skeletal_mesh(face_component, direction)
                result["mapped_complete_skeletal_mesh"] = True
    except Exception as exc:
        result["mapped_complete_skeletal_mesh_error"] = str(exc)

    try:
        rig_component.initialize()
        result["initialize"] = True
    except Exception as exc:
        result["initialize_error"] = str(exc)

    try:
        result["can_execute_after"] = rig_component.can_execute()
    except Exception as exc:
        result["can_execute_after_error"] = str(exc)


def try_get_float(rig_component, control_name):
    try:
        return {"ok": True, "value": rig_component.get_control_float(control_name)}
    except Exception as exc:
        return {"ok": False, "error": str(exc)}


def try_get_vector2d(rig_component, control_name):
    try:
        value = rig_component.get_control_vector2d(control_name)
        return {"ok": True, "value": [value.x, value.y]}
    except Exception as exc:
        return {"ok": False, "error": str(exc)}


def try_get_position(rig_component, control_name):
    try:
        value = rig_component.get_control_position(control_name)
        return {"ok": True, "value": [value.x, value.y, value.z]}
    except Exception as exc:
        return {"ok": False, "error": str(exc)}


def apply_typed_pose(rig_component):
    result = {"float_writes": [], "vector2d_writes": [], "errors": []}

    for control_name, value in FLOAT_POSE.items():
        entry = {
            "control": control_name,
            "target_value": value,
            "before_float": try_get_float(rig_component, control_name),
            "before_vector2d": try_get_vector2d(rig_component, control_name),
        }
        try:
            rig_component.set_control_float(control_name, float(value))
            entry["set_control_float"] = "ok"
        except Exception as exc:
            entry["set_control_float_error"] = str(exc)
            result["errors"].append(entry)
        entry["after_float"] = try_get_float(rig_component, control_name)
        entry["after_vector2d"] = try_get_vector2d(rig_component, control_name)
        result["float_writes"].append(entry)

    for control_name, value in VECTOR2D_POSE.items():
        entry = {
            "control": control_name,
            "target_value": value,
            "before_float": try_get_float(rig_component, control_name),
            "before_vector2d": try_get_vector2d(rig_component, control_name),
            "before_position": try_get_position(rig_component, control_name),
        }
        try:
            rig_component.set_control_vector2d(control_name, unreal.Vector2D(float(value[0]), float(value[1])))
            entry["set_control_vector2d"] = "ok"
        except Exception as exc:
            entry["set_control_vector2d_error"] = str(exc)
            result["errors"].append(entry)
        entry["after_float"] = try_get_float(rig_component, control_name)
        entry["after_vector2d"] = try_get_vector2d(rig_component, control_name)
        entry["after_position"] = try_get_position(rig_component, control_name)
        result["vector2d_writes"].append(entry)

    try:
        rig_component.update(0.0)
        result["update"] = "ok"
    except Exception as exc:
        result["update_error"] = str(exc)
    return result


def main():
    report = {
        "timestamp": time.strftime("%Y-%m-%d %H:%M:%S"),
        "target_actor_prefix": TARGET_ACTOR_LABEL_PREFIX,
        "float_pose": FLOAT_POSE,
        "vector2d_pose": VECTOR2D_POSE,
        "actor_sets": [],
        "targets": [],
    }

    for source, actors in collect_actor_sets():
        matches = [actor for actor in actors if label_of(actor).startswith(TARGET_ACTOR_LABEL_PREFIX)]
        report["actor_sets"].append(
            {
                "source": source,
                "actor_count": len(actors),
                "match_count": len(matches),
                "matches": [label_of(actor) for actor in matches],
            }
        )
        for actor in matches:
            face_component = find_face_component(actor)
            rig_components = find_control_rig_components(actor)
            target = {
                "source": source,
                "actor": label_of(actor),
                "actor_path": object_path(actor),
                "face_component": face_component.get_name() if face_component else None,
                "rig_component_count": len(rig_components),
                "rig_components": [],
            }
            for rig_component in rig_components:
                component_result = {
                    "name": rig_component.get_name(),
                    "class": rig_component.get_class().get_name(),
                }
                try_map_and_initialize(rig_component, face_component, component_result)
                component_result.update(apply_typed_pose(rig_component))
                target["rig_components"].append(component_result)
            report["targets"].append(target)

    STATUS_PATH.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    log(f"Wrote {STATUS_PATH}")
    for target in report["targets"]:
        log(f"{target['source']} {target['actor']} rigs={target['rig_component_count']}")


main()
