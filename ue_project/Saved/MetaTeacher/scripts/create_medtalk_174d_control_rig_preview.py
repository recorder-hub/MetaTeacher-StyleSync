import csv
import json
import sys
from collections import defaultdict
from pathlib import Path

import RigHierarchy
import unreal


SOURCE_MAP = "/Game/NewMap2"
TARGET_MAP = "/Game/MetaTeacher/MEDTalk174DPreview"
SEQUENCE_FOLDER = "/Game/MetaTeacher/MEDTalk"
SEQUENCE_NAME = "LS_MEDTalk_174D_Angry"
SEQUENCE_PATH = f"{SEQUENCE_FOLDER}/{SEQUENCE_NAME}"
RIG_PATH = "/Game/MetaHumans/Common/Face/Face_ControlBoard_CtrlRig"
AUDIO_ASSET = "/Game/MetaTeacher/MEDTalkPreviewAssets/MEDTalk_Angry_Test"

MEDTALK_DATA = Path(
    r"D:\MEDTalk\result\demo_text\angry_gd01_001_006.txt"
)
MEDTALK_NAMES = Path(
    r"D:\MEDTalk\visualization\metahuman_attr_names.txt"
)
RESULT_PATH = Path(
    r"D:\ue_proj\ccc\Saved\MetaTeacher\medtalk_174d_preview_result.json"
)

FPS = 60
TEACHER_LABEL_PREFIX = "BP_teacher_1"
SEQUENCE_ACTOR_LABEL = "LSA_MEDTalk_174D_Angry"
AUDIO_ACTOR_LABEL = "MEDTalk174DPreviewAudio"


def log(message):
    text = f"[MEDTalk174D] {message}"
    unreal.log(text)
    print(text)


def fail(message):
    unreal.log_error(f"[MEDTalk174D] {message}")
    raise RuntimeError(message)


def read_medtalk_data():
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

    if not rows:
        fail(f"No MEDTalk frames found: {MEDTALK_DATA}")
    if len(names) != 174:
        fail(f"Expected 174 controller columns, got {len(names)}")
    bad_rows = [
        index for index, row in enumerate(rows) if len(row) != len(names)
    ]
    if bad_rows:
        fail(
            f"Rows with unexpected column count: {bad_rows[:10]}"
        )
    return names, rows


def create_preview_level():
    if not unreal.EditorAssetLibrary.does_asset_exist(SOURCE_MAP):
        fail(f"Source map not found: {SOURCE_MAP}")
    subsystem = unreal.get_editor_subsystem(unreal.LevelEditorSubsystem)
    if unreal.EditorAssetLibrary.does_asset_exist(TARGET_MAP):
        if not subsystem.load_level(TARGET_MAP):
            fail(f"Could not load existing preview map: {TARGET_MAP}")
        log(f"Loaded existing preview map: {TARGET_MAP}")
        return

    if not subsystem.new_level_from_template(TARGET_MAP, SOURCE_MAP):
        fail(f"Could not create {TARGET_MAP} from {SOURCE_MAP}")
    log(f"Created preview map: {TARGET_MAP}")


def find_teacher_and_face():
    teachers = [
        actor
        for actor in unreal.EditorLevelLibrary.get_all_level_actors()
        if actor.get_actor_label().startswith(TEACHER_LABEL_PREFIX)
    ]
    if not teachers:
        fail(f"No actor starts with {TEACHER_LABEL_PREFIX}")

    teacher = teachers[0]
    face = None
    components = teacher.get_components_by_class(
        unreal.SkeletalMeshComponent
    )
    for component in components:
        if component.get_name().lower() == "face":
            face = component
            break
    if face is None:
        for component in components:
            name = component.get_name().lower()
            if "face" in name:
                face = component
                break
    if face is None:
        fail(
            "BP_teacher_1 has no SkeletalMeshComponent named Face"
        )

    log(
        f"Target actor={teacher.get_actor_label()} "
        f"component={face.get_name()}"
    )
    return teacher, face


