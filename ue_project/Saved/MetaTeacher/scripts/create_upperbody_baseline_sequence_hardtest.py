import json
import math
import sys
from pathlib import Path

import unreal


PROJECT_MAP = "/Game/NewMap2"
SEQUENCE_FOLDER = "/Game/MetaTeacher/MEDTalk"
SEQUENCE_NAME = "LS_MetaTeacher_BodyBaseline_UpperBody"
SEQUENCE_PATH = f"{SEQUENCE_FOLDER}/{SEQUENCE_NAME}"
SEQUENCE_ACTOR_LABEL = "LSA_MetaTeacher_BodyBaseline_UpperBody"
FACE_SEQUENCE_PATH = "/Game/MetaTeacher/MEDTalk/LS_MEDTalk_174D_Angry"
FACE_SEQUENCE_ACTOR_LABEL = "LSA_MEDTalk_174D_Angry"

TARGET_ACTOR_LABEL = "BP_teacher_1"
BODY_COMPONENT_NAME = "Body"
BASELINE_JSON = Path(
    r"D:\MetaTeacherData\face_body_v0\baseline_upperbody_curves.json"
)
RESULT_JSON = Path(
    r"D:\ue_proj\ccc\Saved\MetaTeacher\upperbody_baseline_import_result.json"
)

CLIP_INDEX = 0
AMPLITUDE_SCALE = 50.0
FORCE_HARD_TEST_MOTION = True


CONTROL_SPECS = [
    {
        "logical_name": "spine",
        "candidates": ["spine_05", "spine_04", "spine_03"],
        "curves": {
            "pitch": "spine_pitch_deg",
            "roll": "spine_roll_deg",
        },
    },
    {
        "logical_name": "neck",
        "candidates": ["neck_01", "neck_02"],
        "curves": {
            "pitch": "neck_pitch_deg",
            "yaw": ("head_yaw_deg", 0.35),
        },
    },
    {
        "logical_name": "head",
        "candidates": ["head"],
        "curves": {
            "pitch": "head_pitch_deg",
            "yaw": "head_yaw_deg",
        },
    },
    {
        "logical_name": "left_clavicle",
        "candidates": ["clavicle_l", "clavicle_L", "left_clavicle"],
        "curves": {
            "pitch": "left_clavicle_pitch_deg",
            "roll": "left_clavicle_roll_deg",
        },
    },
    {
        "logical_name": "right_clavicle",
        "candidates": ["clavicle_r", "clavicle_R", "right_clavicle"],
        "curves": {
            "pitch": "right_clavicle_pitch_deg",
            "roll": "right_clavicle_roll_deg",
        },
    },
    {
        "logical_name": "left_upperarm",
        "candidates": ["upperarm_l", "upperarm_L", "left_upperarm"],
        "curves": {
            "roll": "left_upperarm_roll_deg",
        },
    },
    {
        "logical_name": "right_upperarm",
        "candidates": ["upperarm_r", "upperarm_R", "right_upperarm"],
        "curves": {
            "roll": "right_upperarm_roll_deg",
        },
    },
]


def log(message):
    text = f"[MetaTeacherUpperBody] {message}"
    unreal.log(text)
    print(text)


def fail(message):
    unreal.log_error(f"[MetaTeacherUpperBody] {message}")
    raise RuntimeError(message)


