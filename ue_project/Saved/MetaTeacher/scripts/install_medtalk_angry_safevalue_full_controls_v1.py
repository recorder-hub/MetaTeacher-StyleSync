# -*- coding: utf-8 -*-
# install_medtalk_angry_safevalue_full_controls_v1.py
#
# 作用：
# 在已经成功的 SafeValue brow 路线基础上，把剩余可用表情控制也加入。
#
# 当前版本：
# - 继续使用 MEDTalk angry 174D txt
# - 继续使用 smooth v2 的稳定强度曲线，避免眉毛/嘴部一抖一抖
# - 保留已验证有效的 brow_down / brow_lateral
# - 新增 brow_raise / eye_squint / eyelid / cheek / nose / mouth_press / mouth_corner 等候选控制
# - 不写 CTRL_C_jaw / tongue / teeth，避免直接把嘴打歪
# - 为了让 mouth/lip 控件真的生效，本脚本会把 SafeValue Actor 的 bBlockMouthAndJawControls 设为 False
#
# UE Output Log 执行：
# exec(open(r"D:\ue_proj\ccc\Saved\MetaTeacher\scripts\install_medtalk_angry_safevalue_full_controls_v1.py", encoding="utf-8").read())
#
# 执行完成后：
# Stop -> Play
#
# 若嘴/眼过强，先运行 restore_medtalk_angry_smooth_v2.py 恢复上一个稳定版。

import json
import math
import shutil
from pathlib import Path
from datetime import datetime

import unreal


UE_DIR = Path(r"D:\ue_proj\ccc\Saved\MetaTeacher")
SCRIPT_DIR = UE_DIR / "scripts"

MEDTALK_TXT = SCRIPT_DIR / "medtalk_angry_gd01_001_006.txt"

LIVE_JSON = UE_DIR / "safe_controlrig_value_overlay_plan.json"
FULL_JSON = UE_DIR / "medtalk_angry_safevalue_full_controls_v1.json"
JSON_PATH_UE = r"D:/ue_proj/ccc/Saved/MetaTeacher/safe_controlrig_value_overlay_plan.json"

SAFE_VALUE_CLASS = "/Script/ccc.MetaTeacherSafeControlRigValueOverlayPlayer"

FPS = 60.0

# ============================================================
# 1. 当前已验证成功的核心眉毛映射，不动它
# ============================================================
CORE_BROW = {
    "CTRL_L_brow_down":      ("vector2d", 0.0, 18.0),
    "CTRL_L_brow_lateral":   ("vector2d", 8.0, 0.0),
    "CTRL_R_brow_down":      ("vector2d", 0.0, 35.0),
    "CTRL_R_brow_lateral":   ("vector2d", -22.0, 0.0),
}

# ============================================================
# 2. 新增控制：先用保守 scale，不走 raw full 暴力映射
#    注意：某些 control 名如果当前 MetaHuman rig 里不存在，会自然无效。
# ============================================================

# 眉毛补充：让 angry 更像“压眉 + 紧张”，但不大幅抬眉。
EXTRA_BROW = {
    "CTRL_L_brow_raiseIn":   ("vector2d", 0.0, -3.0),
    "CTRL_R_brow_raiseIn":   ("vector2d", 0.0, -4.0),
    "CTRL_L_brow_raiseOut":  ("vector2d", 0.0, -1.5),
    "CTRL_R_brow_raiseOut":  ("vector2d", 0.0, -2.0),
}

# 眼部：增加一点眯眼/眼睑压迫。非常容易过强，所以默认很小。
EYE_CONTROLS = {
    "CTRL_L_eye_squintInner":    ("vector2d", 0.0, 3.5),
    "CTRL_R_eye_squintInner":    ("vector2d", 0.0, 5.0),
    "CTRL_L_eye_squintOuter":    ("vector2d", 0.0, 1.5),
    "CTRL_R_eye_squintOuter":    ("vector2d", 0.0, 2.0),
    "CTRL_L_eye_wide":           ("vector2d", 0.0, -1.2),
    "CTRL_R_eye_wide":           ("vector2d", 0.0, -1.6),
    "CTRL_L_eye_blink":          ("vector2d", 0.0, 0.8),
    "CTRL_R_eye_blink":          ("vector2d", 0.0, 0.8),
    "CTRL_L_eye_lowerLidRaise":  ("vector2d", 0.0, 1.0),
    "CTRL_R_eye_lowerLidRaise":  ("vector2d", 0.0, 1.2),
    "CTRL_L_eye_upperLidPress":  ("vector2d", 0.0, 0.8),
    "CTRL_R_eye_upperLidPress":  ("vector2d", 0.0, 1.0),
}

