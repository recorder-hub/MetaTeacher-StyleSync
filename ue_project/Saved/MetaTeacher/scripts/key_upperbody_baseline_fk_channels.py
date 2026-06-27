import json
import sys
from pathlib import Path

import unreal


SEQUENCE_PATH = "/Game/MetaTeacher/MEDTalk/LS_MetaTeacher_BodyBaseline_UpperBody"
BASELINE_JSON = Path(r"D:\MetaTeacherData\face_body_v0\baseline_upperbody_curves.json")
RESULT_JSON = Path(r"D:\ue_proj\ccc\Saved\MetaTeacher\upperbody_baseline_fk_channel_key_result.json")

# If the baseline JSON has multiple clips, prefer the one generated from this audio.
PREFER_SOURCE_CONTAINS = "angry_gd01_001_006"
FALLBACK_CLIP_INDEX = 0

# Overall motion scale. Start conservative; raise to 1.5 or 2.0 if too subtle.
MOTION_SCALE = 1.0

# Extra damping per body area.
HEAD_SCALE = 0.75
NECK_SCALE = 0.65
SPINE_SCALE = 0.55
SHOULDER_SCALE = 0.45
ARM_SCALE = 0.35

# Body FKControlRig UI axis -> stored channel axis.
# Verified manually: UI Rotation.Pitch is stored in Rotation.Y.
AXIS_MAP = {
    "roll": "X",
    "pitch": "Y",
    "yaw": "Z",
}


def log(message):
    text = f"[UpperBodyBaselineFKChannels] {message}"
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
    raise RuntimeError(
        "No MovieSceneControlRigParameterTrack section found. "
        "Open/create LS_MetaTeacher_BodyBaseline_UpperBody with Body FKControlRig first."
    )


def find_channel(channels, control, channel_axis):
    # Real Body FKControlRig channel examples:
    #   head_CONTROL.Rotation.Y_5
    #   neck_02_CONTROL.Rotation.Z_5
    needle = normalize(f"{control}_CONTROL.Rotation.{channel_axis}")
    for channel in channels:
        if needle in normalize(channel_name(channel)):
            return channel
    return None


def load_baseline_clip():
    if not BASELINE_JSON.is_file():
        raise RuntimeError(f"Baseline JSON not found: {BASELINE_JSON}")
    data = json.loads(BASELINE_JSON.read_text(encoding="utf-8"))
    clips = data.get("clips") or []
    if not clips:
        raise RuntimeError(f"No clips in baseline JSON: {BASELINE_JSON}")

    chosen_index = None
    if PREFER_SOURCE_CONTAINS:
        needle = PREFER_SOURCE_CONTAINS.lower()
        for index, clip in enumerate(clips):
            source = f"{clip.get('source_audio', '')} {clip.get('source_file', '')}".lower()
            if needle in source:
                chosen_index = index
                break

    if chosen_index is None:
        chosen_index = min(FALLBACK_CLIP_INDEX, len(clips) - 1)

    clip = clips[chosen_index]
    frames = clip.get("frames") or []
    if not frames:
        raise RuntimeError(f"Clip {chosen_index} has no frames")
    fps = int(clip.get("fps") or data.get("fps") or 30)
    return chosen_index, clip, frames, fps


def get_curve(frame_data, curve_name, scale=1.0):
    return float(frame_data.get(curve_name, 0.0)) * scale * MOTION_SCALE


