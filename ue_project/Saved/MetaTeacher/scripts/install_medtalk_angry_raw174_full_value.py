# -*- coding: utf-8 -*-
r"""Install raw MEDTalk angry channels into the SafeValue runtime player.

Run inside the UE Python console:

    exec(open(r"D:\ue_proj\ccc\Saved\MetaTeacher\scripts\install_medtalk_angry_raw174_full_value.py", encoding="utf-8").read())

The file is also runnable with normal Python. Outside UE it only generates and
validates the JSON; it does not touch map actors.
"""

from __future__ import annotations

import json
import math
import shutil
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path

try:
    import unreal
except ImportError:
    unreal = None


UE_DIR = Path(r"D:\ue_proj\ccc\Saved\MetaTeacher")
SCRIPT_DIR = UE_DIR / "scripts"

MEDTALK_CANDIDATES = [
    SCRIPT_DIR / "medtalk_angry_gd01_001_006.txt",
    Path(r"D:\MEDTalk\result\demo_label\angry_gd01_001_006.txt"),
    Path(r"D:\MEDTalk\result\demo_text\angry_gd01_001_006.txt"),
]
NAMES_CANDIDATES = [
    Path(r"D:\MEDTalk\visualization\metahuman_attr_names.txt"),
    SCRIPT_DIR / "metahuman_attr_names.txt",
]

CONTROL_TYPE_RESULT = UE_DIR / "medtalk_174d_preview_result.json"
LIVE_JSON = UE_DIR / "safe_controlrig_value_overlay_plan.json"
RAW_JSON = UE_DIR / "medtalk_angry_safevalue_raw174_full.json"
JSON_PATH_UE = r"D:/ue_proj/ccc/Saved/MetaTeacher/safe_controlrig_value_overlay_plan.json"

SAFE_VALUE_CLASS = "/Script/ccc.MetaTeacherSafeControlRigValueOverlayPlayer"

FPS = 60.0
RAW_TO_UE_SCALE = 20.0
CLAMP_ABS_VALUE = 30.0
GLOBAL_VALUE_SCALE_ON_ACTOR = 1.0
LOOP_PLAYBACK = False

DELETE_ACTOR_KEYWORDS = [
    "MetaTeacherControlRigTransformJsonPlayer",
    "MetaTeacherControlRigValueJsonPlayer",
    "MetaTeacherSafeControlRigOverlayPlayer",
    "MetaTeacherSafeControlRigValueOverlayPlayer",
    "MetaTeacherGazeController",
]

# Do not modify A2F/ACE here; its current state must be inspected separately.
# TeacherBehavior and gaze-style rule drivers are disabled because they are
# known to overwrite the SafeValue path.
DISABLE_COMPONENT_KEYWORDS = [
    "TeacherBehaviorPlayer",
    "TeacherBehavior",
    "Gaze",
    "Blink",
]


def first_existing(paths: list[Path], label: str) -> Path:
    for path in paths:
        if path.exists() and path.stat().st_size > 0:
            return path
    raise FileNotFoundError(f"Missing {label}; checked: {[str(path) for path in paths]}")


def parse_rows(path: Path) -> list[list[float]]:
    rows: list[list[float]] = []
    bad_lines: list[int] = []
    for line_number, line in enumerate(
        path.read_text(encoding="utf-8-sig", errors="ignore").splitlines(), start=1
    ):
        line = line.strip()
        if not line:
            continue
        parts = [part.strip() for part in (line.split(",") if "," in line else line.split())]
        parts = [part for part in parts if part]
        try:
            row = [float(value) for value in parts]
        except ValueError:
            bad_lines.append(line_number)
            continue
        rows.append(row)

    if bad_lines:
        raise RuntimeError(f"Non-numeric MEDTalk lines: {bad_lines[:20]}")
    if not rows:
        raise RuntimeError(f"No MEDTalk rows parsed from {path}")

    dims = Counter(len(row) for row in rows)
    if dims != Counter({174: len(rows)}):
        raise RuntimeError(f"Expected every MEDTalk row to have 174 columns, got {dict(dims)}")
    return rows


