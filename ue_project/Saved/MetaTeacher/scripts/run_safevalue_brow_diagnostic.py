# -*- coding: utf-8 -*-
# run_safevalue_brow_diagnostic.py
#
# 这是完整诊断脚本：
# 1. 删除旧 Transform / Value / SafeOverlay / SafeValue / Gaze 播放器 Actor
# 2. 禁用 BP_teacher_1 上的 TeacherBehaviorPlayer / ACEAudioCurveSource 等旧驱动
# 3. 直接生成一个强度很大的 SafeValue JSON
# 4. 只生成一个 SafeValue 播放器
#
# UE Output Log 执行：
# exec(open(r"D:\ue_proj\ccc\Saved\MetaTeacher\scripts\run_safevalue_brow_diagnostic.py", encoding="utf-8").read())
#
# 然后 Stop -> Play。
#
# 观察：
# 0.5s 左眉测试
# 1.5s 右眉测试
# 2.5s 左 lateral 测试
# 3.5s 右 lateral 测试
# 4.5s 双眉一起测试
#
# 如果这版仍然完全没表情：
# 说明 CTRL_L_brow_down / CTRL_R_brow_down / brow_lateral 不是 Vector2D 控件，或者 SetControlVector2D 对它们无效。
#
# 如果有明显变化：
# 说明 SafeValue 路线通了，后面再把 angry 曲线换回来。

import unreal
import json
import math
from pathlib import Path

UE_DIR = Path(r"D:\ue_proj\ccc\Saved\MetaTeacher")
JSON_PATH_WIN = UE_DIR / "safe_controlrig_value_overlay_plan.json"
JSON_PATH_UE = r"D:/ue_proj/ccc/Saved/MetaTeacher/safe_controlrig_value_overlay_plan.json"

SAFE_VALUE_CLASS = "/Script/ccc.MetaTeacherSafeControlRigValueOverlayPlayer"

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

FPS = 60
DURATION = 6.0

# 值故意给大，不是正式效果，是诊断。
BROW_DOWN_Y = 30.0
BROW_LATERAL_X = 20.0


def smoothstep(x):
    x = max(0.0, min(1.0, x))
    return x * x * (3.0 - 2.0 * x)


def pulse(t, center, width=0.75):
    start = center - width / 2.0
    end = center + width / 2.0
    if t < start or t > end:
        return 0.0
    mid = center
    if t <= mid:
        return smoothstep((t - start) / (mid - start))
    return 1.0 - smoothstep((t - mid) / (end - mid))


def make_controls(t):
    controls = {}

    # 左眉 down: 0.5s
    a = pulse(t, 0.5)
    if a > 0:
        controls["CTRL_L_brow_down"] = {
            "type": "vector2d",
            "value2d": [0.0, BROW_DOWN_Y * a]
        }

    # 右眉 down: 1.5s
    a = pulse(t, 1.5)
    if a > 0:
        controls["CTRL_R_brow_down"] = {
            "type": "vector2d",
            "value2d": [0.0, BROW_DOWN_Y * a]
        }

    # 左眉 lateral: 2.5s
    a = pulse(t, 2.5)
    if a > 0:
        controls["CTRL_L_brow_lateral"] = {
            "type": "vector2d",
            "value2d": [BROW_LATERAL_X * a, 0.0]
        }

    # 右眉 lateral: 3.5s
    a = pulse(t, 3.5)
    if a > 0:
        controls["CTRL_R_brow_lateral"] = {
            "type": "vector2d",
            "value2d": [-BROW_LATERAL_X * a, 0.0]
        }

    # 双眉 down + lateral: 4.5s
    a = pulse(t, 4.5, width=1.0)
    if a > 0:
        controls["CTRL_L_brow_down"] = {
            "type": "vector2d",
            "value2d": [0.0, BROW_DOWN_Y * a]
        }
        controls["CTRL_R_brow_down"] = {
            "type": "vector2d",
            "value2d": [0.0, BROW_DOWN_Y * a]
        }
        controls["CTRL_L_brow_lateral"] = {
            "type": "vector2d",
            "value2d": [BROW_LATERAL_X * 0.6 * a, 0.0]
        }
        controls["CTRL_R_brow_lateral"] = {
            "type": "vector2d",
            "value2d": [-BROW_LATERAL_X * 0.6 * a, 0.0]
        }

    return controls


