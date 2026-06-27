from __future__ import annotations

import argparse
import hashlib
import json
import math
import random
import re
import subprocess
import time
import uuid
from http import HTTPStatus
from pathlib import Path
from typing import Any

import run_server as legacy


STYLE_PROJECT_ROOT = Path("D:/github_proj/metateacher")
DEFAULT_STYLE_PROFILE_PATH = STYLE_PROJECT_ROOT / "outputs" / "profile_event_stats_preview" / "teacher_A" / "style_profile.json"
ACTIVE_STYLE_PROFILE_PATH = DEFAULT_STYLE_PROFILE_PATH
STYLE_UPLOAD_ROOT = legacy.PROJECT_ROOT / "outputs" / "style_uploads"
STYLE_UPLOAD_FRONTEND_PATH = legacy.PROJECT_ROOT / "style_profile_upload.html"
STYLE_EXTRACTOR_SCRIPT = STYLE_PROJECT_ROOT / "teacher_style_profile" / "extract_style.py"
STYLE_LANDMARKER_MODEL = STYLE_PROJECT_ROOT / "teacher_style_profile" / "models" / "face_landmarker.task"
STYLE_EXTRACTOR_PYTHON = Path("D:/anaconda3/envs/py311/python.exe")

STATE_POLICIES: dict[str, dict[str, Any]] = {
    "opening": {
        "blink_rate_multiplier": 1.0,
        "smile_rate_multiplier": 0.20,
        "brow_rate_multiplier": 0.65,
        "smile_baseline_multiplier": 1.0,
        "smile_peak_multiplier": 0.45,
        "brow_peak_multiplier": 0.75,
        "smile_windows": ((0.05, 0.95),),
        "brow_windows": ((0.20, 0.55),),
        "min_smile_events": 0,
        "min_brow_events": 0,
        "suppress_blink_near_brow": False,
    },
    "explanation": {
        "blink_rate_multiplier": 1.0,
        "smile_rate_multiplier": 0.15,
        "brow_rate_multiplier": 0.45,
        "smile_baseline_multiplier": 0.55,
        "smile_peak_multiplier": 0.25,
        "brow_peak_multiplier": 0.50,
        "smile_windows": ((0.10, 0.90),),
        "brow_windows": ((0.25, 0.75),),
        "min_smile_events": 0,
        "min_brow_events": 0,
        "suppress_blink_near_brow": False,
    },
    "emphasis": {
        "blink_rate_multiplier": 0.65,
        "smile_rate_multiplier": 0.0,
        "brow_rate_multiplier": 1.35,
        "smile_baseline_multiplier": 0.25,
        "smile_peak_multiplier": 0.15,
        "brow_peak_multiplier": 1.35,
        "smile_windows": ((0.05, 0.95),),
        "brow_windows": ((0.28, 0.72),),
        "min_smile_events": 0,
        "min_brow_events": 1,
        "suppress_blink_near_brow": True,
    },
    "feedback": {
        "blink_rate_multiplier": 1.20,
        "smile_rate_multiplier": 0.60,
        "brow_rate_multiplier": 0.80,
        "smile_baseline_multiplier": 1.10,
        "smile_peak_multiplier": 0.85,
        "brow_peak_multiplier": 0.65,
        "smile_windows": ((0.08, 0.92),),
        "brow_windows": ((0.22, 0.62),),
        "min_smile_events": 1,
        "min_brow_events": 0,
        "suppress_blink_near_brow": False,
    },
}


def load_style_profile(path: Path) -> dict[str, object]:
    with path.open("r", encoding="utf-8") as handle:
        return json.load(handle)


def clamp01(value: float) -> float:
    return max(0.0, min(1.0, float(value)))


def profile_value(profile: dict[str, object], key: str, default: float) -> float:
    raw = profile.get(key, default)
    if raw is None:
        return default
    try:
        return float(raw)
    except (TypeError, ValueError):
        return default


def nested_profile_value(profile: dict[str, object], section: str, key: str, default: float) -> float:
    raw_section = profile.get(section)
    if not isinstance(raw_section, dict):
        return default
    raw = raw_section.get(key, default)
    if raw is None:
        return default
    try:
        return float(raw)
    except (TypeError, ValueError):
        return default


def optional_profile_value(profile: dict[str, object], key: str) -> float | None:
    raw = profile.get(key)
    if raw is None:
        return None
    try:
        return float(raw)
    except (TypeError, ValueError):
        return None


def style_summary(profile: dict[str, object]) -> dict[str, float]:
    return {
        "blink_rate": profile_value(profile, "blink_rate", 0.0),
        "blink_duration_mean": profile_value(profile, "blink_duration_mean", 0.18),
        "smile_baseline": profile_value(profile, "smile_baseline", 0.03),
        "smile_peak_mean": profile_value(profile, "smile_peak_mean", 0.20),
        "brow_amplitude": profile_value(profile, "brow_amplitude", 0.10),
        "expression_speed": profile_value(profile, "expression_speed", 0.08),
        "expression_variance": profile_value(profile, "expression_variance", 0.0),
    }


def gaze_style_summary(profile: dict[str, object]) -> dict[str, object]:
    raw = profile.get("gaze_style")
    if not isinstance(raw, dict):
        return {
            "gaze_style_reliable": False,
            "eye_contact_ratio": 0.65,
            "gaze_shift_rate": 6.0,
            "gaze_shift_amplitude": 0.04,
            "fixation_duration_mean": 1.5,
            "micro_saccade_strength": 0.035,
            "source": "fallback_no_gaze_style",
        }
    return {
        "gaze_style_reliable": bool(raw.get("gaze_style_reliable", False)),
        "eye_contact_ratio": nested_profile_value(profile, "gaze_style", "eye_contact_ratio", 0.65),
        "gaze_shift_rate": nested_profile_value(profile, "gaze_style", "gaze_shift_rate", 6.0),
        "gaze_shift_amplitude": nested_profile_value(profile, "gaze_style", "gaze_shift_amplitude", 0.04),
        "fixation_duration_mean": nested_profile_value(profile, "gaze_style", "fixation_duration_mean", 1.5),
        "micro_saccade_strength": nested_profile_value(profile, "gaze_style", "micro_saccade_strength", 0.035),
        "gaze_center_x": raw.get("gaze_center_x"),
        "gaze_center_y": raw.get("gaze_center_y"),
        "source": "style_profile.gaze_style",
    }