# 面颊/鼻翼：加强 angry 的面部紧绷感。
CHEEK_NOSE_CONTROLS = {
    "CTRL_L_cheek_raise":              ("vector2d", 0.0, 1.5),
    "CTRL_R_cheek_raise":              ("vector2d", 0.0, 2.0),
    "CTRL_L_cheek_squint":             ("vector2d", 0.0, 1.3),
    "CTRL_R_cheek_squint":             ("vector2d", 0.0, 1.6),
    "CTRL_L_nose_wrinkleUpper":        ("vector2d", 0.0, 1.2),
    "CTRL_R_nose_wrinkleUpper":        ("vector2d", 0.0, 1.2),
    "CTRL_L_nose_nasolabialDeepen":    ("vector2d", 0.0, 1.3),
    "CTRL_R_nose_nasolabialDeepen":    ("vector2d", 0.0, 1.3),
}

# 嘴部：只做“压紧/收紧/下压”的小幅 angry 辅助。
# 这里不写 jaw，避免和 A2F 的口型抢下巴。
MOUTH_CONTROLS = {
    "CTRL_L_mouth_pressU":             ("vector2d", 0.0, 2.2),
    "CTRL_R_mouth_pressU":             ("vector2d", 0.0, 2.2),
    "CTRL_L_mouth_pressD":             ("vector2d", 0.0, 2.4),
    "CTRL_R_mouth_pressD":             ("vector2d", 0.0, 2.4),

    "CTRL_L_mouth_cornerDepress":      ("vector2d", 0.0, 1.6),
    "CTRL_R_mouth_cornerDepress":      ("vector2d", 0.0, 1.6),
    "CTRL_L_mouth_cornerPull":         ("vector2d", 0.0, -1.0),
    "CTRL_R_mouth_cornerPull":         ("vector2d", 0.0, -1.0),

    "CTRL_L_mouth_dimple":             ("vector2d", 0.0, 0.9),
    "CTRL_R_mouth_dimple":             ("vector2d", 0.0, 0.9),
    "CTRL_L_mouth_stretch":            ("vector2d", -0.9, 0.0),
    "CTRL_R_mouth_stretch":            ("vector2d", 0.9, 0.0),

    "CTRL_L_mouth_sharpCornerPull":    ("vector2d", 0.0, -0.6),
    "CTRL_R_mouth_sharpCornerPull":    ("vector2d", 0.0, -0.6),
}

# 中央嘴部候选。部分 MetaHuman rig 可能不存在；不存在就无效。
CENTER_MOUTH_FLOATS = {
    "CTRL_C_mouth_close":      ("float", 1.1),
    "CTRL_C_mouth_pucker":     ("float", 0.5),
    "CTRL_C_mouth_funnel":     ("float", 0.4),
    "CTRL_C_mouth_purse":      ("float", 0.4),
}

# 不写 jaw / teeth / tongue。
BLOCKED_NAMES = [
    "CTRL_C_jaw",
    "CTRL_L_jaw",
    "CTRL_R_jaw",
    "CTRL_C_tongue",
    "CTRL_L_tongue",
    "CTRL_R_tongue",
    "CTRL_C_teeth",
    "CTRL_L_teeth",
    "CTRL_R_teeth",
]

# 组级别强度。想更明显可以只调这些。
CORE_BROW_SCALE = 1.0
EXTRA_BROW_SCALE = 1.0
EYE_SCALE = 1.0
CHEEK_NOSE_SCALE = 1.0
MOUTH_SCALE = 1.0
CENTER_MOUTH_SCALE = 1.0

# 全局 SafeValue actor scale。一般先保持 1.0。
GLOBAL_VALUE_SCALE_ON_ACTOR = 1.0