def parse_names(path: Path) -> list[str]:
    names = [
        line.strip()
        for line in path.read_text(encoding="utf-8-sig").splitlines()
        if line.strip()
    ]
    if len(names) != 174:
        raise RuntimeError(f"Expected 174 attr names, got {len(names)} from {path}")
    for item in names:
        if "-" not in item:
            raise RuntimeError(f"Invalid MEDTalk attr name: {item}")
    return names


def build_columns(names: list[str]) -> tuple[dict[str, dict[str, list[int]]], list[str]]:
    columns: dict[str, dict[str, list[int]]] = defaultdict(lambda: defaultdict(list))
    duplicates: list[str] = []
    for index, item in enumerate(names):
        control_name, attribute_name = item.rsplit("-", 1)
        if columns[control_name][attribute_name]:
            duplicates.append(item)
        columns[control_name][attribute_name].append(index)
    return columns, duplicates


def load_control_types() -> tuple[dict[str, str], dict]:
    if not CONTROL_TYPE_RESULT.exists():
        raise FileNotFoundError(
            "Missing ControlRig type inspection result: " + str(CONTROL_TYPE_RESULT)
        )
    data = json.loads(CONTROL_TYPE_RESULT.read_text(encoding="utf-8-sig"))
    controls = data.get("keyed_controls") or []
    type_map = {
        str(control["name"]): str(control["type"]).lower()
        for control in controls
        if control.get("name") and control.get("type") in {"float", "vector2d"}
    }
    if not type_map:
        raise RuntimeError(f"No usable keyed_controls in {CONTROL_TYPE_RESULT}")
    return type_map, data


def mean_channel(row: list[float], indices: list[int] | None) -> float:
    if not indices:
        return 0.0
    return sum(row[index] for index in indices) / float(len(indices))


def scaled(value: float) -> tuple[float, bool]:
    value *= RAW_TO_UE_SCALE
    clipped = max(-CLAMP_ABS_VALUE, min(CLAMP_ABS_VALUE, value))
    return clipped, not math.isclose(value, clipped, rel_tol=0.0, abs_tol=1e-12)


def make_control_value(
    row: list[float],
    control_type: str,
    attributes: dict[str, list[int]],
) -> tuple[dict, int]:
    clipped_count = 0
    if control_type == "vector2d":
        x, clipped_x = scaled(mean_channel(row, attributes.get("translateX")))
        y, clipped_y = scaled(mean_channel(row, attributes.get("translateY")))
        clipped_count += int(clipped_x) + int(clipped_y)
        return {"type": "vector2d", "value2d": [x, y]}, clipped_count

    indices = attributes.get("translateY") or attributes.get("translateX") or []
    value, clipped_value = scaled(mean_channel(row, indices))
    clipped_count += int(clipped_value)
    return {"type": "float", "value": value}, clipped_count


