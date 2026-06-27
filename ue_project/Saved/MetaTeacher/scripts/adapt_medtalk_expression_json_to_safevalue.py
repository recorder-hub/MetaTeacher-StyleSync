# -*- coding: utf-8 -*-
"""Adapt a lossless MEDTalk expression JSON to a calibrated SafeValue JSON.

This is an offline data adapter. It never imports Unreal, changes map actors,
or overwrites the active SafeValue live JSON.
"""

from __future__ import annotations

import argparse
import json
import math
from collections import Counter, defaultdict
from pathlib import Path


UE_DIR = Path(r"D:\ue_proj\ccc\Saved\MetaTeacher")
DEFAULT_INPUT = (
    UE_DIR
    / "medtalk_expression_json"
    / "angry_gd01_001_006.raw174.expression.json"
)
DEFAULT_CONFIG = (
    UE_DIR / "scripts" / "medtalk_safevalue_calibration_native_v1.json"
)
DEFAULT_TYPE_MAP = UE_DIR / "medtalk_174d_preview_result.json"
DEFAULT_OUTPUT = (
    UE_DIR
    / "safevalue_candidates"
    / "angry_gd01_001_006.native_scale1.safevalue.json"
)


def read_json(path: Path) -> dict:
    if not path.exists() or path.stat().st_size <= 0:
        raise FileNotFoundError(f"Missing JSON: {path}")
    return json.loads(path.read_text(encoding="utf-8-sig"))


def load_type_map(path: Path) -> tuple[dict[str, str], dict]:
    data = read_json(path)
    controls = data.get("keyed_controls") or []
    type_map = {
        str(control["name"]): str(control["type"]).lower()
        for control in controls
        if control.get("name") and control.get("type") in {"float", "vector2d"}
    }
    if not type_map:
        raise RuntimeError(f"No float/vector2d keyed_controls in {path}")
    return type_map, data


def classify_control(name: str) -> str:
    lower = name.lower()
    if "jaw" in lower:
        return "jaw"
    if "teeth" in lower:
        return "teeth"
    if "tongue" in lower:
        return "tongue"
    if "mouth" in lower or "lip" in lower:
        return "mouth_lip"
    if "brow" in lower:
        return "brow"
    if "eye" in lower or "eyelash" in lower or "lookat" in lower:
        return "eye"
    if "cheek" in lower or "nose" in lower or "nasolabial" in lower:
        return "cheek_nose"
    if "neck" in lower or "throat" in lower or "swallow" in lower:
        return "neck"
    return "other"


def merged_settings(config: dict, control_name: str) -> dict:
    group_name = classify_control(control_name)
    settings = dict(config.get("default") or {})
    settings.update((config.get("groups") or {}).get(group_name) or {})
    settings.update((config.get("control_overrides") or {}).get(control_name) or {})

    settings.setdefault("scale", 1.0)
    settings.setdefault("x_scale", 1.0)
    settings.setdefault("y_scale", 1.0)
    settings.setdefault("smooth_window", 1)
    settings.setdefault("clamp_abs", None)

    window = int(settings["smooth_window"])
    if window < 1:
        raise ValueError(f"smooth_window must be >= 1 for {control_name}")
    if window % 2 == 0:
        raise ValueError(f"smooth_window must be odd for {control_name}, got {window}")
    settings["smooth_window"] = window
    settings["group"] = group_name
    return settings


def mean_indices(values: list[float], indices: list[int] | None) -> float:
    if not indices:
        return 0.0
    return sum(values[index] for index in indices) / float(len(indices))


def moving_average(values: list[float], window: int) -> list[float]:
    if window <= 1:
        return list(values)
    radius = window // 2
    output = []
    for index in range(len(values)):
        start = max(0, index - radius)
        end = min(len(values), index + radius + 1)
        output.append(sum(values[start:end]) / float(end - start))
    return output


def clamp(value: float, limit: float | None) -> tuple[float, bool]:
    if limit is None:
        return value, False
    limit = abs(float(limit))
    clipped = max(-limit, min(limit, value))
    return clipped, not math.isclose(value, clipped, rel_tol=0.0, abs_tol=1e-12)


def validate_expression(data: dict) -> None:
    if data.get("schema") != "medtalk_raw174_expression_v1":
        raise RuntimeError(f"Unsupported expression schema: {data.get('schema')!r}")
    names = data.get("channel_names") or []
    frames = data.get("frames") or []
    if len(names) != 174:
        raise RuntimeError(f"Expected 174 channel names, got {len(names)}")
    if not frames:
        raise RuntimeError("Expression JSON has no frames")
    for index, frame in enumerate(frames):
        values = frame.get("values") or []
        if len(values) != len(names):
            raise RuntimeError(
                f"Frame {index} has {len(values)} values; expected {len(names)}"
            )
        if not all(math.isfinite(float(value)) for value in values):
            raise RuntimeError(f"Frame {index} contains NaN or infinity")


def extract_series(
    expression: dict,
    type_map: dict[str, str],
) -> tuple[dict[str, dict], list[str]]:
    layout = expression.get("control_layout") or {}
    frames = expression["frames"]
    series = {}
    skipped = []

    for control_name in sorted(layout):
        control_type = type_map.get(control_name)
        if control_type not in {"float", "vector2d"}:
            skipped.append(control_name)
            continue

        attributes = layout[control_name]
        if control_type == "vector2d":
            x_values = [
                mean_indices(frame["values"], attributes.get("translateX"))
                for frame in frames
            ]
            y_values = [
                mean_indices(frame["values"], attributes.get("translateY"))
                for frame in frames
            ]
            series[control_name] = {
                "type": "vector2d",
                "x": x_values,
                "y": y_values,
            }
        else:
            indices = attributes.get("translateY") or attributes.get("translateX") or []
            values = [mean_indices(frame["values"], indices) for frame in frames]
            series[control_name] = {"type": "float", "value": values}

    return series, skipped


