import json
import math
import sys
from pathlib import Path

import unreal


SEQUENCE_PATH = "/Game/MetaTeacher/MEDTalk/LS_MetaTeacher_BodyBaseline_UpperBody"
RESULT_JSON = Path(r"D:\ue_proj\ccc\Saved\MetaTeacher\upperbody_existing_fk_channel_key_result.json")

FRAME_COUNT = 102
FPS = 30


def log(message):
    text = f"[UpperBodyExistingFKChannels] {message}"
    unreal.log(text)
    print(text)


def save_result(payload):
    RESULT_JSON.parent.mkdir(parents=True, exist_ok=True)
    RESULT_JSON.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    log(f"Wrote {RESULT_JSON}")


def normalize(text):
    keep = []
    for char in str(text).lower():
        if char.isalnum():
            keep.append(char)
    return "".join(keep)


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
    channels = []
    cls = getattr(unreal, "MovieSceneScriptingFloatChannel", None)
    if cls is not None and hasattr(section, "get_channels_by_type"):
        try:
            channels = list(section.get_channels_by_type(cls))
        except Exception:
            channels = []
    if not channels and hasattr(section, "get_all_channels"):
        try:
            channels = list(section.get_all_channels())
        except Exception:
            channels = []
    return channels


def find_controlrig_section(sequence):
    for binding in sequence.get_bindings():
        for track in binding.get_tracks():
            if track.get_class().get_name() != "MovieSceneControlRigParameterTrack":
                continue
            sections = list(track.get_sections())
            if sections:
                return binding, track, sections[0]
    raise RuntimeError("No MovieSceneControlRigParameterTrack section found. Open/create the FKControlRig sequence first.")


def find_channel(channels, control, axis):
    # Body FKControlRig channels are named like:
    #   head_CONTROL.Rotation.Y_5
    # From manual test: UI Rotation.Pitch maps to Rotation.Y.
    needle = normalize(f"{control}_CONTROL.Rotation.{axis}")
    matches = []
    for channel in channels:
        name = channel_name(channel)
        if needle in normalize(name):
            matches.append(channel)
    return matches[0] if matches else None


def wave(frame):
    return math.sin(float(frame) / 12.0)


def slow_wave(frame):
    return math.sin(float(frame) / 20.0)


def value_for(control, ui_axis, frame):
    # ui_axis is roll/pitch/yaw. Channel axis mapping is handled elsewhere.
    w = wave(frame)
    s = slow_wave(frame)
    if control == "head":
        if ui_axis == "pitch":
            return 30.0 * w
        if ui_axis == "yaw":
            return 14.0 * s
        if ui_axis == "roll":
            return 5.0 * s
    if control.startswith("neck"):
        if ui_axis == "pitch":
            return 15.0 * w
        if ui_axis == "yaw":
            return 7.0 * s
    if control.startswith("spine"):
        if ui_axis == "pitch":
            return 10.0 * w
        if ui_axis == "roll":
            return 8.0 * s
    if "clavicle_l" in control:
        if ui_axis == "roll":
            return 12.0 * w
    if "clavicle_r" in control:
        if ui_axis == "roll":
            return -12.0 * w
    return 0.0


def main():
    sequence = unreal.load_asset(SEQUENCE_PATH)
    if sequence is None:
        raise RuntimeError(f"Could not load sequence: {SEQUENCE_PATH}")
    unreal.LevelSequenceEditorBlueprintLibrary.open_level_sequence(sequence)
    sequence.set_display_rate(unreal.FrameRate(FPS, 1))
    sequence.set_playback_start(0)
    sequence.set_playback_end(FRAME_COUNT)

    binding, track, section = find_controlrig_section(sequence)
    channels = get_float_channels(section)
    names = [channel_name(ch) for ch in channels]

    # UE UI axis -> FKControlRig channel axis.
    axis_map = {
        "roll": "X",
        "pitch": "Y",
        "yaw": "Z",
    }

    targets = [
        ("head", "pitch"),
        ("head", "yaw"),
        ("head", "roll"),
        ("neck_02", "pitch"),
        ("neck_02", "yaw"),
        ("spine_05", "pitch"),
        ("spine_05", "roll"),
        ("clavicle_l", "roll"),
        ("clavicle_r", "roll"),
    ]

    keyed = []
    missing = []
    errors = []

    for control, ui_axis in targets:
        channel_axis = axis_map[ui_axis]
        channel = find_channel(channels, control, channel_axis)
        if channel is None:
            missing.append({"control": control, "ui_axis": ui_axis, "channel_axis": channel_axis})
            continue
        clear_channel(channel)
        written = 0
        for frame in range(FRAME_COUNT):
            ok, error = add_float_key(channel, frame, value_for(control, ui_axis, frame))
            if ok:
                written += 1
            else:
                errors.append({"channel": channel_name(channel), "frame": frame, "error": error})
                break
        keyed.append(
            {
                "control": control,
                "ui_axis": ui_axis,
                "channel_axis": channel_axis,
                "channel": channel_name(channel),
                "keys_written": written,
            }
        )

    unreal.EditorAssetLibrary.save_asset(SEQUENCE_PATH, only_if_is_dirty=False)

    result = {
        "ok": True,
        "sequence_path": SEQUENCE_PATH,
        "binding": binding.get_display_name(),
        "track_class": track.get_class().get_name(),
        "section_class": section.get_class().get_name(),
        "channel_count": len(channels),
        "keyed": keyed,
        "missing": missing,
        "errors": errors[:20],
        "first_80_channels": names[:80],
    }
    save_result(result)
    log("Done")


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        try:
            save_result({"ok": False, "error": str(exc)})
        except Exception:
            pass
        unreal.log_error(f"[UpperBodyExistingFKChannels] Failed: {exc}")
        print(f"[UpperBodyExistingFKChannels] Failed: {exc}")
        sys.exit(1)
