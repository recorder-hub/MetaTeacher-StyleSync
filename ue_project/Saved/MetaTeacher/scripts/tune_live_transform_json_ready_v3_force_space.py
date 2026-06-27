# -*- coding: utf-8 -*-
# v3 force-space + tune.
# 作用：
# 1) 同时修 live JSON 和 switch_back 可能用到的源 JSON，避免一刷新又被覆盖。
# 2) 给 command 顶层和 transform 节点都补 "space": "global"，修 KeyError: 'space'。
# 3) 同时缩放 brow/eye/mouth 的 location，支持 dict frames 和 commands list 两种结构。

import json
import shutil
import sys
from pathlib import Path
from datetime import datetime

BASE = Path(r"D:\ue_proj\ccc\Saved\MetaTeacher")

FILES_TO_PATCH = [
    BASE / "controlrig_transform_probe.json",
    BASE / "controlrig_medtalk_angry_clean_transform.json",
    BASE / "controlrig_medtalk_angry_candidate_from_screenshot_20260622_075219.json",
]

DEFAULT_SPACE = "global"
PRESET = "safe"

PRESETS = {
    "safe": {
        "CTRL_L_brow_down": 0.70,
        "CTRL_R_brow_down": 0.70,
        "CTRL_L_eye_squintInner": 0.32,
        "CTRL_R_eye_squintInner": 0.32,
        "CTRL_L_mouth_pressD": 0.25,
        "CTRL_R_mouth_pressD": 0.25,
        "CTRL_L_mouth_pressU": 0.25,
        "CTRL_R_mouth_pressU": 0.25,
    },
    "mouth_off": {
        "CTRL_L_brow_down": 0.80,
        "CTRL_R_brow_down": 0.80,
        "CTRL_L_eye_squintInner": 0.25,
        "CTRL_R_eye_squintInner": 0.25,
        "CTRL_L_mouth_pressD": 0.00,
        "CTRL_R_mouth_pressD": 0.00,
        "CTRL_L_mouth_pressU": 0.00,
        "CTRL_R_mouth_pressU": 0.00,
    },
    "brow_only": {
        "CTRL_L_brow_down": 0.85,
        "CTRL_R_brow_down": 0.85,
        "CTRL_L_eye_squintInner": 0.00,
        "CTRL_R_eye_squintInner": 0.00,
        "CTRL_L_mouth_pressD": 0.00,
        "CTRL_R_mouth_pressD": 0.00,
        "CTRL_L_mouth_pressU": 0.00,
        "CTRL_R_mouth_pressU": 0.00,
    },
    "stronger_brow": {
        "CTRL_L_brow_down": 1.00,
        "CTRL_R_brow_down": 1.00,
        "CTRL_L_eye_squintInner": 0.18,
        "CTRL_R_eye_squintInner": 0.18,
        "CTRL_L_mouth_pressD": 0.00,
        "CTRL_R_mouth_pressD": 0.00,
        "CTRL_L_mouth_pressU": 0.00,
        "CTRL_R_mouth_pressU": 0.00,
    },
}

CONTROL_KEYS = ("control", "control_name", "ControlName", "name", "Name")


def pick_preset():
    if len(sys.argv) >= 2 and sys.argv[1] in PRESETS:
        return sys.argv[1]
    return PRESET


def get_control_name(d):
    if not isinstance(d, dict):
        return None
    for k in CONTROL_KEYS:
        v = d.get(k)
        if isinstance(v, str) and v.startswith("CTRL_"):
            return v
    return None


def scale_location_list(loc, scale):
    if isinstance(loc, list) and len(loc) >= 3:
        return [float(x) * scale for x in loc]
    return loc


def ensure_space_on_transform_node(d, stats):
    # transform 节点自己有 location/rotation/scale
    if any(k in d for k in ("location", "rotation", "scale")):
        if "location" not in d:
            d["location"] = [0.0, 0.0, 0.0]
            stats["add_location"] = stats.get("add_location", 0) + 1
        if "rotation" not in d:
            d["rotation"] = [0.0, 0.0, 0.0]
            stats["add_rotation"] = stats.get("add_rotation", 0) + 1
        if "scale" not in d:
            d["scale"] = [1.0, 1.0, 1.0]
            stats["add_scale"] = stats.get("add_scale", 0) + 1
        if "space" not in d:
            d["space"] = DEFAULT_SPACE
            stats["add_space_transform"] = stats.get("add_space_transform", 0) + 1


