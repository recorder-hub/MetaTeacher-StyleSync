from pathlib import Path

import unreal


JSON_PATH = r"D:/ue_proj/ccc/Saved/MetaTeacher/controlrig_medtalk_angry_compare_transform.json"
ACTOR_LABEL = "MetaTeacherControlRigTransformJsonPlayer"
OUT_PATH = Path(r"D:\ue_proj\ccc\Saved\MetaTeacher\controlrig_transform_reload_report.txt")


def log(message):
    text = "[MetaTeacherControlRigReload] " + message
    unreal.log(text)
    print(text)


def label_of(actor):
    try:
        return actor.get_actor_label()
    except Exception:
        return actor.get_name()


def safe_call(obj, names, *args):
    if isinstance(names, str):
        names = [names]
    for name in names:
        fn = getattr(obj, name, None)
        if callable(fn):
            try:
                return True, fn(*args)
            except Exception as exc:
                return False, f"{name} error: {exc}"
    return False, f"missing methods: {names}"


def main():
    actor_class = unreal.load_class(None, "/Script/ccc.MetaTeacherControlRigTransformJsonPlayer")
    if not actor_class:
        raise RuntimeError("Could not load /Script/ccc.MetaTeacherControlRigTransformJsonPlayer. Compile first.")

    matches = []
    try:
        actors = unreal.GameplayStatics.get_all_actors_of_class(unreal.EditorLevelLibrary.get_game_world(), unreal.Actor)
    except Exception:
        actors = []
    try:
        actors += list(unreal.EditorLevelLibrary.get_all_level_actors())
    except Exception:
        pass

    for actor in actors:
        if not actor:
            continue
        if actor.get_class() == actor_class or label_of(actor) == ACTOR_LABEL:
            if actor not in matches:
                matches.append(actor)

    if not matches:
        raise RuntimeError("No MetaTeacherControlRigTransformJsonPlayer actor found.")

    lines = []
    for actor in matches:
        actor.set_editor_property("JsonPath", JSON_PATH)
        actor.set_editor_property("bLoop", True)
        actor.set_editor_property("bUseWorldSpace", True)
        actor.set_editor_property("bShowDebugMessages", True)
        ok, value = safe_call(actor, ["reload_and_play", "ReloadAndPlay"])
        line = f"{label_of(actor)} reload ok={ok} value={value} json={JSON_PATH}"
        lines.append(line)
        log(line)

    OUT_PATH.write_text("\n".join(lines), encoding="utf-8")
    log(f"Wrote {OUT_PATH}")


main()
