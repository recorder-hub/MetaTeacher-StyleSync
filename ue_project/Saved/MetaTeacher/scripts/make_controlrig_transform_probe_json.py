import json
from pathlib import Path


OUTPUT = Path(r"D:\ue_proj\ccc\Saved\MetaTeacher\controlrig_transform_probe.json")
FPS = 60


SEGMENTS = [
    {
        "label": "jaw_50_world",
        "duration_sec": 2.0,
        "controls": {
            "CTRL_C_jaw": {"location": [50.0, 50.0, 50.0]},
        },
    },
    {
        "label": "left_brow_500_world",
        "duration_sec": 2.0,
        "controls": {
            "CTRL_L_brow_raiseOut": {"location": [500.0, 500.0, 500.0]},
        },
    },
    {
        "label": "right_brow_500_world",
        "duration_sec": 2.0,
        "controls": {
            "CTRL_R_brow_raiseOut": {"location": [500.0, 500.0, 500.0]},
        },
    },
    {
        "label": "both_brows_500_world",
        "duration_sec": 2.0,
        "controls": {
            "CTRL_L_brow_raiseOut": {"location": [500.0, 500.0, 500.0]},
            "CTRL_R_brow_raiseOut": {"location": [500.0, 500.0, 500.0]},
        },
    },
    {
        "label": "right_cheek_500_world",
        "duration_sec": 2.0,
        "controls": {
            "CTRL_R_cheek": {"location": [500.0, 500.0, 500.0]},
        },
    },
    {
        "label": "all_test_controls_250_world",
        "duration_sec": 2.0,
        "controls": {
            "CTRL_C_jaw": {"location": [50.0, 50.0, 50.0]},
            "CTRL_L_brow_raiseOut": {"location": [250.0, 250.0, 250.0]},
            "CTRL_R_brow_raiseOut": {"location": [250.0, 250.0, 250.0]},
            "CTRL_R_cheek": {"location": [250.0, 250.0, 250.0]},
        },
    },
    {
        "label": "reset_zero_world",
        "duration_sec": 1.0,
        "controls": {
            "CTRL_C_jaw": {"location": [0.0, 0.0, 0.0]},
            "CTRL_L_brow_raiseOut": {"location": [0.0, 0.0, 0.0]},
            "CTRL_R_brow_raiseOut": {"location": [0.0, 0.0, 0.0]},
            "CTRL_R_cheek": {"location": [0.0, 0.0, 0.0]},
        },
    },
]


def main():
    cursor = 0
    segments = []
    frames = []
    for segment in SEGMENTS:
        count = max(1, int(round(segment["duration_sec"] * FPS)))
        start = cursor
        end = cursor + count
        segments.append(
            {
                "label": segment["label"],
                "start_frame": start,
                "end_frame": end,
                "start_sec": round(start / FPS, 3),
                "duration_sec": round(count / FPS, 3),
            }
        )
        for _ in range(count):
            frames.append(segment["controls"])
        cursor = end

    payload = {
        "schema_version": "metateacher_controlrig_transform_probe_v1",
        "fps": FPS,
        "space": "WorldSpace",
        "duration_sec": round(len(frames) / FPS, 3),
        "segments": segments,
        "frames": frames,
        "notes": "Strong diagnostic values matching the manually tested Set Control Transform blueprint path.",
    }
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Wrote {OUTPUT}")
    print(f"frames={len(frames)} duration_sec={payload['duration_sec']}")
    for segment in segments:
        print(
            f"{segment['label']:28s} "
            f"{segment['start_sec']:5.2f}s +{segment['duration_sec']:4.2f}s"
        )


if __name__ == "__main__":
    main()
