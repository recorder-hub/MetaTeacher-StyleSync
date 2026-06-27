# -*- coding: utf-8 -*-
# install_medtalk_angry_safevalue_smooth_v2.py
#
# 作用：
# 用 MEDTalk angry txt 接入 SafeValue 眉毛 ControlRig，但不直接使用原始逐帧能量。
# 本版会做强平滑、慢释放、稳定保持，并关闭 loop，避免眉毛一抖一抖。
#
# UE Output Log 执行：
# exec(open(r"D:\ue_proj\ccc\Saved\MetaTeacher\scripts\install_medtalk_angry_safevalue_smooth_v2.py", encoding="utf-8").read())
#
# 执行完成后：
# Stop -> Play
#
# 特点：
# - 读取 MEDTalk angry 174D txt
# - 从 174D 提取宏观 angry 强度
# - 强平滑，不保留帧级 jitter
# - bLoop = False，避免循环接缝导致眉毛反复跳
# - 只写眉毛 SafeValue
# - 不写 jaw / mouth / lip / teeth / tongue / eye_squint
# - A2F 继续管口型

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
SMOOTH_JSON = UE_DIR / "medtalk_angry_safevalue_smooth_v2.json"
JSON_PATH_UE = r"D:/ue_proj/ccc/Saved/MetaTeacher/safe_controlrig_value_overlay_plan.json"

SAFE_VALUE_CLASS = "/Script/ccc.MetaTeacherSafeControlRigValueOverlayPlayer"

FPS = 60.0

# 当前已验证成功的眉毛映射。
# 先不要乱改符号，右眉加强版已经确认有效。
LEFT_BROW_DOWN_Y = 18.0
LEFT_BROW_LATERAL_X = 8.0
RIGHT_BROW_DOWN_Y = 35.0
RIGHT_BROW_LATERAL_X = -22.0

# 平滑参数：窗口越大越稳。
ROLLING_MEDIAN_WINDOW = 9
HEAVY_AVG_WINDOW = 45
FINAL_AVG_WINDOW = 17

# 非对称滤波：上升稍快，下降很慢，避免眉毛跟着能量抖。
ATTACK = 0.075
RELEASE = 0.010

# 表情强度范围。高一点才有 angry，但不要跳。
BASE_STRENGTH = 0.56
DYNAMIC_STRENGTH = 0.22

# 首尾缓入缓出，防止突然开始/结束。
FADE_IN_SECONDS = 0.45
FADE_OUT_SECONDS = 0.55

# 关闭循环。否则 3.9s 接缝会看起来像眉毛反复抖一下。
LOOP_PLAYBACK = False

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

    if dim < 100:
        print("[WARN] MEDTalk 维度看起来不是 174D，当前 dim =", dim)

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


def asymmetric_lowpass(values, attack, release):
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
    # 1. 174D RMS 能量，只作为宏观 angry 强度来源，不直接驱动眉毛。
    energy = []
    for r in rows:
        e = math.sqrt(sum(v*v for v in r) / max(len(r), 1))
        energy.append(e)

    # 2. robust 归一化，避免极端帧影响整体。
    p08 = percentile(energy, 8)
    p96 = percentile(energy, 96)
    denom = max(p96 - p08, 1e-8)

    norm = []
    for e in energy:
        x = (e - p08) / denom
        x = max(0.0, min(1.0, x))
        # 稍微增强中等强度，但后面会强平滑。
        x = x ** 0.75
        norm.append(x)

    # 3. 去帧级抖动。
    x = rolling_median(norm, ROLLING_MEDIAN_WINDOW)
    x = moving_average(x, HEAVY_AVG_WINDOW)
    x = asymmetric_lowpass(x, ATTACK, RELEASE)
    x = moving_average(x, FINAL_AVG_WINDOW)

    # 4. 转成稳定的 angry 保持曲线。
    #    不是每帧跟着能量跳，而是维持一个稳定皱眉强度。
    n = len(x)
    fade_in = max(1, int(FADE_IN_SECONDS * FPS))
    fade_out = max(1, int(FADE_OUT_SECONDS * FPS))

    curve = []
    for i, xi in enumerate(x):
        # 先压动态范围，避免眉毛跟着 MEDTalk 每帧抖。
        e = BASE_STRENGTH + DYNAMIC_STRENGTH * xi

        fi = smoothstep(i / float(fade_in))
        fo = smoothstep((n - 1 - i) / float(fade_out))
        fade = min(fi, fo)

        e = e * fade
        e = max(0.0, min(1.0, e))
        curve.append(e)

    curve = moving_average(curve, 9)

    stats = {
        "energy_min": min(energy),
        "energy_max": max(energy),
        "energy_p08": p08,
        "energy_p96": p96,
        "norm_min": min(norm),
        "norm_max": max(norm),
        "smooth_min": min(x),
        "smooth_max": max(x),
        "curve_min": min(curve),
        "curve_max": max(curve),
        "curve_mean": sum(curve) / max(len(curve), 1),
    }
    return curve, stats


