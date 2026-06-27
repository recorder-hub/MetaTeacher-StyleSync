# -*- coding: utf-8 -*-
# install_medtalk_angry_safevalue.py
#
# 作用：
# 把 MEDTalk angry 174D txt 接入当前已经验证成功的 SafeValue 眉毛 ControlRig 路线。
#
# UE Output Log 执行：
# exec(open(r"D:\ue_proj\ccc\Saved\MetaTeacher\scripts\install_medtalk_angry_safevalue.py", encoding="utf-8").read())
#
# 执行完成后：
# Stop -> Play
#
# 当前策略：
# MEDTalk 174D txt -> angry 强度曲线 e(t) -> 已验证眉毛映射
#
# 已验证眉毛映射：
# CTRL_L_brow_down      Y = 18.0 * e
# CTRL_L_brow_lateral   X = 8.0  * e
# CTRL_R_brow_down      Y = 35.0 * e
# CTRL_R_brow_lateral   X = -22.0 * e
#
# 不写 jaw / mouth / lip / teeth / tongue / eye_squint
# 口型继续交给 A2F。

import json
import math
import shutil
from pathlib import Path
from datetime import datetime

import unreal


UE_DIR = Path(r"D:\ue_proj\ccc\Saved\MetaTeacher")
SCRIPT_DIR = UE_DIR / "scripts"

MEDTALK_TXT = SCRIPT_DIR / "medtalk_angry_gd01_001_006.txt"

JSON_PATH_WIN = UE_DIR / "safe_controlrig_value_overlay_plan.json"
JSON_PATH_UE = r"D:/ue_proj/ccc/Saved/MetaTeacher/safe_controlrig_value_overlay_plan.json"

SAFE_VALUE_CLASS = "/Script/ccc.MetaTeacherSafeControlRigValueOverlayPlayer"

FPS = 60.0

# 这是当前已验证成功的第一版 eyebrow angry 映射。
LEFT_BROW_DOWN_Y = 18.0
LEFT_BROW_LATERAL_X = 8.0
RIGHT_BROW_DOWN_Y = 35.0
RIGHT_BROW_LATERAL_X = -22.0

# MEDTalk 曲线处理参数。
# GAMMA 小于 1 会增强中等强度，避免表情太弱。
GAMMA = 0.72
SMOOTH_WINDOW = 9
FADE_FRAMES = 8

# 最终整体强度。先用 1.0。觉得弱就在 UE Details 里改 SafeValue Actor 的 GlobalValueScale。
GLOBAL_VALUE_SCALE_ON_ACTOR = 1.0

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


def _parse_medtalk_txt(path: Path):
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
        raise RuntimeError("MEDTalk txt 没解析出任何数字。")

    dim = len(rows[0])
    good = [r for r in rows if len(r) == dim]

    if len(good) < len(rows):
        print("[WARN] 有部分行维度不一致，已跳过。rows={} good={}".format(len(rows), len(good)))

    if dim < 10:
        raise RuntimeError("MEDTalk txt 维度异常：{}。预期是 174D 左右。".format(dim))

    return good, dim


def _moving_average(values, window):
    if window <= 1:
        return list(values)

    half = window // 2
    out = []
    n = len(values)
    for i in range(n):
        s = 0.0
        c = 0
        for j in range(i - half, i + half + 1):
            jj = min(max(j, 0), n - 1)
            s += values[jj]
            c += 1
        out.append(s / max(c, 1))
    return out


def _percentile(values, q):
    xs = sorted(values)
    if not xs:
        return 0.0
    if len(xs) == 1:
        return xs[0]

    pos = (len(xs) - 1) * (q / 100.0)
    lo = int(math.floor(pos))
    hi = int(math.ceil(pos))
    if lo == hi:
        return xs[lo]
    t = pos - lo
    return xs[lo] * (1.0 - t) + xs[hi] * t


