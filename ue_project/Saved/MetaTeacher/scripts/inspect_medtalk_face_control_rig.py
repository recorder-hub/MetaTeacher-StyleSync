import json
from pathlib import Path

import unreal


RIG_PATH = "/Game/MetaHumans/Common/Face/Face_ControlBoard_CtrlRig"
MEDTALK_NAMES = Path(r"D:\MEDTalk\visualization\metahuman_attr_names.txt")
OUTPUT = Path(
    r"D:\ue_proj\ccc\Saved\MetaTeacher\medtalk_face_control_rig_inspection.json"
)


def main():
    blueprint = unreal.load_asset(RIG_PATH)
    if not blueprint:
        raise RuntimeError(f"Could not load {RIG_PATH}")

    hierarchy = blueprint.hierarchy
    control_keys = [
        key
        for key in hierarchy.get_all_keys(True)
        if key.type == unreal.RigElementType.CONTROL
    ]
    controls = [{"name": str(key.name)} for key in control_keys]

    medtalk_names = [
        line.strip()
        for line in MEDTALK_NAMES.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    medtalk_controls = sorted(set(name.split("-", 1)[0] for name in medtalk_names))
    rig_names = {item["name"] for item in controls}
    matched = sorted(name for name in medtalk_controls if name in rig_names)
    missing = sorted(name for name in medtalk_controls if name not in rig_names)

    result = {
        "rig_path": RIG_PATH,
        "rig_control_count": len(controls),
        "medtalk_column_count": len(medtalk_names),
        "medtalk_unique_control_count": len(medtalk_controls),
        "matched_unique_control_count": len(matched),
        "matched_controls": matched,
        "missing_controls": missing,
        "controls": controls,
    }
    OUTPUT.write_text(json.dumps(result, indent=2), encoding="utf-8")
    unreal.log(
        f"[MEDTalkRigInspect] rig={len(controls)} medtalk={len(medtalk_controls)} "
        f"matched={len(matched)} missing={len(missing)}"
    )


if __name__ == "__main__":
    main()
