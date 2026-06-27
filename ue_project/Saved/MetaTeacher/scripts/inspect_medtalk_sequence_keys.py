import json
from pathlib import Path

import unreal


SEQUENCE_PATH = "/Game/MetaTeacher/MEDTalk/LS_MEDTalk_174D_Angry"
OUTPUT_PATH = Path(
    r"D:\ue_proj\ccc\Saved\MetaTeacher\medtalk_sequence_key_report.json"
)


def main():
    sequence = unreal.load_asset(SEQUENCE_PATH)
    if sequence is None:
        raise RuntimeError(f"Sequence not found: {SEQUENCE_PATH}")

    report = {
        "sequence": SEQUENCE_PATH,
        "bindings": [],
        "total_sections": 0,
        "total_channels": 0,
        "total_keys": 0,
    }

    for binding in sequence.get_bindings():
        binding_data = {
            "name": binding.get_name(),
            "tracks": [],
        }
        for track in binding.get_tracks():
            track_data = {
                "class": track.get_class().get_name(),
                "display_name": str(track.get_display_name()),
                "sections": [],
            }
            for section in track.get_sections():
                report["total_sections"] += 1
                section_data = {
                    "class": section.get_class().get_name(),
                    "channels": [],
                }
                for channel in section.get_all_channels():
                    keys = channel.get_keys()
                    key_count = len(keys)
                    report["total_channels"] += 1
                    report["total_keys"] += key_count
                    section_data["channels"].append(
                        {
                            "name": channel.get_name(),
                            "class": channel.get_class().get_name(),
                            "key_count": key_count,
                        }
                    )
                track_data["sections"].append(section_data)
            binding_data["tracks"].append(track_data)
        report["bindings"].append(binding_data)

    OUTPUT_PATH.write_text(
        json.dumps(report, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    unreal.log(
        "[MEDTalk174D] Sequence key inspection: "
        f"sections={report['total_sections']} "
        f"channels={report['total_channels']} "
        f"keys={report['total_keys']}"
    )


if __name__ == "__main__":
    main()