def build_payload(rows: list[list[float]], names: list[str], source_path: Path, names_path: Path) -> dict:
    columns, duplicate_columns = build_columns(names)
    type_map, type_result = load_control_types()

    matched_controls = sorted(control_name for control_name in columns if control_name in type_map)
    skipped_controls = sorted(control_name for control_name in columns if control_name not in type_map)
    skipped_channels = [
        names[index]
        for control_name in skipped_controls
        for attributes in columns[control_name].values()
        for index in attributes
    ]

    frames = []
    clipped_values = 0
    written_values = 0
    abs_raw_sum = 0.0
    abs_scaled_sum = 0.0
    raw_abs_max = 0.0
    scaled_abs_max = 0.0

    for frame_index, row in enumerate(rows):
        controls = {}
        for control_name in matched_controls:
            control_type = type_map[control_name]
            control, clipped_count = make_control_value(row, control_type, columns[control_name])
            controls[control_name] = control
            clipped_values += clipped_count

            if control_type == "vector2d":
                raw_values = [
                    mean_channel(row, columns[control_name].get("translateX")),
                    mean_channel(row, columns[control_name].get("translateY")),
                ]
                out_values = control["value2d"]
            else:
                indices = columns[control_name].get("translateY") or columns[control_name].get("translateX") or []
                raw_values = [mean_channel(row, indices)]
                out_values = [control["value"]]

            for raw_value, out_value in zip(raw_values, out_values):
                abs_raw = abs(raw_value)
                abs_out = abs(out_value)
                abs_raw_sum += abs_raw
                abs_scaled_sum += abs_out
                raw_abs_max = max(raw_abs_max, abs_raw)
                scaled_abs_max = max(scaled_abs_max, abs_out)
                written_values += 1

        frames.append({
            "time": round(frame_index / FPS, 6),
            "controls": controls,
        })

    type_counts = Counter(type_map[name] for name in matched_controls)
    matched_channel_count = sum(
        len(indices)
        for control_name in matched_controls
        for indices in columns[control_name].values()
    )

    return {
        "version": 140,
        "mode": "medtalk_angry_safevalue_raw174_full_v1",
        "fps": FPS,
        "duration": round(len(frames) / FPS, 6),
        "style": "medtalk_angry_raw174_full",
        "source": {
            "medtalk_txt": str(source_path),
            "attr_names": str(names_path),
            "shape": [len(rows), len(names)],
            "source_channel_count": len(names),
            "source_unique_control_count": len(columns),
            "raw_to_ue_scale": RAW_TO_UE_SCALE,
            "clamp_abs_value": CLAMP_ABS_VALUE,
            "mapping": "ControlRig type inspection; duplicate attr channels averaged",
        },
        "matched_channel_count": matched_channel_count,
        "control_count": len(matched_controls),
        "control_type_counts": dict(type_counts),
        "controls": matched_controls,
        "skipped_controls": skipped_controls,
        "skipped_channels": skipped_channels,
        "duplicate_columns_averaged": duplicate_columns,
        "control_type_source": str(CONTROL_TYPE_RESULT),
        "control_type_source_skipped": type_result.get("skipped_controls", []),
        "loop": LOOP_PLAYBACK,
        "block_mouth_and_jaw": False,
        "stats": {
            "written_scalar_values": written_values,
            "clipped_scalar_values": clipped_values,
            "clipped_fraction": clipped_values / float(max(1, written_values)),
            "raw_abs_mean": abs_raw_sum / float(max(1, written_values)),
            "raw_abs_max": raw_abs_max,
            "output_abs_mean": abs_scaled_sum / float(max(1, written_values)),
            "output_abs_max": scaled_abs_max,
        },
        "note": (
            "Raw MEDTalk angry SafeValue test. Mouth/lip/jaw are enabled. "
            "The adapter does not modify A2F/ACE state. "
            "Six unmatched rig controls (10 source channels) are reported instead of silently claimed."
        ),
        "frames": frames,
    }


def write_payload(payload: dict) -> Path | None:
    backup = None
    if LIVE_JSON.exists():
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        backup = UE_DIR / f"safe_controlrig_value_overlay_plan.before_raw174_full_{timestamp}.json"
        shutil.copy2(LIVE_JSON, backup)
        print("[OK] backup old live plan:", backup)

    text = json.dumps(payload, ensure_ascii=False, indent=2)
    RAW_JSON.write_text(text, encoding="utf-8")
    LIVE_JSON.write_text(text, encoding="utf-8")
    print("[OK] wrote raw174 JSON:", RAW_JSON)
    print("[OK] copied raw174 JSON to live:", LIVE_JSON)
    return backup


def cleanup_old_actors() -> None:
    deleted = []
    for actor in unreal.EditorLevelLibrary.get_all_level_actors():
        text = f"{actor.get_name()} {actor.get_actor_label()} {actor.get_class().get_name()}"
        if any(keyword in text for keyword in DELETE_ACTOR_KEYWORDS):
            deleted.append(text)
            unreal.EditorLevelLibrary.destroy_actor(actor)
    print("[OK] deleted old face driver actors:", len(deleted))
    for item in deleted:
        print("  ", item)