def write_json():
    frames = []
    count = int(DURATION * FPS) + 1
    for i in range(count):
        t = i / FPS
        frames.append({
            "time": round(t, 6),
            "controls": make_controls(t)
        })

    data = {
        "version": 99,
        "mode": "diagnostic_set_control_vector2d",
        "fps": FPS,
        "duration": DURATION,
        "style": "diagnostic_brow_vector2d_strong",
        "note": "Strong diagnostic values. No jaw/mouth/lip/eye. Each control is tested separately.",
        "timeline": [
            "0.5s CTRL_L_brow_down Y+",
            "1.5s CTRL_R_brow_down Y+",
            "2.5s CTRL_L_brow_lateral X+",
            "3.5s CTRL_R_brow_lateral X-",
            "4.5s both brow_down and lateral"
        ],
        "frames": frames
    }

    UE_DIR.mkdir(parents=True, exist_ok=True)
    JSON_PATH_WIN.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    print("[OK] wrote diagnostic JSON:", JSON_PATH_WIN)
    print("[OK] frames:", len(frames), "duration:", DURATION)


def cleanup_actors():
    deleted = []
    for actor in unreal.EditorLevelLibrary.get_all_level_actors():
        name = actor.get_name()
        label = actor.get_actor_label()
        cls = actor.get_class().get_name()
        text = f"{name} {label} {cls}"

        if any(k in text for k in DELETE_ACTOR_KEYWORDS):
            deleted.append(text)
            unreal.EditorLevelLibrary.destroy_actor(actor)

    print("[OK] deleted actors:")
    for x in deleted:
        print("  ", x)
    if not deleted:
        print("  <none>")


def disable_teacher_components():
    disabled = []
    for actor in unreal.EditorLevelLibrary.get_all_level_actors():
        actor_text = f"{actor.get_name()} {actor.get_actor_label()} {actor.get_class().get_name()}"
        if "BP_teacher" not in actor_text:
            continue

        comps = actor.get_components_by_class(unreal.ActorComponent)
        for comp in comps:
            ctext = f"{comp.get_name()} {comp.get_class().get_name()}"
            if any(k in ctext for k in DISABLE_COMPONENT_KEYWORDS):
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

                # 尽量关 TeacherBehavior 的关键布尔属性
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

                disabled.append(f"{actor.get_actor_label()}.{ctext}")

    print("[OK] disabled components:")
    for x in disabled:
        print("  ", x)
    if not disabled:
        print("  <none>")


def spawn_safe_value():
    cls = unreal.load_class(None, SAFE_VALUE_CLASS)
    if not cls:
        raise RuntimeError(
            "找不到 C++ 类 {}。说明 MetaTeacherSafeControlRigValueOverlayPlayer 没编译进 UE。".format(SAFE_VALUE_CLASS)
        )

    actor = unreal.EditorLevelLibrary.spawn_actor_from_class(
        cls,
        unreal.Vector(0, 0, 0),
        unreal.Rotator(0, 0, 0)
    )
    actor.set_actor_label("MetaTeacherSafeControlRigValueOverlayPlayer_DIAGNOSTIC")

    actor.set_editor_property("JsonPath", JSON_PATH_UE)
    actor.set_editor_property("TargetActorNameContains", "BP_teacher")
    actor.set_editor_property("ControlRigComponentName", "FaceRuntimeControlRig")
    actor.set_editor_property("bAutoLoadAndPlayOnBeginPlay", True)
    actor.set_editor_property("bLoop", True)
    actor.set_editor_property("bBlockMouthAndJawControls", True)
    actor.set_editor_property("GlobalValueScale", 1.0)
    actor.set_editor_property("bShowDebugMessages", True)

    print("[OK] spawned SafeValue diagnostic player")
    print("[OK] JsonPath =", JSON_PATH_UE)


write_json()
cleanup_actors()
disable_teacher_components()
spawn_safe_value()
unreal.EditorLoadingAndSavingUtils.save_dirty_packages(True, True)

print("========== DONE ==========")
print("现在 UE 里 Stop -> Play。")
print("看 0.5s / 1.5s / 2.5s / 3.5s / 4.5s 是否有明显眉毛变化。")
