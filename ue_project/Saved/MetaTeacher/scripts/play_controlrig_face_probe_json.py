import json
import time
from pathlib import Path

import unreal


JSON_PATH = Path(r"D:\ue_proj\ccc\Saved\MetaTeacher\controlrig_face_probe.json")
STATUS_PATH = Path(r"D:\ue_proj\ccc\Saved\MetaTeacher\controlrig_face_probe_runtime_status.json")
TARGET_ACTOR_LABEL_PREFIX = "BP_teacher_1"
TARGET_FACE_COMPONENT_NAME = "Face"


def log(message):
    text = f"[MetaTeacherControlRigProbe] {message}"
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


def load_payload():
    if not JSON_PATH.exists():
        raise RuntimeError(f"JSON not found: {JSON_PATH}")
    payload = json.loads(JSON_PATH.read_text(encoding="utf-8"))
    if payload.get("schema_version") != "metateacher_controlrig_face_probe_v1":
        raise RuntimeError(f"Unexpected schema: {payload.get('schema_version')}")
    if not payload.get("frames") or not payload.get("control_specs"):
        raise RuntimeError("Probe JSON has no frames/control_specs")
    return payload


def label_of(actor):
    try:
        return actor.get_actor_label()
    except Exception:
        return actor.get_name() if actor else "None"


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
    actor_sets = []
    for world in get_world_candidates():
        actor_sets.append((f"world:{world.get_path_name()}", get_world_actors(world)))
    actor_sets.append(("editor_actors", get_editor_actors()))

    inspected = []
    for source, actors in actor_sets:
        matches = [actor for actor in actors if label_of(actor).startswith(TARGET_ACTOR_LABEL_PREFIX)]
        inspected.append(f"{source}={len(actors)} actors/{len(matches)} matches")
        if matches:
            log(f"using actor source: {source}")
            return matches[0]

    raise RuntimeError(
        f"No actor label starts with {TARGET_ACTOR_LABEL_PREFIX}. "
        f"Inspected: {'; '.join(inspected)}"
    )


def find_face_component(actor):
    components = actor.get_components_by_class(unreal.SkeletalMeshComponent)
    for component in components:
        if component.get_name() == TARGET_FACE_COMPONENT_NAME:
            return component
    for component in components:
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
        raise RuntimeError("Actor has no ControlRigComponent. Check the Face Runtime Control Rig component.")

    preferred = []
    for component in components:
        name = component.get_name().lower().replace(" ", "")
        if "face" in name or "runtime" in name:
            preferred.append(component)
    return (preferred or components)[0]


def ensure_rig_ready(rig_component, face_component):
    # This mirrors the blueprint path the user already tested, but stays guarded
    # because the component may already be initialized during PIE.
    try:
        if face_component is not None and hasattr(rig_component, "add_mapped_complete_skeletal_mesh"):
            direction = getattr(getattr(unreal, "ControlRigComponentMapDirection", object), "OUTPUT", None)
            if direction is None:
                direction = getattr(getattr(unreal, "ControlRigComponentMapDirection", object), "Output", None)
            if direction is not None:
                rig_component.add_mapped_complete_skeletal_mesh(face_component, direction)
    except Exception as exc:
        log(f"AddMappedCompleteSkeletalMesh skipped: {exc}")

    try:
        if hasattr(rig_component, "initialize"):
            rig_component.initialize()
    except Exception as exc:
        log(f"Initialize skipped: {exc}")


def set_one_control(rig_component, spec, value):
    name = spec["name"]
    control_type = spec["type"]
    if control_type == "vector2d":
        rig_component.set_control_vector2d(name, unreal.Vector2D(float(value[0]), float(value[1])))
    elif control_type == "float":
        rig_component.set_control_float(name, float(value))
    else:
        raise RuntimeError(f"Unsupported control type: {control_type} for {name}")


def apply_frame(rig_component, payload, frame_index):
    frames = payload["frames"]
    frame_index = max(0, min(frame_index, len(frames) - 1))
    values = frames[frame_index]
    specs = payload["control_specs"]
    for spec, value in zip(specs, values):
        set_one_control(rig_component, spec, value)
    rig_component.update(0.0)


class ControlRigProbePlayer:
    def __init__(self, rig_component, payload):
        self.rig_component = rig_component
        self.payload = payload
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
            apply_frame(self.rig_component, self.payload, len(self.payload["frames"]) - 1)
            self.stop("finished")
            return

        frame_index = int(elapsed * self.fps)
        apply_frame(self.rig_component, self.payload, frame_index)
        segment = self.current_segment(frame_index)
        if segment != self.last_segment:
            self.last_segment = segment
            log(f"segment={segment} frame={frame_index}")

    def start(self):
        self.tick_handle = unreal.register_slate_post_tick_callback(self.tick)
        apply_frame(self.rig_component, self.payload, 0)
        log(
            f"started controls={len(self.payload['control_specs'])} "
            f"frames={len(self.payload['frames'])} duration={self.duration_sec:.2f}s"
        )

    def stop(self, reason="stopped"):
        if self.tick_handle is not None:
            unreal.unregister_slate_post_tick_callback(self.tick_handle)
            self.tick_handle = None
        write_status(
            running=False,
            stop_reason=reason,
            stopped_at=time.strftime("%Y-%m-%d %H:%M:%S"),
        )
        log(f"stopped: {reason}")


def stop_existing_player():
    existing = globals().get("_META_TEACHER_CONTROL_RIG_PROBE_PLAYER")
    if existing is not None:
        try:
            existing.stop("replaced")
        except Exception as exc:
            log(f"Failed to stop previous player: {exc}")


def main():
    stop_existing_player()
    payload = load_payload()
    actor = find_teacher_actor()
    face_component = find_face_component(actor)
    rig_component = find_control_rig_component(actor)
    ensure_rig_ready(rig_component, face_component)

    player = ControlRigProbePlayer(rig_component, payload)
    globals()["_META_TEACHER_CONTROL_RIG_PROBE_PLAYER"] = player
    write_status(
        running=True,
        actor=label_of(actor),
        rig_component=rig_component.get_name(),
        face_component=face_component.get_name() if face_component else None,
        json_path=str(JSON_PATH),
        controls=len(payload["control_specs"]),
        frames=len(payload["frames"]),
        duration_sec=payload["duration_sec"],
        started_at=time.strftime("%Y-%m-%d %H:%M:%S"),
    )
    player.start()


main()