def gaze_playback_parameters(profile: dict[str, object]) -> dict[str, object]:
    gaze = gaze_style_summary(profile)
    eye_contact_ratio = float(gaze["eye_contact_ratio"])
    shift_rate = float(gaze["gaze_shift_rate"])
    shift_amplitude = float(gaze["gaze_shift_amplitude"])
    micro_strength = float(gaze["micro_saccade_strength"])

    style_motion = max(shift_amplitude, micro_strength)
    contact_damping = max(0.72, min(1.10, 1.10 - 0.35 * eye_contact_ratio))
    yaw_deg = max(0.28, min(1.35, (0.42 + style_motion * 9.5) * contact_damping))
    pitch_deg = max(0.16, min(0.78, yaw_deg * 0.58))
    mean_interval = max(1.6, min(5.0, 60.0 / max(shift_rate, 1.5)))

    return {
        "gaze_style_reliable": gaze["gaze_style_reliable"],
        "eye_contact_ratio": round(eye_contact_ratio, 6),
        "gaze_shift_rate": round(shift_rate, 6),
        "gaze_shift_amplitude": round(shift_amplitude, 6),
        "micro_saccade_strength": round(micro_strength, 6),
        "eye_bone_micro_saccade_yaw_deg": round(yaw_deg, 6),
        "eye_bone_micro_saccade_pitch_deg": round(pitch_deg, 6),
        "micro_saccade_interval_min_sec": round(max(0.8, mean_interval * 0.65), 6),
        "micro_saccade_interval_max_sec": round(max(1.2, mean_interval * 1.35), 6),
        "source": gaze["source"],
        "notes": [
            "Playback keeps eye contact centered; extracted gaze style modulates micro eye motion strength and timing.",
            "Gaze features are proxy-based and not calibrated 3D eye tracking.",
        ],
    }


def event_count_from_rate(rate_per_minute: float, duration_sec: float, minimum: int) -> int:
    expected = max(0.0, rate_per_minute) * duration_sec / 60.0
    return max(minimum, int(round(expected)))


def compress_observed_rate(rate_per_minute: float, max_rate_per_minute: float, saturation_rate_per_minute: float) -> float:
    raw = max(0.0, rate_per_minute)
    if raw <= 0.0:
        return 0.0
    return max_rate_per_minute * (1.0 - math.exp(-raw / max(saturation_rate_per_minute, 1e-6)))


def playback_smile_peak(observed_peak: float) -> float:
    raw = max(0.0, observed_peak)
    return max(0.0, min(0.18, 0.03 + 0.15 * (1.0 - math.exp(-raw / 0.35))))


def playback_blink_rate(observed_rate_per_minute: float) -> tuple[float, str]:
    physiology_floor = 6.0
    style_component = compress_observed_rate(observed_rate_per_minute, 10.0, 12.0)
    return min(18.0, physiology_floor + style_component), "physiology_floor_plus_observed_style"


def inferred_smile_rate(profile: dict[str, object]) -> tuple[float, str]:
    explicit = optional_profile_value(profile, "smile_event_rate")
    if explicit is not None:
        return max(0.0, explicit), "style_profile.smile_event_rate"
    smile_baseline = profile_value(profile, "smile_baseline", 0.03)
    smile_peak = profile_value(profile, "smile_peak_mean", 0.20)
    return 0.5 + 2.0 * clamp01(smile_peak) + 0.5 * clamp01(smile_baseline), "fallback_from_smile_amplitude"


def inferred_brow_rate(profile: dict[str, object]) -> tuple[float, str]:
    explicit = optional_profile_value(profile, "brow_event_rate")
    if explicit is not None:
        return max(0.0, explicit), "style_profile.brow_event_rate"
    brow_amplitude = profile_value(profile, "brow_amplitude", 0.10)
    return 0.3 + 2.0 * clamp01(brow_amplitude), "fallback_from_brow_amplitude"


def inferred_smile_duration(profile: dict[str, object], expression_speed: float) -> tuple[float, str]:
    explicit = optional_profile_value(profile, "smile_duration_mean")
    if explicit is not None and explicit > 0.0:
        return max(0.35, min(4.0, explicit)), "style_profile.smile_duration_mean"
    return max(0.75, min(2.2, 1.8 - expression_speed * 6.0)), "fallback_from_expression_speed"


def inferred_brow_duration(profile: dict[str, object], expression_speed: float) -> tuple[float, str]:
    explicit = optional_profile_value(profile, "brow_duration_mean")
    if explicit is not None and explicit > 0.0:
        return max(0.25, min(3.0, explicit)), "style_profile.brow_duration_mean"
    return max(0.45, min(1.5, 1.1 - expression_speed * 3.0)), "fallback_from_expression_speed"


def stable_seed(profile: dict[str, object], state: str) -> int:
    payload = json.dumps({"state": state, "style_summary": style_summary(profile)}, sort_keys=True)
    return int(hashlib.sha1(payload.encode("utf-8")).hexdigest()[:8], 16)


def expression_variability(expression_variance: float) -> float:
    if expression_variance <= 0.0:
        return 0.03
    return max(0.03, min(0.12, math.sqrt(expression_variance)))


def evenly_spaced_centers(count: int, windows: tuple[tuple[float, float], ...], duration_sec: float) -> list[float]:
    if count <= 0:
        return []
    absolute_windows = [(duration_sec * start, duration_sec * end) for start, end in windows]
    if len(absolute_windows) == 1:
        start, end = absolute_windows[0]
        if count == 1:
            return [0.5 * (start + end)]
        step = (end - start) / float(count - 1)
        return [start + step * index for index in range(count)]

    centers: list[float] = []
    remaining = count
    for index, (start, end) in enumerate(absolute_windows):
        if index == len(absolute_windows) - 1:
            local_count = remaining
        else:
            local_count = max(1, int(round(count / len(absolute_windows))))
            remaining -= local_count
        if local_count == 1:
            centers.append(0.5 * (start + end))
        else:
            step = (end - start) / float(local_count - 1)
            centers.extend(start + step * local_index for local_index in range(local_count))
    return sorted(centers[:count])


