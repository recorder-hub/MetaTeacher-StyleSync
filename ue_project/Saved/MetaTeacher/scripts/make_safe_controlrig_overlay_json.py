# -*- coding: utf-8 -*-
# 生成安全版 ControlRig Overlay JSON。
# 输出：
#   D:\ue_proj\ccc\Saved\MetaTeacher\safe_controlrig_overlay_plan.json
#
# 这个 JSON 不写 jaw / mouth，只写上半脸。C++ 播放器会先缓存中性 BaseTransform，再把这里的 location_offset 加上去。

import json
from pathlib import Path

OUT = Path(r"D:\ue_proj\ccc\Saved\MetaTeacher\safe_controlrig_overlay_plan.json")

FPS = 60
DURATION = 4.0

def smoothstep(x):
    x = max(0.0, min(1.0, x))
    return x * x * (3.0 - 2.0 * x)

def envelope(t):
    if t < 0.5:
        return 0.0
    if t < 1.0:
        return smoothstep((t - 0.5) / 0.5)
    if t < 2.6:
        return 1.0
    if t < 3.2:
        return 1.0 - smoothstep((t - 2.6) / 0.6)
    return 0.0

frames = []
for i in range(int(DURATION * FPS) + 1):
    t = i / FPS
    a = envelope(t)

    # 这里是 correction_serious 的安全上半脸版本。
    # 后续你只需要改这里，不要再动 jaw/mouth。
    controls = {
        "CTRL_L_brow_down": {
            "location_offset": [8.0 * a, 8.0 * a, 8.0 * a]
        },
        "CTRL_R_brow_down": {
            "location_offset": [8.0 * a, 8.0 * a, 8.0 * a]
        },
        "CTRL_L_eye_squintInner": {
            "location_offset": [2.5 * a, 2.5 * a, 2.5 * a]
        },
        "CTRL_R_eye_squintInner": {
            "location_offset": [2.5 * a, 2.5 * a, 2.5 * a]
        }
    }

    frames.append({
        "time": round(t, 6),
        "controls": controls
    })

data = {
    "version": 1,
    "mode": "relative_offset_from_cached_base_pose",
    "fps": FPS,
    "duration": DURATION,
    "style": "correction_serious_safe_upperface",
    "note": "Safe overlay. Player caches BaseTransform and applies offsets. No jaw/mouth.",
    "frames": frames
}

OUT.parent.mkdir(parents=True, exist_ok=True)
OUT.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
print("[OK] wrote", OUT)
print("[OK] frames", len(frames), "duration", DURATION)
