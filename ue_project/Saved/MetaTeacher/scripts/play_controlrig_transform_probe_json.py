import json
import time
from pathlib import Path

import unreal


JSON_PATH = Path(r"D:\ue_proj\ccc\Saved\MetaTeacher\controlrig_transform_probe.json")
STATUS_PATH = Path(r"D:\ue_proj\ccc\Saved\MetaTeacher\controlrig_transform_probe_runtime_status.json")
TARGET_ACTOR_LABEL_PREFIX = "BP_teacher_1"
TARGET_FACE_COMPONENT_NAME = "Face"


def log(message):
    text = f"[MetaTeacherControlRigTransformProbe] {message}"
    unreal.log(text)
    print(text)


def write_status(**updates):
    status = {}
    if STATUS_PATH.exists():
        try:
            status = json.loads(STATUS_PATH.read_text(encoding="utf-8"))
        except Exception:
            status = {}
    status.update(updates)
    STATUS_PATH.write_text(json.dumps(status, ensure_ascii=False, indent=2), encoding="utf-8")


def label_of(actor):
    try:
        return actor.get_actor_label()
    except Exception:
        return actor.get_name() if actor else "None"


def load_payload():
    if not JSON_PATH.exists():
        raise RuntimeError(f"JSON not found: {JSON_PATH}")
    payload = json.loads(JSON_PATH.read_text(encoding="utf-8"))
    if payload.get("schema_version") != "metateacher_controlrig_transform_probe_v1":
        raise RuntimeError(f"Unexpected schema: {payload.get('schema_version')}")
    return payload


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


def find_teacher_actor():
    inspected = []
    for world in get_world_candidates():
        actors = get_world_actors(world)
        matches = [actor for actor in actors if label_of(actor).startswith(TARGET_ACTOR_LABEL_PREFIX)]
        inspected.append(f"world:{world.get_path_name()}={len(actors)} actors/{len(matches)} matches")
        if matches:
            log(f"using actor source: world:{world.get_path_name()}")
            return matches[0], inspected

    actors = get_editor_actors()
    matches = [actor for actor in actors if label_of(actor).startswith(TARGET_ACTOR_LABEL_PREFIX)]
    inspected.append(f"editor_actors={len(actors)} actors/{len(matches)} matches")
    if matches:
        log("using actor source: editor_actors")
        return matches[0], inspected

    raise RuntimeError(
        f"No actor label starts with {TARGET_ACTOR_LABEL_PREFIX}. "
        f"Inspected: {'; '.join(inspected)}"
    )


def find_face_component(actor):
    for component in actor.get_components_by_class(unreal.SkeletalMeshComponent):
        if component.get_name() == TARGET_FACE_COMPONENT_NAME:
            return component
    for component in actor.get_components_by_class(unreal.SkeletalMeshComponent):
        if "face" in component.get_name().lower():
            return component
    return None


def find_control_rig_component(actor):
    control_rig_class = getattr(unreal, "ControlRigComponent", None)
    if control_rig_class is not None:
        components = actor.get_components_by_class(control_rig_class)
    else:
        components = actor.get_components_by_class(unreal.ActorComponent)
        components = [component for component in components if "controlrig" in component.get_class().get_name().lower()]

    if not components:
        raise RuntimeError("Actor has no ControlRigComponent.")

    preferred = []
    for component in components:
        normalized_name = component.get_name().lower().replace(" ", "")
        if "face" in normalized_name or "runtime" in normalized_name:
            preferred.append(component)
    return (preferred or components)[0], components


def enum_value(enum_obj, names):
    if enum_obj is None:
        return None
    for name in names:
        if hasattr(enum_obj, name):
            return getattr(enum_obj, name)
    return None


def resolve_space():
    enum_obj = getattr(unreal, "ControlRigComponentSpace", None)
    return enum_value(
        enum_obj,
        [
            "WORLD_SPACE",
            "WORLDSPACE",
            "WorldSpace",
            "WORLD",
            "world_space",
        ],
    )


def make_transform(location):
    return unreal.Transform(
        unreal.Vector(float(location[0]), float(location[1]), float(location[2])),
        unreal.Rotator(0.0, 0.0, 0.0),
        unreal.Vector(1.0, 1.0, 1.0),
    )


def ensure_rig_ready(rig_component, face_component):
    details = {}
    try:
        details["can_execute_before"] = rig_component.can_execute()
    except Exception as exc:
        details["can_execute_before_error"] = str(exc)

    try:
        if face_component is not None and hasattr(rig_component, "add_mapped_complete_skeletal_mesh"):
            direction_enum = getattr(unreal, "ControlRigComponentMapDirection", None)
            direction = enum_value(direction_enum, ["OUTPUT", "Output", "OUTPUT_DIRECTION"])
            if direction is not None:
                rig_component.add_mapped_complete_skeletal_mesh(face_component, direction)
                details["mapped_complete_skeletal_mesh"] = True
            else:
                details["mapped_complete_skeletal_mesh"] = "skipped_no_enum"
    except Exception as exc:
        details["mapped_complete_skeletal_mesh_error"] = str(exc)

    try:
        rig_component.initialize()
        details["initialize"] = True
    except Exception as exc:
        details["initialize_error"] = str(exc)

    try:
        details["can_execute_after"] = rig_component.can_execute()
    except Exception as exc:
        details["can_execute_after_error"] = str(exc)
    return details


