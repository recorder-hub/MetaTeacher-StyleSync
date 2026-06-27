import datetime
import os

import unreal


SCRIPT_PATH = globals().get("__file__", os.path.abspath(__file__) if "__file__" in globals() else os.getcwd())
PROJECT_ROOT = os.path.abspath(os.path.join(os.path.dirname(SCRIPT_PATH), "..", "..", ".."))
REPORT_PATH = os.path.join(
    PROJECT_ROOT,
    "Saved",
    "MetaTeacher",
    "reports",
    "public_release_asset_cleanup_report.md",
)

SRC_BP = "/Game/MetaHumans/NewMetaHumanCharacter/BP_NewMetaHumanCharacter"
DST_BP = "/Game/MetaHumans/teacher/BP_teacher_1"
DST_DIR = "/Game/MetaHumans/teacher"

OLD_ASSET_PATHS = [
    "/Game/MetaHumans/XiaoWa_Characters",
    "/Game/MetaHumans/metahuman_base_skel_Sequence1",
    "/Game/MetaHumans/teacher/BP_teacher",
    "/Game/MetaHumans/teacher/BP_teacher_beifen",
    "/Game/MetaHumans/teacher/BP_teacher_c",
    "/Game/MetaHumans/teacher/BP_teacher_latest",
    "/Game/MetaHumans/teacher/NewMetaHumanCharacter",
]

OLD_DIRECTORIES = [
    "/Game/MetaHumans/XiaoWa_Characters",
    "/Game/MetaHumans/XiaoWa_Characters_2",
    "/Game/MetaHumans/XiaoWa_Characters_3",
    "/Game/MetaHumans/XiaoWa_Characters_new",
    "/Game/MetaHumans/teacher/Body",
    "/Game/MetaHumans/teacher/Clothing",
    "/Game/MetaHumans/teacher/Face",
    "/Game/MetaHumans/teacher/NewMetaHumanCharacter",
]


def exists_asset(path):
    return unreal.EditorAssetLibrary.does_asset_exist(path)


def exists_dir(path):
    return unreal.EditorAssetLibrary.does_directory_exist(path)


def append(lines, text):
    lines.append(text)
    unreal.log("[MetaTeacherPublicRelease] " + text)


def main():
    report = []
    append(report, "# MetaTeacher Public Release Asset Cleanup Report")
    append(report, "")
    append(report, f"- Time: {datetime.datetime.now().isoformat(timespec='seconds')}")
    append(report, f"- Project: `{PROJECT_ROOT}`")
    append(report, "")

    if not exists_asset(SRC_BP):
        append(report, f"ERROR: Source blueprint not found: `{SRC_BP}`")
        write_report(report)
        raise RuntimeError("source blueprint missing")

    if not exists_dir(DST_DIR):
        unreal.EditorAssetLibrary.make_directory(DST_DIR)
        append(report, f"Created destination directory: `{DST_DIR}`")

    if exists_asset(DST_BP):
        ok = unreal.EditorAssetLibrary.delete_asset(DST_BP)
        append(report, f"Deleted old destination blueprint `{DST_BP}`: {ok}")

    ok = unreal.EditorAssetLibrary.duplicate_asset(SRC_BP, DST_BP)
    append(report, f"Duplicated `{SRC_BP}` to `{DST_BP}`: {bool(ok)}")

    saved = unreal.EditorAssetLibrary.save_asset(DST_BP, only_if_is_dirty=False)
    append(report, f"Saved destination blueprint `{DST_BP}`: {saved}")

    append(report, "")
    append(report, "## Removed old character assets")
    for asset_path in OLD_ASSET_PATHS:
        if exists_asset(asset_path):
            ok = unreal.EditorAssetLibrary.delete_asset(asset_path)
            append(report, f"- Asset `{asset_path}`: deleted={ok}")
        else:
            append(report, f"- Asset `{asset_path}`: not found")

    for directory in OLD_DIRECTORIES:
        if exists_dir(directory):
            ok = unreal.EditorAssetLibrary.delete_directory(directory)
            append(report, f"- Directory `{directory}`: deleted={ok}")
        else:
            append(report, f"- Directory `{directory}`: not found")

    append(report, "")
    append(report, "## Kept local-only MetaHuman dependencies")
    append(report, "- `/Game/MetaHumans/NewMetaHumanCharacter`")
    append(report, "- `/Game/MetaHumans/Common`")
    append(report, "- `/Game/MetaHumans/teacher/BP_teacher_1`")
    append(report, "")
    append(report, "For a public GitHub release, do not include MetaHuman or custom character assets. Keep only source code, config, scripts, backend code, and documentation.")

    unreal.EditorAssetLibrary.save_directory("/Game", only_if_is_dirty=True, recursive=True)
    write_report(report)


def write_report(lines):
    os.makedirs(os.path.dirname(REPORT_PATH), exist_ok=True)
    with open(REPORT_PATH, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    unreal.log("[MetaTeacherPublicRelease] Wrote report: " + REPORT_PATH)


if __name__ == "__main__":
    main()
