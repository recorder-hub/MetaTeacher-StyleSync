# -*- coding: utf-8 -*-
# restore_accepted_angry_safevalue_v1.py
#
# 恢复刚才保存的第一个成功基线。
# UE Output Log 执行：
# exec(open(r"D:\ue_proj\ccc\Saved\MetaTeacher\scripts\restore_accepted_angry_safevalue_v1.py", encoding="utf-8").read())
#
# 然后 Stop -> Play。

import shutil
from pathlib import Path
import unreal

UE_DIR = Path(r"D:\ue_proj\ccc\Saved\MetaTeacher")
SRC = UE_DIR / "accepted_angry_safevalue_v1.json"
DST = UE_DIR / "safe_controlrig_value_overlay_plan.json"

SAFE_VALUE_CLASS = "/Script/ccc.MetaTeacherSafeControlRigValueOverlayPlayer"
JSON_PATH_UE = r"D:/ue_proj/ccc/Saved/MetaTeacher/safe_controlrig_value_overlay_plan.json"

DELETE_ACTOR_KEYWORDS = [
    "MetaTeacherControlRigTransformJsonPlayer",
    "MetaTeacherControlRigValueJsonPlayer",
    "MetaTeacherSafeControlRigOverlayPlayer",
    "MetaTeacherSafeControlRigValueOverlayPlayer",
    "MetaTeacherGazeController",
]

if not SRC.exists():
    raise FileNotFoundError(SRC)

shutil.copy2(SRC, DST)
print("[OK] restored:", SRC, "->", DST)

for actor in unreal.EditorLevelLibrary.get_all_level_actors():
    text = "{} {} {}".format(actor.get_name(), actor.get_actor_label(), actor.get_class().get_name())
    if any(k in text for k in DELETE_ACTOR_KEYWORDS):
        unreal.EditorLevelLibrary.destroy_actor(actor)

cls = unreal.load_class(None, SAFE_VALUE_CLASS)
if not cls:
    raise RuntimeError("找不到 SafeValue C++ 类。")

actor = unreal.EditorLevelLibrary.spawn_actor_from_class(cls, unreal.Vector(0, 0, 0), unreal.Rotator(0, 0, 0))
actor.set_actor_label("MetaTeacherSafeControlRigValueOverlayPlayer_ACCEPTED_V1")
actor.set_editor_property("JsonPath", JSON_PATH_UE)
actor.set_editor_property("TargetActorNameContains", "BP_teacher")
actor.set_editor_property("ControlRigComponentName", "FaceRuntimeControlRig")
actor.set_editor_property("bAutoLoadAndPlayOnBeginPlay", True)
actor.set_editor_property("bLoop", False)
actor.set_editor_property("bBlockMouthAndJawControls", True)
actor.set_editor_property("GlobalValueScale", 1.0)
actor.set_editor_property("bShowDebugMessages", True)

unreal.EditorLoadingAndSavingUtils.save_dirty_packages(True, True)
print("[OK] restored accepted angry baseline. Stop -> Play.")