def _make_angry_curve(rows):
    # 用 MEDTalk 174D 的全局能量生成 angry 强度曲线。
    # 这里不是随便 envelope，而是直接从每帧 174D 数值的 RMS 能量提取。
    energy = []
    for r in rows:
        e = math.sqrt(sum(v * v for v in r) / max(len(r), 1))
        energy.append(e)

    # 先平滑，避免模型帧抖动。
    energy = _moving_average(energy, SMOOTH_WINDOW)

    # 去基线 + robust 归一化。
    lo = _percentile(energy, 8)
    hi = _percentile(energy, 96)
    denom = max(hi - lo, 1e-8)

    curve = []
    for e in energy:
        x = (e - lo) / denom
        x = max(0.0, min(1.0, x))
        x = x ** GAMMA
        curve.append(x)

    # 首尾淡入淡出，防止一开始突然皱眉。
    n = len(curve)
    fade = min(FADE_FRAMES, max(1, n // 6))
    for i in range(n):
        if i < fade:
            curve[i] *= i / float(fade)
        if i > n - fade - 1:
            curve[i] *= max(0.0, (n - 1 - i) / float(fade))

    # 再平滑一次。
    curve = _moving_average(curve, 5)

    # 限制范围。
    curve = [max(0.0, min(1.0, x)) for x in curve]

    return curve, {
        "energy_min": min(energy),
        "energy_max": max(energy),
        "energy_p08": lo,
        "energy_p96": hi,
        "curve_min": min(curve),
        "curve_max": max(curve),
        "curve_mean": sum(curve) / max(len(curve), 1),
    }


def _write_safevalue_json(rows, dim):
    curve, stats = _make_angry_curve(rows)

    frames = []
    for i, e in enumerate(curve):
        t = i / FPS

        frames.append({
            "time": round(t, 6),
            "controls": {
                "CTRL_L_brow_down": {
                    "type": "vector2d",
                    "value2d": [0.0, LEFT_BROW_DOWN_Y * e]
                },
                "CTRL_L_brow_lateral": {
                    "type": "vector2d",
                    "value2d": [LEFT_BROW_LATERAL_X * e, 0.0]
                },
                "CTRL_R_brow_down": {
                    "type": "vector2d",
                    "value2d": [0.0, RIGHT_BROW_DOWN_Y * e]
                },
                "CTRL_R_brow_lateral": {
                    "type": "vector2d",
                    "value2d": [RIGHT_BROW_LATERAL_X * e, 0.0]
                },
            }
        })

    data = {
        "version": 110,
        "mode": "medtalk_angry_to_safevalue_brow_controlrig",
        "fps": FPS,
        "duration": round(len(frames) / FPS, 6),
        "style": "medtalk_angry_safevalue_v1",
        "source": {
            "medtalk_txt": str(MEDTALK_TXT),
            "shape": [len(rows), dim],
            "curve_method": "rms_energy_from_174d -> baseline_remove -> robust_normalize -> gamma -> smooth",
            "stats": stats,
        },
        "mapping": {
            "CTRL_L_brow_down": {"type": "vector2d", "formula": "Y = 18.0 * e"},
            "CTRL_L_brow_lateral": {"type": "vector2d", "formula": "X = 8.0 * e"},
            "CTRL_R_brow_down": {"type": "vector2d", "formula": "Y = 35.0 * e"},
            "CTRL_R_brow_lateral": {"type": "vector2d", "formula": "X = -22.0 * e"},
        },
        "blocked_controls": [
            "jaw",
            "mouth",
            "lip",
            "teeth",
            "tongue",
            "eye_squint"
        ],
        "note": "MEDTalk angry 174D txt has been converted to the verified SafeValue eyebrow ControlRig route. A2F keeps mouth/jaw/lips.",
        "frames": frames
    }

    UE_DIR.mkdir(parents=True, exist_ok=True)

    if JSON_PATH_WIN.exists():
        ts = datetime.now().strftime("%Y%m%d_%H%M%S")
        backup = UE_DIR / ("safe_controlrig_value_overlay_plan.before_medtalk_angry_%s.json" % ts)
        shutil.copy2(JSON_PATH_WIN, backup)
        print("[OK] backup old plan:", backup)

    JSON_PATH_WIN.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    print("[OK] wrote MEDTalk angry SafeValue JSON:", JSON_PATH_WIN)
    print("[OK] medtalk shape:", [len(rows), dim])
    print("[OK] frames:", len(frames), "duration:", data["duration"], "fps:", FPS)
    print("[OK] curve stats:", stats)


def _cleanup_old_actors():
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


def _disable_teacher_components():
    disabled = []
    for actor in unreal.EditorLevelLibrary.get_all_level_actors():
        actor_text = "{} {} {}".format(actor.get_name(), actor.get_actor_label(), actor.get_class().get_name())
        if "BP_teacher" not in actor_text:
            continue

        comps = actor.get_components_by_class(unreal.ActorComponent)
        for comp in comps:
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


def _spawn_safevalue_player():
    cls = unreal.load_class(None, SAFE_VALUE_CLASS)
    if not cls:
        raise RuntimeError(
            "找不到 C++ 类 {}。说明 MetaTeacherSafeControlRigValueOverlayPlayer 还没编译进 UE。".format(SAFE_VALUE_CLASS)
        )

    actor = unreal.EditorLevelLibrary.spawn_actor_from_class(
        cls,
        unreal.Vector(0, 0, 0),
        unreal.Rotator(0, 0, 0)
    )
    actor.set_actor_label("MetaTeacherSafeControlRigValueOverlayPlayer_MEDTALK_ANGRY")

    actor.set_editor_property("JsonPath", JSON_PATH_UE)
    actor.set_editor_property("TargetActorNameContains", "BP_teacher")
    actor.set_editor_property("ControlRigComponentName", "FaceRuntimeControlRig")
    actor.set_editor_property("bAutoLoadAndPlayOnBeginPlay", True)
    actor.set_editor_property("bLoop", True)
    actor.set_editor_property("bBlockMouthAndJawControls", True)
    actor.set_editor_property("GlobalValueScale", GLOBAL_VALUE_SCALE_ON_ACTOR)
    actor.set_editor_property("bShowDebugMessages", True)

    print("[OK] spawned MEDTalk angry SafeValue player")
    print("[OK] JsonPath =", JSON_PATH_UE)
    print("[OK] GlobalValueScale =", GLOBAL_VALUE_SCALE_ON_ACTOR)


def main():
    rows, dim = _parse_medtalk_txt(MEDTALK_TXT)
    _write_safevalue_json(rows, dim)
    _cleanup_old_actors()
    _disable_teacher_components()
    _spawn_safevalue_player()
    unreal.EditorLoadingAndSavingUtils.save_dirty_packages(True, True)

    print("========== MEDTALK ANGRY SAFEVALUE READY ==========")
    print("现在 Stop -> Play。")
    print("左上应看到 SafeValue: Loaded safe VALUE overlay JSON。")
    print("如果效果弱，选中 MetaTeacherSafeControlRigValueOverlayPlayer_MEDTALK_ANGRY，把 GlobalValueScale 改成 1.5 或 2.0。")


main()