def save_result(payload):
    RESULT_JSON.parent.mkdir(parents=True, exist_ok=True)
    RESULT_JSON.write_text(
        json.dumps(payload, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )
    log(f"Wrote result report: {RESULT_JSON}")


def load_baseline_clip():
    if not BASELINE_JSON.is_file():
        fail(f"Baseline curve JSON not found: {BASELINE_JSON}")
    with BASELINE_JSON.open("r", encoding="utf-8") as handle:
        data = json.load(handle)

    clips = data.get("clips", [])
    if not clips:
        fail(f"No clips in baseline JSON: {BASELINE_JSON}")
    if CLIP_INDEX >= len(clips):
        fail(f"CLIP_INDEX={CLIP_INDEX} but only {len(clips)} clips exist")

    clip = clips[CLIP_INDEX]
    frames = clip.get("frames", [])
    if not frames:
        fail(f"No frames in clip index {CLIP_INDEX}")

    fps = int(clip.get("fps") or data.get("fps") or 30)
    log(
        f"Loaded baseline clip index={CLIP_INDEX}, "
        f"source={clip.get('source_audio')}, frames={len(frames)}, fps={fps}"
    )
    return clip, frames, fps


def get_or_load_current_world():
    world = unreal.EditorLevelLibrary.get_editor_world()
    if world is not None:
        return world

    subsystem = unreal.get_editor_subsystem(unreal.LevelEditorSubsystem)
    if not subsystem.load_level(PROJECT_MAP):
        fail(f"Could not load map: {PROJECT_MAP}")
    world = unreal.EditorLevelLibrary.get_editor_world()
    if world is None:
        fail("Could not get editor world after loading map")
    return world


def try_load_world_partition_actors():
    try:
        wp_lib = unreal.WorldPartitionBlueprintLibrary
        world = unreal.EditorLevelLibrary.get_editor_world()
        if world is not None and hasattr(wp_lib, "load_actors"):
            wp_lib.load_actors(world)
            log("Requested World Partition actors to load")
    except Exception as exc:
        log(f"World Partition actor load skipped: {exc}")


def find_actor_by_label(label):
    actors = unreal.EditorLevelLibrary.get_all_level_actors()
    exact = [actor for actor in actors if actor.get_actor_label() == label]
    if exact:
        return exact[0]

    prefix = [
        actor
        for actor in actors
        if actor.get_actor_label().startswith(label)
    ]
    if prefix:
        return prefix[0]
    return None


def find_body_component(actor):
    components = actor.get_components_by_class(unreal.SkeletalMeshComponent)
    for component in components:
        if component.get_name() == BODY_COMPONENT_NAME:
            return component
    for component in components:
        name = component.get_name().lower()
        if "body" in name:
            return component
    return None


def find_teacher_and_body():
    try_load_world_partition_actors()
    actor = find_actor_by_label(TARGET_ACTOR_LABEL)
    if actor is None:
        labels = [
            a.get_actor_label()
            for a in unreal.EditorLevelLibrary.get_all_level_actors()
        ]
        fail(
            f"Could not find actor '{TARGET_ACTOR_LABEL}'. "
            f"Open NewMap2 in the editor and make sure BP_teacher_1 is loaded. "
            f"Visible actors include: {labels[:20]}"
        )

    body = find_body_component(actor)
    if body is None:
        fail(f"Actor {actor.get_actor_label()} has no Body skeletal mesh component")

    log(
        f"Target actor={actor.get_actor_label()}, "
        f"body component={body.get_name()}"
    )
    return actor, body


def create_or_reuse_sequence(frame_count, fps):
    sequence = unreal.load_asset(SEQUENCE_PATH)
    if sequence is None:
        asset_tools = unreal.AssetToolsHelpers.get_asset_tools()
        sequence = asset_tools.create_asset(
            SEQUENCE_NAME,
            SEQUENCE_FOLDER,
            unreal.LevelSequence,
            unreal.LevelSequenceFactoryNew(),
        )
        if sequence is None:
            fail(f"Could not create sequence: {SEQUENCE_PATH}")
        log(f"Created sequence: {SEQUENCE_PATH}")
    else:
        log(f"Reusing sequence: {SEQUENCE_PATH}")

    sequence.set_display_rate(unreal.FrameRate(fps, 1))
    sequence.set_playback_start(0)
    sequence.set_playback_end(frame_count)
    return sequence


def clear_sequence(sequence):
    removed = 0
    for binding in list(sequence.get_bindings()):
        try:
            binding.remove()
            removed += 1
        except Exception as exc:
            log(f"Could not remove old binding {binding.get_display_name()}: {exc}")
    if removed:
        log(f"Cleared {removed} old sequence bindings from {SEQUENCE_PATH}")


def find_created_control_rig(sequence, track):
    proxies = unreal.ControlRigSequencerLibrary.get_control_rigs(sequence)
    for proxy in proxies:
        proxy_track = proxy.get_editor_property("track")
        if proxy_track == track:
            return proxy.get_editor_property("control_rig")
    if len(proxies) == 1:
        return proxies[0].get_editor_property("control_rig")
    return None


def list_control_names(control_rig):
    names = set()
    hierarchy = getattr(control_rig, "hierarchy", None)
    if hierarchy is None:
        return names
    try:
        keys = hierarchy.get_all_keys(True)
    except Exception:
        try:
            keys = hierarchy.get_all_keys()
        except Exception:
            return names

    for key in keys:
        try:
            key_type = key.get_editor_property("type")
            if key_type != unreal.RigElementType.CONTROL:
                continue
            names.add(str(key.get_editor_property("name")))
        except Exception:
            try:
                names.add(str(key.name))
            except Exception:
                pass
    return names


def pick_control(control_names, candidates):
    if not control_names:
        return candidates[0]
    for candidate in candidates:
        if candidate in control_names:
            return candidate
    lower_map = {name.lower(): name for name in control_names}
    for candidate in candidates:
        found = lower_map.get(candidate.lower())
        if found:
            return found
    return None


def curve_value(frame_data, curve_spec):
    if curve_spec is None:
        return 0.0
    scale = 1.0
    name = curve_spec
    if isinstance(curve_spec, (list, tuple)):
        name = curve_spec[0]
        scale = float(curve_spec[1])
    return float(frame_data.get(name, 0.0)) * scale * AMPLITUDE_SCALE


def make_euler_transform(pitch=0.0, yaw=0.0, roll=0.0):
    return unreal.EulerTransform(
        unreal.Vector(0.0, 0.0, 0.0),
        unreal.Rotator(float(pitch), float(yaw), float(roll)),
        unreal.Vector(1.0, 1.0, 1.0),
    )


def key_one_control(sequence, control_rig, control_name, frames, values):
    # Use per-frame writes for this visible test. In some UE builds the batch
    # setter reports success but leaves Sequencer channels at zero.
    for frame, value in zip(frames, values):
        unreal.ControlRigSequencerLibrary.set_local_control_rig_euler_transform(
            sequence,
            control_rig,
            control_name,
            frame,
            value,
            unreal.MovieSceneTimeUnit.DISPLAY_RATE,
            True,
        )
    return "per_frame_euler_visible_test"


def visible_test_rotation(logical_name, index):
    t = float(index) / 12.0
    wave = math.sin(t)
    if logical_name == "head":
        return 25.0 * wave, 12.0 * math.sin(t * 0.55), 0.0
    if logical_name == "neck":
        return 12.0 * wave, 5.0 * math.sin(t * 0.55), 0.0
    if logical_name == "spine":
        return 8.0 * wave, 0.0, 5.0 * math.sin(t * 0.7)
    if logical_name == "left_clavicle":
        return 0.0, 0.0, 10.0 * wave
    if logical_name == "right_clavicle":
        return 0.0, 0.0, -10.0 * wave
    if logical_name == "left_upperarm":
        return 0.0, 0.0, 12.0 * wave
    if logical_name == "right_upperarm":
        return 0.0, 0.0, -12.0 * wave
    return 0.0, 0.0, 0.0


def key_body_fk_control_rig(sequence, body_component, baseline_frames):
    unreal.LevelSequenceEditorBlueprintLibrary.open_level_sequence(sequence)
    binding = sequence.add_possessable(body_component)
    world = unreal.EditorLevelLibrary.get_editor_world()
    track = unreal.ControlRigSequencerLibrary.find_or_create_control_rig_track(
        world,
        sequence,
        unreal.FKControlRig.static_class(),
        binding,
        False,
    )
    if track is None:
        fail("Could not create FK Control Rig track for Body component")

    control_rig = find_created_control_rig(sequence, track)
    if control_rig is None:
        fail("FK Control Rig track exists but its ControlRig instance was not found")

    control_names = list_control_names(control_rig)
    log(f"FK Control Rig exposes {len(control_names)} control names")

    frame_numbers = [
        unreal.FrameNumber(int(frame.get("frame", index)))
        for index, frame in enumerate(baseline_frames)
    ]
    keyed_controls = []
    missing_controls = []

    for spec in CONTROL_SPECS:
        control_name = pick_control(control_names, spec["candidates"])
        if not control_name:
            missing_controls.append(
                {
                    "logical_name": spec["logical_name"],
                    "candidates": spec["candidates"],
                }
            )
            log(
                f"Missing control for {spec['logical_name']}: "
                f"{', '.join(spec['candidates'])}"
            )
            continue

        values = []
        for index, frame_data in enumerate(baseline_frames):
            if FORCE_HARD_TEST_MOTION:
                pitch, yaw, roll = visible_test_rotation(spec["logical_name"], index)
            else:
                pitch = curve_value(frame_data, spec["curves"].get("pitch"))
                yaw = curve_value(frame_data, spec["curves"].get("yaw"))
                roll = curve_value(frame_data, spec["curves"].get("roll"))
            values.append(make_euler_transform(pitch=pitch, yaw=yaw, roll=roll))

        key_mode = key_one_control(
            sequence,
            control_rig,
            control_name,
            frame_numbers,
            values,
        )
        keyed_controls.append(
            {
                "logical_name": spec["logical_name"],
                "control_name": control_name,
                "source_curves": spec["curves"],
                "frame_count": len(values),
                "key_mode": key_mode,
            }
        )
        log(
            f"Keyed {spec['logical_name']} -> {control_name} "
            f"({len(values)} frames)"
        )

    return {
        "binding_id": str(binding.get_id()),
        "track_class": track.get_class().get_name(),
        "control_name_count": len(control_names),
        "keyed_controls": keyed_controls,
        "missing_controls": missing_controls,
    }


def get_or_spawn_sequence_actor(sequence):
    actor = find_actor_by_label(SEQUENCE_ACTOR_LABEL)
    if actor is None:
        actor = unreal.EditorLevelLibrary.spawn_actor_from_class(
            unreal.LevelSequenceActor,
            unreal.Vector(0.0, 0.0, 0.0),
            unreal.Rotator(0.0, 0.0, 0.0),
        )
        if actor is None:
            fail("Could not spawn LevelSequenceActor for upper-body baseline")
        actor.set_actor_label(SEQUENCE_ACTOR_LABEL, mark_dirty=True)
        log(f"Spawned sequence actor: {SEQUENCE_ACTOR_LABEL}")
    else:
        log(f"Reusing sequence actor: {SEQUENCE_ACTOR_LABEL}")

    actor.set_sequence(sequence)
    settings = actor.get_editor_property("playback_settings")
    settings.set_editor_property("auto_play", True)
    settings.set_editor_property("pause_at_end", False)
    settings.set_editor_property("disable_camera_cuts", True)
    actor.set_editor_property("playback_settings", settings)
    return actor


def inspect_face_sequence_actor():
    face_sequence = unreal.load_asset(FACE_SEQUENCE_PATH)
    actor = find_actor_by_label(FACE_SEQUENCE_ACTOR_LABEL)
    return {
        "face_sequence_path": FACE_SEQUENCE_PATH,
        "face_sequence_exists": face_sequence is not None,
        "face_sequence_actor_label": FACE_SEQUENCE_ACTOR_LABEL,
        "face_sequence_actor_exists": actor is not None,
    }


def main():
    get_or_load_current_world()
    clip, baseline_frames, fps = load_baseline_clip()
    teacher, body = find_teacher_and_body()
    sequence = create_or_reuse_sequence(len(baseline_frames), fps)
    clear_sequence(sequence)
    key_result = key_body_fk_control_rig(sequence, body, baseline_frames)
    sequence_actor = get_or_spawn_sequence_actor(sequence)

    unreal.EditorAssetLibrary.save_asset(SEQUENCE_PATH, only_if_is_dirty=False)
    unreal.EditorLevelLibrary.save_current_level()

    result = {
        "map_hint": PROJECT_MAP,
        "sequence_path": SEQUENCE_PATH,
        "sequence_actor": sequence_actor.get_actor_label(),
        "baseline_json": str(BASELINE_JSON),
        "clip_index": CLIP_INDEX,
        "clip_source_file": clip.get("source_file"),
        "clip_source_audio": clip.get("source_audio"),
        "fps": fps,
        "frame_count": len(baseline_frames),
        "duration_sec": len(baseline_frames) / float(fps),
        "amplitude_scale": AMPLITUDE_SCALE,
        "target_actor": teacher.get_actor_label(),
        "body_component": body.get_name(),
        **key_result,
        **inspect_face_sequence_actor(),
    }
    save_result(result)
    log("Upper-body baseline import finished")


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        payload = {
            "ok": False,
            "error": str(exc),
            "baseline_json": str(BASELINE_JSON),
            "sequence_path": SEQUENCE_PATH,
        }
        try:
            save_result(payload)
        except Exception:
            pass
        unreal.log_error(f"[MetaTeacherUpperBody] Failed: {exc}")
        print(f"[MetaTeacherUpperBody] Failed: {exc}")
        sys.exit(1)
