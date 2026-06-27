import argparse
import csv
import json
import shutil
from pathlib import Path


DEFAULT_NAMES = Path(r"D:\MEDTalk\visualization\metahuman_attr_names.txt")
DEFAULT_NEUTRAL = Path(
    r"E:\SyntheticTeacherExpressionDataset\label_test\sample_000001\neutral\sample_000001_neutral.txt"
)
DEFAULT_INPUT = Path(
    r"E:\SyntheticTeacherExpressionDataset\label_test\sample_000001\angry\sample_000001_angry.txt"
)
DEFAULT_OUTPUT = Path(
    r"D:\ue_proj\ccc\Saved\MetaTeacher\controlrig_medtalk_angry_compare_transform.json"
)
DEFAULT_LIVE = Path(r"D:\ue_proj\ccc\Saved\MetaTeacher\controlrig_transform_probe.json")

FPS = 60

# Start with the controls that showed strong MEDTalk label differences and are
# useful for visual diagnosis. Full 174D-to-transform is possible later, but
# this subset keeps runtime and debugging sane.
DEFAULT_CONTROLS = [
    "CTRL_C_jaw",
    "CTRL_C_mouth",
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


def read_names(path):
    names = [line.strip() for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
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
    smoothed = []
    for index, row in enumerate(rows):
        prev_row = rows[max(0, index - 1)]
        next_row = rows[min(len(rows) - 1, index + 1)]
        smoothed.append([(prev_row[i] + row[i] * 2.0 + next_row[i]) / 4.0 for i in range(len(row))])
    return smoothed


def sample_rows(rows, target_count):
    if len(rows) == target_count:
        return rows
    if target_count <= 1:
        return [rows[0]]
    out = []
    last = len(rows) - 1
    for index in range(target_count):
        out.append(rows[round(index * last / (target_count - 1))])
    return out


def build_control_specs(columns, controls):
    specs = []
    for control_name in controls:
        attrs = columns.get(control_name)
        if not attrs:
            continue
        specs.append(
            {
                "name": control_name,
                "translateX": attrs.get("translateX"),
                "translateY": attrs.get("translateY"),
                "attrs": sorted(attrs.keys()),
            }
        )
    return specs


def make_location(x_value, y_value, scale, mode):
    x = 0.0 if x_value is None else x_value * scale
    y = 0.0 if y_value is None else y_value * scale
    if mode == "all_axes_from_y":
        value = y if y_value is not None else x
        return [value, value, value]
    if mode == "xy_yz":
        return [x, y, y]
    return [x, y, 0.0]


def row_to_frame(row, specs, scale, mode):
    frame = {}
    for spec in specs:
        x_value = row[spec["translateX"]] if spec["translateX"] is not None else None
        y_value = row[spec["translateY"]] if spec["translateY"] is not None else None
        frame[spec["name"]] = {
            "location": make_location(x_value, y_value, scale, mode),
            "rotation": [0.0, 0.0, 0.0],
            "scale": [1.0, 1.0, 1.0],
        }
    return frame


def add_clip(frames, segments, label, rows, specs, scale, mode, fps, duration_sec=None):
    if duration_sec is not None:
        rows = sample_rows(rows, max(1, int(round(duration_sec * fps))))
    start = len(frames)
    for row in rows:
        frames.append(row_to_frame(row, specs, scale, mode))
    end = len(frames)
    segments.append(
        {
            "label": label,
            "start_frame": start,
            "end_frame": end,
            "start_sec": round(start / fps, 3),
            "duration_sec": round((end - start) / fps, 3),
        }
    )


def parse_args():
    parser = argparse.ArgumentParser(description="Convert MEDTalk 174D txt to runtime ControlRig Transform JSON.")
    parser.add_argument("--input", type=Path, default=DEFAULT_INPUT)
    parser.add_argument("--neutral", type=Path, default=DEFAULT_NEUTRAL)
    parser.add_argument("--names", type=Path, default=DEFAULT_NAMES)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--live-output", type=Path, default=DEFAULT_LIVE)
    parser.add_argument("--fps", type=int, default=FPS)
    parser.add_argument("--scale", type=float, default=500.0)
    parser.add_argument(
        "--mode",
        choices=["all_axes_from_y", "xy_yz", "xy"],
        default="all_axes_from_y",
        help="Transform-location mapping. all_axes_from_y matches the visible manual Blueprint probe best.",
    )
    parser.add_argument("--no-neutral-padding", action="store_true")
    parser.add_argument("--neutral-sec", type=float, default=0.5)
    parser.add_argument("--copy-live", action="store_true", help="Also overwrite the player's current live JSON path.")
    return parser.parse_args()


def main():
    args = parse_args()
    names, columns = read_names(args.names)
    if len(names) != 174:
        raise RuntimeError(f"Expected 174 MEDTalk attr names, got {len(names)}")

    specs = build_control_specs(columns, DEFAULT_CONTROLS)
    if not specs:
        raise RuntimeError("No controls matched MEDTalk attr names")

    input_rows = smooth_rows(read_rows(args.input))
    neutral_rows = smooth_rows(read_rows(args.neutral)) if args.neutral.exists() else []

    frames = []
    segments = []
    if not args.no_neutral_padding and neutral_rows:
        add_clip(frames, segments, "neutral_before", neutral_rows, specs, args.scale, args.mode, args.fps, args.neutral_sec)

    label = args.input.stem.replace("sample_000001_", "")
    add_clip(frames, segments, label, input_rows, specs, args.scale, args.mode, args.fps)

    if not args.no_neutral_padding and neutral_rows:
        add_clip(frames, segments, "neutral_after", neutral_rows, specs, args.scale, args.mode, args.fps, args.neutral_sec)

    payload = {
        "schema_version": "metateacher_controlrig_transform_probe_v1",
        "fps": args.fps,
        "space": "WorldSpace",
        "duration_sec": round(len(frames) / args.fps, 3),
        "source": {
            "input": str(args.input),
            "neutral": str(args.neutral),
            "names": str(args.names),
            "scale": args.scale,
            "mode": args.mode,
            "controls": [spec["name"] for spec in specs],
        },
        "segments": segments,
        "frames": frames,
    }

    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    if args.copy_live:
        args.live_output.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(args.output, args.live_output)

    print(f"Wrote {args.output}")
    if args.copy_live:
        print(f"Copied live JSON to {args.live_output}")
    print(f"controls={len(specs)} frames={len(frames)} duration_sec={payload['duration_sec']}")
    print(f"scale={args.scale} mode={args.mode}")
    for segment in segments:
        print(
            f"{segment['label']:16s} "
            f"{segment['start_sec']:5.2f}s +{segment['duration_sec']:4.2f}s "
            f"frames {segment['start_frame']}:{segment['end_frame']}"
        )


if __name__ == "__main__":
    main()
