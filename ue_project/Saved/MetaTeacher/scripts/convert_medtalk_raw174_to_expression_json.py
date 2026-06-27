# -*- coding: utf-8 -*-
"""Convert a MEDTalk 174D txt sequence to a lossless expression JSON.

This script is deliberately independent from Unreal Engine. It does not scale,
clip, retarget, spawn actors, or overwrite the SafeValue live JSON.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
from collections import Counter, defaultdict
from pathlib import Path


DEFAULT_INPUT = Path(
    r"D:\ue_proj\ccc\Saved\MetaTeacher\scripts\medtalk_angry_gd01_001_006.txt"
)
DEFAULT_NAMES = Path(r"D:\MEDTalk\visualization\metahuman_attr_names.txt")
DEFAULT_OUTPUT = Path(
    r"D:\ue_proj\ccc\Saved\MetaTeacher\medtalk_expression_json"
    r"\angry_gd01_001_006.raw174.expression.json"
)


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def read_names(path: Path) -> list[str]:
    if not path.exists():
        raise FileNotFoundError(f"Controller-name file not found: {path}")
    names = [
        line.strip()
        for line in path.read_text(encoding="utf-8-sig").splitlines()
        if line.strip()
    ]
    if len(names) != 174:
        raise RuntimeError(f"Expected 174 controller attributes, got {len(names)}")
    for name in names:
        if "-" not in name:
            raise RuntimeError(f"Invalid controller attribute name: {name}")
    return names


def read_rows(path: Path) -> list[list[float]]:
    if not path.exists():
        raise FileNotFoundError(f"MEDTalk txt not found: {path}")

    rows: list[list[float]] = []
    errors: list[str] = []
    for line_number, line in enumerate(
        path.read_text(encoding="utf-8-sig", errors="strict").splitlines(), start=1
    ):
        line = line.strip()
        if not line:
            continue
        parts = line.split(",") if "," in line else line.split()
        parts = [part.strip() for part in parts if part.strip()]
        try:
            values = [float(part) for part in parts]
        except ValueError as exc:
            errors.append(f"line {line_number}: {exc}")
            continue
        if len(values) != 174:
            errors.append(f"line {line_number}: expected 174 values, got {len(values)}")
            continue
        if not all(math.isfinite(value) for value in values):
            errors.append(f"line {line_number}: contains NaN or infinity")
            continue
        rows.append(values)

    if errors:
        preview = "\n".join(errors[:20])
        raise RuntimeError(f"Invalid MEDTalk rows:\n{preview}")
    if not rows:
        raise RuntimeError(f"No valid MEDTalk rows in {path}")
    return rows


def build_control_layout(names: list[str]) -> tuple[dict, list[dict]]:
    grouped: dict[str, dict[str, list[int]]] = defaultdict(lambda: defaultdict(list))
    for index, item in enumerate(names):
        control_name, attribute_name = item.rsplit("-", 1)
        grouped[control_name][attribute_name].append(index)

    layout = {}
    duplicates = []
    for control_name in sorted(grouped):
        attributes = {}
        for attribute_name in sorted(grouped[control_name]):
            indices = grouped[control_name][attribute_name]
            attributes[attribute_name] = indices
            if len(indices) > 1:
                duplicates.append(
                    {
                        "control": control_name,
                        "attribute": attribute_name,
                        "channel_indices": indices,
                    }
                )
        layout[control_name] = attributes
    return layout, duplicates


def sequence_stats(rows: list[list[float]]) -> dict:
    count = len(rows) * len(rows[0])
    total = 0.0
    abs_total = 0.0
    value_min = float("inf")
    value_max = float("-inf")
    abs_max = 0.0
    for row in rows:
        for value in row:
            total += value
            abs_total += abs(value)
            value_min = min(value_min, value)
            value_max = max(value_max, value)
            abs_max = max(abs_max, abs(value))
    return {
        "value_min": value_min,
        "value_max": value_max,
        "value_mean": total / count,
        "abs_mean": abs_total / count,
        "abs_max": abs_max,
    }


def channel_stats(rows: list[list[float]], names: list[str]) -> list[dict]:
    output = []
    for column, name in enumerate(names):
        values = [row[column] for row in rows]
        output.append(
            {
                "index": column,
                "name": name,
                "min": min(values),
                "max": max(values),
                "mean": sum(values) / len(values),
                "abs_max": max(abs(value) for value in values),
            }
        )
    return output


def convert(input_path: Path, names_path: Path, output_path: Path, fps: float) -> dict:
    if fps <= 0.0:
        raise ValueError("FPS must be positive")

    names = read_names(names_path)
    rows = read_rows(input_path)
    layout, duplicate_attributes = build_control_layout(names)

    frames = [
        {
            "frame": frame_index,
            "time": round(frame_index / fps, 6),
            "values": row,
        }
        for frame_index, row in enumerate(rows)
    ]

    payload = {
        "schema": "medtalk_raw174_expression_v1",
        "kind": "facial_controller_sequence",
        "fps": fps,
        "frame_count": len(rows),
        "duration": round(len(rows) / fps, 6),
        "channel_count": len(names),
        "unique_control_count": len(layout),
        "source": {
            "motion_txt": str(input_path),
            "motion_sha256": sha256(input_path),
            "controller_names": str(names_path),
            "controller_names_sha256": sha256(names_path),
        },
        "value_policy": {
            "scale": 1.0,
            "offset": 0.0,
            "clip": None,
            "description": "Original MEDTalk values; no UE retargeting or calibration applied.",
        },
        "channel_names": names,
        "control_layout": layout,
        "duplicate_attributes": duplicate_attributes,
        "sequence_stats": sequence_stats(rows),
        "channel_stats": channel_stats(rows, names),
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
        description="Convert a MEDTalk T x 174 txt file to lossless expression JSON."
    )
    parser.add_argument("--input", type=Path, default=DEFAULT_INPUT)
    parser.add_argument("--names", type=Path, default=DEFAULT_NAMES)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--fps", type=float, default=60.0)
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    payload = convert(args.input, args.names, args.output, args.fps)
    print("[OK] expression JSON:", args.output)
    print("[OK] shape:", [payload["frame_count"], payload["channel_count"]])
    print("[OK] unique controls:", payload["unique_control_count"])
    print("[OK] duration:", payload["duration"])
    print("[OK] duplicate attributes:", payload["duplicate_attributes"])
    print("[OK] value policy:", payload["value_policy"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

