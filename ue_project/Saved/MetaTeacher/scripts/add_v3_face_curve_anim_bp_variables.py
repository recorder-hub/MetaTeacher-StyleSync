from pathlib import Path

import unreal


BP_PATH = "/Game/MetaHumans/Common/Face/face_anim_bp"
OUT_PATH = Path(r"D:\ue_proj\ccc\Saved\MetaTeacher\add_v3_face_curve_anim_bp_variables_result.txt")

VARIABLES = [
    "BrowDownLeftAlpha",
    "BrowDownRightAlpha",
    "EyeSquintLeftAlpha",
    "EyeSquintRightAlpha",
    "EyeWideLeftAlpha",
    "EyeWideRightAlpha",
    "MouthFrownLeftAlpha",
    "MouthFrownRightAlpha",
    "MouthPressLeftAlpha",
    "MouthPressRightAlpha",
    "CheekSquintLeftAlpha",
    "CheekSquintRightAlpha",
    "MouthDimpleLeftAlpha",
    "MouthDimpleRightAlpha",
    "MouthStretchLeftAlpha",
    "MouthStretchRightAlpha",
]


def make_float_pin_type():
    pin_type = unreal.EdGraphPinType()
    pin_type.import_text(
        '(PinCategory="real",PinSubCategory="float",PinSubCategoryObject=None,'
        'PinSubCategoryMemberReference=(MemberParent=None,MemberName="",MemberGuid=00000000000000000000000000000000),'
        'PinValueType=(TerminalCategory="",TerminalSubCategory="",TerminalSubCategoryObject=None,'
        'bTerminalIsConst=False,bTerminalIsWeakPointer=False,bTerminalIsUObjectWrapper=False),'
        'ContainerType=None,bIsReference=False,bIsConst=False,bIsWeakPointer=False,'
        'bIsUObjectWrapper=False,bSerializeAsSinglePrecisionFloat=True)'
    )
    return pin_type


def main():
    bp = unreal.load_asset(BP_PATH)
    if not bp:
        raise RuntimeError(f"Could not load {BP_PATH}")

    pin_type = make_float_pin_type()
    lines = [f"blueprint={BP_PATH}", f"pin_type={pin_type.export_text()}"]
    added = []
    skipped_or_existing = []

    for var_name in VARIABLES:
        ok = unreal.BlueprintEditorLibrary.add_member_variable(bp, unreal.Name(var_name), pin_type)
        if ok:
            added.append(var_name)
            try:
                unreal.BlueprintEditorLibrary.set_blueprint_variable_instance_editable(bp, unreal.Name(var_name), False)
            except Exception as exc:
                lines.append(f"set_instance_editable_failed {var_name}: {exc}")
        else:
            skipped_or_existing.append(var_name)

    unreal.BlueprintEditorLibrary.compile_blueprint(bp)
    saved = unreal.EditorAssetLibrary.save_loaded_asset(bp)

    lines.append("added=" + ",".join(added))
    lines.append("skipped_or_existing=" + ",".join(skipped_or_existing))
    lines.append(f"saved={saved}")
    OUT_PATH.write_text("\n".join(lines), encoding="utf-8")
    print("\n".join(lines))


if __name__ == "__main__":
    main()
