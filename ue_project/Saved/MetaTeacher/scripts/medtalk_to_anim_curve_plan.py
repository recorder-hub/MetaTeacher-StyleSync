from __future__ import annotations

import argparse
import csv
import json
import math
import shutil
import time
from pathlib import Path


DEFAULT_INPUT = Path(
    r"E:\SyntheticTeacherExpressionDataset\label_test\sample_000001\happy\sample_000001_happy.txt"
)
DEFAULT_ATTR_NAMES = Path(r"D:\MEDTalk\visualization\metahuman_attr_names.txt")
DEFAULT_OUTPUT = Path(
    r"D:\ue_proj\ccc\Saved\MetaTeacher\medtalk_curve_preview\sample_000001_happy_anim_curve_plan.json"
)
DEFAULT_LIVE_PLAN = Path(r"D:\ue_proj\ccc\Saved\MetaTeacher\teacher_behavior_plan.json")


def read_motion(path: Path) -> list[list[float]]:
    errors: list[str] = []
    for delimiter in (",", None):
        try:
            rows: list[list[float]] = []
            with path.open("r", encoding="utf-8", newline="") as handle:
                if delimiter == ",":
                    iterator = csv.reader(handle)
                    for row in iterator:
                        if row:
                            rows.append([float(value) for value in row])
                else:
                    for line in handle:
                        line = line.strip()
                        if line:
                            rows.append([float(value) for value in line.split()])
            if rows:
                return rows
        except Exception as exc:  # noqa: BLE001 - delimiter fallback.
            errors.append(f"delimiter={delimiter!r}: {exc}")
    raise RuntimeError(f"Failed to read MEDTalk motion: {path}\n" + "\n".join(errors))


