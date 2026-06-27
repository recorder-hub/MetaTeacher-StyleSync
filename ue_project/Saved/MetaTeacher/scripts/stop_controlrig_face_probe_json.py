import unreal


def main():
    player = globals().get("_META_TEACHER_CONTROL_RIG_PROBE_PLAYER")
    if player is None:
        unreal.log("[MetaTeacherControlRigProbe] no active player in this Python context")
        print("[MetaTeacherControlRigProbe] no active player in this Python context")
        return
    player.stop("manual_stop")
    globals()["_META_TEACHER_CONTROL_RIG_PROBE_PLAYER"] = None


main()