def build_targets():
    # A target writes one baseline curve into one FKControlRig rotation channel.
    # If a control does not exist in this MetaHuman FK rig, it is reported as missing.
    return [
        # Head and neck are the most reliable visible controls.
        {
            "control_candidates": ["head"],
            "ui_axis": "pitch",
            "curve": "head_pitch_deg",
            "scale": HEAD_SCALE,
            "logical": "head_pitch",
        },
        {
            "control_candidates": ["head"],
            "ui_axis": "yaw",
            "curve": "head_yaw_deg",
            "scale": HEAD_SCALE,
            "logical": "head_yaw",
        },
        {
            "control_candidates": ["neck_02", "neck_01"],
            "ui_axis": "pitch",
            "curve": "neck_pitch_deg",
            "scale": NECK_SCALE,
            "logical": "neck_pitch",
        },
        {
            "control_candidates": ["neck_02", "neck_01"],
            "ui_axis": "yaw",
            "curve": "head_yaw_deg",
            "scale": NECK_SCALE * 0.35,
            "logical": "neck_yaw_follow",
        },
        # Spine controls may be present deeper in the 3078 channel list.
        {
            "control_candidates": ["spine_05", "spine_04", "spine_03"],
            "ui_axis": "pitch",
            "curve": "spine_pitch_deg",
            "scale": SPINE_SCALE,
            "logical": "spine_pitch",
        },
        {
            "control_candidates": ["spine_05", "spine_04", "spine_03"],
            "ui_axis": "roll",
            "curve": "spine_roll_deg",
            "scale": SPINE_SCALE,
            "logical": "spine_roll",
        },
        # Prefer real clavicle controls if exposed.
        {
            "control_candidates": ["clavicle_l"],
            "ui_axis": "pitch",
            "curve": "left_clavicle_pitch_deg",
            "scale": SHOULDER_SCALE,
            "logical": "left_clavicle_pitch",
        },
        {
            "control_candidates": ["clavicle_r"],
            "ui_axis": "pitch",
            "curve": "right_clavicle_pitch_deg",
            "scale": SHOULDER_SCALE,
            "logical": "right_clavicle_pitch",
        },
        {
            "control_candidates": ["clavicle_l"],
            "ui_axis": "roll",
            "curve": "left_clavicle_roll_deg",
            "scale": SHOULDER_SCALE,
            "logical": "left_clavicle_roll",
        },
        {
            "control_candidates": ["clavicle_r"],
            "ui_axis": "roll",
            "curve": "right_clavicle_roll_deg",
            "scale": SHOULDER_SCALE,
            "logical": "right_clavicle_roll",
        },
        # Some MetaHuman FK rigs expose upperarm as directional controls.
        {
            "control_candidates": ["upperarm_l", "upperarm_out_l", "upperarm_in_l", "upperarm_fwd_l", "upperarm_bck_l"],
            "ui_axis": "roll",
            "curve": "left_upperarm_roll_deg",
            "scale": ARM_SCALE,
            "logical": "left_upperarm_roll",
        },
        {
            "control_candidates": ["upperarm_r", "upperarm_out_r", "upperarm_in_r", "upperarm_fwd_r", "upperarm_bck_r"],
            "ui_axis": "roll",
            "curve": "right_upperarm_roll_deg",
            "scale": ARM_SCALE,
            "logical": "right_upperarm_roll",
        },
    ]


def key_target(channels, frames, target):
    channel_axis = AXIS_MAP[target["ui_axis"]]
    for control in target["control_candidates"]:
        channel = find_channel(channels, control, channel_axis)
        if channel is None:
            continue

        clear_channel(channel)
        written = 0
        first_value = None
        last_value = None
        max_abs_value = 0.0
        for frame_index, frame_data in enumerate(frames):
            frame_number = int(frame_data.get("frame", frame_index))
            value = get_curve(frame_data, target["curve"], target["scale"])
            if first_value is None:
                first_value = value
            last_value = value
            max_abs_value = max(max_abs_value, abs(value))
            ok, error = add_float_key(channel, frame_number, value)
            if not ok:
                return {
                    "ok": False,
                    "logical": target["logical"],
                    "control": control,
                    "ui_axis": target["ui_axis"],
                    "channel_axis": channel_axis,
                    "channel": channel_name(channel),
                    "keys_written": written,
                    "error": error,
                }
            written += 1

        return {
            "ok": True,
            "logical": target["logical"],
            "control": control,
            "ui_axis": target["ui_axis"],
            "channel_axis": channel_axis,
            "curve": target["curve"],
            "scale": target["scale"],
            "channel": channel_name(channel),
            "keys_written": written,
            "first_value": first_value,
            "last_value": last_value,
            "max_abs_value": max_abs_value,
        }

    return {
        "ok": False,
        "logical": target["logical"],
        "control_candidates": target["control_candidates"],
        "ui_axis": target["ui_axis"],
        "channel_axis": channel_axis,
        "curve": target["curve"],
        "error": "channel_not_found",
    }


def main():
    chosen_index, clip, frames, fps = load_baseline_clip()
    sequence = unreal.load_asset(SEQUENCE_PATH)
    if sequence is None:
        raise RuntimeError(f"Could not load sequence: {SEQUENCE_PATH}")

    unreal.LevelSequenceEditorBlueprintLibrary.open_level_sequence(sequence)
    sequence.set_display_rate(unreal.FrameRate(fps, 1))
    sequence.set_playback_start(0)
    sequence.set_playback_end(len(frames))

    binding, track, section = find_controlrig_section(sequence)
    channels = get_float_channels(section)
    if not channels:
        raise RuntimeError("No float channels found on Body FKControlRig section")

    keyed = []
    missing = []
    errors = []
    for target in build_targets():
        result = key_target(channels, frames, target)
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
        "baseline_json": str(BASELINE_JSON),
        "clip_index": chosen_index,
        "clip_source_audio": clip.get("source_audio"),
        "clip_source_file": clip.get("source_file"),
        "fps": fps,
        "frame_count": len(frames),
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
        unreal.log_error(f"[UpperBodyBaselineFKChannels] Failed: {exc}")
        print(f"[UpperBodyBaselineFKChannels] Failed: {exc}")
        sys.exit(1)