def jitter_centers(
    centers: list[float],
    windows: tuple[tuple[float, float], ...],
    duration_sec: float,
    event_duration: float,
    jitter_sec: float,
    rng: random.Random,
) -> list[float]:
    if not centers:
        return []
    absolute_windows = [(duration_sec * start, duration_sec * end) for start, end in windows]
    jittered: list[float] = []
    for center in centers:
        shifted = center + rng.uniform(-jitter_sec, jitter_sec)
        containing = next(((start, end) for start, end in absolute_windows if start <= center <= end), None)
        if containing is not None:
            start, end = containing
            half = event_duration * 0.5
            low = min(end, start + half)
            high = max(low, end - half)
            shifted = max(low, min(high, shifted))
        jittered.append(shifted)
    return sorted(jittered)


def varied_value(base: float, variability: float, rng: random.Random, minimum: float, maximum: float) -> float:
    factor = 1.0 + rng.uniform(-variability, variability)
    return max(minimum, min(maximum, base * factor))


def avoid_windows(times: list[float], blocked: list[tuple[float, float]], duration_sec: float) -> list[float]:
    adjusted: list[float] = []
    for time_sec in times:
        current = time_sec
        for start, end in blocked:
            if start <= current <= end:
                left = max(0.0, start - 0.25)
                right = min(duration_sec, end + 0.25)
                current = left if abs(current - left) <= abs(right - current) else right
        adjusted.append(current)
    return sorted(adjusted)


def build_state_events(profile: dict[str, object], duration_sec: float, state: str) -> tuple[list[dict[str, object]], dict[str, object]]:
    policy = STATE_POLICIES[state]
    summary = style_summary(profile)
    rng = random.Random(stable_seed(profile, state))

    observed_blink_rate = max(0.0, summary["blink_rate"])
    natural_blink_rate, blink_rate_source = playback_blink_rate(observed_blink_rate)
    blink_duration = max(0.10, min(0.45, summary["blink_duration_mean"]))
    smile_rate, smile_rate_source = inferred_smile_rate(profile)
    brow_rate, brow_rate_source = inferred_brow_rate(profile)
    smile_duration, smile_duration_source = inferred_smile_duration(profile, summary["expression_speed"])
    brow_duration, brow_duration_source = inferred_brow_duration(profile, summary["expression_speed"])

    expression_speed = summary["expression_speed"]
    edge = max(0.08, min(0.28, 0.30 - expression_speed * 1.8))
    variability = expression_variability(summary["expression_variance"])
    jitter_sec = max(0.12, min(0.30, 0.12 + variability * 1.5))
    smile_baseline = clamp01(summary["smile_baseline"] * float(policy["smile_baseline_multiplier"]))
    conversational_smile_peak = playback_smile_peak(summary["smile_peak_mean"])
    smile_peak = clamp01(max(summary["smile_baseline"], conversational_smile_peak * float(policy["smile_peak_multiplier"])))
    brow_peak = clamp01(summary["brow_amplitude"] * float(policy["brow_peak_multiplier"]))

    blink_count = event_count_from_rate(
        natural_blink_rate * float(policy["blink_rate_multiplier"]),
        duration_sec,
        minimum=1 if duration_sec >= 3.0 else 0,
    )
    playback_smile_rate = compress_observed_rate(smile_rate, 18.0, 24.0)
    playback_brow_rate = compress_observed_rate(brow_rate, 12.0, 18.0)
    smile_count = event_count_from_rate(
        playback_smile_rate * float(policy["smile_rate_multiplier"]),
        duration_sec,
        int(policy["min_smile_events"]),
    )
    brow_count = event_count_from_rate(
        playback_brow_rate * float(policy["brow_rate_multiplier"]),
        duration_sec,
        int(policy["min_brow_events"]),
    )

    smile_windows = tuple(policy["smile_windows"])
    brow_windows = tuple(policy["brow_windows"])
    smile_centers = jitter_centers(
        evenly_spaced_centers(smile_count, smile_windows, duration_sec),
        smile_windows,
        duration_sec,
        smile_duration,
        jitter_sec,
        rng,
    )
    brow_centers = jitter_centers(
        evenly_spaced_centers(brow_count, brow_windows, duration_sec),
        brow_windows,
        duration_sec,
        brow_duration,
        jitter_sec,
        rng,
    )

    events: list[dict[str, object]] = []
    if smile_baseline > 0.0:
        events.append(
            {
                "type": "smile_baseline",
                "start": 0.0,
                "duration": round(duration_sec, 4),
                "peak": round(smile_baseline, 4),
                "edge": round(min(max(edge, 0.12), max(duration_sec * 0.15, 0.12)), 4),
                "reason": f"{state} state plus teacher smile baseline",
                "driven_by": ["smile_baseline"],
            }
        )

    for center in smile_centers:
        local_duration = varied_value(smile_duration, variability, rng, 0.35, min(4.0, duration_sec))
        local_peak = varied_value(smile_peak, variability * 0.75, rng, smile_baseline, 1.0)
        start = max(0.0, min(max(0.0, duration_sec - local_duration), center - local_duration * 0.5))
        events.append(
            {
                "type": "smile",
                "start": round(start, 4),
                "duration": round(local_duration, 4),
                "peak": round(local_peak, 4),
                "edge": round(edge, 4),
                "reason": f"{state} state plus teacher smile profile",
                "driven_by": [
                    "smile_baseline",
                    "smile_peak_mean",
                    smile_rate_source,
                    smile_duration_source,
                    "expression_speed",
                ],
            }
        )

    for center in brow_centers:
        local_duration = varied_value(brow_duration, variability, rng, 0.25, min(3.0, duration_sec))
        local_peak = varied_value(brow_peak, variability * 0.75, rng, 0.0, 1.0)
        start = max(0.0, min(max(0.0, duration_sec - local_duration), center - local_duration * 0.5))
        events.append(
            {
                "type": "brow",
                "start": round(start, 4),
                "duration": round(local_duration, 4),
                "peak": round(local_peak, 4),
                "edge": round(edge, 4),
                "reason": f"{state} state plus teacher brow profile",
                "driven_by": [
                    "brow_amplitude",
                    brow_rate_source,
                    brow_duration_source,
                    "expression_speed",
                ],
            }
        )

    blocked_windows = [
        (float(event["start"]), float(event["start"]) + float(event["duration"]))
        for event in events
        if event["type"] == "brow" and bool(policy["suppress_blink_near_brow"])
    ]
    blink_centers = jitter_centers(
        evenly_spaced_centers(blink_count, ((0.12, 0.88),), duration_sec),
        ((0.12, 0.88),),
        duration_sec,
        blink_duration,
        jitter_sec,
        rng,
    )
    blink_centers = avoid_windows(blink_centers, blocked_windows, duration_sec)
    for center in blink_centers:
        local_duration = varied_value(blink_duration, variability * 0.5, rng, 0.10, 0.45)
        start = max(0.0, min(max(0.0, duration_sec - local_duration), center - local_duration * 0.5))
        events.append(
            {
                "type": "blink",
                "start": round(start, 4),
                "duration": round(local_duration, 4),
                "peak": 1.0,
                "reason": f"{state} state plus teacher blink profile",
                "driven_by": ["blink_rate", "blink_duration_mean"],
            }
        )

    metadata = {
        "planner": "profile_driven_state_scheduler_v2",
        "state": state,
        "style_summary": summary,
        "gaze_style": gaze_style_summary(profile),
        "derived_parameters": {
            "blink_count": blink_count,
            "observed_blink_rate_per_min": round(observed_blink_rate, 6),
            "playback_blink_rate_per_min": round(natural_blink_rate, 6),
            "blink_rate_source": blink_rate_source,
            "smile_count": smile_count,
            "brow_count": brow_count,
            "smile_rate_per_min": round(smile_rate, 6),
            "smile_rate_source": smile_rate_source,
            "playback_smile_rate_per_min": round(playback_smile_rate, 6),
            "observed_smile_peak": round(summary["smile_peak_mean"], 6),
            "playback_smile_peak": round(conversational_smile_peak, 6),
            "brow_rate_per_min": round(brow_rate, 6),
            "brow_rate_source": brow_rate_source,
            "playback_brow_rate_per_min": round(playback_brow_rate, 6),
            "smile_duration_sec": round(smile_duration, 6),
            "smile_duration_source": smile_duration_source,
            "brow_duration_sec": round(brow_duration, 6),
            "brow_duration_source": brow_duration_source,
            "edge_sec": round(edge, 6),
            "smile_baseline_playback": round(smile_baseline, 6),
            "event_variability": round(variability, 6),
            "timing_jitter_sec": round(jitter_sec, 6),
            "gaze_playback": gaze_playback_parameters(profile),
        },
    }
    return sorted(events, key=lambda event: (float(event["start"]), str(event["type"]))), metadata


