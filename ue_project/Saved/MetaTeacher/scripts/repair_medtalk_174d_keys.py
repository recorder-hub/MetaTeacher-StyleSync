import csv
import json
from collections import defaultdict
from pathlib import Path

import unreal


SEQUENCE_PATH = "/Game/MetaTeacher/MEDTalk/LS_MEDTalk_174D_Angry"
MEDTALK_DATA = Path(
    #r"D:\MEDTalk\result\demo_text\angry_gd01_001_006.txt"
    r"D:\MEDTalk\result\demo_label\angry_gd01_001_006.txt"
)
)
MEDTALK_NAMES = Path(
    r"D:\MEDTalk\visualization\metahuman_attr_names.txt"
)
IMPORT_RESULT = Path(
    r"D:\ue_proj\ccc\Saved\MetaTeacher\medtalk_174d_preview_result.json"
)
VERIFY_RESULT = Path(
    r"D:\ue_proj\ccc\Saved\MetaTeacher\medtalk_174d_key_repair.json"
)


def read_source():
    names = [
        line.strip()
        for line in MEDTALK_NAMES.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    with MEDTALK_DATA.open("r", encoding="utf-8", newline="") as handle:
        rows = [
            [float(value) for value in row]
            for row in csv.reader(handle)
            if row
        ]
    if len(names) != 174:
        raise RuntimeError(f"Expected 174 names, got {len(names)}")
    if not rows or any(len(row) != 174 for row in rows):
        raise RuntimeError("MEDTalk data must have shape [frames, 174]")
    return names, rows


def build_columns(names):
    columns = defaultdict(dict)
    for index, item in enumerate(names):
        control_name, attribute_name = item.split("-", 1)
        if attribute_name not in columns[control_name]:
            columns[control_name][attribute_name] = index
    return columns


def count_keys(sequence):
    total_channels = 0
    total_keys = 0
    keyed_channels = 0
    for binding in sequence.get_bindings():
        for track in binding.get_tracks():
            for section in track.get_sections():
                for channel in section.get_all_channels():
                    key_count = len(channel.get_keys())
                    total_channels += 1
                    total_keys += key_count
                    if key_count:
                        keyed_channels += 1
    return {
        "total_channels": total_channels,
        "keyed_channels": keyed_channels,
        "total_keys": total_keys,
    }


def main():
    sequence = unreal.load_asset(SEQUENCE_PATH)
    if sequence is None:
        raise RuntimeError(f"Sequence not found: {SEQUENCE_PATH}")

    unreal.LevelSequenceEditorBlueprintLibrary.open_level_sequence(sequence)
    proxies = unreal.ControlRigSequencerLibrary.get_control_rigs(sequence)
    if not proxies:
        raise RuntimeError("No Control Rig track found")
    control_rig = proxies[0].get_editor_property("control_rig")

    names, rows = read_source()
    columns = build_columns(names)
    import_result = json.loads(IMPORT_RESULT.read_text(encoding="utf-8"))
    controls = import_result["keyed_controls"]
    before = count_keys(sequence)
    written_values = 0

    for control_index, control in enumerate(controls, start=1):
        control_name = control["name"]
        attributes = columns[control_name]

        if control["type"] == "float":
            column_index = attributes.get("translateY")
            if column_index is None:
                column_index = attributes.get("translateX")
            if column_index is None:
                continue

            for frame_index, row in enumerate(rows):
                unreal.ControlRigSequencerLibrary.set_local_control_rig_float(
                    sequence,
                    control_rig,
                    control_name,
                    unreal.FrameNumber(frame_index),
                    row[column_index],
                    unreal.MovieSceneTimeUnit.DISPLAY_RATE,
                    True,
                )
                written_values += 1

        elif control["type"] == "vector2d":
            x_index = attributes.get("translateX")
            y_index = attributes.get("translateY")
            for frame_index, row in enumerate(rows):
                value = unreal.Vector2D(
                    row[x_index] if x_index is not None else 0.0,
                    row[y_index] if y_index is not None else 0.0,
                )
                unreal.ControlRigSequencerLibrary.set_local_control_rig_vector2d(
                    sequence,
                    control_rig,
                    control_name,
                    unreal.FrameNumber(frame_index),
                    value,
                    unreal.MovieSceneTimeUnit.DISPLAY_RATE,
                    True,
                )
                written_values += 1

        if control_index % 20 == 0:
            unreal.log(
                f"[MEDTalk174D] Keyed {control_index}/{len(controls)} controls"
            )

    sequence.set_display_rate(unreal.FrameRate(60, 1))
    sequence.set_playback_start(0)
    sequence.set_playback_end(len(rows))
    unreal.EditorAssetLibrary.save_asset(
        SEQUENCE_PATH, only_if_is_dirty=False
    )
    unreal.LevelSequenceEditorBlueprintLibrary.refresh_current_level_sequence()

    after = count_keys(sequence)
    result = {
        "sequence": SEQUENCE_PATH,
        "frame_count": len(rows),
        "control_count": len(controls),
        "written_control_values": written_values,
        "before": before,
        "after": after,
    }
    VERIFY_RESULT.write_text(
        json.dumps(result, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    unreal.log(
        "[MEDTalk174D] Repair complete: "
        f"values={written_values}, keys={after['total_keys']}, "
        f"keyed_channels={after['keyed_channels']}"
    )


if __name__ == "__main__":
    main()
