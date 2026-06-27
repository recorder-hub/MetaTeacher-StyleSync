import argparse
import csv
import json
import shutil
import time
from pathlib import Path


NAMES_PATH = Path(r"D:\MEDTalk\visualization\metahuman_attr_names.txt")
LABEL_ROOT = Path(r"E:\SyntheticTeacherExpressionDataset\label_test\sample_000001")
OUTPUT_DIR = Path(r"D:\ue_proj\ccc\Saved\MetaTeacher")
LIVE_OUTPUT = OUTPUT_DIR / "controlrig_transform_probe.json"
FPS = 60


def read_names():
    names = [line.strip() for line in NAMES_PATH.read_text(encoding="utf-8").splitlines() if line.strip()]
    controls = {}
    duplicate_attrs = []
    for index, full_name in enumerate(names):
        control_name, attr_name = full_name.split("-", 1)
        if attr_name in controls.setdefault(control_name, {}):
            duplicate_attrs.append(full_name)
            continue
        controls[control_name][attr_name] = index
    return names, controls, duplicate_attrs


def resolve_input(label):
    folder = LABEL_ROOT / label
    expected = folder / f"sample_000001_{label}.txt"
    if expected.exists():
        return expected
    matches = sorted(folder.glob("*.txt"))
    if not matches:
        raise FileNotFoundError(f"No txt found for label: {label}")
    return matches[0]


def read_rows(path):
    rows = []
    with path.open("r", encoding="utf-8", newline="") as handle:
        for row in csv.reader(handle):
            if row:
                rows.append([float(value) for value in row])
    if not rows:
        raise ValueError(f"No rows found: {path}")
    return rows


def control_location(row, attrs, scale):
    x = row[attrs["translateX"]] if "translateX" in attrs else 0.0
    y = row[attrs["translateY"]] if "translateY" in attrs else 0.0
    return [x * scale, y * scale, 0.0]


def row_to_frame(row, controls, scale):
    frame = {}
    for control_name, attrs in controls.items():
        if "translateX" not in attrs and "translateY" not in attrs:
            continue
        frame[control_name] = {
            "location": control_location(row, attrs, scale),
            "rotation": [0.0, 0.0, 0.0],
            "scale": [1.0, 1.0, 1.0],
        }
    return frame


def build_payload(label, scale):
    names, controls, duplicate_attrs = read_names()
    input_path = resolve_input(label)
    rows = read_rows(input_path)
    if len(names) != 174:
        raise RuntimeError(f"Expected 174 MEDTalk attr names, got {len(names)}")
    bad_rows = [index for index, row in enumerate(rows) if len(row) != len(names)]
    if bad_rows:
        raise RuntimeError(f"Rows with bad width: {bad_rows[:10]}")

    frames = [row_to_frame(row, controls, scale) for row in rows]
    return {
        "schema_version": "metateacher_controlrig_transform_probe_v1",
        "fps": FPS,
        "space": "WorldSpace",
        "duration_sec": round(len(frames) / FPS, 3),
        "source": {
            "input": str(input_path),
            "names": str(NAMES_PATH),
            "formula": f"raw MEDTalk {label}; no neutral subtraction, no mask, no smoothing, no clean retarget",
            "scale": scale,
            "mapping": "translateX -> location.x, translateY -> location.y, location.z = 0",
            "medtalk_attr_count": len(names),
            "unique_control_count": len(controls),
            "duplicate_attrs_ignored": duplicate_attrs,
        },
        "segments": [
            {
                "label": f"medtalk_{label}_raw_full_scale{scale:g}",
                "start_frame": 0,
                "end_frame": len(frames),
                "start_sec": 0.0,
                "duration_sec": round(len(frames) / FPS, 3),
            }
        ],
        "frames": frames,
    }


def write_payload(payload, path):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def parse_args():
    parser = argparse.ArgumentParser(description="Create raw full MEDTalk label ControlRig Transform JSON.")
    parser.add_argument("--label", required=True, choices=["neutral", "happy", "angry", "sad", "surprised", "fear", "disgust"])
    parser.add_argument("--live-scale", type=float, default=500.0)
    parser.add_argument("--archive-scale", type=float, default=1.0)
    parser.add_argument("--no-copy-live", action="store_true")
    return parser.parse_args()


def main():
    args = parse_args()
    archive_payload = build_payload(args.label, args.archive_scale)
    live_payload = build_payload(args.label, args.live_scale)

    archive_path = OUTPUT_DIR / f"controlrig_medtalk_{args.label}_raw_full_scale{args.archive_scale:g}_transform.json"
    live_source_path = OUTPUT_DIR / f"controlrig_medtalk_{args.label}_raw_full_scale{args.live_scale:g}_transform.json"
    write_payload(archive_payload, archive_path)
    write_payload(live_payload, live_source_path)

    backup = None
    if not args.no_copy_live:
        stamp = time.strftime("%Y%m%d_%H%M%S")
        backup = LIVE_OUTPUT.with_name(f"{LIVE_OUTPUT.stem}.before_raw_{args.label}_{stamp}.bak.json")
        if LIVE_OUTPUT.exists():
            shutil.copyfile(LIVE_OUTPUT, backup)
        shutil.copyfile(live_source_path, LIVE_OUTPUT)

    print(f"Wrote archive raw scale {args.archive_scale:g}: {archive_path}")
    print(f"Wrote preview raw scale {args.live_scale:g}: {live_source_path}")
    if backup:
        print(f"Backup previous live JSON: {backup}")
        print(f"Copied preview JSON to live: {LIVE_OUTPUT}")
    print(
        "frames={frames} duration_sec={duration} controls={controls}".format(
            frames=len(live_payload["frames"]),
            duration=live_payload["duration_sec"],
            controls=live_payload["source"]["unique_control_count"],
        )
    )
    print(f"segment={live_payload['segments'][0]['label']}")


if __name__ == "__main__":
    main()