def calibrate_series(
    raw_series: dict[str, dict],
    config: dict,
) -> tuple[dict[str, dict], dict]:
    calibrated = {}
    clipped_count = 0
    scalar_count = 0
    input_abs_max = 0.0
    output_abs_max = 0.0
    group_counts: Counter[str] = Counter()
    settings_used = {}

    for control_name, raw in raw_series.items():
        settings = merged_settings(config, control_name)
        settings_used[control_name] = settings
        group_counts[settings["group"]] += 1
        scale = float(settings["scale"])
        window = int(settings["smooth_window"])
        limit = settings["clamp_abs"]

        if raw["type"] == "vector2d":
            x_raw = moving_average(raw["x"], window)
            y_raw = moving_average(raw["y"], window)
            x_out = []
            y_out = []
            for x_value, y_value in zip(x_raw, y_raw):
                input_abs_max = max(input_abs_max, abs(x_value), abs(y_value))
                x_value *= scale * float(settings["x_scale"])
                y_value *= scale * float(settings["y_scale"])
                x_value, x_clipped = clamp(x_value, limit)
                y_value, y_clipped = clamp(y_value, limit)
                clipped_count += int(x_clipped) + int(y_clipped)
                scalar_count += 2
                output_abs_max = max(output_abs_max, abs(x_value), abs(y_value))
                x_out.append(x_value)
                y_out.append(y_value)
            calibrated[control_name] = {
                "type": "vector2d",
                "x": x_out,
                "y": y_out,
            }
        else:
            values_raw = moving_average(raw["value"], window)
            values_out = []
            for value in values_raw:
                input_abs_max = max(input_abs_max, abs(value))
                value *= scale
                value, was_clipped = clamp(value, limit)
                clipped_count += int(was_clipped)
                scalar_count += 1
                output_abs_max = max(output_abs_max, abs(value))
                values_out.append(value)
            calibrated[control_name] = {"type": "float", "value": values_out}

    return calibrated, {
        "control_group_counts": dict(group_counts),
        "scalar_value_count": scalar_count,
        "clipped_scalar_value_count": clipped_count,
        "clipped_fraction": clipped_count / float(max(1, scalar_count)),
        "input_abs_max": input_abs_max,
        "output_abs_max": output_abs_max,
        "control_settings": settings_used,
    }


def build_frames(expression: dict, calibrated: dict[str, dict]) -> list[dict]:
    frame_count = len(expression["frames"])
    frames = []
    for frame_index in range(frame_count):
        controls = {}
        for control_name, series in calibrated.items():
            if series["type"] == "vector2d":
                controls[control_name] = {
                    "type": "vector2d",
                    "value2d": [series["x"][frame_index], series["y"][frame_index]],
                }
            else:
                controls[control_name] = {
                    "type": "float",
                    "value": series["value"][frame_index],
                }
        frames.append(
            {
                "time": expression["frames"][frame_index]["time"],
                "controls": controls,
            }
        )
    return frames


def adapt(
    input_path: Path,
    config_path: Path,
    type_map_path: Path,
    output_path: Path,
) -> dict:
    expression = read_json(input_path)
    validate_expression(expression)
    config = read_json(config_path)
    if config.get("schema") != "medtalk_safevalue_calibration_v1":
        raise RuntimeError(f"Unsupported calibration schema: {config.get('schema')!r}")

    type_map, type_source = load_type_map(type_map_path)
    raw_series, skipped_controls = extract_series(expression, type_map)
    calibrated, stats = calibrate_series(raw_series, config)
    frames = build_frames(expression, calibrated)

    payload = {
        "version": 150,
        "mode": "medtalk_angry_safevalue_native_calibrated_v1",
        "fps": float(expression["fps"]),
        "duration": float(expression["duration"]),
        "style": "medtalk_angry_native_calibrated",
        "candidate_only": True,
        "loop": False,
        "block_mouth_and_jaw": False,
        "source": {
            "expression_json": str(input_path),
            "expression_schema": expression["schema"],
            "calibration": str(config_path),
            "control_type_map": str(type_map_path),
            "source_shape": [expression["frame_count"], expression["channel_count"]],
        },
        "control_count": len(calibrated),
        "control_type_counts": dict(Counter(item["type"] for item in calibrated.values())),
        "controls": sorted(calibrated),
        "skipped_controls": skipped_controls,
        "type_source_skipped_controls": type_source.get("skipped_controls", []),
        "stats": stats,
        "note": (
            "Candidate generated from native MEDTalk values. No uniform x20 scale. "
            "This file is not installed into UE automatically."
        ),
        "frames": frames,
    }

    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    return payload


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Adapt a MEDTalk expression JSON to a calibrated SafeValue candidate."
    )
    parser.add_argument("--input", type=Path, default=DEFAULT_INPUT)
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG)
    parser.add_argument("--type-map", type=Path, default=DEFAULT_TYPE_MAP)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    payload = adapt(args.input, args.config, args.type_map, args.output)
    print("[OK] SafeValue candidate:", args.output)
    print("[OK] controls:", payload["control_count"], payload["control_type_counts"])
    print("[OK] skipped controls:", payload["skipped_controls"])
    print("[OK] group counts:", payload["stats"]["control_group_counts"])
    print("[OK] clipped fraction:", payload["stats"]["clipped_fraction"])
    print("[OK] input/output abs max:", payload["stats"]["input_abs_max"], payload["stats"]["output_abs_max"])
    print("[OK] candidate_only:", payload["candidate_only"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

