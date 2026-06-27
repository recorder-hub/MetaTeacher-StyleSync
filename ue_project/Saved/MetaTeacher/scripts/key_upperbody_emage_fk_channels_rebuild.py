import json
import sys
from pathlib import Path

import unreal


PROJECT_MAP = "/Game/NewMap2"
SEQUENCE_FOLDER = "/Game/MetaTeacher/MEDTalk"
SEQUENCE_NAME = "LS_MetaTeacher_BodyBaseline_UpperBody"
SEQUENCE_PATH = f"{SEQUENCE_FOLDER}/{SEQUENCE_NAME}"

TARGET_ACTOR_LABEL = "BP_teacher_1"
BODY_COMPONENT_NAME = "Body"

EMAGE_FK_JSON = Path(r"D:\MetaTeacherData\face_body_v0\emage_upperbody_fk_curves.json")
RESULT_JSON = Path(r"D:\ue_proj\ccc\Saved\MetaTeacher\upperbody_emage_fk_channel_key_result.json")

MOTION_SCALE = 1.0

AXIS_MAP = {
    "rotation_x_deg": "X",
    "rotation_y_deg": "Y",
    "rotation_z_deg": "Z",
}


def log(message):
    text = f"[UpperBodyEMAGEFKRebuild] {message}"
    unreal.log(text)
    print(text)


def save_result(payload):
    RESULT_JSON.parent.mkdir(parents=True, exist_ok=True)
    RESULT_JSON.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    log(f"Wrote {RESULT_JSON}")


def normalize(text):
    chars = []
    for char in str(text).lower():
        if char.isalnum():
            chars.append(char)
    return "".join(chars)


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


def clear_channel(channel):
    try:
        keys = list(channel.get_keys())
    except Exception:
        return
    for key in keys:
        try:
            channel.remove_key(key)
        except Exception:
            pass


def add_float_key(channel, frame, value):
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


def get_float_channels(section):
    cls = getattr(unreal, "MovieSceneScriptingFloatChannel", None)
    if cls is not None and hasattr(section, "get_channels_by_type"):
        try:
            channels = list(section.get_channels_by_type(cls))
            if channels:
                return channels
        except Exception:
            pass
    if hasattr(section, "get_all_channels"):
        try:
            return list(section.get_all_channels())
        except Exception:
            pass
    return []


def get_best_controlrig_section(sequence):
    best = None
    best_channels = []
    for binding in sequence.get_bindings():
        for track in binding.get_tracks():
            if track.get_class().get_name() != "MovieSceneControlRigParameterTrack":
                continue
            for section in track.get_sections():
                channels = get_float_channels(section)
                if best is None or len(channels) > len(best_channels):
                    best = (binding, track, section)
                    best_channels = channels
    return best, best_channels


def find_channel(channels, control, channel_axis):
    needle = normalize(f"{control}_CONTROL.Rotation.{channel_axis}")
    for channel in channels:
        if needle in normalize(channel_name(channel)):
            return channel
    return None


def load_emage_fk():
    if not EMAGE_FK_JSON.is_file():
        raise RuntimeError(f"EMAGE FK JSON not found: {EMAGE_FK_JSON}")
    data = json.loads(EMAGE_FK_JSON.read_text(encoding="utf-8"))
    if not data.get("controls"):
        raise RuntimeError(f"No controls in {EMAGE_FK_JSON}")
    return data


def load_or_create_sequence(frame_count, fps):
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
            raise RuntimeError(f"Could not create sequence: {SEQUENCE_PATH}")
    sequence.set_display_rate(unreal.FrameRate(fps, 1))
    sequence.set_playback_start(0)
    sequence.set_playback_end(frame_count)
    return sequence


def ensure_world_and_body():
    subsystem = unreal.get_editor_subsystem(unreal.LevelEditorSubsystem)
    try:
        subsystem.load_level(PROJECT_MAP)
    except Exception:
        pass

    actors = unreal.EditorLevelLibrary.get_all_level_actors()
    teacher = None
    for actor in actors:
        if actor.get_actor_label() == TARGET_ACTOR_LABEL:
            teacher = actor
            break
    if teacher is None:
        for actor in actors:
            if actor.get_actor_label().startswith(TARGET_ACTOR_LABEL):
                teacher = actor
                break
    if teacher is None:
        labels = [actor.get_actor_label() for actor in actors[:30]]
        raise RuntimeError(f"Could not find actor {TARGET_ACTOR_LABEL}. Visible actors: {labels}")

    components = teacher.get_components_by_class(unreal.SkeletalMeshComponent)
    body = None
    for component in components:
        if component.get_name() == BODY_COMPONENT_NAME:
            body = component
            break
    if body is None:
        for component in components:
            if "body" in component.get_name().lower():
                body = component
                break
    if body is None:
        raise RuntimeError(f"Could not find Body skeletal mesh component on {teacher.get_actor_label()}")
    return teacher, body


def clear_sequence(sequence):
    for binding in list(sequence.get_bindings()):
        try:
            binding.remove()
        except Exception as exc:
            log(f"Could not remove binding {binding.get_display_name()}: {exc}")


def find_proxy_control_rig(sequence, track):
    try:
        proxies = unreal.ControlRigSequencerLibrary.get_control_rigs(sequence)
    except Exception:
        return None
    for proxy in proxies:
        try:
            if proxy.get_editor_property("track") == track:
                return proxy.get_editor_property("control_rig")
        except Exception:
            pass
    if proxies:
        try:
            return proxies[-1].get_editor_property("control_rig")
        except Exception:
            return None
    return None


