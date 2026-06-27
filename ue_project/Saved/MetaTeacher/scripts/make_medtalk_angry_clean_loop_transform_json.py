import csv
import json
import shutil
from pathlib import Path


NAMES_PATH = Path(r"D:\MEDTalk\visualization\metahuman_attr_names.txt")
NEUTRAL_PATH = Path(
    r"E:\SyntheticTeacherExpressionDataset\label_test\sample_000001\neutral\sample_000001_neutral.txt"
)
ANGRY_PATH = Path(
    r"E:\SyntheticTeacherExpressionDataset\label_test\sample_000001\angry\sample_000001_angry.txt"
)
OUTPUT = Path(r"D:\ue_proj\ccc\Saved\MetaTeacher\controlrig_medtalk_angry_clean_loop_transform.json")
LIVE_OUTPUT = Path(r"D:\ue_proj\ccc\Saved\MetaTeacher\controlrig_transform_probe.json")

FPS = 60

CONTROL_SCALES = {
    "CTRL_L_brow_down": 360.0,
    "CTRL_R_brow_down": 360.0,
    "CTRL_L_eye_squintInner": 250.0,
    "CTRL_R_eye_squintInner": 250.0,
    "CTRL_L_mouth_pressD": 320.0,
    "CTRL_R_mouth_pressD": 320.0,
    "CTRL_L_mouth_pressU": 320.0,
    "CTRL_R_mouth_pressU": 320.0,
}

MAX_ABS_TRANSLATE = 170.0


def read_names():
    names = [line.strip() for line in NAMES_PATH.read_text(encoding="utf-8").splitlines() if line.strip()]
    columns = {}
    for index, full_name in enumerate(names):
        control_name, attr_name = full_name.split("-", 1)
        columns.setdefault(control_name, {})[attr_name] = index
    return names, columns


def read_rows(path):
    rows = []
    with path.open("r", encoding="utf-8", newline="") as handle:
        for row in csv.reader(handle):
            if row:
                rows.append([float(value) for value in row])
    if not rows:
        raise ValueError(f"No rows in {path}")
    return rows


def smooth_rows(rows):
    if len(rows) < 3:
        return rows
    out = []
    for index, row in enumerate(rows):
        prev_row = rows[max(0, index - 1)]
        next_row = rows[min(len(rows) - 1, index + 1)]
        out.append([(prev_row[i] + row[i] * 2.0 + next_row[i]) / 4.0 for i in range(len(row))])
    return out


def clamp(value, limit):
    return max(-limit, min(limit, value))


def ease(t):
    t = max(0.0, min(1.0, t))
    return t * t * (3.0 - 2.0 * t)


def zero_frame():
    return {
        name: {
            "location": [0.0, 0.0, 0.0],
            "rotation": [0.0, 0.0, 0.0],
            "scale": [1.0, 1.0, 1.0],
        }
        for name in CONTROL_SCALES
    }


def make_peak_frame(neutral_rows, angry_rows, columns):
    # Use the mean residual so the loop pose is stable instead of noisy.
    frame = {}
    n = min(len(neutral_rows), len(angry_rows))
    for control_name, scale in CONTROL_SCALES.items():
        column = columns[control_name]["translateY"]
        mean_delta = sum(angry_rows[i][column] - neutral_rows[i][column] for i in range(n)) / max(1, n)
        value = clamp(mean_delta * scale, MAX_ABS_TRANSLATE)
        frame[control_name] = {
            "location": [value, value, value],
            "rotation": [0.0, 0.0, 0.0],
            "scale": [1.0, 1.0, 1.0],
        }
    return frame


def lerp_frame(a, b, alpha):
    alpha = ease(alpha)
    out = {}
    for control_name in CONTROL_SCALES:
        loc_a = a[control_name]["location"]
        loc_b = b[control_name]["location"]
        loc = [loc_a[i] + (loc_b[i] - loc_a[i]) * alpha for i in range(3)]
        out[control_name] = {
            "location": loc,
            "rotation": [0.0, 0.0, 0.0],
            "scale": [1.0, 1.0, 1.0],
        }
    return out


def add_hold(frames, segments, label, frame, seconds):
    start = len(frames)
    count = int(round(seconds * FPS))
    for _ in range(count):
        frames.append(frame)
    segments.append(
        {
            "label": label,
            "start_frame": start,
            "end_frame": len(frames),
            "start_sec": round(start / FPS, 3),
            "duration_sec": round(count / FPS, 3),
        }
    )


def add_ramp(frames, segments, label, start_frame_value, end_frame_value, seconds):
    start = len(frames)
    count = max(2, int(round(seconds * FPS)))
    for index in range(count):
        frames.append(lerp_frame(start_frame_value, end_frame_value, index / (count - 1)))
    segments.append(
        {
            "label": label,
            "start_frame": start,
            "end_frame": len(frames),
            "start_sec": round(start / FPS, 3),
            "duration_sec": round(count / FPS, 3),
        }
    )


def main():
    names, columns = read_names()
    if len(names) != 174:
        raise RuntimeError(f"Expected 174 MEDTalk attr names, got {len(names)}")
    for control_name in CONTROL_SCALES:
        if control_name not in columns or "translateY" not in columns[control_name]:
            raise RuntimeError(f"Missing translateY column for {control_name}")

    neutral_rows = smooth_rows(read_rows(NEUTRAL_PATH))
    angry_rows = smooth_rows(read_rows(ANGRY_PATH))
    neutral = zero_frame()
    angry = make_peak_frame(neutral_rows, angry_rows, columns)

    frames = []
    segments = []
    add_hold(frames, segments, "neutral_hold_2s", neutral, 2.0)
    add_ramp(frames, segments, "neutral_to_angry_1s", neutral, angry, 1.0)
    add_hold(frames, segments, "angry_clean_hold_2s", angry, 2.0)
    add_ramp(frames, segments, "angry_to_neutral_1s", angry, neutral, 1.0)
    add_hold(frames, segments, "neutral_hold_end_2s", neutral, 2.0)

    payload = {
        "schema_version": "metateacher_controlrig_transform_probe_v1",
        "fps": FPS,
        "space": "WorldSpace",
        "duration_sec": round(len(frames) / FPS, 3),
        "source": {
            "neutral": str(NEUTRAL_PATH),
            "angry": str(ANGRY_PATH),
            "formula": "stable mean residual loop: neutral hold -> ramp -> angry hold -> ramp -> neutral hold",
            "control_scales": CONTROL_SCALES,
            "max_abs_translate": MAX_ABS_TRANSLATE,
        },
        "segments": segments,
        "frames": frames,
    }

    OUTPUT.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    backup = LIVE_OUTPUT.with_name(f"{LIVE_OUTPUT.stem}.before_angry_clean_loop.bak.json")
    if LIVE_OUTPUT.exists():
        shutil.copyfile(LIVE_OUTPUT, backup)
    shutil.copyfile(OUTPUT, LIVE_OUTPUT)

    print(f"Wrote {OUTPUT}")
    print(f"Copied live JSON to {LIVE_OUTPUT}")
    print(f"Backup previous live JSON to {backup}")
    print(f"frames={len(frames)} duration_sec={payload['duration_sec']}")
    for segment in segments:
        print(
            f"{segment['label']:24s} "
            f"{segment['start_sec']:5.2f}s +{segment['duration_sec']:4.2f}s "
            f"frames {segment['start_frame']}:{segment['end_frame']}"
        )


if __name__ == "__main__":
    main()
