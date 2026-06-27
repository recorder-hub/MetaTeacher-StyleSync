import json
import sys
from pathlib import Path

import unreal


SEQUENCE_PATH = "/Game/MetaTeacher/MEDTalk/LS_MetaTeacher_BodyBaseline_UpperBody"
EMAGE_FK_JSON = Path(r"D:\MetaTeacherData\face_body_v0\emage_upperbody_fk_curves.json")
RESULT_JSON = Path(r"D:\ue_proj\ccc\Saved\MetaTeacher\upperbody_emage_fk_channel_key_result.json")

# Overall UE-side scale. Keep this low if the direct SMPL-X -> MetaHuman axis
# mapping looks too strong.
MOTION_SCALE = 1.0

AXIS_MAP = {
    "rotation_x_deg": "X",
    "rotation_y_deg": "Y",
    "rotation_z_deg": "Z",
}


def log(message):
    text = f"[UpperBodyEMAGEFKChannels] {message}"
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


def find_controlrig_section(sequence):
    for binding in sequence.get_bindings():
        for track in binding.get_tracks():
            if track.get_class().get_name() != "MovieSceneControlRigParameterTrack":
                continue
            sections = list(track.get_sections())
            if sections:
                return binding, track, sections[0]
    raise RuntimeError("No Body FKControlRig parameter section found")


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
    controls = data.get("controls") or {}
    if not controls:
        raise RuntimeError(f"No controls in {EMAGE_FK_JSON}")
    return data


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
    sequence = unreal.load_asset(SEQUENCE_PATH)
    if sequence is None:
        raise RuntimeError(f"Could not load sequence: {SEQUENCE_PATH}")

    fps = int(data.get("fps") or 30)
    frame_count = int(data.get("frame_count") or 1)

    unreal.LevelSequenceEditorBlueprintLibrary.open_level_sequence(sequence)
    sequence.set_display_rate(unreal.FrameRate(fps, 1))
    sequence.set_playback_start(0)
    sequence.set_playback_end(frame_count)

    binding, track, section = find_controlrig_section(sequence)
    channels = get_float_channels(section)
    if not channels:
        raise RuntimeError("No float channels found on Body FKControlRig section")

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

    report = {
        "ok": not errors,
        "sequence_path": SEQUENCE_PATH,
        "emage_fk_json": str(EMAGE_FK_JSON),
        "source": data.get("source"),
        "fps": fps,
        "frame_count": frame_count,
        "motion_scale": MOTION_SCALE,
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
    log(f"Done. keyed={len(keyed)}, missing={len(missing)}, errors={len(errors)}")


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        try:
            save_result({"ok": False, "error": str(exc)})
        except Exception:
            pass
        unreal.log_error(f"[UpperBodyEMAGEFKChannels] Failed: {exc}")
        print(f"[UpperBodyEMAGEFKChannels] Failed: {exc}")
        sys.exit(1)
