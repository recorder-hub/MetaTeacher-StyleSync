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
OUTPUT = Path(r"D:\ue_proj\ccc\Saved\MetaTeacher\controlrig_medtalk_angry_clean_transform.json")
LIVE_OUTPUT = Path(r"D:\ue_proj\ccc\Saved\MetaTeacher\controlrig_transform_probe.json")

FPS = 60

# Clean angry profile: avoid smile/cheek corner-pull controls from the raw label.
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
NEUTRAL_PAD_FRAMES = 30


def read_names():
    names = [line.strip() for line in NAMES_PATH.read_text(encoding="utf-8").splitlines() if line.strip()]
    columns = {}
    for index, full_name in enumerate(names):
        control_name, attribute_name = full_name.split("-", 1)
        columns.setdefault(control_name, {})[attribute_name] = index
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


def sample_row(rows, index, target_count):
    if target_count <= 1:
        return rows[0]
    source_index = round(index * (len(rows) - 1) / (target_count - 1))
    return rows[source_index]


def clamp(value, limit):
    return max(-limit, min(limit, value))


def zero_frame(control_names):
    return {
        name: {
            "location": [0.0, 0.0, 0.0],
            "rotation": [0.0, 0.0, 0.0],
            "scale": [1.0, 1.0, 1.0],
        }
        for name in control_names
    }


def residual_frame(angry_row, neutral_row, columns):
    frame = {}
    for control_name, scale in CONTROL_SCALES.items():
        column = columns[control_name]["translateY"]
        delta = angry_row[column] - neutral_row[column]
        value = clamp(delta * scale, MAX_ABS_TRANSLATE)
        frame[control_name] = {
            "location": [value, value, value],
            "rotation": [0.0, 0.0, 0.0],
            "scale": [1.0, 1.0, 1.0],
        }
    return frame


def main():
    names, columns = read_names()
    if len(names) != 174:
        raise RuntimeError(f"Expected 174 MEDTalk attr names, got {len(names)}")

    for control_name in CONTROL_SCALES:
        if control_name not in columns or "translateY" not in columns[control_name]:
            raise RuntimeError(f"Missing translateY column for {control_name}")

    neutral_rows = smooth_rows(read_rows(NEUTRAL_PATH))
    angry_rows = smooth_rows(read_rows(ANGRY_PATH))
    frame_count = min(len(neutral_rows), len(angry_rows))
    control_names = list(CONTROL_SCALES.keys())

    frames = []
    segments = []

    start = len(frames)
    for _ in range(NEUTRAL_PAD_FRAMES):
        frames.append(zero_frame(control_names))
    segments.append(
        {
            "label": "neutral_zero_before",
            "start_frame": start,
            "end_frame": len(frames),
            "start_sec": round(start / FPS, 3),
            "duration_sec": round((len(frames) - start) / FPS, 3),
        }
    )

    start = len(frames)
    for index in range(frame_count):
        frames.append(
            residual_frame(
                angry_rows[index],
                sample_row(neutral_rows, index, frame_count),
                columns,
            )
        )
    segments.append(
        {
            "label": "angry_clean_residual",
            "start_frame": start,
            "end_frame": len(frames),
            "start_sec": round(start / FPS, 3),
            "duration_sec": round((len(frames) - start) / FPS, 3),
        }
    )

    start = len(frames)
    for _ in range(NEUTRAL_PAD_FRAMES):
        frames.append(zero_frame(control_names))
    segments.append(
        {
            "label": "neutral_zero_after",
            "start_frame": start,
            "end_frame": len(frames),
            "start_sec": round(start / FPS, 3),
            "duration_sec": round((len(frames) - start) / FPS, 3),
        }
    )

    payload = {
        "schema_version": "metateacher_controlrig_transform_probe_v1",
        "fps": FPS,
        "space": "WorldSpace",
        "duration_sec": round(len(frames) / FPS, 3),
        "source": {
            "neutral": str(NEUTRAL_PATH),
            "angry": str(ANGRY_PATH),
            "formula": "clean residual transform: angry - neutral",
            "control_scales": CONTROL_SCALES,
            "max_abs_translate": MAX_ABS_TRANSLATE,
        },
        "segments": segments,
        "frames": frames,
    }

    OUTPUT.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    backup = LIVE_OUTPUT.with_name(f"{LIVE_OUTPUT.stem}.before_angry_clean.bak.json")
    if LIVE_OUTPUT.exists():
        shutil.copyfile(LIVE_OUTPUT, backup)
    shutil.copyfile(OUTPUT, LIVE_OUTPUT)

    print(f"Wrote {OUTPUT}")
    print(f"Copied live JSON to {LIVE_OUTPUT}")
    print(f"Backup previous live JSON to {backup}")
    print(f"controls={len(control_names)} frames={len(frames)} duration_sec={payload['duration_sec']}")
    for segment in segments:
        print(
            f"{segment['label']:24s} "
            f"{segment['start_sec']:5.2f}s +{segment['duration_sec']:4.2f}s "
            f"frames {segment['start_frame']}:{segment['end_frame']}"
        )


if __name__ == "__main__":
    main()