def create_sequence(frame_count):
    existing = unreal.load_asset(SEQUENCE_PATH)
    if existing is not None:
        log(f"Reusing existing sequence: {SEQUENCE_PATH}")
        return existing

    asset_tools = unreal.AssetToolsHelpers.get_asset_tools()
    sequence = asset_tools.create_asset(
        SEQUENCE_NAME,
        SEQUENCE_FOLDER,
        unreal.LevelSequence,
        unreal.LevelSequenceFactoryNew(),
    )
    if sequence is None:
        fail(f"Could not create sequence: {SEQUENCE_PATH}")

    sequence.set_display_rate(unreal.FrameRate(FPS, 1))
    sequence.set_playback_start(0)
    sequence.set_playback_end(frame_count)
    unreal.EditorAssetLibrary.save_asset(
        SEQUENCE_PATH, only_if_is_dirty=False
    )
    log(
        f"Created sequence: {SEQUENCE_PATH}, "
        f"frames={frame_count}, fps={FPS}"
    )
    return sequence


def get_rig_control_types():
    rig_blueprint = unreal.load_asset(RIG_PATH)
    if rig_blueprint is None:
        fail(f"Control Rig not found: {RIG_PATH}")

    wrapper = RigHierarchy.hierarchy_wrapper(rig_blueprint.hierarchy)
    control_types = {}
    for element in wrapper.get_elements():
        if element.get_type() != unreal.RigElementType.CONTROL:
            continue
        settings = element.get_control_settings()
        control_types[str(element.get_name())] = settings.control_type
    return rig_blueprint, control_types


def build_control_columns(names):
    columns = defaultdict(dict)
    duplicates = []
    for index, name in enumerate(names):
        control_name, attribute_name = name.split("-", 1)
        if attribute_name in columns[control_name]:
            duplicates.append(name)
            continue
        columns[control_name][attribute_name] = index
    return columns, duplicates


def find_created_control_rig(sequence, track):
    proxies = unreal.ControlRigSequencerLibrary.get_control_rigs(sequence)
    for proxy in proxies:
        proxy_track = proxy.get_editor_property("track")
        if proxy_track == track:
            return proxy.get_editor_property("control_rig")
    if len(proxies) == 1:
        return proxies[0].get_editor_property("control_rig")
    return None


def key_control_rig(sequence, face_component, names, rows):
    rig_blueprint, control_types = get_rig_control_types()
    columns, duplicates = build_control_columns(names)

    unreal.LevelSequenceEditorBlueprintLibrary.open_level_sequence(sequence)
    binding = sequence.add_possessable(face_component)
    world = unreal.EditorLevelLibrary.get_editor_world()
    track = unreal.ControlRigSequencerLibrary.find_or_create_control_rig_track(
        world,
        sequence,
        rig_blueprint.generated_class(),
        binding,
        False,
    )
    if track is None:
        fail("Could not create Control Rig track for Face component")

    control_rig = find_created_control_rig(sequence, track)
    if control_rig is None:
        fail("Control Rig track exists but its ControlRig instance was not found")

    frames = [unreal.FrameNumber(index) for index in range(len(rows))]
    keyed_controls = []
    skipped_controls = []
    unsupported_controls = []

    for control_name, attributes in sorted(columns.items()):
        control_type = control_types.get(control_name)
        if control_type is None:
            skipped_controls.append(control_name)
            continue

        if control_type == unreal.RigControlType.FLOAT:
            column_index = attributes.get("translateY")
            if column_index is None:
                column_index = attributes.get("translateX")
            if column_index is None:
                unsupported_controls.append(control_name)
                continue
            values = [row[column_index] for row in rows]
            unreal.ControlRigSequencerLibrary.set_local_control_rig_floats(
                sequence,
                control_rig,
                control_name,
                frames,
                values,
                unreal.MovieSceneTimeUnit.DISPLAY_RATE,
            )
            keyed_controls.append(
                {
                    "name": control_name,
                    "type": "float",
                    "attributes": sorted(attributes.keys()),
                }
            )
            continue

        if control_type == unreal.RigControlType.VECTOR2D:
            x_index = attributes.get("translateX")
            y_index = attributes.get("translateY")
            values = []
            for row in rows:
                x = row[x_index] if x_index is not None else 0.0
                y = row[y_index] if y_index is not None else 0.0
                values.append(unreal.Vector2D(x, y))
            for frame, value in zip(frames, values):
                unreal.ControlRigSequencerLibrary.set_local_control_rig_vector2d(
                    sequence,
                    control_rig,
                    control_name,
                    frame,
                    value,
                    unreal.MovieSceneTimeUnit.DISPLAY_RATE,
                    True,
                )
            keyed_controls.append(
                {
                    "name": control_name,
                    "type": "vector2d",
                    "attributes": sorted(attributes.keys()),
                }
            )
            continue

        unsupported_controls.append(control_name)

    log(
        f"Keyed {len(keyed_controls)} controls x {len(frames)} frames; "
        f"skipped={len(skipped_controls)}, unsupported={len(unsupported_controls)}"
    )
    return {
        "keyed_controls": keyed_controls,
        "skipped_controls": skipped_controls,
        "unsupported_controls": unsupported_controls,
        "duplicate_columns": duplicates,
        "binding_id": str(binding.get_id()),
        "track_class": track.get_class().get_name(),
    }


