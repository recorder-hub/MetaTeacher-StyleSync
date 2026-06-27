"""Convert a runtime 174D MEDTalk/V3 motion array to a core SafeValue plan.

The converter uses the already validated core31 template only for the UE
ControlRig control list and value types. Motion values always come from the
current runtime prediction, so style switching does not reuse a fixed pose.
"""

from __future__ import annotations

import copy
import json
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

import numpy as np


DEFAULT_TEMPLATE = Path(
    r"D:\ue_proj\ccc\Saved\MetaTeacher"
    r"\safe_controlrig_value_overlay_plan.core31.json"
)


def _read_template(path: Path) -> dict[str, Any]:
    if not path.exists() or path.stat().st_size <= 0:
        raise FileNotFoundError(f"SafeValue core template not found: {path}")
    payload = json.loads(path.read_text(encoding="utf-8-sig"))
    controls = payload.get("controls") or []
    frames = payload.get("frames") or []
    if not controls or not frames:
        raise ValueError(f"SafeValue template has no controls or frames: {path}")
    return payload


def _build_layout(attribute_names: list[str]) -> dict[str, dict[str, list[int]]]:
    layout: dict[str, dict[str, list[int]]] = defaultdict(lambda: defaultdict(list))
    for index, full_name in enumerate(attribute_names):
        if "-" not in full_name:
            raise ValueError(f"Invalid MEDTalk controller attribute: {full_name}")
        control_name, attribute_name = full_name.rsplit("-", 1)
        layout[control_name][attribute_name].append(index)
    return layout


def _mean_columns(motion: np.ndarray, indices: list[int] | None) -> np.ndarray:
    if not indices:
        return np.zeros((motion.shape[0],), dtype=np.float32)
    return np.mean(motion[:, indices], axis=1, dtype=np.float32).astype(np.float32)


def _control_types(template: dict[str, Any]) -> dict[str, str]:
    first_controls = template["frames"][0]["controls"]
    result = {}
    for name in template["controls"]:
        value_type = str(first_controls[name].get("type", "")).lower()
        if value_type not in {"float", "vector2d"}:
            raise ValueError(f"Unsupported SafeValue type for {name}: {value_type}")
        result[name] = value_type
    return result


def convert_motion_to_safevalue(
    motion: np.ndarray,
    attribute_names: list[str],
    style: str,
    fps: float,
    source_motion_path: Path,
    output_path: Path,
    template_path: Path = DEFAULT_TEMPLATE,
) -> dict[str, Any]:
    motion = np.asarray(motion, dtype=np.float32)
    if motion.ndim != 2 or motion.shape[0] < 2:
        raise ValueError(f"Expected motion shape T x D with T >= 2, got {motion.shape}")
    if motion.shape[1] != len(attribute_names):
        raise ValueError(
            f"Motion dim {motion.shape[1]} does not match {len(attribute_names)} attributes"
        )
    if fps <= 0.0:
        raise ValueError(f"FPS must be positive, got {fps}")

    template = _read_template(template_path)
    layout = _build_layout(attribute_names)
    control_types = _control_types(template)
    control_names = list(template["controls"])
    missing = [name for name in control_names if name not in layout]
    if missing:
        raise ValueError(f"Runtime motion is missing core controls: {missing}")

    series: dict[str, dict[str, np.ndarray | str]] = {}
    for control_name in control_names:
        attributes = layout[control_name]
        value_type = control_types[control_name]
        if value_type == "vector2d":
            series[control_name] = {
                "type": value_type,
                "x": _mean_columns(motion, attributes.get("translateX")),
                "y": _mean_columns(motion, attributes.get("translateY")),
            }
        else:
            indices = attributes.get("translateY") or attributes.get("translateX")
            series[control_name] = {
                "type": value_type,
                "value": _mean_columns(motion, indices),
            }

    frames: list[dict[str, Any]] = []
    output_abs_max = 0.0
    scalar_count = 0
    for frame_index in range(motion.shape[0]):
        controls: dict[str, Any] = {}
        for control_name in control_names:
            item = series[control_name]
            if item["type"] == "vector2d":
                x = float(np.clip(item["x"][frame_index], -2.0, 2.0))
                y = float(np.clip(item["y"][frame_index], -2.0, 2.0))
                controls[control_name] = {"type": "vector2d", "value2d": [x, y]}
                output_abs_max = max(output_abs_max, abs(x), abs(y))
                scalar_count += 2
            else:
                value = float(np.clip(item["value"][frame_index], -2.0, 2.0))
                controls[control_name] = {"type": "float", "value": value}
                output_abs_max = max(output_abs_max, abs(value))
                scalar_count += 1
        frames.append({"time": round(frame_index / fps, 6), "controls": controls})

    payload = {key: copy.deepcopy(value) for key, value in template.items() if key != "frames"}
    payload.update(
        {
            "version": 151,
            "mode": "metateacher_runtime_v3_core31",
            "fps": float(fps),
            "duration": round(motion.shape[0] / fps, 6),
            "style": style,
            "candidate_only": False,
            "loop": False,
            "block_mouth_and_jaw": False,
            "source": {
                "runtime_engine": "TeacherStyleResidualV3",
                "motion_txt": source_motion_path.resolve().as_posix(),
                "source_shape": [int(motion.shape[0]), int(motion.shape[1])],
                "core_template": template_path.resolve().as_posix(),
            },
            "control_count": len(control_names),
            "control_type_counts": dict(Counter(control_types.values())),
            "controls": control_names,
            "note": (
                "Runtime style-synchronized core31 plan generated from the current "
                "V3 174D prediction. No fixed emotion pose or rule overlay."
            ),
            "frames": frames,
        }
    )
    stats = payload.setdefault("stats", {})
    stats["scalar_value_count"] = scalar_count
    stats["input_abs_max"] = float(np.max(np.abs(motion)))
    stats["output_abs_max"] = output_abs_max

    output_path.parent.mkdir(parents=True, exist_ok=True)
    temporary_path = output_path.with_suffix(output_path.suffix + ".tmp")
    temporary_path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    temporary_path.replace(output_path)
    return payload