def read_attr_names(path: Path) -> list[str]:
    return [line.strip() for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def clamp(value: float, lower: float = 0.0, upper: float = 1.0) -> float:
    return max(lower, min(upper, value))


def mean(values: list[float]) -> float:
    return sum(values) / len(values) if values else 0.0


def moving_average(values: list[float], radius: int) -> list[float]:
    if radius <= 0 or not values:
        return values
    result: list[float] = []
    for index in range(len(values)):
        start = max(0, index - radius)
        end = min(len(values), index + radius + 1)
        result.append(mean(values[start:end]))
    return result


def build_index(names: list[str]) -> dict[str, int]:
    return {name: index for index, name in enumerate(names)}


def get(row: list[float], columns: dict[str, int], name: str) -> float:
    index = columns.get(name)
    if index is None or index >= len(row):
        return 0.0
    return row[index]


def medtalk_to_curve_values(rows: list[list[float]], names: list[str]) -> dict[str, list[float]]:
    columns = build_index(names)
    blink_values: list[float] = []
    smile_values: list[float] = []
    brow_values: list[float] = []

    for row in rows:
        blink_raw = mean(
            [
                get(row, columns, "CTRL_L_eye_blink-translateY"),
                get(row, columns, "CTRL_R_eye_blink-translateY"),
            ]
        )
        blink = clamp((blink_raw - 0.02) / 0.45)

        corner_pull = mean(
            [
                get(row, columns, "CTRL_L_mouth_cornerPull-translateY"),
                get(row, columns, "CTRL_R_mouth_cornerPull-translateY"),
            ]
        )
        cheek_raise = mean(
            [
                get(row, columns, "CTRL_L_eye_cheekRaise-translateY"),
                get(row, columns, "CTRL_R_eye_cheekRaise-translateY"),
            ]
        )
        smile = clamp(((corner_pull - 0.08) / 0.50) + (max(0.0, cheek_raise - 0.02) / 0.45) * 0.25)

        brow_raise = mean(
            [
                get(row, columns, "CTRL_L_brow_raiseIn-translateY"),
                get(row, columns, "CTRL_L_brow_raiseOut-translateY"),
                get(row, columns, "CTRL_R_brow_raiseIn-translateY"),
                get(row, columns, "CTRL_R_brow_raiseOut-translateY"),
            ]
        )
        brow_down = mean(
            [
                get(row, columns, "CTRL_L_brow_down-translateY"),
                get(row, columns, "CTRL_R_brow_down-translateY"),
            ]
        )
        brow = clamp(max((brow_raise - 0.08) / 0.75, (brow_down - 0.06) / 0.40) * 0.8)

        blink_values.append(blink)
        smile_values.append(smile)
        brow_values.append(brow)

    return {
        "blink": moving_average(blink_values, 1),
        "smile": moving_average(smile_values, 2),
        "brow": moving_average(brow_values, 2),
    }


def dense_events(curve_name: str, values: list[float], fps: float, threshold: float) -> list[dict]:
    frame_dt = 1.0 / fps
    duration = frame_dt * 1.5
    if curve_name == "blink":
        event_type = "blink"
        curve_names = ["EyeBlinkLeft", "EyeBlinkRight"]
    elif curve_name == "smile":
        event_type = "smile"
        curve_names = ["MouthSmileLeft", "MouthSmileRight"]
    else:
        event_type = "brow_raise"
        curve_names = ["BrowInnerUp"]

    events: list[dict] = []
    for frame, value in enumerate(values):
        peak = clamp(value)
        if peak < threshold:
            continue
        events.append(
            {
                "event_type": event_type,
                "curve_names": curve_names,
                "start_sec": round(frame * frame_dt, 6),
                "duration_sec": round(duration, 6),
                "peak_value": round(peak, 6),
                "attack_sec": 0.0,
                "release_sec": 0.0,
                "source_reason": f"MEDTalk 174D dense {curve_name} preview frame {frame}",
            }
        )
    return events


def write_plan(args: argparse.Namespace) -> dict:
    rows = read_motion(args.input)
    names = read_attr_names(args.attr_names)
    if not rows:
        raise RuntimeError(f"No rows in MEDTalk motion: {args.input}")
    width_set = {len(row) for row in rows}
    if len(width_set) != 1:
        raise RuntimeError(f"Inconsistent MEDTalk row widths: {sorted(width_set)}")
    width = next(iter(width_set))
    if width != len(names):
        raise RuntimeError(f"Motion dim {width} does not match attr name count {len(names)}")

    source_curves = medtalk_to_curve_values(rows, names)
    repeat = max(1, int(args.repeat))
    curves = {
        name: values * repeat
        for name, values in source_curves.items()
    }
    events: list[dict] = []
    events.extend(dense_events("blink", curves["blink"], args.fps, threshold=0.05))
    events.extend(dense_events("smile", curves["smile"], args.fps, threshold=0.01))
    events.extend(dense_events("brow", curves["brow"], args.fps, threshold=0.01))
    events.sort(key=lambda item: (item["start_sec"], item["event_type"]))

    frame_count = len(rows) * repeat
    duration_sec = frame_count / args.fps
    stats = {
        name: {
            "min": round(min(values), 6),
            "max": round(max(values), 6),
            "mean": round(mean(values), 6),
        }
        for name, values in curves.items()
    }
    plan = {
        "schema_version": "medtalk_anim_curve_preview_v1",
        "duration_sec": round(duration_sec, 6),
        "source": "MEDTalk 174D to MetaTeacher face_anim_bp preview",
        "source_txt": str(args.input),
        "controller_names": str(args.attr_names),
        "target_system": "TeacherBehaviorPlayerComponent -> face_anim_bp BlinkAlpha/SmileAlpha/BrowAlpha -> Modify Curve",
        "fps": args.fps,
        "frame_count": frame_count,
        "source_frame_count": len(rows),
        "preview_repeat": repeat,
        "dim": width,
        "mapping": {
            "BlinkAlpha": ["CTRL_L_eye_blink-translateY", "CTRL_R_eye_blink-translateY"],
            "SmileAlpha": [
                "CTRL_L_mouth_cornerPull-translateY",
                "CTRL_R_mouth_cornerPull-translateY",
                "CTRL_L_eye_cheekRaise-translateY",
                "CTRL_R_eye_cheekRaise-translateY",
            ],
            "BrowAlpha": [
                "CTRL_L_brow_raiseIn-translateY",
                "CTRL_L_brow_raiseOut-translateY",
                "CTRL_R_brow_raiseIn-translateY",
                "CTRL_R_brow_raiseOut-translateY",
                "CTRL_L_brow_down-translateY",
                "CTRL_R_brow_down-translateY",
            ],
        },
        "curve_stats": stats,
        "face_events": events,
        "warnings": [
            "Preview mapping only: this compresses MEDTalk 174D into three AnimBP variables.",
            "Use a richer ARKit/A2F curve player for final real-time playback.",
        ],
    }

    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(plan, ensure_ascii=False, indent=2), encoding="utf-8")

    if args.live_plan:
        args.live_plan.parent.mkdir(parents=True, exist_ok=True)
        if args.live_plan.exists() and args.backup:
            backup = args.live_plan.with_suffix(args.live_plan.suffix + f".bak_{time.strftime('%Y%m%d_%H%M%S')}")
            shutil.copy2(args.live_plan, backup)
            plan["live_plan_backup"] = str(backup)
        args.live_plan.write_text(json.dumps(plan, ensure_ascii=False, indent=2), encoding="utf-8")

    return {
        "input": str(args.input),
        "output": str(args.output),
        "live_plan": str(args.live_plan) if args.live_plan else "",
        "shape": [frame_count, width],
        "duration_sec": round(duration_sec, 6),
        "event_count": len(events),
        "curve_stats": stats,
    }


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Convert MEDTalk 174D txt to a MetaTeacher AnimBP preview behavior plan.")
    parser.add_argument("--input", type=Path, default=DEFAULT_INPUT)
    parser.add_argument("--attr-names", type=Path, default=DEFAULT_ATTR_NAMES)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--live-plan", type=Path, default=DEFAULT_LIVE_PLAN)
    parser.add_argument("--fps", type=float, default=60.0)
    parser.add_argument("--repeat", type=int, default=3, help="Repeat the source motion for easier live preview.")
    parser.add_argument("--no-backup", dest="backup", action="store_false")
    parser.set_defaults(backup=True)
    return parser.parse_args()


if __name__ == "__main__":
    result = write_plan(parse_args())
    print(json.dumps(result, ensure_ascii=False, indent=2))