def write_json(rows, dim):
    curve, stats = make_stable_medtalk_curve(rows)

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
        "version": 120,
        "mode": "medtalk_angry_safevalue_smooth_no_jitter_v2",
        "fps": FPS,
        "duration": round(len(frames) / FPS, 6),
        "style": "medtalk_angry_smooth_v2",
        "source": {
            "medtalk_txt": str(MEDTALK_TXT),
            "shape": [len(rows), dim],
            "curve_method": "174D RMS -> robust normalize -> median -> heavy moving average -> asymmetric lowpass -> stable envelope",
            "stats": stats,
        },
        "mapping": {
            "CTRL_L_brow_down": {"type": "vector2d", "formula": "Y = 18.0 * e"},
            "CTRL_L_brow_lateral": {"type": "vector2d", "formula": "X = 8.0 * e"},
            "CTRL_R_brow_down": {"type": "vector2d", "formula": "Y = 35.0 * e"},
            "CTRL_R_brow_lateral": {"type": "vector2d", "formula": "X = -22.0 * e"},
        },
        "blocked_controls": ["jaw", "mouth", "lip", "teeth", "tongue", "eye_squint"],
        "loop": LOOP_PLAYBACK,
        "note": "Smooth v2. This version removes frame-level MEDTalk jitter and disables loop playback to avoid eyebrow twitch.",
        "frames": frames,
    }

    if LIVE_JSON.exists():
        ts = datetime.now().strftime("%Y%m%d_%H%M%S")
        backup = UE_DIR / ("safe_controlrig_value_overlay_plan.before_smooth_v2_%s.json" % ts)
        shutil.copy2(LIVE_JSON, backup)
        print("[OK] backup old live plan:", backup)

    SMOOTH_JSON.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    LIVE_JSON.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")

    print("[OK] wrote smooth v2 JSON:", SMOOTH_JSON)
    print("[OK] copied to live JSON:", LIVE_JSON)
    print("[OK] shape:", [len(rows), dim])
    print("[OK] frames:", len(frames), "duration:", data["duration"])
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
    actor.set_actor_label("MetaTeacherSafeControlRigValueOverlayPlayer_MEDTALK_ANGRY_SMOOTH_V2")

    actor.set_editor_property("JsonPath", JSON_PATH_UE)
    actor.set_editor_property("TargetActorNameContains", "BP_teacher")
    actor.set_editor_property("ControlRigComponentName", "FaceRuntimeControlRig")
    actor.set_editor_property("bAutoLoadAndPlayOnBeginPlay", True)
    actor.set_editor_property("bLoop", LOOP_PLAYBACK)
    actor.set_editor_property("bBlockMouthAndJawControls", True)
    actor.set_editor_property("GlobalValueScale", GLOBAL_VALUE_SCALE_ON_ACTOR)
    actor.set_editor_property("bShowDebugMessages", True)

    print("[OK] spawned smooth v2 SafeValue player")
    print("[OK] bLoop =", LOOP_PLAYBACK)
    print("[OK] GlobalValueScale =", GLOBAL_VALUE_SCALE_ON_ACTOR)


def main():
    rows, dim = parse_medtalk_txt(MEDTALK_TXT)
    write_json(rows, dim)
    cleanup_old_actors()
    disable_teacher_components()
    spawn_safevalue_player()
    unreal.EditorLoadingAndSavingUtils.save_dirty_packages(True, True)

    print("========== MEDTALK ANGRY SMOOTH V2 READY ==========")
    print("现在 Stop -> Play。")
    print("这版是 no-jitter / no-loop。")
    print("如果觉得不够狠，选中 MEDTALK_ANGRY_SMOOTH_V2，把 GlobalValueScale 改成 1.2 或 1.5。")


main()