def make_seed_transform(pitch=10.0):
    return unreal.EulerTransform(
        unreal.Vector(0.0, 0.0, 0.0),
        unreal.Rotator(float(pitch), 0.0, 0.0),
        unreal.Vector(1.0, 1.0, 1.0),
    )


def seed_control_channels(sequence, track):
    control_rig = find_proxy_control_rig(sequence, track)
    if control_rig is None:
        return ["no_control_rig_proxy"]

    errors = []
    for name in ("head", "head_CONTROL", "neck_02", "neck_02_CONTROL"):
        try:
            unreal.ControlRigSequencerLibrary.set_local_control_rig_euler_transform(
                sequence,
                control_rig,
                name,
                unreal.FrameNumber(0),
                make_seed_transform(10.0),
                unreal.MovieSceneTimeUnit.DISPLAY_RATE,
                True,
            )
        except Exception as exc:
            errors.append(f"{name}: {exc}")
    return errors


def rebuild_body_fk_sequence(sequence, body):
    clear_sequence(sequence)
    unreal.LevelSequenceEditorBlueprintLibrary.open_level_sequence(sequence)
    binding = sequence.add_possessable(body)
    world = unreal.EditorLevelLibrary.get_editor_world()
    track = unreal.ControlRigSequencerLibrary.find_or_create_control_rig_track(
        world,
        sequence,
        unreal.FKControlRig.static_class(),
        binding,
        False,
    )
    if track is None:
        raise RuntimeError("Could not create Body FKControlRig track")
    seed_errors = seed_control_channels(sequence, track)
    unreal.EditorAssetLibrary.save_asset(SEQUENCE_PATH, only_if_is_dirty=False)
    unreal.LevelSequenceEditorBlueprintLibrary.open_level_sequence(sequence)
    return seed_errors


def ensure_channels(sequence, body):
    found, channels = get_best_controlrig_section(sequence)
    if found is not None and channels:
        return found, channels, False, []

    log("No float channels found; rebuilding Body FKControlRig sequence")
    seed_errors = rebuild_body_fk_sequence(sequence, body)
    found, channels = get_best_controlrig_section(sequence)
    if found is not None and channels:
        return found, channels, True, seed_errors

    raise RuntimeError(
        "No float channels found after rebuilding Body FKControlRig. "
        "Open the sequence, manually key head Rotation.Pitch once, then rerun this script."
    )


def key_one_axis(channels, control, axis_name, values):
    channel_axis = AXIS_MAP[axis_name]
    channel = find_channel(channels, control, channel_axis)
    if channel is None:
        return {
            "ok": False,
            "control": control,
            "axis_name": axis_name,
            "channel_axis": channel_axis,
            "error": "channel_not_found",
        }

    clear_channel(channel)
    written = 0
    max_abs = 0.0
    for frame, raw_value in enumerate(values):
        value = float(raw_value) * MOTION_SCALE
        max_abs = max(max_abs, abs(value))
        ok, error = add_float_key(channel, frame, value)
        if not ok:
            return {
                "ok": False,
                "control": control,
                "axis_name": axis_name,
                "channel_axis": channel_axis,
                "channel": channel_name(channel),
                "keys_written": written,
                "error": error,
            }
        written += 1

    return {
        "ok": True,
        "control": control,
        "axis_name": axis_name,
        "channel_axis": channel_axis,
        "channel": channel_name(channel),
        "keys_written": written,
        "max_abs_value": max_abs,
    }


def main():
    data = load_emage_fk()
    fps = int(data.get("fps") or 30)
    frame_count = int(data.get("frame_count") or 1)

    teacher, body = ensure_world_and_body()
    sequence = load_or_create_sequence(frame_count, fps)
    unreal.LevelSequenceEditorBlueprintLibrary.open_level_sequence(sequence)

    (binding, track, section), channels, rebuilt, seed_errors = ensure_channels(sequence, body)

    keyed = []
    missing = []
    errors = []
    for control, control_data in data["controls"].items():
        for axis_name in ("rotation_x_deg", "rotation_y_deg", "rotation_z_deg"):
            values = control_data.get(axis_name)
            if not values:
                continue
            result = key_one_axis(channels, control, axis_name, values)
            if result["ok"]:
                keyed.append(result)
            elif result.get("error") == "channel_not_found":
                missing.append(result)
            else:
                errors.append(result)

    unreal.EditorAssetLibrary.save_asset(SEQUENCE_PATH, only_if_is_dirty=False)
    try:
        unreal.EditorLevelLibrary.save_current_level()
    except Exception:
        pass

    report = {
        "ok": not errors,
        "sequence_path": SEQUENCE_PATH,
        "emage_fk_json": str(EMAGE_FK_JSON),
        "source": data.get("source"),
        "fps": fps,
        "frame_count": frame_count,
        "motion_scale": MOTION_SCALE,
        "target_actor": teacher.get_actor_label(),
        "body_component": body.get_name(),
        "rebuilt_sequence": rebuilt,
        "seed_errors": seed_errors,
        "binding": str(binding.get_display_name()),
        "track_class": track.get_class().get_name(),
        "section_class": section.get_class().get_name(),
        "channel_count": len(channels),
        "keyed": keyed,
        "missing": missing,
        "errors": errors,
        "sample_channels": [channel_name(channel) for channel in channels[:80]],
    }
    save_result(report)
    log(f"Done. keyed={len(keyed)}, missing={len(missing)}, errors={len(errors)}, rebuilt={rebuilt}")


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        try:
            save_result({"ok": False, "error": str(exc)})
        except Exception:
            pass
        unreal.log_error(f"[UpperBodyEMAGEFKRebuild] Failed: {exc}")
        print(f"[UpperBodyEMAGEFKRebuild] Failed: {exc}")
        sys.exit(1)
