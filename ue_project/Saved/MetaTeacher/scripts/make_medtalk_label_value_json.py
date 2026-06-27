import argparse
import csv
import json
import shutil
import time
from pathlib import Path


NAMES_PATH = Path(r"D:\MEDTalk\visualization\metahuman_attr_names.txt")
LABEL_ROOT = Path(r"E:\SyntheticTeacherExpressionDataset\label_test\sample_000001")
OUTPUT_DIR = Path(r"D:\ue_proj\ccc\Saved\MetaTeacher")
LIVE_OUTPUT = OUTPUT_DIR / "controlrig_value_probe.json"
FPS = 60


def read_names():
    names = [line.strip() for line in NAMES_PATH.read_text(encoding="utf-8").splitlines() if line.strip()]
    controls = {}
    duplicates = []
    for index, full_name in enumerate(names):
        control_name, attr_name = full_name.split("-", 1)
        if attr_name in controls.setdefault(control_name, {}):
            duplicates.append(full_name)
            continue
        controls[control_name][attr_name] = index
    return names, controls, duplicates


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


def build_specs(controls):
    specs = []
    for control_name, attrs in sorted(controls.items()):
        if "translateX" in attrs and "translateY" in attrs:
            specs.append({"name": control_name, "type": "vector2d", "x": attrs["translateX"], "y": attrs["translateY"]})
        elif "translateY" in attrs:
            specs.append({"name": control_name, "type": "float", "y": attrs["translateY"]})
        elif "translateX" in attrs:
            specs.append({"name": control_name, "type": "float", "x": attrs["translateX"]})
    return specs


def row_to_values(row, specs, scale):
    values = []
    for spec in specs:
        if spec["type"] == "vector2d":
            values.append(row[spec["x"]] * scale)
            values.append(row[spec["y"]] * scale)
        else:
            column = spec.get("y", spec.get("x"))
            values.append(row[column] * scale)
    return values


def build_payload(label, value_scale):
    names, controls, duplicates = read_names()
    input_path = resolve_input(label)
    rows = read_rows(input_path)
    if len(names) != 174:
        raise RuntimeError(f"Expected 174 MEDTalk attr names, got {len(names)}")
    bad_rows = [index for index, row in enumerate(rows) if len(row) != len(names)]
    if bad_rows:
        raise RuntimeError(f"Rows with bad width: {bad_rows[:10]}")

    specs = build_specs(controls)
    frames = [row_to_values(row, specs, value_scale) for row in rows]
    public_specs = [{"name": spec["name"], "type": spec["type"]} for spec in specs]
    return {
        "schema_version": "metateacher_controlrig_value_v1",
        "fps": FPS,
        "duration_sec": round(len(frames) / FPS, 3),
        "source": {
            "input": str(input_path),
            "names": str(NAMES_PATH),
            "formula": f"raw MEDTalk {label}; ControlRig value playback; no Transform conversion",
            "value_scale": value_scale,
            "medtalk_attr_count": len(names),
            "unique_control_count": len(controls),
            "spec_count": len(specs),
            "frame_width": len(frames[0]) if frames else 0,
            "duplicate_attrs_ignored": duplicates,
        },
        "control_specs": public_specs,
        "segments": [
            {
                "label": f"medtalk_{label}_raw_value_scale{value_scale:g}",
                "start_frame": 0,
                "end_frame": len(frames),
                "start_sec": 0.0,
                "duration_sec": round(len(frames) / FPS, 3),
            }
        ],
        "frames": frames,
    }


def parse_args():
    parser = argparse.ArgumentParser(description="Create runtime ControlRig value JSON from a MEDTalk label txt.")
    parser.add_argument("--label", required=True, choices=["neutral", "happy", "angry", "sad", "surprised", "fear", "disgust"])
    parser.add_argument("--value-scale", type=float, default=1.0)
    parser.add_argument("--no-copy-live", action="store_true")
    return parser.parse_args()


def main():
    args = parse_args()
    payload = build_payload(args.label, args.value_scale)
    out = OUTPUT_DIR / f"controlrig_medtalk_{args.label}_raw_value_scale{args.value_scale:g}.json"
    out.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")

    backup = None
    if not args.no_copy_live:
        stamp = time.strftime("%Y%m%d_%H%M%S")
        backup = LIVE_OUTPUT.with_name(f"{LIVE_OUTPUT.stem}.before_value_{args.label}_{stamp}.bak.json")
        if LIVE_OUTPUT.exists():
            shutil.copyfile(LIVE_OUTPUT, backup)
        shutil.copyfile(out, LIVE_OUTPUT)

    print(f"Wrote {out}")
    if backup:
        print(f"Backup previous live value JSON: {backup}")
        print(f"Copied to live: {LIVE_OUTPUT}")
    print(
        "specs={specs} frame_width={width} frames={frames} duration={duration} segment={segment}".format(
            specs=payload["source"]["spec_count"],
            width=payload["source"]["frame_width"],
            frames=len(payload["frames"]),
            duration=payload["duration_sec"],
            segment=payload["segments"][0]["label"],
        )
    )


if __name__ == "__main__":
    main()
