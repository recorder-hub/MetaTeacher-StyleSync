# -*- coding: utf-8 -*-
# restore_medtalk_angry_smooth_v2.py
#
# 作用：
# 恢复刚才你认可的 smooth v2 版本。
#
# UE Output Log 执行：
# exec(open(r"D:\ue_proj\ccc\Saved\MetaTeacher\scripts\restore_medtalk_angry_smooth_v2.py", encoding="utf-8").read())
#
# 然后 Stop -> Play。

import shutil
from pathlib import Path
import unreal

UE_DIR = Path(r"D:\ue_proj\ccc\Saved\MetaTeacher")
SRC1 = UE_DIR / "medtalk_angry_safevalue_smooth_v2.json"
SRC2 = UE_DIR / "accepted_angry_safevalue_v1.json"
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

src = SRC1 if SRC1.exists() else SRC2
if not src.exists():
    raise FileNotFoundError("找不到 medtalk_angry_safevalue_smooth_v2.json 或 accepted_angry_safevalue_v1.json")

shutil.copy2(src, DST)
print("[OK] restored:", src, "->", DST)

for actor in unreal.EditorLevelLibrary.get_all_level_actors():
    text = "{} {} {}".format(actor.get_name(), actor.get_actor_label(), actor.get_class().get_name())
    if any(k in text for k in DELETE_ACTOR_KEYWORDS):
        unreal.EditorLevelLibrary.destroy_actor(actor)

cls = unreal.load_class(None, SAFE_VALUE_CLASS)
if not cls:
    raise RuntimeError("找不到 SafeValue C++ 类。")

actor = unreal.EditorLevelLibrary.spawn_actor_from_class(cls, unreal.Vector(0, 0, 0), unreal.Rotator(0, 0, 0))
actor.set_actor_label("MetaTeacherSafeControlRigValueOverlayPlayer_MEDTALK_ANGRY_SMOOTH_V2_RESTORED")
actor.set_editor_property("JsonPath", JSON_PATH_UE)
actor.set_editor_property("TargetActorNameContains", "BP_teacher")
actor.set_editor_property("ControlRigComponentName", "FaceRuntimeControlRig")
actor.set_editor_property("bAutoLoadAndPlayOnBeginPlay", True)
actor.set_editor_property("bLoop", False)
actor.set_editor_property("bBlockMouthAndJawControls", True)
actor.set_editor_property("GlobalValueScale", 1.0)
actor.set_editor_property("bShowDebugMessages", True)

unreal.EditorLoadingAndSavingUtils.save_dirty_packages(True, True)
print("[OK] restored smooth v2. Stop -> Play.")