def disable_rule_components() -> None:
    disabled = []
    for actor in unreal.EditorLevelLibrary.get_all_level_actors():
        actor_text = f"{actor.get_name()} {actor.get_actor_label()} {actor.get_class().get_name()}"
        if "BP_teacher" not in actor_text:
            continue

        for component in actor.get_components_by_class(unreal.ActorComponent):
            component_text = f"{component.get_name()} {component.get_class().get_name()}"
            if not any(keyword in component_text for keyword in DISABLE_COMPONENT_KEYWORDS):
                continue

            try:
                component.deactivate()
            except Exception:
                pass
            try:
                component.set_component_tick_enabled(False)
            except Exception:
                pass
            try:
                component.set_editor_property("auto_activate", False)
            except Exception:
                pass
            for property_name in [
                "bAutoLoadDefaultPlanOnBeginPlay",
                "bAutoReloadAndPlayOnPlanFileChange",
                "bDriveFaceAnimInstanceVariables",
                "bShowDebugMessages",
            ]:
                try:
                    component.set_editor_property(property_name, False)
                except Exception:
                    pass
            disabled.append(f"{actor.get_actor_label()}.{component_text}")

    print("[OK] disabled rule/gaze components:", len(disabled))
    for item in disabled:
        print("  ", item)


def spawn_raw174_player() -> None:
    cls = unreal.load_class(None, SAFE_VALUE_CLASS)
    if not cls:
        raise RuntimeError(
            "SafeValue C++ class is unavailable. Close UE and perform a full Development Editor build."
        )

    actor = unreal.EditorLevelLibrary.spawn_actor_from_class(
        cls,
        unreal.Vector(0, 0, 0),
        unreal.Rotator(0, 0, 0),
    )
    actor.set_actor_label("MetaTeacherSafeControlRigValueOverlayPlayer_MEDTALK_ANGRY_RAW174_FULL")
    actor.set_editor_property("JsonPath", JSON_PATH_UE)
    actor.set_editor_property("TargetActorNameContains", "BP_teacher")
    actor.set_editor_property("ControlRigComponentName", "FaceRuntimeControlRig")
    actor.set_editor_property("bAutoLoadAndPlayOnBeginPlay", True)
    actor.set_editor_property("bLoop", LOOP_PLAYBACK)
    actor.set_editor_property("bBlockMouthAndJawControls", False)
    actor.set_editor_property("bResetToZeroWhenStop", True)
    actor.set_editor_property("GlobalValueScale", GLOBAL_VALUE_SCALE_ON_ACTOR)
    actor.set_editor_property("bShowDebugMessages", True)
    print("[OK] spawned raw174 SafeValue player")


def main() -> None:
    source_path = first_existing(MEDTALK_CANDIDATES, "MEDTalk angry txt")
    names_path = first_existing(NAMES_CANDIDATES, "metahuman_attr_names.txt")
    rows = parse_rows(source_path)
    names = parse_names(names_path)
    payload = build_payload(rows, names, source_path, names_path)
    write_payload(payload)

    print("[OK] source shape:", payload["source"]["shape"])
    print("[OK] matched channels:", payload["matched_channel_count"], "/ 174")
    print("[OK] controls:", payload["control_count"], payload["control_type_counts"])
    print("[OK] skipped controls:", payload["skipped_controls"])
    print("[OK] skipped channels:", payload["skipped_channels"])
    print("[OK] duplicate columns averaged:", payload["duplicate_columns_averaged"])
    print("[OK] stats:", payload["stats"])

    if unreal is None:
        print("[INFO] Normal Python generation complete. Run this script in UE to replace the actor.")
        return

    cleanup_old_actors()
    disable_rule_components()
    spawn_raw174_player()
    unreal.EditorLoadingAndSavingUtils.save_dirty_packages(True, True)

    print("========== MEDTALK ANGRY RAW174 FULL READY ==========")
    print("Now Stop -> Play.")
    print("Observe brow, mouth/lip, jaw, jitter, and A2F/ACE conflict.")
    print("Restore with restore_medtalk_angry_smooth_v2.py if the face is distorted.")


main()
