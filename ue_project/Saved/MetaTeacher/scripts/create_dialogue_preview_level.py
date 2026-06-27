import math
import sys

import unreal


SOURCE_MAP = "/Game/NewMap"
TARGET_MAP = "/Game/MetaTeacher/TeacherDialoguePreview"
SOURCE_TEACHER_BP = "/Game/MetaHumans/teacher/BP_teacher_c"
TARGET_TEACHER_BP = "/Game/MetaTeacher/BP_teacher_dialogue_preview"


def log(message):
    unreal.log("[MetaTeacherDialoguePreview] " + message)


def fail(message):
    unreal.log_error("[MetaTeacherDialoguePreview] " + message)
    raise RuntimeError(message)


def ensure_asset_exists(asset_path, label):
    if not unreal.EditorAssetLibrary.does_asset_exist(asset_path):
        fail(f"Missing {label}: {asset_path}")


def duplicate_asset_no_overwrite(source_path, target_path, label):
    ensure_asset_exists(source_path, label + " source")
    if unreal.EditorAssetLibrary.does_asset_exist(target_path):
        log(f"{label} already exists, reusing: {target_path}")
        return unreal.load_asset(target_path)

    duplicated = unreal.EditorAssetLibrary.duplicate_asset(source_path, target_path)
    if not duplicated:
        fail(f"Failed to duplicate {label}: {source_path} -> {target_path}")
    unreal.EditorAssetLibrary.save_asset(target_path, only_if_is_dirty=False)
    log(f"Duplicated {label}: {source_path} -> {target_path}")
    return duplicated


def set_actor_label(actor, label):
    try:
        actor.set_actor_label(label, mark_dirty=True)
    except Exception:
        log(f"Could not set actor label: {label}")


def spawn_teacher_actor(teacher_class):
    level_actors = unreal.EditorLevelLibrary.get_all_level_actors()
    for actor in level_actors:
        if actor.get_actor_label() == "BP_teacher_dialogue_preview":
            log("Teacher actor already exists in target map, reusing it.")
            return actor

    location = unreal.Vector(0.0, -120.0, 0.0)
    rotation = unreal.Rotator(0.0, 180.0, 0.0)
    actor = unreal.EditorLevelLibrary.spawn_actor_from_class(teacher_class, location, rotation)
    if not actor:
        fail("Failed to spawn duplicated teacher blueprint actor.")
    set_actor_label(actor, "BP_teacher_dialogue_preview")
    log("Spawned duplicated teacher blueprint actor in dialogue preview map.")
    return actor


def look_at_rotation(from_location, to_location):
    direction = to_location - from_location
    yaw = math.degrees(math.atan2(direction.y, direction.x))
    xy_len = math.sqrt(direction.x * direction.x + direction.y * direction.y)
    pitch = math.degrees(math.atan2(direction.z, xy_len))
    return unreal.Rotator(pitch, yaw, 0.0)


def spawn_or_reuse_camera():
    for actor in unreal.EditorLevelLibrary.get_all_level_actors():
        if actor.get_actor_label() == "CAM_DialoguePreview_Face":
            log("Camera already exists in target map, reusing it.")
            return actor

    camera_class = unreal.CameraActor
    camera_location = unreal.Vector(250.0, -620.0, 145.0)
    target_location = unreal.Vector(0.0, -120.0, 130.0)
    camera_rotation = look_at_rotation(camera_location, target_location)
    camera = unreal.EditorLevelLibrary.spawn_actor_from_class(camera_class, camera_location, camera_rotation)
    if not camera:
        fail("Failed to spawn dialogue preview camera.")
    set_actor_label(camera, "CAM_DialoguePreview_Face")
    camera_component = camera.get_cine_camera_component() if hasattr(camera, "get_cine_camera_component") else None
    if camera_component:
        camera_component.set_editor_property("current_focal_length", 55.0)
    log("Spawned face-focused dialogue preview camera.")
    return camera


def spawn_or_reuse_fill_light():
    for actor in unreal.EditorLevelLibrary.get_all_level_actors():
        if actor.get_actor_label() == "MetaTeacher_Dialogue_FillLight":
            log("Fill light already exists in target map, reusing it.")
            return actor

    light = unreal.EditorLevelLibrary.spawn_actor_from_class(
        unreal.RectLight,
        unreal.Vector(180.0, -360.0, 220.0),
        unreal.Rotator(-20.0, 145.0, 0.0),
    )
    if not light:
        fail("Failed to spawn fill light.")
    set_actor_label(light, "MetaTeacher_Dialogue_FillLight")
    component = light.get_component_by_class(unreal.RectLightComponent)
    if component:
        component.set_editor_property("intensity", 350.0)
        component.set_editor_property("source_width", 180.0)
        component.set_editor_property("source_height", 120.0)
    log("Spawned soft fill light for face visibility.")
    return light


def main():
    ensure_asset_exists(SOURCE_MAP, "source layout map")
    ensure_asset_exists(SOURCE_TEACHER_BP, "source teacher blueprint")

    duplicate_asset_no_overwrite(SOURCE_MAP, TARGET_MAP, "dialogue preview map")
    teacher_bp_asset = duplicate_asset_no_overwrite(SOURCE_TEACHER_BP, TARGET_TEACHER_BP, "teacher blueprint")

    subsystem = unreal.get_editor_subsystem(unreal.LevelEditorSubsystem)
    if not subsystem.load_level(TARGET_MAP):
        fail(f"Failed to load target map: {TARGET_MAP}")

    generated_class = teacher_bp_asset.generated_class()
    if not generated_class:
        fail(f"Duplicated teacher blueprint has no generated class: {TARGET_TEACHER_BP}")

    teacher_actor = spawn_teacher_actor(generated_class)
    camera = spawn_or_reuse_camera()
    fill_light = spawn_or_reuse_fill_light()

    try:
        subsystem.set_current_level_viewport_camera_info(
            camera.get_actor_location(),
            camera.get_actor_rotation(),
        )
    except Exception as exc:
        log(f"Could not set editor viewport camera: {exc}")

    unreal.EditorLevelLibrary.save_current_level()
    unreal.EditorAssetLibrary.save_loaded_asset(unreal.EditorLevelLibrary.get_editor_world(), only_if_is_dirty=False)

    log("Created dialogue preview setup.")
    log(f"Map: {TARGET_MAP}")
    log(f"Teacher BP asset: {TARGET_TEACHER_BP}")
    log(f"Teacher actor: {teacher_actor.get_actor_label()}")
    log(f"Camera: {camera.get_actor_label()}")
    log(f"Fill light: {fill_light.get_actor_label()}")


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        unreal.log_error("[MetaTeacherDialoguePreview] Failed: " + str(exc))
        sys.exit(1)