# 关闭循环，避免接缝跳。
LOOP_PLAYBACK = False

DELETE_ACTOR_KEYWORDS = [
    "MetaTeacherControlRigTransformJsonPlayer",
    "MetaTeacherControlRigValueJsonPlayer",
    "MetaTeacherSafeControlRigOverlayPlayer",
    "MetaTeacherSafeControlRigValueOverlayPlayer",
    "MetaTeacherGazeController",
]

DISABLE_COMPONENT_KEYWORDS = [
    "TeacherBehaviorPlayer",
    "TeacherBehavior",
    "ACEAudioCurveSource",
    "Gaze",
    "Blink",
]


def parse_medtalk_txt(path: Path):
    if not path.exists():
        raise FileNotFoundError(
            "找不到 MEDTalk angry txt：{}\n"
            "请把 medtalk_angry_gd01_001_006.txt 放到 D:\\ue_proj\\ccc\\Saved\\MetaTeacher\\scripts\\".format(path)
        )

    rows = []
    text = path.read_text(encoding="utf-8-sig", errors="ignore")
    for line in text.splitlines():
        line = line.strip()
        if not line:
            continue

        if "," in line:
            parts = [p.strip() for p in line.split(",") if p.strip()]
        else:
            parts = [p.strip() for p in line.split() if p.strip()]

        try:
            vals = [float(x) for x in parts]
        except Exception:
            continue

        if vals:
            rows.append(vals)

    if not rows:
        raise RuntimeError("MEDTalk txt 没解析出数字。")

    dim = len(rows[0])
    rows = [r for r in rows if len(r) == dim]
    return rows, dim


def percentile(values, q):
    xs = sorted(values)
    if not xs:
        return 0.0
    if len(xs) == 1:
        return xs[0]
    pos = (len(xs) - 1) * q / 100.0
    lo = int(math.floor(pos))
    hi = int(math.ceil(pos))
    if lo == hi:
        return xs[lo]
    t = pos - lo
    return xs[lo] * (1.0 - t) + xs[hi] * t


