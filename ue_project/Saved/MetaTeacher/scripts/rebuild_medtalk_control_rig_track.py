import csv
import json
from collections import defaultdict
from pathlib import Path

import unreal


SEQUENCE_PATH = "/Game/MetaTeacher/MEDTalk/LS_MEDTalk_174D_Angry"
RIG_PATH = "/Game/MetaHumans/Common/Face/Face_ControlBoard_CtrlRig"
MEDTALK_DATA = Path(
   # r"D:\MEDTalk\result\demo_text\angry_gd01_001_006.txt"
    r"D:\MEDTalk\result\demo_label\angry_gd01_001_006.txt"
)
MEDTALK_NAMES = Path(
    r"D:\MEDTalk\visualization\metahuman_attr_names.txt"
)
IMPORT_RESULT = Path(
    r"D:\ue_proj\ccc\Saved\MetaTeacher\medtalk_174d_preview_result.json"
)
PROGRESS_PATH = Path(
    r"D:\ue_proj\ccc\Saved\MetaTeacher\medtalk_174d_rebuild_progress.json"
)


def get_sequence():
    sequence = unreal.load_asset(SEQUENCE_PATH)
    if sequence is None:
        raise RuntimeError(f"Sequence not found: {SEQUENCE_PATH}")
    unreal.LevelSequenceEditorBlueprintLibrary.open_level_sequence(sequence)
    return sequence


def find_current_face():
    matches = [
        actor
        for actor in unreal.EditorLevelLibrary.get_all_level_actors()
        if actor.get_actor_label() == "BP_teacher_1"
    ]
    if len(matches) != 1:
        raise RuntimeError(
            f"Expected one BP_teacher_1 in current level, found {len(matches)}"
        )
    teacher = matches[0]
    faces = [
        component
        for component in teacher.get_components_by_class(
            unreal.SkeletalMeshComponent
        )
        if component.get_name() == "Face"
    ]
    if len(faces) != 1:
        raise RuntimeError(
            f"Expected one Face component, found {len(faces)}"
        )
    return teacher, faces[0]


def get_control_rig(sequence):
    proxies = unreal.ControlRigSequencerLibrary.get_control_rigs(sequence)
    if not proxies:
        raise RuntimeError("No Control Rig track found")
    return proxies[0].get_editor_property("control_rig")


def count_keys(sequence):
    total_channels = 0
    keyed_channels = 0
    total_keys = 0
    for binding in sequence.get_bindings():
        for track in binding.get_tracks():
            for section in track.get_sections():
                for channel in section.get_all_channels():
                    count = len(channel.get_keys())
                    total_channels += 1
                    total_keys += count
                    keyed_channels += int(count > 0)
    return {
        "total_channels": total_channels,
        "keyed_channels": keyed_channels,
        "total_keys": total_keys,
    }


