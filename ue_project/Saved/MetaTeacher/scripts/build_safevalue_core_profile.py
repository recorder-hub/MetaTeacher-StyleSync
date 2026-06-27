"""Build a reduced SafeValue JSON profile without modifying the accepted source.

The profiles keep progressively smaller sets of expressive controls. Fine lip
sticky/tweaker controls plus teeth, tongue, neck, ears, gaze, and eyelashes are
omitted to reduce per-frame ControlRig writes.
"""

from __future__ import annotations

import argparse
import copy
import hashlib
import json
import shutil
from collections import Counter
from datetime import datetime
from pathlib import Path


DEFAULT_SOURCE = Path(
    r"D:\ue_proj\ccc\Saved\MetaTeacher\accepted\v1_angry_medtalk"
    r"\safevalue\accepted_v1_angry_medtalk.safevalue.json"
)
DEFAULT_OUTPUT = Path(
    r"D:\ue_proj\ccc\Saved\MetaTeacher"
    r"\safe_controlrig_value_overlay_plan.core46.json"
)
DEFAULT_LIVE = Path(
    r"D:\ue_proj\ccc\Saved\MetaTeacher\safe_controlrig_value_overlay_plan.json"
)


CORE46 = {
    # Brows: preserve the main angry silhouette.
    "CTRL_L_brow_down",
    "CTRL_L_brow_lateral",
    "CTRL_L_brow_raiseIn",
    "CTRL_L_brow_raiseOut",
    "CTRL_R_brow_down",
    "CTRL_R_brow_lateral",
    "CTRL_R_brow_raiseIn",
    "CTRL_R_brow_raiseOut",
    # Eyelids and eye-area deformation; gaze and pupil controls are omitted.
    "CTRL_L_eye_blink",
    "CTRL_L_eye_cheekRaise",
    "CTRL_L_eye_eyelidD",
    "CTRL_L_eye_eyelidU",
    "CTRL_L_eye_faceScrunch",
    "CTRL_L_eye_lidPress",
    "CTRL_L_eye_squintInner",
    "CTRL_R_eye_blink",
    "CTRL_R_eye_cheekRaise",
    "CTRL_R_eye_eyelidD",
    "CTRL_R_eye_eyelidU",
    "CTRL_R_eye_faceScrunch",
    "CTRL_R_eye_lidPress",
    "CTRL_R_eye_squintInner",
    # Nose and nasolabial deformation.
    "CTRL_L_nose",
    "CTRL_L_nose_nasolabialDeepen",
    "CTRL_L_nose_wrinkleUpper",
    "CTRL_R_nose",
    "CTRL_R_nose_nasolabialDeepen",
    "CTRL_R_nose_wrinkleUpper",
    # Core jaw motion.
    "CTRL_C_jaw",
    "CTRL_C_jaw_fwdBack",
    "CTRL_C_jaw_openExtreme",
    # Central and left/right mouth shape.
    "CTRL_C_mouth",
    "CTRL_C_mouth_lipShiftD",
    "CTRL_C_mouth_lipShiftU",
    "CTRL_L_mouth_corner",
    "CTRL_L_mouth_cornerDepress",
    "CTRL_L_mouth_cornerPull",
    "CTRL_L_mouth_dimple",
    "CTRL_L_mouth_lowerLipDepress",
    "CTRL_L_mouth_upperLipRaise",
    "CTRL_R_mouth_corner",
    "CTRL_R_mouth_cornerDepress",
    "CTRL_R_mouth_cornerPull",
    "CTRL_R_mouth_dimple",
    "CTRL_R_mouth_lowerLipDepress",
    "CTRL_R_mouth_upperLipRaise",
}


CORE31 = {
    # Angry silhouette and eye tension.
    "CTRL_L_brow_down",
    "CTRL_L_brow_lateral",
    "CTRL_L_brow_raiseIn",
    "CTRL_L_brow_raiseOut",
    "CTRL_R_brow_down",
    "CTRL_R_brow_lateral",
    "CTRL_R_brow_raiseIn",
    "CTRL_R_brow_raiseOut",
    "CTRL_L_eye_blink",
    "CTRL_L_eye_cheekRaise",
    "CTRL_L_eye_faceScrunch",
    "CTRL_L_eye_squintInner",
    "CTRL_R_eye_blink",
    "CTRL_R_eye_cheekRaise",
    "CTRL_R_eye_faceScrunch",
    "CTRL_R_eye_squintInner",
    # Nose and nasolabial tension.
    "CTRL_L_nose_nasolabialDeepen",
    "CTRL_L_nose_wrinkleUpper",
    "CTRL_R_nose_nasolabialDeepen",
    "CTRL_R_nose_wrinkleUpper",
    # Core jaw and mouth shape.
    "CTRL_C_jaw",
    "CTRL_C_jaw_openExtreme",
    "CTRL_C_mouth",
    "CTRL_L_mouth_corner",
    "CTRL_L_mouth_cornerDepress",
    "CTRL_L_mouth_cornerPull",
    "CTRL_L_mouth_dimple",
    "CTRL_R_mouth_corner",
    "CTRL_R_mouth_cornerDepress",
    "CTRL_R_mouth_cornerPull",
    "CTRL_R_mouth_dimple",
}