def build_timeline_events(
    profile: dict[str, object],
    duration_sec: float,
    segments: list[tuple[str, float, float]],
) -> tuple[list[dict[str, object]], dict[str, object]]:
    all_events: list[dict[str, object]] = []
    segment_metadata: list[dict[str, object]] = []
    summary = style_summary(profile)
    timeline_rng = random.Random(stable_seed(profile, "timeline"))

    for state, start_sec, end_sec in segments:
        local_events, local_metadata = build_state_events(profile, end_sec - start_sec, state)
        for event in local_events:
            if event["type"] == "blink":
                continue
            shifted = dict(event)
            shifted["start"] = round(float(event["start"]) + start_sec, 4)
            shifted["segment_state"] = state
            all_events.append(shifted)
        segment_metadata.append(
            {
                "state": state,
                "start_sec": round(start_sec, 4),
                "end_sec": round(end_sec, 4),
                "duration_sec": round(end_sec - start_sec, 4),
                "derived_parameters": local_metadata["derived_parameters"],
            }
        )

    observed_blink_rate = max(0.0, summary["blink_rate"])
    natural_blink_rate, blink_rate_source = playback_blink_rate(observed_blink_rate)
    weighted_blink_multiplier = sum(
        (end_sec - start_sec) * float(STATE_POLICIES[state]["blink_rate_multiplier"])
        for state, start_sec, end_sec in segments
    ) / max(duration_sec, 1e-6)
    timeline_blink_count = event_count_from_rate(
        natural_blink_rate * weighted_blink_multiplier,
        duration_sec,
        minimum=1 if duration_sec >= 3.0 else 0,
    )
    variability = expression_variability(summary["expression_variance"])
    jitter_sec = max(0.12, min(0.30, 0.12 + variability * 1.5))
    blink_duration = max(0.10, min(0.45, summary["blink_duration_mean"]))
    blocked_windows = [
        (float(event["start"]), float(event["start"]) + float(event["duration"]))
        for event in all_events
        if event["type"] == "brow"
        and bool(STATE_POLICIES[str(event.get("segment_state", "explanation"))]["suppress_blink_near_brow"])
    ]
    blink_centers = jitter_centers(
        evenly_spaced_centers(timeline_blink_count, ((0.12, 0.88),), duration_sec),
        ((0.12, 0.88),),
        duration_sec,
        blink_duration,
        jitter_sec,
        timeline_rng,
    )
    blink_centers = avoid_windows(blink_centers, blocked_windows, duration_sec)
    for center in blink_centers:
        local_duration = varied_value(blink_duration, variability * 0.5, timeline_rng, 0.10, 0.45)
        start = max(0.0, min(max(0.0, duration_sec - local_duration), center - local_duration * 0.5))
        all_events.append(
            {
                "type": "blink",
                "start": round(start, 4),
                "duration": round(local_duration, 4),
                "peak": 1.0,
                "reason": "timeline-wide blink schedule plus teacher blink profile",
                "driven_by": ["blink_rate", "blink_duration_mean"],
            }
        )

    metadata = {
        "planner": "profile_driven_timeline_scheduler_v1",
        "state": "timeline",
        "style_summary": summary,
        "gaze_style": gaze_style_summary(profile),
        "gaze_playback": gaze_playback_parameters(profile),
        "segments": segment_metadata,
        "timeline_blink_parameters": {
            "observed_blink_rate_per_min": round(observed_blink_rate, 6),
            "playback_blink_rate_per_min": round(natural_blink_rate, 6),
            "blink_rate_source": blink_rate_source,
            "weighted_state_multiplier": round(weighted_blink_multiplier, 6),
            "blink_count": timeline_blink_count,
        },
        "notes": [
            "Timeline mode composes multiple teaching states into one answer-level behavior plan.",
            "Each segment still uses the same teacher profile; the segment state only changes how that profile is expressed.",
            "Blink events are scheduled once over the full answer timeline so short semantic segments do not accidentally erase natural blinking.",
            "This runtime backend implementation is standard-library only so the dialogue server can keep its zero-install startup path.",
        ],
    }
    return sorted(all_events, key=lambda event: (float(event["start"]), str(event["type"]))), metadata