def call_set_transform(rig_component, control_name, location, space):
    transform = make_transform(location)
    if space is not None:
        rig_component.set_control_transform(control_name, transform, space)
    else:
        rig_component.set_control_transform(control_name, transform)


def call_set_position(rig_component, control_name, location, space):
    vector = unreal.Vector(float(location[0]), float(location[1]), float(location[2]))
    if space is not None:
        rig_component.set_control_position(control_name, vector, space)
    else:
        rig_component.set_control_position(control_name, vector)


def apply_frame(rig_component, payload, frame_index, state):
    frames = payload["frames"]
    frame_index = max(0, min(frame_index, len(frames) - 1))
    controls = frames[frame_index]
    space = state["space"]

    successes = 0
    errors = state.setdefault("errors", [])
    for control_name, spec in controls.items():
        location = spec.get("location", [0.0, 0.0, 0.0])
        try:
            call_set_transform(rig_component, control_name, location, space)
            successes += 1
            continue
        except Exception as transform_exc:
            try:
                call_set_position(rig_component, control_name, location, space)
                successes += 1
                continue
            except Exception as position_exc:
                if len(errors) < 20:
                    errors.append(
                        {
                            "control": control_name,
                            "location": location,
                            "set_control_transform_error": str(transform_exc),
                            "set_control_position_error": str(position_exc),
                        }
                    )

    try:
        rig_component.update(0.0)
        state["last_update_ok"] = True
    except Exception as exc:
        state["last_update_error"] = str(exc)
    state["last_successful_control_writes"] = successes


class TransformProbePlayer:
    def __init__(self, rig_component, payload, state):
        self.rig_component = rig_component
        self.payload = payload
        self.state = state
        self.fps = float(payload["fps"])
        self.duration_sec = float(payload["duration_sec"])
        self.start_time = time.perf_counter()
        self.tick_handle = None
        self.last_segment = None

    def current_segment(self, frame_index):
        for segment in self.payload.get("segments", []):
            if segment["start_frame"] <= frame_index < segment["end_frame"]:
                return segment["label"]
        return "unknown"

    def tick(self, delta_time):
        elapsed = time.perf_counter() - self.start_time
        if elapsed >= self.duration_sec:
            apply_frame(self.rig_component, self.payload, len(self.payload["frames"]) - 1, self.state)
            self.stop("finished")
            return

        frame_index = int(elapsed * self.fps)
        apply_frame(self.rig_component, self.payload, frame_index, self.state)
        segment = self.current_segment(frame_index)
        if segment != self.last_segment:
            self.last_segment = segment
            log(f"segment={segment} frame={frame_index} writes={self.state.get('last_successful_control_writes')}")

    def start(self):
        self.tick_handle = unreal.register_slate_post_tick_callback(self.tick)
        apply_frame(self.rig_component, self.payload, 0, self.state)
        log(f"started frames={len(self.payload['frames'])} duration={self.duration_sec:.2f}s")

    def stop(self, reason):
        if self.tick_handle is not None:
            unreal.unregister_slate_post_tick_callback(self.tick_handle)
            self.tick_handle = None
        write_status(
            running=False,
            stop_reason=reason,
            stopped_at=time.strftime("%Y-%m-%d %H:%M:%S"),
            **self.state,
        )
        log(f"stopped: {reason}")


def stop_existing_player():
    existing = globals().get("_META_TEACHER_CONTROL_RIG_TRANSFORM_PROBE_PLAYER")
    if existing is not None:
        try:
            existing.stop("replaced")
        except Exception as exc:
            log(f"Failed to stop previous player: {exc}")


def main():
    stop_existing_player()
    payload = load_payload()
    actor, inspected_sources = find_teacher_actor()
    face_component = find_face_component(actor)
    rig_component, all_rig_components = find_control_rig_component(actor)
    ready_details = ensure_rig_ready(rig_component, face_component)
    space = resolve_space()

    state = {
        "actor": label_of(actor),
        "actor_path": actor.get_path_name(),
        "inspected_sources": inspected_sources,
        "rig_component": rig_component.get_name(),
        "rig_component_class": rig_component.get_class().get_name(),
        "all_rig_components": [
            {
                "name": component.get_name(),
                "class": component.get_class().get_name(),
            }
            for component in all_rig_components
        ],
        "face_component": face_component.get_name() if face_component else None,
        "space_resolved": str(space),
        "ready_details": ready_details,
    }

    player = TransformProbePlayer(rig_component, payload, state)
    globals()["_META_TEACHER_CONTROL_RIG_TRANSFORM_PROBE_PLAYER"] = player
    write_status(
        running=True,
        json_path=str(JSON_PATH),
        frames=len(payload["frames"]),
        duration_sec=payload["duration_sec"],
        started_at=time.strftime("%Y-%m-%d %H:%M:%S"),
        **state,
    )
    player.start()


main()