PROFILES = {
    "core46": CORE46,
    "core31": CORE31,
}


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def scalar_values(control: dict) -> list[float]:
    if control.get("type") == "vector2d":
        return [float(value) for value in control.get("value2d", [0.0, 0.0])]
    return [float(control.get("value", 0.0))]


def build_core_profile(
    source: Path,
    output: Path,
    profile_name: str,
    profile_controls: set[str],
) -> dict:
    with source.open("r", encoding="utf-8") as handle:
        plan = json.load(handle)

    source_controls = list(plan.get("controls", []))
    missing = sorted(profile_controls.difference(source_controls))
    if missing:
        raise ValueError(f"Source is missing required controls: {missing}")

    kept = [name for name in source_controls if name in profile_controls]
    removed = [name for name in source_controls if name not in profile_controls]
    result = copy.deepcopy(plan)

    for frame in result.get("frames", []):
        controls = frame.get("controls", {})
        frame["controls"] = {name: controls[name] for name in kept}

    first_controls = result["frames"][0]["controls"]
    type_counts = Counter(control["type"] for control in first_controls.values())
    values = [
        scalar
        for frame in result["frames"]
        for control in frame["controls"].values()
        for scalar in scalar_values(control)
    ]

    result["mode"] = f"{plan.get('mode', 'safevalue')}_{profile_name}"
    result["style"] = f"{plan.get('style', 'angry')}_{profile_name}"
    result["control_count"] = len(kept)
    result["control_type_counts"] = dict(type_counts)
    result["controls"] = kept
    result["skipped_controls"] = sorted(
        set(result.get("skipped_controls", [])).union(removed)
    )
    result["reduction"] = {
        "profile": profile_name,
        "source_path": str(source),
        "source_sha256": sha256(source),
        "source_control_count": len(source_controls),
        "kept_control_count": len(kept),
        "removed_control_count": len(removed),
        "removed_controls": removed,
    }
    result["note"] = (
        f"Runtime {profile_name} test: keeps primary facial deformation and omits fine "
        "mouth, teeth, tongue, neck, ear, eyelash, pupil, and gaze controls. "
        "Accepted V1 source remains unchanged."
    )

    stats = result.setdefault("stats", {})
    settings = stats.get("control_settings", {})
    stats["control_settings"] = {
        name: settings[name] for name in kept if name in settings
    }
    stats["control_group_counts"] = dict(
        Counter(
            settings.get(name, {}).get("group", "unknown")
            for name in kept
        )
    )
    stats["scalar_value_count"] = len(values)
    stats["input_abs_max"] = max((abs(value) for value in values), default=0.0)
    stats["output_abs_max"] = stats["input_abs_max"]
    stats["clipped_scalar_value_count"] = 0
    stats["clipped_fraction"] = 0.0

    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open("w", encoding="utf-8", newline="\n") as handle:
        json.dump(result, handle, ensure_ascii=False, indent=2)
        handle.write("\n")

    return result


def install(output: Path, live: Path, profile_name: str) -> Path | None:
    backup = None
    if live.exists():
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        backup = live.with_name(
            f"{live.stem}.before_{profile_name}_{timestamp}{live.suffix}"
        )
        shutil.copy2(live, backup)
    shutil.copy2(output, live)
    return backup


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, default=DEFAULT_SOURCE)
    parser.add_argument("--profile", choices=sorted(PROFILES), default="core46")
    parser.add_argument("--output", type=Path)
    parser.add_argument("--live", type=Path, default=DEFAULT_LIVE)
    parser.add_argument(
        "--install",
        action="store_true",
        help="Back up the current live JSON and install the generated profile.",
    )
    args = parser.parse_args()

    output = args.output or DEFAULT_OUTPUT.with_name(
        f"safe_controlrig_value_overlay_plan.{args.profile}.json"
    )

    result = build_core_profile(
        args.source,
        output,
        args.profile,
        PROFILES[args.profile],
    )
    backup = install(output, args.live, args.profile) if args.install else None

    print(f"source={args.source}")
    print(f"source_sha256={sha256(args.source)}")
    print(f"profile={args.profile}")
    print(f"output={output}")
    print(f"output_sha256={sha256(output)}")
    print(f"frames={len(result['frames'])}")
    print(f"controls={result['control_count']}")
    print(f"types={result['control_type_counts']}")
    if backup:
        print(f"live_backup={backup}")
        print(f"installed={args.live}")


if __name__ == "__main__":
    main()
