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

TARGET_ACTOR_LABEL = "BP_teacher_1"
BODY_COMPONENT_NAME = "Body"
BASELINE_JSON = Path(r"D:\MetaTeacherData\face_body_v0\baseline_upperbody_curves.json")
RESULT_JSON = Path(
    r"D:\ue_proj\ccc\Saved\MetaTeacher\upperbody_direct_channel_result.json"
)

FPS = 30
DEFAULT_FRAME_COUNT = 120


def log(message):
    text = f"[UpperBodyDirectChannels] {message}"
    unreal.log(text)
    print(text)


def fail(message):
    unreal.log_error(f"[UpperBodyDirectChannels] {message}")
    raise RuntimeError(message)


def save_result(payload):
    RESULT_JSON.parent.mkdir(parents=True, exist_ok=True)
    RESULT_JSON.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    log(f"Wrote result report: {RESULT_JSON}")


def load_frame_count():
    if not BASELINE_JSON.is_file():
        return DEFAULT_FRAME_COUNT, FPS
    data = json.loads(BASELINE_JSON.read_text(encoding="utf-8"))
    clips = data.get("clips") or []
    if not clips:
        return DEFAULT_FRAME_COUNT, int(data.get("fps") or FPS)
    frames = clips[0].get("frames") or []
    fps = int(clips[0].get("fps") or data.get("fps") or FPS)
    return max(len(frames), 1), fps


def ensure_world():
    subsystem = unreal.get_editor_subsystem(unreal.LevelEditorSubsystem)
    if not subsystem.load_level(PROJECT_MAP):
        fail(f"Could not load map: {PROJECT_MAP}")


def find_actor_by_label(label):
    actors = unreal.EditorLevelLibrary.get_all_level_actors()
    for actor in actors:
        if actor.get_actor_label() == label:
            return actor
    for actor in actors:
        if actor.get_actor_label().startswith(label):
            return actor
    return None


def find_teacher_body():
    teacher = find_actor_by_label(TARGET_ACTOR_LABEL)
    if teacher is None:
        labels = [a.get_actor_label() for a in unreal.EditorLevelLibrary.get_all_level_actors()]
        fail(f"Could not find {TARGET_ACTOR_LABEL}. Visible actors: {labels[:30]}")

    components = teacher.get_components_by_class(unreal.SkeletalMeshComponent)
    for component in components:
        if component.get_name() == BODY_COMPONENT_NAME:
            return teacher, component
    for component in components:
        if "body" in component.get_name().lower():
            return teacher, component
    fail(f"Could not find Body skeletal mesh component on {teacher.get_actor_label()}")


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
    for binding in list(sequence.get_bindings()):
        try:
            binding.remove()
        except Exception as exc:
            log(f"Could not remove binding {binding.get_display_name()}: {exc}")


def create_fk_track(sequence, body_component):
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
        fail("Could not create FKControlRig track")
    return binding, track


def get_sections(track):
    try:
        return list(track.get_sections())
    except Exception:
        return []


def get_channels(section):
    for method_name in ("get_channels", "get_all_channels"):
        method = getattr(section, method_name, None)
        if method is None:
            continue
        try:
            channels = method()
            return list(channels)
        except Exception:
            pass
    return []


def channel_name(channel):
    for method_name in ("get_name", "get_display_name"):
        method = getattr(channel, method_name, None)
        if method is None:
            continue
        try:
            return str(method())
        except Exception:
            pass
    return str(channel)


def normalize(text):
    keep = []
    for char in text.lower():
        if char.isalnum():
            keep.append(char)
    return "".join(keep)


def add_key(channel, frame, value):
    frame_number = unreal.FrameNumber(int(frame))
    attempts = [
        (frame_number, float(value), 0.0, unreal.MovieSceneTimeUnit.DISPLAY_RATE),
        (frame_number, float(value), 0.0),
        (frame_number, float(value)),
    ]
    last_error = None
    for args in attempts:
        try:
            channel.add_key(*args)
            return True, None
        except Exception as exc:
            last_error = exc
    return False, str(last_error)


def clear_channel(channel):
    try:
        for key in list(channel.get_keys()):
            try:
                channel.remove_key(key)
            except Exception:
                pass
    except Exception:
        pass