def infer_timeline_segments(reply_text: str, duration_sec: float) -> list[tuple[str, float, float]]:
    """Create a small answer-level teaching-state timeline from reply text."""
    duration_sec = max(1.0, float(duration_sec))
    if duration_sec <= 2.0:
        return [("feedback", 0.0, duration_sec)]

    units = legacy.split_text_units(reply_text)
    has_emphasis_cue = len(units) >= 2 or any(
        marker in reply_text for marker in ("重点", "注意", "关键", "首先", "其次", "必须", "所以", "因此", "！", "!", "？", "?")
    )

    opening_end = round(min(1.0, max(0.6, duration_sec * 0.15)), 3)
    feedback_duration = round(min(1.2, max(0.8, duration_sec * 0.18)), 3)
    feedback_start = round(max(opening_end, duration_sec - feedback_duration), 3)

    if has_emphasis_cue and feedback_start - opening_end >= 1.6:
        emphasis_duration = round(min(1.2, max(0.8, duration_sec * 0.16)), 3)
        emphasis_start = round(max(opening_end + 0.6, feedback_start - emphasis_duration), 3)
        return [
            ("opening", 0.0, opening_end),
            ("explanation", opening_end, emphasis_start),
            ("emphasis", emphasis_start, feedback_start),
            ("feedback", feedback_start, duration_sec),
        ]

    return [
        ("opening", 0.0, opening_end),
        ("explanation", opening_end, feedback_start),
        ("feedback", feedback_start, duration_sec),
    ]


def planner_event_to_ue_event(event: dict[str, object]) -> dict[str, object] | None:
    event_type = str(event.get("type", ""))
    duration_sec = max(0.0, float(event.get("duration", 0.0)))
    if duration_sec <= 0.0:
        return None

    start_sec = max(0.0, float(event.get("start", 0.0)))
    peak_value = clamp01(float(event.get("peak", 0.0)))
    source_reason = str(event.get("reason", "profile-driven planner event"))

    if event_type == "blink":
        ue_event_type = "blink"
        curve_names = ["EyeBlinkLeft", "EyeBlinkRight"]
        attack_sec = round(duration_sec * 0.4, 4)
        release_sec = round(duration_sec * 0.6, 4)
    elif event_type in ("smile", "smile_baseline"):
        ue_event_type = "smile"
        curve_names = ["MouthSmileLeft", "MouthSmileRight"]
        edge = min(max(float(event.get("edge", 0.2)), 0.0), duration_sec * 0.45)
        attack_sec = round(edge, 4)
        release_sec = round(edge, 4)
    elif event_type == "brow":
        ue_event_type = "brow_raise"
        curve_names = ["BrowInnerUp"]
        edge = min(max(float(event.get("edge", 0.2)), 0.0), duration_sec * 0.45)
        attack_sec = round(edge, 4)
        release_sec = round(edge, 4)
    else:
        return None

    converted = {
        "event_type": ue_event_type,
        "curve_names": curve_names,
        "start_sec": round(start_sec, 4),
        "duration_sec": round(duration_sec, 4),
        "peak_value": round(peak_value, 4),
        "attack_sec": attack_sec,
        "release_sec": release_sec,
        "source_reason": source_reason,
        "planner_event_type": event_type,
    }
    if "segment_state" in event:
        converted["segment_state"] = event["segment_state"]
    return converted


def build_profiled_face_behavior_plan(reply_text: str, duration_sec: float, style_profile_path: Path) -> dict[str, Any]:
    profile = load_style_profile(style_profile_path)
    segments = infer_timeline_segments(reply_text, duration_sec)
    planner_events, planner_metadata = build_timeline_events(profile, duration_sec, segments)
    ue_events = [converted for event in planner_events if (converted := planner_event_to_ue_event(event)) is not None]

    return {
        "schema_version": "1.0",
        "duration_sec": round(max(1.0, float(duration_sec)), 3),
        "source": "MetaTeacherDialogueBackendProfiled",
        "target_system": "Unreal Engine MetaHuman ARKit curves",
        "style_profile_path": legacy.to_ue_path(style_profile_path),
        "timeline_segments": [
            {"state": state, "start_sec": round(start, 3), "end_sec": round(end, 3)}
            for state, start, end in segments
        ],
        "planner_metadata": planner_metadata,
        "events": ue_events,
        "warnings": [
            "Profile-driven face plan generated from extracted teacher style profile; text-to-state timeline is still heuristic."
        ],
    }


