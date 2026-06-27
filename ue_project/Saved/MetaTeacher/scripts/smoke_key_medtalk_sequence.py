import unreal


SEQUENCE_PATH = "/Game/MetaTeacher/MEDTalk/LS_MEDTalk_174D_Angry"


def main():
    sequence = unreal.load_asset(SEQUENCE_PATH)
    if sequence is None:
        raise RuntimeError(f"Sequence not found: {SEQUENCE_PATH}")

    unreal.LevelSequenceEditorBlueprintLibrary.open_level_sequence(sequence)
    proxies = unreal.ControlRigSequencerLibrary.get_control_rigs(sequence)
    if not proxies:
        raise RuntimeError("No Control Rig track found")

    control_rig = proxies[0].get_editor_property("control_rig")
    frames = [0, 30, 60]
    blink_values = [0.0, 1.0, 0.0]
    jaw_values = [
        unreal.Vector2D(0.0, 0.0),
        unreal.Vector2D(0.0, -1.0),
        unreal.Vector2D(0.0, 0.0),
    ]

    for frame, value in zip(frames, blink_values):
        unreal.ControlRigSequencerLibrary.set_local_control_rig_float(
            sequence,
            control_rig,
            "CTRL_L_eye_blink",
            unreal.FrameNumber(frame),
            value,
            unreal.MovieSceneTimeUnit.DISPLAY_RATE,
            True,
        )
        unreal.ControlRigSequencerLibrary.set_local_control_rig_float(
            sequence,
            control_rig,
            "CTRL_R_eye_blink",
            unreal.FrameNumber(frame),
            value,
            unreal.MovieSceneTimeUnit.DISPLAY_RATE,
            True,
        )

    for frame, value in zip(frames, jaw_values):
        unreal.ControlRigSequencerLibrary.set_local_control_rig_vector2d(
            sequence,
            control_rig,
            "CTRL_C_jaw",
            unreal.FrameNumber(frame),
            value,
            unreal.MovieSceneTimeUnit.DISPLAY_RATE,
            True,
        )

    unreal.EditorAssetLibrary.save_asset(
        SEQUENCE_PATH, only_if_is_dirty=False
    )
    unreal.log("[MEDTalk174D] Added smoke keys for blink and jaw")


if __name__ == "__main__":
    main()
