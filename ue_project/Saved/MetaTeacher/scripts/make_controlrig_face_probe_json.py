import csv
import json
from pathlib import Path


DATA_ROOT = Path(r"E:\SyntheticTeacherExpressionDataset\label_test\sample_000001")
ATTR_NAMES = Path(r"D:\MEDTalk\visualization\metahuman_attr_names.txt")
OUTPUT = Path(r"D:\ue_proj\ccc\Saved\MetaTeacher\controlrig_face_probe.json")

FPS = 60

# Small, high-signal subset first. These controls showed clear label deltas in
# sample_000001 and are easier to debug than all 174 MEDTalk channels at once.
SELECTED_CONTROLS = [
    "CTRL_C_jaw",
    "CTRL_L_brow_raiseIn",
    "CTRL_R_brow_raiseIn",
    "CTRL_L_brow_raiseOut",
    "CTRL_R_brow_raiseOut",
    "CTRL_L_brow_down",
    "CTRL_R_brow_down",
    "CTRL_L_eye_squintInner",
    "CTRL_R_eye_squintInner",
    "CTRL_L_eye_cheekRaise",
    "CTRL_R_eye_cheekRaise",
    "CTRL_L_eye_eyelidD",
    "CTRL_R_eye_eyelidD",
    "CTRL_L_mouth_cornerPull",
    "CTRL_R_mouth_cornerPull",
    "CTRL_L_mouth_pressD",
    "CTRL_R_mouth_pressD",
    "CTRL_L_mouth_pressU",
    "CTRL_R_mouth_pressU",
]

CLIP_ORDER = [
    ("neutral", 0.75),
    ("happy", 2.9),
    ("neutral", 0.45),
    ("surprised", 2.9),
    ("neutral", 0.45),
    ("angry", 2.9),
    ("neutral", 0.75),
]


def read_names():
    names = [line.strip() for line in ATTR_NAMES.read_text(encoding="utf-8").splitlines() if line.strip()]
    columns = {}
    for index, full_name in enumerate(names):
        control, channel = full_name.split("-", 1)
        columns.setdefault(control, {})[channel] = index
    return names, columns


def read_rows(emotion):
    path = DATA_ROOT / emotion / f"sample_000001_{emotion}.txt"
    if not path.exists():
        matches = sorted((DATA_ROOT / emotion).glob("*.txt"))
        if not matches:
            raise FileNotFoundError(f"No txt found for emotion: {emotion}")
        path = matches[0]

    rows = []
    with path.open("r", encoding="utf-8", newline="") as handle:
        for row in csv.reader(handle):
            if row:
                rows.append([float(value) for value in row])
    if not rows:
        raise ValueError(f"No rows in {path}")
    return path, rows


def smooth_rows(rows):
    if len(rows) < 3:
        return rows
    out = []
    for index, row in enumerate(rows):
        prev_row = rows[max(0, index - 1)]
        next_row = rows[min(len(rows) - 1, index + 1)]
        out.append([(prev_row[i] + row[i] * 2.0 + next_row[i]) / 4.0 for i in range(len(row))])
    return out


def build_control_specs(columns):
    specs = []
    for control in SELECTED_CONTROLS:
        attrs = columns.get(control)
        if not attrs:
            raise KeyError(f"Missing control in attr names: {control}")
        if "translateX" in attrs and "translateY" in attrs:
            specs.append(
                {
                    "name": control,
                    "type": "vector2d",
                    "x_column": attrs["translateX"],
                    "y_column": attrs["translateY"],
                    "x_channel": f"{control}-translateX",
                    "y_channel": f"{control}-translateY",
                }
            )
        elif "translateY" in attrs:
            specs.append(
                {
                    "name": control,
                    "type": "float",
                    "column": attrs["translateY"],
                    "channel": f"{control}-translateY",
                }
            )
        else:
            raise KeyError(f"Unsupported control columns: {control} -> {sorted(attrs)}")
    return specs


def sample_clip(rows, target_frame_count):
    if target_frame_count <= 0:
        return []
    if len(rows) == target_frame_count:
        return rows
    if target_frame_count == 1:
        return [rows[0]]

    sampled = []
    last = len(rows) - 1
    for frame in range(target_frame_count):
        source_index = round(frame * last / (target_frame_count - 1))
        sampled.append(rows[source_index])
    return sampled


def extract_frame(row, specs):
    frame = []
    for spec in specs:
        if spec["type"] == "vector2d":
            frame.append([row[spec["x_column"]], row[spec["y_column"]]])
        else:
            frame.append(row[spec["column"]])
    return frame


def main():
    names, columns = read_names()
    if len(names) != 174:
        raise RuntimeError(f"Expected 174 MEDTalk attrs, got {len(names)}")

    specs = build_control_specs(columns)
    emotion_rows = {}
    sources = {}
    for emotion, _duration in CLIP_ORDER:
        if emotion in emotion_rows:
            continue
        source_path, rows = read_rows(emotion)
        emotion_rows[emotion] = smooth_rows(rows)
        sources[emotion] = str(source_path)

    frames = []
    segments = []
    cursor = 0
    for emotion, duration_sec in CLIP_ORDER:
        count = max(1, int(round(duration_sec * FPS)))
        rows = sample_clip(emotion_rows[emotion], count)
        for row in rows:
            frames.append(extract_frame(row, specs))
        segments.append(
            {
                "label": emotion,
                "start_frame": cursor,
                "end_frame": cursor + count,
                "start_sec": round(cursor / FPS, 3),
                "duration_sec": round(count / FPS, 3),
            }
        )
        cursor += count

    payload = {
        "schema_version": "metateacher_controlrig_face_probe_v1",
        "fps": FPS,
        "duration_sec": round(len(frames) / FPS, 3),
        "source": "sample_000001 MEDTalk label_test",
        "source_files": sources,
        "control_specs": [
            {
                key: value
                for key, value in spec.items()
                if key not in {"column", "x_column", "y_column"}
            }
            for spec in specs
        ],
        "segments": segments,
        "frames": frames,
    }

    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Wrote {OUTPUT}")
    print(f"controls={len(specs)} frames={len(frames)} duration_sec={payload['duration_sec']}")
    for segment in segments:
        print(
            f"{segment['label']:10s} "
            f"{segment['start_sec']:5.2f}s +{segment['duration_sec']:4.2f}s "
            f"frames {segment['start_frame']}:{segment['end_frame']}"
        )


if __name__ == "__main__":
    main()
