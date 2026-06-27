# -*- coding: utf-8 -*-
"""Install the native scale=1 SafeValue candidate into the current UE map.

Run in the UE Python console. This script does not generate or recalibrate
motion data; it only backs up the stable live plan and installs one candidate.
"""

import json
import shutil
from datetime import datetime
from pathlib import Path

import unreal


UE_DIR = Path(r"D:\ue_proj\ccc\Saved\MetaTeacher")
CANDIDATE_JSON = (
    UE_DIR
    / "safevalue_candidates"
    / "angry_gd01_001_006.demo_label_angry.native_scale1.safevalue.json"
)
LIVE_JSON = UE_DIR / "safe_controlrig_value_overlay_plan.json"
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
    "Gaze",
    "Blink",
]


def validate_candidate():
    if not CANDIDATE_JSON.exists() or CANDIDATE_JSON.stat().st_size <= 0:
        raise FileNotFoundError(f"Missing SafeValue candidate: {CANDIDATE_JSON}")

    data = json.loads(CANDIDATE_JSON.read_text(encoding="utf-8-sig"))
    if data.get("mode") != "medtalk_angry_safevalue_native_calibrated_v1":
        raise RuntimeError(f"Unexpected candidate mode: {data.get('mode')!r}")
    if data.get("candidate_only") is not True:
        raise RuntimeError("Candidate JSON is missing candidate_only=true")
    if len(data.get("frames") or []) != 204:
        raise RuntimeError(f"Expected 204 candidate frames, got {len(data.get('frames') or [])}")
    if int(data.get("control_count", 0)) != 153:
        raise RuntimeError(f"Expected 153 controls, got {data.get('control_count')}")
    return data


def backup_and_install():
    backup = None
    if LIVE_JSON.exists():
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        backup = UE_DIR / f"safe_controlrig_value_overlay_plan.before_native_scale1_{timestamp}.json"
        shutil.copy2(LIVE_JSON, backup)
        print("[OK] backup live plan:", backup)

    shutil.copy2(CANDIDATE_JSON, LIVE_JSON)
    print("[OK] installed candidate JSON:", CANDIDATE_JSON, "->", LIVE_JSON)
    return backup


def cleanup_old_actors():
    deleted = []
    for actor in unreal.EditorLevelLibrary.get_all_level_actors():
        text = f"{actor.get_name()} {actor.get_actor_label()} {actor.get_class().get_name()}"
        if any(keyword in text for keyword in DELETE_ACTOR_KEYWORDS):
            deleted.append(text)
            unreal.EditorLevelLibrary.destroy_actor(actor)
    print("[OK] deleted old face driver actors:", len(deleted))
    for item in deleted:
        print("  ", item)


def disable_rule_components():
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


def spawn_player():
    cls = unreal.load_class(None, SAFE_VALUE_CLASS)
    if not cls:
        raise RuntimeError("SafeValue C++ class is unavailable; perform a full Development Editor build.")

    actor = unreal.EditorLevelLibrary.spawn_actor_from_class(
        cls,
        unreal.Vector(0, 0, 0),
        unreal.Rotator(0, 0, 0),
    )
    actor.set_actor_label("MetaTeacherSafeControlRigValueOverlayPlayer_MEDTALK_LABEL_ANGRY_NATIVE_SCALE1")
    actor.set_editor_property("JsonPath", JSON_PATH_UE)
    actor.set_editor_property("TargetActorNameContains", "BP_teacher")
    actor.set_editor_property("ControlRigComponentName", "FaceRuntimeControlRig")
    actor.set_editor_property("bAutoLoadAndPlayOnBeginPlay", True)
    actor.set_editor_property("bLoop", False)
    actor.set_editor_property("bResetToZeroWhenStop", True)
    actor.set_editor_property("bBlockMouthAndJawControls", False)
    actor.set_editor_property("GlobalValueScale", 1.0)
    actor.set_editor_property("bShowDebugMessages", True)
    print("[OK] spawned native scale1 SafeValue player")


def main():
    data = validate_candidate()
    backup = backup_and_install()
    cleanup_old_actors()
    disable_rule_components()
    spawn_player()
    unreal.EditorLoadingAndSavingUtils.save_dirty_packages(True, True)

    print("========== NATIVE SCALE1 SAFE VALUE CANDIDATE READY ==========")
    print("mode:", data["mode"])
    print("frames:", len(data["frames"]), "controls:", data["control_count"])
    print("backup:", backup)
    print("A2F/ACE state is left unchanged; verify its active state separately.")
    print("Now Stop -> Play.")


main()