def tune_and_repair(obj, scale_map, stats, parent_key=None):
    if isinstance(obj, dict):
        # 1) 如果当前 dict 是一个 transform 节点，补齐字段。
        ensure_space_on_transform_node(obj, stats)

        # 2) 如果当前 dict 是 command 顶层，通常播放器会 cmd["space"]。
        control_name = get_control_name(obj)
        if control_name or "transform" in obj:
            if "space" not in obj:
                obj["space"] = DEFAULT_SPACE
                stats["add_space_command"] = stats.get("add_space_command", 0) + 1

        # 3) 情况 A：控制器名作为 key，value 是 transform。
        for key, value in list(obj.items()):
            if key in scale_map and isinstance(value, dict):
                ensure_space_on_transform_node(value, stats)
                if "location" in value:
                    value["location"] = scale_location_list(value.get("location"), scale_map[key])
                    stats[f"scale_{key}"] = stats.get(f"scale_{key}", 0) + 1

                # 如果 value 还有 nested transform
                if isinstance(value.get("transform"), dict):
                    t = value["transform"]
                    ensure_space_on_transform_node(t, stats)
                    if "location" in t:
                        t["location"] = scale_location_list(t.get("location"), scale_map[key])
                        stats[f"scale_{key}"] = stats.get(f"scale_{key}", 0) + 1

            tune_and_repair(value, scale_map, stats, key)

        # 4) 情况 B：commands list 里的单条命令，control 名在字段里。
        cn = get_control_name(obj)
        if cn in scale_map:
            # location 在 command 顶层
            if "location" in obj:
                obj["location"] = scale_location_list(obj.get("location"), scale_map[cn])
                stats[f"scale_{cn}"] = stats.get(f"scale_{cn}", 0) + 1

            # location 在 transform 子节点
            if isinstance(obj.get("transform"), dict):
                t = obj["transform"]
                ensure_space_on_transform_node(t, stats)
                if "space" not in t:
                    t["space"] = DEFAULT_SPACE
                    stats["add_space_transform"] = stats.get("add_space_transform", 0) + 1
                if "location" in t:
                    t["location"] = scale_location_list(t.get("location"), scale_map[cn])
                    stats[f"scale_{cn}"] = stats.get(f"scale_{cn}", 0) + 1

    elif isinstance(obj, list):
        for item in obj:
            tune_and_repair(item, scale_map, stats, parent_key)


def count_missing_space(obj, result):
    if isinstance(obj, dict):
        # 可能被播放器当成 command 或 transform 的对象
        if any(k in obj for k in ("location", "rotation", "scale", "transform")) or get_control_name(obj):
            if "space" not in obj:
                result["missing_space_like_node"] = result.get("missing_space_like_node", 0) + 1
        for v in obj.values():
            count_missing_space(v, result)
    elif isinstance(obj, list):
        for item in obj:
            count_missing_space(item, result)


def patch_one(path, scale_map, preset_name):
    if not path.exists():
        print(f"[SKIP] 不存在: {path}")
        return

    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    backup = path.with_name(path.stem + f".before_v3_{preset_name}_{ts}" + path.suffix)
    shutil.copy2(path, backup)

    text = path.read_text(encoding="utf-8-sig")
    data = json.loads(text)

    stats = {}
    tune_and_repair(data, scale_map, stats)

    missing = {}
    count_missing_space(data, missing)

    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")

    print()
    print(f"[OK] patched: {path}")
    print(f"     backup : {backup}")
    print(f"     stats  : {stats}")
    print(f"     missing: {missing}")


def main():
    preset_name = pick_preset()
    scale_map = PRESETS[preset_name]

    print(f"[INFO] preset={preset_name}, space={DEFAULT_SPACE}")
    print("[INFO] scale map:")
    for k, v in scale_map.items():
        print(f"  {k}: x{v}")

    for p in FILES_TO_PATCH:
        patch_one(p, scale_map, preset_name)

    print()
    print("========== DONE V3 ==========")
    print("下一步：UE 里 Stop，再 Play。")
    print("如果还报 KeyError: 'space'，说明播放器读的是另一个 JSON；把最新红字第一段发我。")


if __name__ == "__main__":
    main()