def write_progress(**updates):
    progress = {}
    if PROGRESS_PATH.exists():
        progress = json.loads(PROGRESS_PATH.read_text(encoding="utf-8"))
    progress.update(updates)
    PROGRESS_PATH.write_text(
        json.dumps(progress, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )


def reset_track():
    sequence = get_sequence()
    for binding in list(sequence.get_bindings()):
        binding.remove()

    teacher, face = find_current_face()
    rig_blueprint = unreal.load_asset(RIG_PATH)
    if rig_blueprint is None:
        raise RuntimeError(f"Control Rig not found: {RIG_PATH}")

    binding = sequence.add_possessable(face)
    world = unreal.EditorLevelLibrary.get_editor_world()
    track = unreal.ControlRigSequencerLibrary.find_or_create_control_rig_track(
        world,
        sequence,
        rig_blueprint.generated_class(),
        binding,
        False,
    )
    if track is None:
        raise RuntimeError("Failed to create Control Rig track")

    sequence.set_display_rate(unreal.FrameRate(60, 1))
    sequence.set_playback_start(0)
    sequence.set_playback_end(204)
    unreal.EditorAssetLibrary.save_asset(
        SEQUENCE_PATH, only_if_is_dirty=False
    )
    unreal.LevelSequenceEditorBlueprintLibrary.refresh_current_level_sequence()
    stats = count_keys(sequence)
    write_progress(
        current_level=world.get_path_name(),
        teacher=teacher.get_path_name(),
        face=face.get_path_name(),
        reset_stats=stats,
        completed_ranges=[],
    )
    unreal.log(
        "[MEDTalk174D] Rebuilt binding to "
        f"{teacher.get_actor_label()}.{face.get_name()}: {stats}"
    )
    return stats


def smoke_test():
    sequence = get_sequence()
    rig = get_control_rig(sequence)
    frames = [0, 30, 60]
    for frame, value in zip(frames, [0.0, 1.0, 0.0]):
        for name in ("CTRL_L_eye_blink", "CTRL_R_eye_blink"):
            unreal.ControlRigSequencerLibrary.set_local_control_rig_float(
                sequence,
                rig,
                name,
                unreal.FrameNumber(frame),
                value,
                unreal.MovieSceneTimeUnit.DISPLAY_RATE,
                True,
            )
    for frame, value in zip(frames, [0.0, -1.0, 0.0]):
        unreal.ControlRigSequencerLibrary.set_local_control_rig_vector2d(
            sequence,
            rig,
            "CTRL_C_jaw",
            unreal.FrameNumber(frame),
            unreal.Vector2D(0.0, value),
            unreal.MovieSceneTimeUnit.DISPLAY_RATE,
            True,
        )
    unreal.EditorAssetLibrary.save_asset(
        SEQUENCE_PATH, only_if_is_dirty=False
    )
    unreal.LevelSequenceEditorBlueprintLibrary.refresh_current_level_sequence()
    stats = count_keys(sequence)
    write_progress(smoke_stats=stats)
    unreal.log(f"[MEDTalk174D] Smoke keys written: {stats}")
    return stats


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
    columns = defaultdict(dict)
    for index, item in enumerate(names):
        control_name, attribute_name = item.split("-", 1)
        if attribute_name not in columns[control_name]:
            columns[control_name][attribute_name] = index
    controls = json.loads(
        IMPORT_RESULT.read_text(encoding="utf-8")
    )["keyed_controls"]
    return rows, columns, controls


def key_range(start, end):
    sequence = get_sequence()
    rig = get_control_rig(sequence)
    rows, columns, controls = read_source()
    selected = controls[start:end]
    written = 0

    for control in selected:
        name = control["name"]
        attributes = columns[name]
        if control["type"] == "float":
            column = attributes.get("translateY")
            if column is None:
                column = attributes.get("translateX")
            if column is None:
                continue
            for frame, row in enumerate(rows):
                unreal.ControlRigSequencerLibrary.set_local_control_rig_float(
                    sequence,
                    rig,
                    name,
                    unreal.FrameNumber(frame),
                    row[column],
                    unreal.MovieSceneTimeUnit.DISPLAY_RATE,
                    True,
                )
                written += 1
        elif control["type"] == "vector2d":
            x_column = attributes.get("translateX")
            y_column = attributes.get("translateY")
            for frame, row in enumerate(rows):
                unreal.ControlRigSequencerLibrary.set_local_control_rig_vector2d(
                    sequence,
                    rig,
                    name,
                    unreal.FrameNumber(frame),
                    unreal.Vector2D(
                        row[x_column] if x_column is not None else 0.0,
                        row[y_column] if y_column is not None else 0.0,
                    ),
                    unreal.MovieSceneTimeUnit.DISPLAY_RATE,
                    True,
                )
                written += 1

    unreal.EditorAssetLibrary.save_asset(
        SEQUENCE_PATH, only_if_is_dirty=False
    )
    unreal.LevelSequenceEditorBlueprintLibrary.refresh_current_level_sequence()
    stats = count_keys(sequence)
    progress = {}
    if PROGRESS_PATH.exists():
        progress = json.loads(PROGRESS_PATH.read_text(encoding="utf-8"))
    ranges = progress.get("completed_ranges", [])
    ranges.append([start, end])
    write_progress(
        completed_ranges=ranges,
        last_range=[start, end],
        last_written_values=written,
        current_stats=stats,
    )
    unreal.log(
        f"[MEDTalk174D] Keyed controls [{start}, {end}), "
        f"values={written}, stats={stats}"
    )
    return stats