def spawn_sequence_actor(sequence):
    actor = unreal.EditorLevelLibrary.spawn_actor_from_class(
        unreal.LevelSequenceActor,
        unreal.Vector(0.0, 0.0, 0.0),
        unreal.Rotator(0.0, 0.0, 0.0),
    )
    if actor is None:
        fail("Could not spawn LevelSequenceActor")

    actor.set_actor_label(SEQUENCE_ACTOR_LABEL, mark_dirty=True)
    actor.set_sequence(sequence)
    settings = actor.get_editor_property("playback_settings")
    settings.set_editor_property("auto_play", True)
    settings.set_editor_property("pause_at_end", False)
    settings.set_editor_property("disable_camera_cuts", True)
    actor.set_editor_property("playback_settings", settings)
    log(f"Spawned autoplay sequence actor: {SEQUENCE_ACTOR_LABEL}")
    return actor


def spawn_audio_actor():
    sound = unreal.load_asset(AUDIO_ASSET)
    if sound is None:
        log(f"Audio asset not found; preview will be silent: {AUDIO_ASSET}")
        return None

    actor = unreal.EditorLevelLibrary.spawn_actor_from_class(
        unreal.AmbientSound,
        unreal.Vector(1500.0, -500.0, -155.0),
        unreal.Rotator(0.0, 0.0, 0.0),
    )
    if actor is None:
        fail("Could not spawn preview audio actor")

    actor.set_actor_label(AUDIO_ACTOR_LABEL, mark_dirty=True)
    component = actor.get_component_by_class(unreal.AudioComponent)
    component.set_editor_property("sound", sound)
    component.set_editor_property("auto_activate", True)
    log(f"Spawned autoplay audio actor: {AUDIO_ACTOR_LABEL}")
    return actor


def main():
    if not MEDTALK_DATA.is_file():
        fail(f"MEDTalk output not found: {MEDTALK_DATA}")
    if not MEDTALK_NAMES.is_file():
        fail(f"MEDTalk controller list not found: {MEDTALK_NAMES}")

    names, rows = read_medtalk_data()
    create_preview_level()
    teacher, face = find_teacher_and_face()
    sequence = create_sequence(len(rows))
    key_result = key_control_rig(sequence, face, names, rows)
    sequence_actor = spawn_sequence_actor(sequence)
    audio_actor = spawn_audio_actor()

    unreal.EditorAssetLibrary.save_asset(
        SEQUENCE_PATH, only_if_is_dirty=False
    )
    unreal.EditorLevelLibrary.save_current_level()

    result = {
        "map": TARGET_MAP,
        "sequence": SEQUENCE_PATH,
        "source_txt": str(MEDTALK_DATA),
        "controller_names": str(MEDTALK_NAMES),
        "fps": FPS,
        "frame_count": len(rows),
        "duration_sec": len(rows) / FPS,
        "teacher_actor": teacher.get_actor_label(),
        "face_component": face.get_name(),
        "sequence_actor": sequence_actor.get_actor_label(),
        "audio_actor": (
            audio_actor.get_actor_label() if audio_actor else None
        ),
        **key_result,
    }
    RESULT_PATH.write_text(
        json.dumps(result, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )
    log(f"Wrote result report: {RESULT_PATH}")


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        unreal.log_error(f"[MEDTalk174D] Failed: {exc}")
        print(f"[MEDTalk174D] Failed: {exc}")
        sys.exit(1)