def value_for(control, axis, frame):
    t = float(frame) / 12.0
    wave = math.sin(t)
    slow = math.sin(t * 0.55)

    if control == "head":
        if axis == "pitch":
            return 30.0 * wave
        if axis == "yaw":
            return 15.0 * slow
        return 0.0

    if control.startswith("neck"):
        if axis == "pitch":
            return 15.0 * wave
        if axis == "yaw":
            return 8.0 * slow
        return 0.0

    if control.startswith("spine"):
        if axis == "pitch":
            return 10.0 * wave
        if axis == "roll":
            return 8.0 * math.sin(t * 0.7)
        return 0.0

    if "clavicle_l" in control or "upperarm" in control and control.endswith("_l"):
        return 12.0 * wave if axis == "roll" else 0.0

    if "clavicle_r" in control or "upperarm" in control and control.endswith("_r"):
        return -12.0 * wave if axis == "roll" else 0.0

    return 0.0


def build_targets():
    return [
        ("head", "pitch"),
        ("head", "yaw"),
        ("neck_02", "pitch"),
        ("neck_02", "yaw"),
        ("neck_01", "pitch"),
        ("neck_01", "yaw"),
        ("spine_05", "pitch"),
        ("spine_05", "roll"),
        ("spine_04", "pitch"),
        ("spine_04", "roll"),
        ("spine_03", "pitch"),
        ("spine_03", "roll"),
        ("clavicle_l", "roll"),
        ("clavicle_r", "roll"),
        ("upperarm_l", "roll"),
        ("upperarm_r", "roll"),
        ("upperarm_bck_l", "roll"),
        ("upperarm_bck_r", "roll"),
        ("upperarm_fwd_l", "roll"),
        ("upperarm_fwd_r", "roll"),
        ("upperarm_in_l", "roll"),
        ("upperarm_in_r", "roll"),
        ("upperarm_out_l", "roll"),
        ("upperarm_out_r", "roll"),
    ]


def channel_matches(name, control, axis):
    n = normalize(name)
    c = normalize(control)
    a = normalize(axis)
    if c not in n:
        return False
    if "rotation" not in n and "rot" not in n:
        return False
    return a in n


def key_direct_channels(track, frame_count):
    sections = get_sections(track)
    all_channels = []
    for section in sections:
        all_channels.extend(get_channels(section))

    channel_labels = [channel_name(channel) for channel in all_channels]
    keyed = []
    missing = []
    errors = []

    for control, axis in build_targets():
        matches = [
            channel
            for channel in all_channels
            if channel_matches(channel_name(channel), control, axis)
        ]
        if not matches:
            missing.append({"control": control, "axis": axis})
            continue

        channel = matches[0]
        name = channel_name(channel)
        clear_channel(channel)
        written = 0
        for frame in range(frame_count):
            ok, error = add_key(channel, frame, value_for(control, axis, frame))
            if ok:
                written += 1
            else:
                errors.append({"channel": name, "frame": frame, "error": error})
                break
        keyed.append(
            {
                "control": control,
                "axis": axis,
                "channel": name,
                "keys_written": written,
            }
        )

    return {
        "section_count": len(sections),
        "channel_count": len(all_channels),
        "channel_names_first_200": channel_labels[:200],
        "keyed_channels": keyed,
        "missing_targets": missing,
        "errors": errors[:50],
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
            fail("Could not spawn LevelSequenceActor")
        actor.set_actor_label(SEQUENCE_ACTOR_LABEL, mark_dirty=True)
    actor.set_sequence(sequence)
    settings = actor.get_editor_property("playback_settings")
    settings.set_editor_property("auto_play", True)
    settings.set_editor_property("disable_camera_cuts", True)
    actor.set_editor_property("playback_settings", settings)
    return actor


def main():
    ensure_world()
    frame_count, fps = load_frame_count()
    teacher, body = find_teacher_body()
    sequence = create_or_reuse_sequence(frame_count, fps)
    clear_sequence(sequence)
    binding, track = create_fk_track(sequence, body)
    key_result = key_direct_channels(track, frame_count)
    actor = get_or_spawn_sequence_actor(sequence)

    unreal.EditorAssetLibrary.save_asset(SEQUENCE_PATH, only_if_is_dirty=False)
    unreal.EditorLevelLibrary.save_current_level()

    result = {
        "ok": True,
        "sequence_path": SEQUENCE_PATH,
        "sequence_actor": actor.get_actor_label(),
        "target_actor": teacher.get_actor_label(),
        "body_component": body.get_name(),
        "frame_count": frame_count,
        "fps": fps,
        "binding_id": str(binding.get_id()),
        "track_class": track.get_class().get_name(),
        **key_result,
    }
    save_result(result)
    log("Direct channel key test finished")


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        try:
            save_result({"ok": False, "error": str(exc)})
        except Exception:
            pass
        unreal.log_error(f"[UpperBodyDirectChannels] Failed: {exc}")
        print(f"[UpperBodyDirectChannels] Failed: {exc}")
        sys.exit(1)