def build_calm_head_motion_plan(reply_text: str, duration_sec: float, style_profile: dict[str, object]) -> dict[str, Any]:
    """Keep speech head motion empty for now; UE idle motion is smoother than sparse speech impulses."""
    duration_sec = max(1.0, float(duration_sec))

    return {
        "schema_version": "1.0",
        "duration_sec": round(duration_sec, 3),
        "source": "MetaTeacherDialogueBackendProfiled",
        "reply_text_preview": reply_text[:80],
        "gaze_style_playback": gaze_playback_parameters(style_profile),
        "events": [],
    }


def build_profiled_teacher_behavior_plan(reply_text: str, duration_sec: float, style_profile_path: Path) -> dict[str, Any]:
    style_profile = load_style_profile(style_profile_path)
    face_plan = build_profiled_face_behavior_plan(reply_text, duration_sec, style_profile_path)
    head_plan = build_calm_head_motion_plan(reply_text, duration_sec, style_profile)
    face_events = face_plan["events"]
    head_events = head_plan["events"]
    all_events: list[dict[str, Any]] = []

    for event in face_events:
        item = dict(event)
        item["motion_domain"] = "face"
        all_events.append(item)
    for event in head_events:
        item = dict(event)
        item["motion_domain"] = "head"
        all_events.append(item)

    return {
        "schema_version": "1.0",
        "duration_sec": round(max(1.0, float(duration_sec)), 3),
        "source": "MetaTeacherDialogueBackendProfiled",
        "target_system": "Unreal Engine MetaHuman A2F plus profile-driven ARKit behavior curves plus body head look",
        "reply_text_preview": reply_text[:80],
        "style_profile_path": face_plan["style_profile_path"],
        "timeline_segments": face_plan["timeline_segments"],
        "planner_metadata": face_plan["planner_metadata"],
        "gaze_style_playback": head_plan["gaze_style_playback"],
        "face_events": face_events,
        "head_events": head_events,
        "events": all_events,
        "warnings": face_plan["warnings"],
    }


def write_profiled_behavior_plans(reply_text: str, wav_path: Path) -> tuple[bool, dict[str, str], float]:
    duration_sec = legacy.get_wav_duration_sec(wav_path)
    teacher_plan = build_profiled_teacher_behavior_plan(reply_text, duration_sec, ACTIVE_STYLE_PROFILE_PATH)
    face_plan = {
        "schema_version": "1.0",
        "duration_sec": teacher_plan["duration_sec"],
        "source": teacher_plan["source"],
        "target_system": "Unreal Engine MetaHuman ARKit curves",
        "style_profile_path": teacher_plan["style_profile_path"],
        "timeline_segments": teacher_plan["timeline_segments"],
        "planner_metadata": teacher_plan["planner_metadata"],
        "events": teacher_plan["face_events"],
        "warnings": teacher_plan["warnings"],
    }
    head_plan = {
        "schema_version": "1.0",
        "duration_sec": teacher_plan["duration_sec"],
        "source": teacher_plan["source"],
        "reply_text_preview": teacher_plan["reply_text_preview"],
        "gaze_style_playback": teacher_plan.get("gaze_style_playback", {}),
        "events": teacher_plan["head_events"],
    }

    try:
        legacy.UE_META_TEACHER_DIR.mkdir(parents=True, exist_ok=True)
        legacy.UE_TEACHER_PLAN_PATH.write_text(json.dumps(teacher_plan, ensure_ascii=False, indent=2), encoding="utf-8")
        legacy.UE_FACE_PLAN_PATH.write_text(json.dumps(face_plan, ensure_ascii=False, indent=2), encoding="utf-8")
        legacy.UE_HEAD_PLAN_PATH.write_text(json.dumps(head_plan, ensure_ascii=False, indent=2), encoding="utf-8")
        return True, {
            "teacher_behavior_plan_path": legacy.to_ue_path(legacy.UE_TEACHER_PLAN_PATH),
            "face_behavior_plan_path": legacy.to_ue_path(legacy.UE_FACE_PLAN_PATH),
            "head_motion_plan_path": legacy.to_ue_path(legacy.UE_HEAD_PLAN_PATH),
        }, duration_sec
    except Exception:
        return False, {}, duration_sec


def sanitize_upload_name(filename: str) -> str:
    name = Path(filename or "teacher_video.mp4").name
    stem = "".join(ch if ch.isalnum() or ch in ("-", "_") else "_" for ch in Path(name).stem).strip("_")
    suffix = Path(name).suffix.lower() or ".mp4"
    return f"{stem or 'teacher_video'}{suffix}"


def summarize_style_profile(profile: dict[str, Any]) -> dict[str, Any]:
    return {
        "stable_profile_reliable": bool(profile.get("stable_profile_reliable", False)),
        "face_detection_rate": profile.get("face_detection_rate"),
        "stable_face_duration_sec": profile.get("stable_face_duration_sec"),
        "blink_rate": profile.get("blink_rate"),
        "smile_peak_mean": profile.get("smile_peak_mean"),
        "brow_amplitude": profile.get("brow_amplitude"),
        "expression_speed": profile.get("expression_speed"),
        "expression_variance": profile.get("expression_variance"),
        "gaze_style": profile.get("gaze_style") or {},
        "warnings": profile.get("warnings") or [],
    }


def parse_multipart_video(body: bytes, content_type: str) -> tuple[str, bytes]:
    marker = "boundary="
    if marker not in content_type:
        raise ValueError("Missing multipart boundary")
    boundary = content_type.split(marker, 1)[1].strip().strip('"')
    if not boundary:
        raise ValueError("Empty multipart boundary")

    delimiter = ("--" + boundary).encode("utf-8")
    for part in body.split(delimiter):
        if b'name="video"' not in part or b"filename=" not in part:
            continue
        header_blob, separator, payload = part.partition(b"\r\n\r\n")
        if not separator:
            continue
        header_text = header_blob.decode("utf-8", errors="replace")
        match = re.search(r'filename="([^"]+)"', header_text)
        filename = match.group(1) if match else "teacher_video.mp4"
        return filename, payload.rstrip(b"\r\n")
    raise ValueError("Multipart field 'video' not found")


