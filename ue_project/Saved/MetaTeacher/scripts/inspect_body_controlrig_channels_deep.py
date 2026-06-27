import json
from pathlib import Path

import unreal


SEQUENCE_PATH = "/Game/MetaTeacher/MEDTalk/LS_MetaTeacher_BodyBaseline_UpperBody"
OUTPUT = Path(r"D:\ue_proj\ccc\Saved\MetaTeacher\body_controlrig_channels_deep.json")


def as_text(value):
    try:
        return str(value)
    except Exception:
        return "<unprintable>"


def json_safe(value):
    if value is None or isinstance(value, (bool, int, float, str)):
        return value
    if isinstance(value, (list, tuple)):
        return [json_safe(item) for item in value]
    if isinstance(value, dict):
        return {as_text(key): json_safe(item) for key, item in value.items()}
    return as_text(value)


def safe_call(obj, method_name, *args):
    method = getattr(obj, method_name, None)
    if method is None:
        return {"ok": False, "error": "method_not_found"}
    try:
        value = method(*args)
        return {"ok": True, "value": value}
    except Exception as exc:
        return {"ok": False, "error": str(exc)}


def object_summary(obj):
    summary = {
        "repr": as_text(obj),
        "class": obj.get_class().get_name() if hasattr(obj, "get_class") else type(obj).__name__,
        "python_type": type(obj).__name__,
    }
    names = []
    try:
        names = sorted([name for name in dir(obj) if not name.startswith("_")])
    except Exception:
        pass
    summary["methods_containing_channel"] = [
        name for name in names if "channel" in name.lower()
    ]
    summary["methods_containing_key"] = [
        name for name in names if "key" in name.lower()
    ]
    summary["methods_containing_parameter"] = [
        name for name in names if "parameter" in name.lower()
    ]
    return summary


def channel_summary(channel):
    item = object_summary(channel)
    for method_name in ("get_name", "get_display_name", "get_num_keys", "get_keys"):
        result = safe_call(channel, method_name)
        if not result["ok"]:
            item[method_name] = {"ok": False, "error": result["error"]}
            continue
        value = result["value"]
        if method_name == "get_keys":
            try:
                keys = list(value)
                item[method_name] = {"ok": True, "count": len(keys), "first_keys": [as_text(k) for k in keys[:5]]}
            except Exception as exc:
                item[method_name] = {"ok": False, "error": str(exc)}
        else:
            item[method_name] = {"ok": True, "value": as_text(value)}
    return item


def try_channel_extractors(section):
    out = {}

    for method_name in ("get_channels", "get_all_channels"):
        result = safe_call(section, method_name)
        if result["ok"]:
            try:
                channels = list(result["value"])
                out[method_name] = {
                    "ok": True,
                    "count": len(channels),
                    "channels": [channel_summary(ch) for ch in channels[:80]],
                }
            except Exception as exc:
                out[method_name] = {"ok": False, "error": str(exc)}
        else:
            out[method_name] = result

    channel_classes = [
        "MovieSceneScriptingFloatChannel",
        "MovieSceneScriptingDoubleChannel",
        "MovieSceneScriptingIntegerChannel",
        "MovieSceneScriptingBoolChannel",
        "MovieSceneScriptingByteChannel",
        "MovieSceneScriptingStringChannel",
        "MovieSceneScriptingObjectPathChannel",
    ]
    out["get_channels_by_type"] = {}
    for class_name in channel_classes:
        cls = getattr(unreal, class_name, None)
        if cls is None:
            out["get_channels_by_type"][class_name] = {"ok": False, "error": "class_not_found"}
            continue
        result = safe_call(section, "get_channels_by_type", cls)
        if result["ok"]:
            try:
                channels = list(result["value"])
                out["get_channels_by_type"][class_name] = {
                    "ok": True,
                    "count": len(channels),
                    "channels": [channel_summary(ch) for ch in channels[:120]],
                }
            except Exception as exc:
                out["get_channels_by_type"][class_name] = {"ok": False, "error": str(exc)}
        else:
            out["get_channels_by_type"][class_name] = result

    return out


def main():
    sequence = unreal.load_asset(SEQUENCE_PATH)
    if sequence is None:
        raise RuntimeError(f"Could not load sequence: {SEQUENCE_PATH}")

    unreal.LevelSequenceEditorBlueprintLibrary.open_level_sequence(sequence)

    data = {
        "sequence_path": SEQUENCE_PATH,
        "sequence_class": sequence.get_class().get_name(),
        "bindings": [],
        "control_rig_proxies": [],
    }

    for binding in sequence.get_bindings():
        binding_data = {
            "display_name": as_text(binding.get_display_name()),
            "id": as_text(binding.get_id()),
            "tracks": [],
        }
        for track in binding.get_tracks():
            track_data = object_summary(track)
            sections = []
            try:
                section_list = list(track.get_sections())
            except Exception:
                section_list = []
            for section in section_list:
                section_data = object_summary(section)
                section_data["channel_extractors"] = try_channel_extractors(section)
                sections.append(section_data)
            track_data["sections"] = sections
            binding_data["tracks"].append(track_data)
        data["bindings"].append(binding_data)

    try:
        proxies = unreal.ControlRigSequencerLibrary.get_control_rigs(sequence)
        for proxy in proxies:
            item = object_summary(proxy)
            for prop in ("track", "control_rig"):
                try:
                    value = proxy.get_editor_property(prop)
                    item[prop] = object_summary(value)
                except Exception as exc:
                    item[prop] = {"error": str(exc)}
            data["control_rig_proxies"].append(item)
    except Exception as exc:
        data["control_rig_proxies_error"] = str(exc)

    OUTPUT.write_text(json.dumps(json_safe(data), ensure_ascii=False, indent=2), encoding="utf-8")
    unreal.log(f"[DeepControlRigInspect] Wrote {OUTPUT}")
    print(f"[DeepControlRigInspect] Wrote {OUTPUT}")


if __name__ == "__main__":
    main()