def rolling_median(values, window):
    if window <= 1:
        return list(values)
    n = len(values)
    h = window // 2
    out = []
    for i in range(n):
        part = []
        for j in range(i - h, i + h + 1):
            jj = min(max(j, 0), n - 1)
            part.append(values[jj])
        part.sort()
        out.append(part[len(part)//2])
    return out


def moving_average(values, window):
    if window <= 1:
        return list(values)
    n = len(values)
    h = window // 2
    out = []
    for i in range(n):
        s = 0.0
        c = 0
        for j in range(i - h, i + h + 1):
            jj = min(max(j, 0), n - 1)
            s += values[jj]
            c += 1
        out.append(s / max(c, 1))
    return out


def asymmetric_lowpass(values, attack=0.075, release=0.010):
    if not values:
        return []
    y = values[0]
    out = []
    for x in values:
        a = attack if x > y else release
        y = y + a * (x - y)
        out.append(y)
    return out


def smoothstep(x):
    x = max(0.0, min(1.0, x))
    return x * x * (3.0 - 2.0 * x)


def make_stable_medtalk_curve(rows):
    energy = []
    for r in rows:
        e = math.sqrt(sum(v*v for v in r) / max(len(r), 1))
        energy.append(e)

    p08 = percentile(energy, 8)
    p96 = percentile(energy, 96)
    denom = max(p96 - p08, 1e-8)

    norm = []
    for e in energy:
        x = (e - p08) / denom
        x = max(0.0, min(1.0, x))
        x = x ** 0.75
        norm.append(x)

    x = rolling_median(norm, 9)
    x = moving_average(x, 45)
    x = asymmetric_lowpass(x, attack=0.075, release=0.010)
    x = moving_average(x, 17)

    n = len(x)
    fade_in = max(1, int(0.45 * FPS))
    fade_out = max(1, int(0.55 * FPS))

    curve = []
    for i, xi in enumerate(x):
        # 和 smooth v2 一样：稳定 angry 保持，而不是跟 MEDTalk 每帧乱跳
        e = 0.56 + 0.22 * xi

        fi = smoothstep(i / float(fade_in))
        fo = smoothstep((n - 1 - i) / float(fade_out))
        fade = min(fi, fo)

        e = e * fade
        curve.append(max(0.0, min(1.0, e)))

    curve = moving_average(curve, 9)

    stats = {
        "energy_min": min(energy),
        "energy_max": max(energy),
        "energy_p08": p08,
        "energy_p96": p96,
        "curve_min": min(curve),
        "curve_max": max(curve),
        "curve_mean": sum(curve) / max(len(curve), 1),
    }
    return curve, stats


def add_vector2d(controls, name, x, y):
    if name in BLOCKED_NAMES:
        return
    controls[name] = {
        "type": "vector2d",
        "value2d": [float(x), float(y)]
    }


def add_float(controls, name, v):
    if name in BLOCKED_NAMES:
        return
    controls[name] = {
        "type": "float",
        "value": float(v)
    }


def add_group(controls, group, e, group_scale):
    for name, spec in group.items():
        if spec[0] == "vector2d":
            _, x, y = spec
            add_vector2d(controls, name, x * e * group_scale, y * e * group_scale)
        else:
            _, v = spec
            add_float(controls, name, v * e * group_scale)


def make_frame_controls(e):
    controls = {}

    add_group(controls, CORE_BROW, e, CORE_BROW_SCALE)
    add_group(controls, EXTRA_BROW, e, EXTRA_BROW_SCALE)
    add_group(controls, EYE_CONTROLS, e, EYE_SCALE)
    add_group(controls, CHEEK_NOSE_CONTROLS, e, CHEEK_NOSE_SCALE)
    add_group(controls, MOUTH_CONTROLS, e, MOUTH_SCALE)
    add_group(controls, CENTER_MOUTH_FLOATS, e, CENTER_MOUTH_SCALE)

    return controls


def write_json(rows, dim):
    curve, stats = make_stable_medtalk_curve(rows)

    frames = []
    for i, e in enumerate(curve):
        t = i / FPS
        frames.append({
            "time": round(t, 6),
            "controls": make_frame_controls(e)
        })

    all_control_names = list(make_frame_controls(1.0).keys())

    data = {
        "version": 130,
        "mode": "medtalk_angry_safevalue_full_controls_v1",
        "fps": FPS,
        "duration": round(len(frames) / FPS, 6),
        "style": "medtalk_angry_full_controls_v1",
        "source": {
            "medtalk_txt": str(MEDTALK_TXT),
            "shape": [len(rows), dim],
            "curve_method": "smooth_v2 stable envelope, then expanded calibrated controls",
            "stats": stats,
        },
        "control_count": len(all_control_names),
        "controls": all_control_names,
        "groups": {
            "core_brow": list(CORE_BROW.keys()),
            "extra_brow": list(EXTRA_BROW.keys()),
            "eye": list(EYE_CONTROLS.keys()),
            "cheek_nose": list(CHEEK_NOSE_CONTROLS.keys()),
            "mouth": list(MOUTH_CONTROLS.keys()),
            "center_mouth_float": list(CENTER_MOUTH_FLOATS.keys()),
        },
        "blocked_controls": BLOCKED_NAMES,
        "loop": LOOP_PLAYBACK,
        "note": "Full controls v1. Conservative full-face candidate. Jaw/tongue/teeth are still blocked. Mouth/lip helper controls are enabled with small values.",
        "frames": frames,
    }

    if LIVE_JSON.exists():
        ts = datetime.now().strftime("%Y%m%d_%H%M%S")
        backup = UE_DIR / ("safe_controlrig_value_overlay_plan.before_full_controls_v1_%s.json" % ts)
        shutil.copy2(LIVE_JSON, backup)
        print("[OK] backup old live plan:", backup)

    FULL_JSON.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    LIVE_JSON.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")

    print("[OK] wrote full controls JSON:", FULL_JSON)
    print("[OK] copied to live JSON:", LIVE_JSON)
    print("[OK] shape:", [len(rows), dim])
    print("[OK] frames:", len(frames), "duration:", data["duration"])
    print("[OK] control_count:", len(all_control_names))
    print("[OK] curve stats:", stats)


def cleanup_old_actors():
    deleted = []
    for actor in unreal.EditorLevelLibrary.get_all_level_actors():
        text = "{} {} {}".format(actor.get_name(), actor.get_actor_label(), actor.get_class().get_name())
        if any(k in text for k in DELETE_ACTOR_KEYWORDS):
            deleted.append(text)
            unreal.EditorLevelLibrary.destroy_actor(actor)

    print("[OK] deleted old face driver actors:")
    if deleted:
        for x in deleted:
            print("  ", x)
    else:
        print("   <none>")


def disable_teacher_components():
    disabled = []
    for actor in unreal.EditorLevelLibrary.get_all_level_actors():
        actor_text = "{} {} {}".format(actor.get_name(), actor.get_actor_label(), actor.get_class().get_name())
        if "BP_teacher" not in actor_text:
            continue

        for comp in actor.get_components_by_class(unreal.ActorComponent):
            ctext = "{} {}".format(comp.get_name(), comp.get_class().get_name())
            if not any(k in ctext for k in DISABLE_COMPONENT_KEYWORDS):
                continue

            try:
                comp.deactivate()
            except Exception:
                pass
            try:
                comp.set_component_tick_enabled(False)
            except Exception:
                pass
            try:
                comp.set_editor_property("auto_activate", False)
            except Exception:
                pass

            for prop_name in [
                "bAutoLoadDefaultPlanOnBeginPlay",
                "bAutoReloadAndPlayOnPlanFileChange",
                "bDriveFaceAnimInstanceVariables",
                "bShowDebugMessages",
            ]:
                try:
                    if comp.has_editor_property(prop_name):
                        comp.set_editor_property(prop_name, False)
                except Exception:
                    pass

            disabled.append("{}.{}".format(actor.get_actor_label(), ctext))

    print("[OK] disabled possible old components:")
    if disabled:
        for x in disabled:
            print("  ", x)
    else:
        print("   <none>")


def spawn_safevalue_player():
    cls = unreal.load_class(None, SAFE_VALUE_CLASS)
    if not cls:
        raise RuntimeError("找不到 SafeValue C++ 类，请确认已经完整 Build。")

    actor = unreal.EditorLevelLibrary.spawn_actor_from_class(
        cls,
        unreal.Vector(0, 0, 0),
        unreal.Rotator(0, 0, 0)
    )
    actor.set_actor_label("MetaTeacherSafeControlRigValueOverlayPlayer_MEDTALK_ANGRY_FULL_CONTROLS_V1")

    actor.set_editor_property("JsonPath", JSON_PATH_UE)
    actor.set_editor_property("TargetActorNameContains", "BP_teacher")
    actor.set_editor_property("ControlRigComponentName", "FaceRuntimeControlRig")
    actor.set_editor_property("bAutoLoadAndPlayOnBeginPlay", True)
    actor.set_editor_property("bLoop", LOOP_PLAYBACK)

    # 关键：全控件版需要嘴部辅助控制，所以这里关闭 block。
    # 但我们没有写 jaw/tongue/teeth。
    actor.set_editor_property("bBlockMouthAndJawControls", False)

    actor.set_editor_property("GlobalValueScale", GLOBAL_VALUE_SCALE_ON_ACTOR)
    actor.set_editor_property("bShowDebugMessages", True)

    print("[OK] spawned full controls SafeValue player")
    print("[OK] bLoop =", LOOP_PLAYBACK)
    print("[OK] bBlockMouthAndJawControls = False")
    print("[OK] GlobalValueScale =", GLOBAL_VALUE_SCALE_ON_ACTOR)


def main():
    rows, dim = parse_medtalk_txt(MEDTALK_TXT)
    write_json(rows, dim)
    cleanup_old_actors()
    disable_teacher_components()
    spawn_safevalue_player()
    unreal.EditorLoadingAndSavingUtils.save_dirty_packages(True, True)

    print("========== MEDTALK ANGRY FULL CONTROLS V1 READY ==========")
    print("现在 Stop -> Play。")
    print("如果嘴部怪，先运行 restore_medtalk_angry_smooth_v2.py。")
    print("如果整体弱，选中 FULL_CONTROLS_V1，把 GlobalValueScale 改成 1.2。")


main()