class ProfiledDialogueBackend(legacy.DialogueBackend):
    def __init__(self, *args: Any, **kwargs: Any):
        super().__init__(*args, **kwargs)
        self.last_style_job: dict[str, Any] | None = None
        self.pending_system_messages_by_session: dict[str, list[str]] = {}
        self.style_revision = 0
        self.latest_style_notice = ""

    def current_style_payload(self) -> dict[str, Any]:
        profile_path = ACTIVE_STYLE_PROFILE_PATH
        profile: dict[str, Any] = {}
        if profile_path.exists():
            try:
                profile = json.loads(profile_path.read_text(encoding="utf-8"))
            except Exception:
                profile = {}
        return {
            "ok": True,
            "active_style_profile_path": legacy.to_ue_path(profile_path),
            "summary": summarize_style_profile(profile) if profile else {},
            "last_style_job": self.last_style_job,
            "style_revision": self.style_revision,
            "style_notice": self.latest_style_notice,
            "available_teacher_styles": [
                {"id": style_id, "label": legacy.teacher_style_label(style_id)}
                for style_id in legacy.TEACHER_STYLE_PROMPTS
            ],
            "selected_teacher_styles": self.teacher_style_by_session,
        }

    def handle_style_select(self, payload: dict[str, Any]) -> dict[str, Any]:
        response = super().handle_style_select(payload)
        self.style_revision += 1
        self.latest_style_notice = f"Teacher style selected: {response['teacher_style_label']}"
        self.pending_system_messages_by_session.setdefault(response["session_id"], []).append(self.latest_style_notice)
        return {
            **response,
            "style_revision": self.style_revision,
            "style_notice": self.latest_style_notice,
        }

    def handle_style_upload(self, filename: str, file_bytes: bytes) -> dict[str, Any]:
        global ACTIVE_STYLE_PROFILE_PATH

        if not file_bytes:
            return {"ok": False, "error": "Uploaded video is empty."}
        if not STYLE_EXTRACTOR_SCRIPT.exists():
            return {"ok": False, "error": f"Extractor script not found: {STYLE_EXTRACTOR_SCRIPT}"}
        if not STYLE_EXTRACTOR_PYTHON.exists():
            return {"ok": False, "error": f"Extractor Python not found: {STYLE_EXTRACTOR_PYTHON}"}

        job_id = f"{time.strftime('%Y%m%d_%H%M%S')}_{uuid.uuid4().hex[:8]}"
        safe_name = sanitize_upload_name(filename)
        job_dir = STYLE_UPLOAD_ROOT / job_id
        video_dir = job_dir / "input"
        output_dir = job_dir / "style_profile"
        video_dir.mkdir(parents=True, exist_ok=True)
        output_dir.mkdir(parents=True, exist_ok=True)
        video_path = video_dir / safe_name
        video_path.write_bytes(file_bytes)

        command = [
            str(STYLE_EXTRACTOR_PYTHON),
            str(STYLE_EXTRACTOR_SCRIPT),
            str(video_path),
            "--output-dir",
            str(output_dir),
            "--sample-fps",
            "10",
            "--min-stable-duration",
            "25",
            "--min-stable-segments",
            "1",
            "--landmarker-model",
            str(STYLE_LANDMARKER_MODEL),
        ]
        result = subprocess.run(
            command,
            cwd=str(STYLE_PROJECT_ROOT),
            capture_output=True,
            text=True,
            timeout=1800,
        )
        profile_path = output_dir / "style_profile.json"
        if result.returncode != 0 or not profile_path.exists():
            error_tail = (result.stderr or result.stdout or "").strip()[-1200:]
            self.last_style_job = {
                "job_id": job_id,
                "ok": False,
                "video_path": legacy.to_ue_path(video_path),
                "output_dir": legacy.to_ue_path(output_dir),
                "error": error_tail or f"Extractor exited with {result.returncode}",
            }
            return {"ok": False, **self.last_style_job}

        profile = json.loads(profile_path.read_text(encoding="utf-8"))
        summary = summarize_style_profile(profile)
        activated = bool(summary["stable_profile_reliable"])
        if activated:
            ACTIVE_STYLE_PROFILE_PATH = profile_path
            self.style_revision += 1
            self.latest_style_notice = "已切换到新教师风格，后续回答将按该风格生成表情。"
            self.pending_system_messages_by_session.setdefault("default", []).append(self.latest_style_notice)

        self.last_style_job = {
            "job_id": job_id,
            "ok": True,
            "activated": activated,
            "video_path": legacy.to_ue_path(video_path),
            "output_dir": legacy.to_ue_path(output_dir),
            "style_profile_path": legacy.to_ue_path(profile_path),
            "summary": summary,
            "extractor_stdout_tail": result.stdout.strip()[-1200:],
        }
        return {
            "ok": True,
            "activated": activated,
            "active_style_profile_path": legacy.to_ue_path(ACTIVE_STYLE_PROFILE_PATH),
            **self.last_style_job,
        }

    def handle_chat(self, payload: dict[str, Any]) -> dict[str, Any]:
        session_id = str(payload.get("session_id") or "default")
        response = super().handle_chat(payload)
        pending_messages = self.pending_system_messages_by_session.pop(session_id, [])
        if pending_messages:
            response["system_messages"] = pending_messages
        return response


def make_profiled_handler(backend: ProfiledDialogueBackend):
    class MetaTeacherProfiledRequestHandler(legacy.BaseHTTPRequestHandler):
        server_version = "MetaTeacherProfiledDialogueBackend/0.2"

        def _send_json(self, status_code: int, data: dict[str, Any]) -> None:
            body = json.dumps(data, ensure_ascii=False, indent=2).encode("utf-8")
            self.send_response(status_code)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Access-Control-Allow-Origin", "*")
            self.send_header("Access-Control-Allow-Headers", "Content-Type")
            self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def _send_html(self, html: str) -> None:
            body = html.encode("utf-8")
            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_OPTIONS(self) -> None:
            self._send_json(200, {"ok": True})

        def do_GET(self) -> None:
            if self.path in ("/", "/health"):
                self._send_json(
                    200,
                    {
                        "ok": True,
                        "service": "MetaTeacher profiled dialogue backend",
                        "chat_endpoint": "/chat",
                        "style_upload_page": "/style",
                        "style_upload_endpoint": "/style/upload",
                        "current_style_endpoint": "/style/current",
                        "style_select_endpoint": "/style/select",
                        "llm_provider": backend.llm_provider,
                        "ollama_model": backend.ollama_model,
                    },
                )
                return
            if self.path == "/style":
                self._send_html(STYLE_UPLOAD_FRONTEND_PATH.read_text(encoding="utf-8"))
                return
            if self.path == "/style/current":
                self._send_json(200, backend.current_style_payload())
                return
            self._send_json(404, {"ok": False, "error": f"Unknown path: {self.path}"})

        def do_POST(self) -> None:
            if self.path == "/chat":
                try:
                    content_length = int(self.headers.get("Content-Length", "0"))
                    raw_body = self.rfile.read(content_length).decode("utf-8")
                    payload = json.loads(raw_body) if raw_body else {}
                    response = backend.handle_chat(payload)
                except Exception as exc:
                    self._send_json(500, {"ok": False, "error": str(exc)})
                    return
                self._send_json(200, response)
                return

            if self.path == "/style/select":
                try:
                    content_length = int(self.headers.get("Content-Length", "0"))
                    raw_body = self.rfile.read(content_length).decode("utf-8")
                    payload = json.loads(raw_body) if raw_body else {}
                    response = backend.handle_style_select(payload)
                except Exception as exc:
                    self._send_json(400, {"ok": False, "error": str(exc)})
                    return
                self._send_json(200, response)
                return

            if self.path == "/style/upload":
                try:
                    content_length = int(self.headers.get("Content-Length", "0"))
                    body = self.rfile.read(content_length)
                    filename, payload = parse_multipart_video(body, self.headers.get("Content-Type", ""))
                    response = backend.handle_style_upload(filename, payload)
                    self._send_json(200 if response.get("ok") else 400, response)
                except Exception as exc:
                    self._send_json(400, {"ok": False, "error": str(exc)})
                return

            self._send_json(404, {"ok": False, "error": f"Unknown path: {self.path}"})

        def log_message(self, fmt: str, *args: Any) -> None:
            message = fmt % args
            if "GET /style/current" in message:
                return
            print(f"[{time.strftime('%H:%M:%S')}] {self.address_string()} - {message}")

    return MetaTeacherProfiledRequestHandler


def main() -> None:
    global ACTIVE_STYLE_PROFILE_PATH

    parser = argparse.ArgumentParser(description="MetaTeacher local dialogue backend with profile-driven face behavior.")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--no-tts", action="store_true", help="Return JSON without generating a wav file.")
    parser.add_argument("--llm-provider", choices=("ollama", "mock"), default="ollama")
    parser.add_argument("--ollama-url", default=legacy.DEFAULT_OLLAMA_URL)
    parser.add_argument("--ollama-model", default=legacy.DEFAULT_OLLAMA_MODEL)
    parser.add_argument("--ollama-timeout", type=float, default=120.0)
    parser.add_argument("--max-history-turns", type=int, default=4)
    parser.add_argument("--style-profile", default=str(DEFAULT_STYLE_PROFILE_PATH))
    parser.add_argument("--tts-engine", choices=("edge", "sapi"), default=legacy.DEFAULT_TTS_ENGINE)
    parser.add_argument("--edge-tts-voice", default=legacy.DEFAULT_EDGE_TTS_VOICE)
    parser.add_argument("--edge-tts-rate", default=legacy.DEFAULT_EDGE_TTS_RATE)
    parser.add_argument("--edge-tts-pitch", default=legacy.DEFAULT_EDGE_TTS_PITCH)
    parser.add_argument("--edge-tts-sample-rate", type=int, default=legacy.DEFAULT_EDGE_TTS_SAMPLE_RATE)
    args = parser.parse_args()

    ACTIVE_STYLE_PROFILE_PATH = Path(args.style_profile)
    if not ACTIVE_STYLE_PROFILE_PATH.exists():
        raise FileNotFoundError(f"Style profile not found: {ACTIVE_STYLE_PROFILE_PATH}")

    legacy.write_behavior_plans = write_profiled_behavior_plans
    legacy.TTS_OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    backend = ProfiledDialogueBackend(
        enable_tts=not args.no_tts,
        llm_provider=args.llm_provider,
        ollama_model=args.ollama_model,
        ollama_url=args.ollama_url,
        ollama_timeout_sec=args.ollama_timeout,
        max_history_turns=args.max_history_turns,
        tts_engine=args.tts_engine,
        edge_tts_voice=args.edge_tts_voice,
        edge_tts_rate=args.edge_tts_rate,
        edge_tts_pitch=args.edge_tts_pitch,
        edge_tts_sample_rate=args.edge_tts_sample_rate,
    )
    server = legacy.ThreadingHTTPServer((args.host, args.port), make_profiled_handler(backend))

    print(f"MetaTeacher profiled dialogue backend listening on http://{args.host}:{args.port}")
    print(f"LLM provider: {args.llm_provider}")
    if args.llm_provider == "ollama":
        print(f"Ollama: {args.ollama_model} at {args.ollama_url}")
    print(f"TTS: {args.tts_engine}")
    if args.tts_engine == "edge":
        print(f"Edge voice: {args.edge_tts_voice}, rate={args.edge_tts_rate}, pitch={args.edge_tts_pitch}, sample_rate={args.edge_tts_sample_rate}")
    print(f"Style profile: {legacy.to_ue_path(ACTIVE_STYLE_PROFILE_PATH)}")
    print(f"Style upload page: http://{args.host}:{args.port}/style")
    print("POST /chat with JSON: {\"session_id\":\"default\", \"user_text\":\"hello\"}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopping backend.")
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
