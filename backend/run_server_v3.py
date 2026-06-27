from __future__ import annotations

import argparse
import json
import math
import sys
import threading
import time
import wave
from pathlib import Path
from typing import Any

import numpy as np

import run_server as legacy
import run_server_profiled


DATASET_ROOT = Path(r"E:\SyntheticTeacherExpressionDataset_EduChatV4")
DATASET_SCRIPTS = DATASET_ROOT / "scripts"
UE_SCRIPTS = Path(r"D:\ue_proj\ccc\Saved\MetaTeacher\scripts")
DEFAULT_MODEL_PATH = DATASET_ROOT / "teacher_style_residual_v3" / "teacher_style_residual_v3.pt"
DEFAULT_NEUTRAL_PATH = DATASET_ROOT / "label_results" / "sample_000001" / "neutral" / "sample_000001_neutral.txt"
DEFAULT_STYLE_BASIS_ROOT = DATASET_ROOT / "label_results" / "sample_000001"
DEFAULT_ATTR_NAMES = Path(r"D:\MEDTalk\visualization\metahuman_attr_names.txt")
DEFAULT_COSYVOICE_ROOT = Path(r"F:\CosyVoice3\CosyVoice")
DEFAULT_COSYVOICE_PYTHON = Path(r"F:\CosyVoice3\env_gpu\python.exe")
V3_MOTION_OUTPUT_DIR = legacy.PROJECT_ROOT / "outputs" / "v3_runtime_motions"
V3_PLAN_OUTPUT_DIR = legacy.PROJECT_ROOT / "outputs" / "v3_runtime_plans"
V3_SAFE_VALUE_OUTPUT_DIR = legacy.PROJECT_ROOT / "outputs" / "v3_runtime_safevalue"


if str(DATASET_SCRIPTS) not in sys.path:
    sys.path.insert(0, str(DATASET_SCRIPTS))
if str(UE_SCRIPTS) not in sys.path:
    sys.path.insert(0, str(UE_SCRIPTS))

from build_teacher_style_pseudo_dataset import TEACHER_STYLES, load_motion, save_motion  # noqa: E402
from medtalk_to_anim_curve_plan import dense_events, medtalk_to_curve_values, read_attr_names  # noqa: E402
from train_teacher_style_adapter import make_features  # noqa: E402
from train_teacher_style_residual_v3 import TemporalResidualMLP, neutral_velocity, time_features  # noqa: E402
from runtime_motion_to_safevalue import convert_motion_to_safevalue  # noqa: E402


STYLE_TTS_PROMPTS = {
    "calm_explain": "语速适中，语气平稳，像老师解释概念。",
    "encouraging_smile": "语气温和积极，带鼓励感，像老师肯定学生的思路。",
    "questioning_prompt": "句尾略上扬，语气带疑问，引导学生继续思考。",
    "correction_serious": "语气认真但不生硬，像老师纠正错误并提醒重点。",
    "thinking_pause": "语速稍慢，有停顿感，像老师一步步引导推理。",
}

STYLE_INTENSITY = {
    "calm_explain": 0.38,
    "encouraging_smile": 0.72,
    "questioning_prompt": 0.62,
    "correction_serious": 0.66,
    "thinking_pause": 0.50,
}


STYLE_BASIS_WEIGHTS = {
    "calm_explain": {},
    "encouraging_smile": {"happy": 0.35},
    "questioning_prompt": {"surprised": 0.45, "happy": 0.15},
    "correction_serious": {"angry": 0.50},
    "thinking_pause": {"sad": 0.35},
}


RUNTIME_STYLE_LOCK = threading.RLock()


def resample_motion(motion: np.ndarray, target_frames: int) -> np.ndarray:
    target_frames = max(2, int(target_frames))
    if motion.shape[0] == target_frames:
        return motion.astype(np.float32, copy=False)
    old_x = np.linspace(0.0, 1.0, num=motion.shape[0], dtype=np.float32)
    new_x = np.linspace(0.0, 1.0, num=target_frames, dtype=np.float32)
    columns = [np.interp(new_x, old_x, motion[:, dim]).astype(np.float32) for dim in range(motion.shape[1])]
    return np.stack(columns, axis=1).astype(np.float32)


def sustained_curve_event(
    event_type: str,
    curve_names: list[str],
    peak_value: float,
    duration_sec: float,
    source_reason: str,
) -> dict[str, Any]:
    duration = max(0.2, float(duration_sec) - 0.1)
    return {
        "event_type": event_type,
        "curve_names": curve_names,
        "start_sec": 0.05,
        "duration_sec": round(duration, 6),
        "peak_value": round(float(np.clip(peak_value, 0.0, 1.0)), 6),
        "attack_sec": round(min(0.35, duration * 0.25), 6),
        "release_sec": round(min(0.45, duration * 0.25), 6),
        "source_reason": source_reason,
    }


def build_style_visible_events(style: str, duration_sec: float) -> list[dict[str, Any]]:
    style = legacy.normalize_teacher_style(style)
    specs: dict[str, list[tuple[str, list[str], float]]] = {
        "calm_explain": [
            ("calm_soft_smile", ["MouthSmileLeft", "MouthSmileRight"], 0.035),
        ],
        "encouraging_smile": [
            ("encouraging_smile", ["MouthSmileLeft", "MouthSmileRight"], 0.18),
            ("encouraging_cheek", ["CheekSquintLeft", "CheekSquintRight"], 0.07),
            ("encouraging_brow_soften", ["BrowInnerUp"], 0.035),
        ],
        "questioning_prompt": [
            ("question_brow", ["BrowInnerUp"], 0.22),
            ("question_eye_wide", ["EyeWideLeft", "EyeWideRight"], 0.10),
            ("question_soft_smile", ["MouthSmileLeft", "MouthSmileRight"], 0.055),
        ],
        "correction_serious": [
            ("correction_brow_down", ["BrowDownLeft", "BrowDownRight"], 0.20),
            ("correction_mouth_press", ["MouthPressLeft", "MouthPressRight"], 0.10),
            ("correction_eye_focus", ["EyeSquintLeft", "EyeSquintRight"], 0.06),
        ],
        "thinking_pause": [
            ("thinking_eye_squint", ["EyeSquintLeft", "EyeSquintRight"], 0.10),
            ("thinking_brow_tension", ["BrowDownLeft", "BrowDownRight"], 0.10),
            ("thinking_mouth_press", ["MouthPressLeft", "MouthPressRight"], 0.055),
        ],
    }
    return [
        sustained_curve_event(
            event_type=event_type,
            curve_names=curve_names,
            peak_value=peak_value,
            duration_sec=duration_sec,
            source_reason=f"Runtime V3 style-visible render guide for {style}",
        )
        for event_type, curve_names, peak_value in specs.get(style, specs["calm_explain"])
    ]


def moving_average_np(values: np.ndarray, radius: int) -> np.ndarray:
    if radius <= 0 or values.size == 0:
        return values.astype(np.float32, copy=False)
    result = np.empty_like(values, dtype=np.float32)
    for index in range(values.shape[0]):
        start = max(0, index - radius)
        end = min(values.shape[0], index + radius + 1)
        result[index] = float(np.mean(values[start:end]))
    return result


def controller_values(motion: np.ndarray, names: list[str], controller_name: str) -> np.ndarray:
    try:
        index = names.index(controller_name)
    except ValueError:
        return np.zeros((motion.shape[0],), dtype=np.float32)
    return motion[:, index].astype(np.float32, copy=False)


def mean_controller_values(motion: np.ndarray, names: list[str], controller_names: list[str]) -> np.ndarray:
    series = [controller_values(motion, names, name) for name in controller_names]
    if not series:
        return np.zeros((motion.shape[0],), dtype=np.float32)
    return np.mean(np.stack(series, axis=0), axis=0).astype(np.float32)


def normalized_curve(values: np.ndarray, threshold: float, scale: float, max_value: float) -> np.ndarray:
    scale = max(scale, 1e-6)
    curve = ((values.astype(np.float32) - threshold) / scale) * max_value
    return np.clip(curve, 0.0, max_value).astype(np.float32)


def dense_named_curve_events(
    event_type: str,
    curve_names: list[str],
    values: np.ndarray,
    fps: float,
    threshold: float,
    frame_stride: int = 2,
) -> list[dict[str, Any]]:
    frame_stride = max(1, int(frame_stride))
    frame_dt = 1.0 / max(1e-6, fps)
    duration = frame_dt * (frame_stride + 0.5)
    events: list[dict[str, Any]] = []
    for frame in range(0, int(values.shape[0]), frame_stride):
        peak = float(np.clip(values[frame], 0.0, 1.0))
        if peak < threshold:
            continue
        events.append(
            {
                "event_type": event_type,
                "motion_domain": "face",
                "curve_names": curve_names,
                "start_sec": round(frame * frame_dt, 6),
                "duration_sec": round(duration, 6),
                "peak_value": round(peak, 6),
                "attack_sec": 0.0,
                "release_sec": 0.0,
                "source_reason": f"TeacherStyleResidual V3 174D direct curve {event_type}",
            }
        )
    return events


def build_v3_direct_curve_events(
    motion: np.ndarray,
    names: list[str],
    fps: float,
) -> tuple[list[dict[str, Any]], dict[str, dict[str, float]]]:
    raw_curves: dict[str, np.ndarray] = {
        "BrowDownLeft": normalized_curve(controller_values(motion, names, "CTRL_L_brow_down-translateY"), 0.055, 0.24, 0.30),
        "BrowDownRight": normalized_curve(controller_values(motion, names, "CTRL_R_brow_down-translateY"), 0.045, 0.22, 0.30),
        "EyeSquintLeft": normalized_curve(controller_values(motion, names, "CTRL_L_eye_squintInner-translateY"), 0.22, 0.35, 0.24),
        "EyeSquintRight": normalized_curve(controller_values(motion, names, "CTRL_R_eye_squintInner-translateY"), 0.22, 0.35, 0.24),
        "CheekSquintLeft": normalized_curve(controller_values(motion, names, "CTRL_L_eye_cheekRaise-translateY"), 0.030, 0.18, 0.18),
        "CheekSquintRight": normalized_curve(controller_values(motion, names, "CTRL_R_eye_cheekRaise-translateY"), 0.030, 0.18, 0.18),
        "MouthPressLeft": normalized_curve(
            mean_controller_values(motion, names, ["CTRL_L_mouth_pressD-translateY", "CTRL_L_mouth_pressU-translateY"]),
            0.025,
            0.18,
            0.16,
        ),
        "MouthPressRight": normalized_curve(
            mean_controller_values(motion, names, ["CTRL_R_mouth_pressD-translateY", "CTRL_R_mouth_pressU-translateY"]),
            0.035,
            0.18,
            0.16,
        ),
        "MouthDimpleLeft": normalized_curve(controller_values(motion, names, "CTRL_L_mouth_dimple-translateY"), 0.12, 0.40, 0.16),
        "MouthDimpleRight": normalized_curve(controller_values(motion, names, "CTRL_R_mouth_dimple-translateY"), 0.12, 0.40, 0.16),
        "MouthFunnel": normalized_curve(
            mean_controller_values(
                motion,
                names,
                [
                    "CTRL_L_mouth_funnelD-translateY",
                    "CTRL_L_mouth_funnelU-translateY",
                    "CTRL_R_mouth_funnelD-translateY",
                    "CTRL_R_mouth_funnelU-translateY",
                ],
            ),
            0.30,
            0.70,
            0.14,
        ),
        "MouthPucker": normalized_curve(
            mean_controller_values(
                motion,
                names,
                [
                    "CTRL_L_mouth_purseD-translateY",
                    "CTRL_L_mouth_purseU-translateY",
                    "CTRL_R_mouth_purseD-translateY",
                    "CTRL_R_mouth_purseU-translateY",
                ],
            ),
            0.38,
            0.80,
            0.12,
        ),
        "JawOpen": normalized_curve(controller_values(motion, names, "CTRL_C_jaw-translateY"), 0.11, 0.35, 0.12),
    }
    curves = {name: moving_average_np(values, 2) for name, values in raw_curves.items()}
    events: list[dict[str, Any]] = []
    for curve_name, values in curves.items():
        events.extend(dense_named_curve_events(f"v3_{curve_name}", [curve_name], values, fps, threshold=0.015, frame_stride=3))
    stats = {
        f"v3_{name}": {
            "min": round(float(np.min(values)), 6),
            "max": round(float(np.max(values)), 6),
            "mean": round(float(np.mean(values)), 6),
        }
        for name, values in curves.items()
    }
    return events, stats


def build_v3_neck_head_plan(
    motion: np.ndarray,
    names: list[str],
    duration_sec: float,
    fps: float,
    reply_text: str,
    style: str,
    motion_path: Path,
) -> tuple[dict[str, Any], dict[str, dict[str, float]]]:
    left_mastoid = controller_values(motion, names, "CTRL_L_neck_mastoidContract-translateY")
    left_stretch = controller_values(motion, names, "CTRL_L_neck_stretch-translateY")
    right_mastoid = controller_values(motion, names, "CTRL_R_neck_mastoidContract-translateY")
    right_stretch = controller_values(motion, names, "CTRL_R_neck_stretch-translateY")
    digastric = controller_values(motion, names, "CTRL_neck_digastricUpDown-translateY")
    throat_up_down = controller_values(motion, names, "CTRL_neck_throatUpDown-translateY")

    yaw = ((right_mastoid + right_stretch) - (left_mastoid + left_stretch)) * 25.0
    pitch = (digastric - throat_up_down) * 20.0
    roll = (left_stretch - right_stretch) * 15.0
    yaw = moving_average_np(yaw, 4)
    pitch = moving_average_np(pitch, 4)
    roll = moving_average_np(roll, 4)
    yaw = np.clip(yaw, -2.5, 2.5)
    pitch = np.clip(pitch, -2.0, 2.0)
    roll = np.clip(roll, -1.2, 1.2)

    frame_stride = max(1, int(round(fps / 12.0)))
    frame_dt = 1.0 / max(1e-6, fps)
    event_duration = frame_dt * (frame_stride + 1.0)
    events: list[dict[str, Any]] = []
    for frame in range(0, motion.shape[0], frame_stride):
        y = float(yaw[frame])
        p = float(pitch[frame])
        r = float(roll[frame])
        if max(abs(y), abs(p), abs(r)) < 0.03:
            continue
        events.append(
            {
                "event_type": "v3_neck_head",
                "motion_domain": "head",
                "start_sec": round(frame * frame_dt, 6),
                "duration_sec": round(event_duration, 6),
                "strength": 1.0,
                "yaw_deg": round(y, 6),
                "pitch_deg": round(p, 6),
                "roll_deg": round(r, 6),
                "attack_sec": 0.0,
                "release_sec": 0.0,
                "source_reason": "TeacherStyleResidual V3 174D neck controllers mapped to UE head/neck variables",
            }
        )

    stats = {
        "v3_neck_yaw_deg": {"min": round(float(np.min(yaw)), 6), "max": round(float(np.max(yaw)), 6), "mean": round(float(np.mean(yaw)), 6)},
        "v3_neck_pitch_deg": {"min": round(float(np.min(pitch)), 6), "max": round(float(np.max(pitch)), 6), "mean": round(float(np.mean(pitch)), 6)},
        "v3_neck_roll_deg": {"min": round(float(np.min(roll)), 6), "max": round(float(np.max(roll)), 6), "mean": round(float(np.mean(roll)), 6)},
    }
    head_plan = {
        "schema_version": "runtime_v3_overwrite_1.0",
        "duration_sec": round(float(duration_sec), 6),
        "source": "MetaTeacherRuntimeV3Overwrite",
        "reply_text_preview": reply_text[:120],
        "style": style,
        "v3_motion_path": legacy.to_ue_path(motion_path),
        "head_events": events,
        "events": events,
        "neck_controller_stats": stats,
    }
    return head_plan, stats


class CosyVoice3Synthesizer:
    def __init__(self, cosyvoice_root: Path = DEFAULT_COSYVOICE_ROOT) -> None:
        self.cosyvoice_root = cosyvoice_root
        self.model = None
        self.sample_rate = 24000

    def _load(self) -> None:
        if self.model is not None:
            return
        sys.path.insert(0, str(self.cosyvoice_root))
        sys.path.insert(0, str(self.cosyvoice_root / "third_party" / "Matcha-TTS"))
        from cosyvoice.cli.cosyvoice import AutoModel

        model_dir = self.cosyvoice_root / "pretrained_models" / "Fun-CosyVoice3-0.5B"
        if not model_dir.exists():
            raise FileNotFoundError(f"CosyVoice3 model dir not found: {model_dir}")
        self.model = AutoModel(model_dir=str(model_dir))
        self.sample_rate = int(getattr(self.model, "sample_rate", 24000))

    def synthesize(self, text: str, style: str, output_path: Path) -> None:
        import torchaudio

        self._load()
        prompt_wav = self.cosyvoice_root / "asset" / "zero_shot_prompt.wav"
        if not prompt_wav.exists():
            raise FileNotFoundError(f"CosyVoice3 prompt wav not found: {prompt_wav}")

        style_prompt = STYLE_TTS_PROMPTS.get(style, STYLE_TTS_PROMPTS["calm_explain"])
        instruct = f"You are a helpful classroom teacher. {style_prompt}<|endofprompt|>"
        output_path.parent.mkdir(parents=True, exist_ok=True)
        outputs = self.model.inference_instruct2(
            text,
            instruct,
            str(prompt_wav),
            stream=False,
            speed=1.0,
        )
        for item in outputs:
            torchaudio.save(
                str(output_path),
                item["tts_speech"].cpu(),
                self.sample_rate,
                encoding="PCM_S",
                bits_per_sample=16,
            )
            return
        raise RuntimeError("CosyVoice3 returned no audio chunks")


class RuntimeV3Planner:
    def __init__(
        self,
        model_path: Path = DEFAULT_MODEL_PATH,
        neutral_path: Path = DEFAULT_NEUTRAL_PATH,
        attr_names_path: Path = DEFAULT_ATTR_NAMES,
        fps: float = 60.0,
    ) -> None:
        self.model_path = model_path
        self.neutral_path = neutral_path
        self.attr_names_path = attr_names_path
        self.fps = fps
        self.model_data: dict[str, Any] | None = None
        self.model = None
        self.neutral_template: np.ndarray | None = None
        self.style_basis: dict[str, np.ndarray] | None = None
        self.attr_names: list[str] | None = None
        self.current_style = "calm_explain"

    def _load(self) -> None:
        if self.model is not None:
            return
        import torch

        self.model_data = torch.load(self.model_path, map_location="cpu")
        self.model = TemporalResidualMLP(
            input_dim=int(self.model_data["input_dim"]),
            output_dim=int(self.model_data["output_dim"]),
            hidden_dim=int(self.model_data["hidden_dim"]),
        )
        self.model.load_state_dict(self.model_data["state_dict"])
        self.model.eval()
        self.neutral_template = load_motion(self.neutral_path)
        self.style_basis = {"neutral": self.neutral_template}
        for emotion in ("happy", "surprised", "angry", "sad"):
            basis_path = DEFAULT_STYLE_BASIS_ROOT / emotion / f"sample_000001_{emotion}.txt"
            self.style_basis[emotion] = load_motion(basis_path)
        self.attr_names = read_attr_names(self.attr_names_path)

    def predict_motion(self, reply_text: str, duration_sec: float, style: str) -> tuple[np.ndarray, dict[str, Any]]:
        import torch

        self._load()
        style = legacy.normalize_teacher_style(style)
        target_frames = max(2, int(round(duration_sec * self.fps)))
        neutral = resample_motion(self.neutral_template, target_frames)
        frame_count = neutral.shape[0]
        frame_ids = np.arange(frame_count, dtype=np.int64)
        vel = neutral_velocity(neutral)
        sample = {
            "sample_id": "runtime_v3",
            # Training pairs use the same source/teacher style. Keeping that
            # relationship at inference avoids an out-of-distribution conflict
            # between the two correlated one-hot feature blocks.
            "source_style_name": style,
            "teacher_style_name": style,
            "chinese_text": reply_text,
            "intensity": STYLE_INTENSITY.get(style, 0.55),
            "duration": duration_sec,
        }
        global_features, _ = make_features(sample, self.model_data["source_style_names"])
        global_block = np.repeat(global_features.reshape(1, -1), frame_count, axis=0)
        x = np.concatenate(
            [neutral.astype(np.float32), vel.astype(np.float32), time_features(frame_ids, frame_count), global_block],
            axis=1,
        ).astype(np.float32)
        x_mean = np.asarray(self.model_data["x_mean"], dtype=np.float32)
        x_std = np.asarray(self.model_data["x_std"], dtype=np.float32)
        y_mean = np.asarray(self.model_data["y_mean"], dtype=np.float32)
        y_std = np.asarray(self.model_data["y_std"], dtype=np.float32)
        x = (x - x_mean) / x_std
        with torch.no_grad():
            residual_norm = self.model(torch.from_numpy(x)).detach().cpu().numpy()
        learned_residual = residual_norm * y_std + y_mean
        style_anchor = np.zeros_like(learned_residual, dtype=np.float32)
        for emotion, weight in STYLE_BASIS_WEIGHTS[style].items():
            basis = resample_motion(self.style_basis[emotion], target_frames)
            style_anchor += float(weight) * (
                basis[:, : learned_residual.shape[1]]
                - neutral[:, : learned_residual.shape[1]]
            )
        residual = style_anchor + learned_residual
        motion = np.clip(neutral[:, : residual.shape[1]] + residual, -2.0, 2.0).astype(np.float32)
        meta = {
            "style": style,
            "frames": int(motion.shape[0]),
            "dim": int(motion.shape[1]),
            "duration_sec": round(duration_sec, 6),
            "residual_abs_mean": float(np.mean(np.abs(residual))),
            "residual_abs_max": float(np.max(np.abs(residual))),
            "style_anchor_weights": STYLE_BASIS_WEIGHTS[style],
            "style_anchor_abs_mean": float(np.mean(np.abs(style_anchor))),
            "style_anchor_abs_max": float(np.max(np.abs(style_anchor))),
            "learned_residual_abs_mean": float(np.mean(np.abs(learned_residual))),
            "learned_residual_abs_max": float(np.max(np.abs(learned_residual))),
        }
        return motion, meta

    def write_behavior_plan(self, reply_text: str, wav_path: Path, style: str) -> tuple[bool, dict[str, str], float]:
        self._load()
        duration_sec = legacy.get_wav_duration_sec(wav_path)
        motion, meta = self.predict_motion(reply_text, duration_sec, style)
        timestamp = f"{legacy.now_id()}_{int(time.time() * 1000) % 1000:03d}"
        motion_path = V3_MOTION_OUTPUT_DIR / f"runtime_v3_{timestamp}_{style}.txt"
        save_motion(motion_path, motion)
        safevalue_path = V3_SAFE_VALUE_OUTPUT_DIR / f"runtime_v3_{timestamp}_{style}.core31.json"
        safevalue_plan = convert_motion_to_safevalue(
            motion=motion,
            attribute_names=self.attr_names,
            style=style,
            fps=self.fps,
            source_motion_path=motion_path,
            output_path=safevalue_path,
        )

        curves = medtalk_to_curve_values(motion.tolist(), self.attr_names)
        events: list[dict[str, Any]] = []
        events.extend(dense_events("blink", curves["blink"], self.fps, threshold=0.05))
        events.extend(dense_events("smile", curves["smile"], self.fps, threshold=0.01))
        events.extend(dense_events("brow", curves["brow"], self.fps, threshold=0.01))
        v3_direct_events, v3_direct_stats = build_v3_direct_curve_events(motion, self.attr_names, self.fps)
        events.extend(v3_direct_events)
        events.sort(key=lambda item: (item["start_sec"], item["event_type"]))

        curve_stats = {
            name: {
                "min": round(float(min(values)), 6),
                "max": round(float(max(values)), 6),
                "mean": round(float(sum(values) / max(1, len(values))), 6),
            }
            for name, values in curves.items()
        }
        curve_stats.update(v3_direct_stats)
        head_plan, neck_stats = build_v3_neck_head_plan(
            motion=motion,
            names=self.attr_names,
            duration_sec=duration_sec,
            fps=self.fps,
            reply_text=reply_text,
            style=style,
            motion_path=motion_path,
        )
        all_events: list[dict[str, Any]] = []
        for event in events:
            item = dict(event)
            item["motion_domain"] = "face"
            all_events.append(item)
        all_events.extend(head_plan["head_events"])
        teacher_plan = {
            "schema_version": "runtime_v3_overwrite_1.0",
            "source": "MetaTeacherRuntimeV3Overwrite",
            "target_system": "CosyVoice3 plus MEDTalk style anchor plus TeacherStyleResidual V3 micro residual",
            "reply_text_preview": reply_text[:120],
            "wav_path": legacy.to_ue_path(wav_path),
            "v3_motion_path": legacy.to_ue_path(motion_path),
            "safevalue_json_path": legacy.to_ue_path(safevalue_path),
            "safevalue_control_count": int(safevalue_plan["control_count"]),
            "model_path": legacy.to_ue_path(self.model_path),
            "neutral_template_path": legacy.to_ue_path(self.neutral_path),
            "controller_names": legacy.to_ue_path(self.attr_names_path),
            "fps": self.fps,
            "duration_sec": round(duration_sec, 6),
            "frame_count": int(motion.shape[0]),
            "style": style,
            "v3_meta": meta,
            "curve_stats": curve_stats,
            "neck_controller_stats": neck_stats,
            "face_events": events,
            "head_events": head_plan["head_events"],
            "events": all_events,
            "warnings": [
                "Runtime V3 preview uses a neutral template motion instead of running MEDTalk neutral per utterance.",
                "Visible V3 baseline uses a MEDTalk style anchor plus the learned micro residual because the original V3 model has weak standalone style separation.",
                "Runtime V3 overwrite mode: no rule/profile teacher_behavior_plan overlay and no fixed style-visible event layer.",
                "Head/neck motion is derived from V3 174D neck controllers and written to head_motion_plan.json.",
            ],
        }
        face_plan = {
            "schema_version": "runtime_v3_overwrite_1.0",
            "duration_sec": teacher_plan["duration_sec"],
            "events": events,
            "source": teacher_plan["source"],
            "v3_motion_path": teacher_plan["v3_motion_path"],
            "curve_stats": curve_stats,
        }

        V3_PLAN_OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
        V3_MOTION_OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
        plan_copy = V3_PLAN_OUTPUT_DIR / f"runtime_v3_plan_{timestamp}_{style}.json"
        legacy.UE_TEACHER_PLAN_PATH.parent.mkdir(parents=True, exist_ok=True)
        legacy.UE_TEACHER_PLAN_PATH.write_text(json.dumps(teacher_plan, ensure_ascii=False, indent=2), encoding="utf-8")
        legacy.UE_FACE_PLAN_PATH.write_text(json.dumps(face_plan, ensure_ascii=False, indent=2), encoding="utf-8")
        legacy.UE_HEAD_PLAN_PATH.write_text(json.dumps(head_plan, ensure_ascii=False, indent=2), encoding="utf-8")
        plan_copy.write_text(json.dumps(teacher_plan, ensure_ascii=False, indent=2), encoding="utf-8")
        return True, {
            "teacher_behavior_plan_path": legacy.to_ue_path(legacy.UE_TEACHER_PLAN_PATH),
            "face_behavior_plan_path": legacy.to_ue_path(legacy.UE_FACE_PLAN_PATH),
            "head_motion_plan_path": legacy.to_ue_path(legacy.UE_HEAD_PLAN_PATH),
            "v3_motion_path": legacy.to_ue_path(motion_path),
            "safevalue_json_path": legacy.to_ue_path(safevalue_path),
            "v3_plan_copy_path": legacy.to_ue_path(plan_copy),
        }, duration_sec


V3_PLANNER = RuntimeV3Planner()
COSY_SYNTH = CosyVoice3Synthesizer()


class RuntimeV3DialogueBackend(run_server_profiled.ProfiledDialogueBackend):
    def handle_chat(self, payload: dict[str, Any]) -> dict[str, Any]:
        with RUNTIME_STYLE_LOCK:
            return self._handle_chat_synchronized(payload)

    def _handle_chat_synchronized(self, payload: dict[str, Any]) -> dict[str, Any]:
        session_id = str(payload.get("session_id") or "default")
        selected = payload.get("teacher_style") or payload.get("teacher_style_name") or self.teacher_style_by_session.get(session_id)
        V3_PLANNER.current_style = legacy.normalize_teacher_style(selected)
        response = super().handle_chat(payload)
        response["runtime_engine"] = "runtime_v3_preview"
        response["runtime_style"] = V3_PLANNER.current_style
        response["tts_style_prompt"] = STYLE_TTS_PROMPTS[V3_PLANNER.current_style]
        try:
            teacher_plan = json.loads(legacy.UE_TEACHER_PLAN_PATH.read_text(encoding="utf-8"))
            response["v3_motion_path"] = teacher_plan.get("v3_motion_path", "")
            response["safevalue_json_path"] = teacher_plan.get("safevalue_json_path", "")
            response["safevalue_control_count"] = teacher_plan.get("safevalue_control_count", 0)
            response["v3_plan_schema"] = teacher_plan.get("schema_version", "")
            response["v3_curve_stats"] = teacher_plan.get("curve_stats", {})
            response["v3_head_event_count"] = len(teacher_plan.get("head_events", []))
            response["v3_neck_stats"] = teacher_plan.get("neck_controller_stats", {})
        except Exception:
            response["v3_motion_path"] = response.get("v3_motion_path") or ""
        return response

    def handle_style_select(self, payload: dict[str, Any]) -> dict[str, Any]:
        with RUNTIME_STYLE_LOCK:
            response = super().handle_style_select(payload)
            style = legacy.normalize_teacher_style(response.get("teacher_style"))
            V3_PLANNER.current_style = style
            response["runtime_engine"] = "runtime_v3_preview"
            response["expression_profile"] = "safevalue_core31"
            response["tts_style_prompt"] = STYLE_TTS_PROMPTS[style]
            return response

    def synthesize_speech(self, text: str, wav_path: Path, warnings: list[str]) -> str:
        tts_text = legacy.prepare_text_for_a2f_tts(text)
        if tts_text != text:
            warnings.append("TTS text normalized for smoother A2F playback.")
        try:
            COSY_SYNTH.synthesize(tts_text, V3_PLANNER.current_style, wav_path)
            return "cosyvoice3"
        except Exception as exc:  # noqa: BLE001 - keep v3 backend alive for testing.
            warnings.append(f"CosyVoice3 failed, falling back to Edge/SAPI: {exc}")
            return super().synthesize_speech(text, wav_path, warnings)


def write_runtime_v3_behavior_plans(reply_text: str, wav_path: Path) -> tuple[bool, dict[str, str], float]:
    return V3_PLANNER.write_behavior_plan(reply_text, wav_path, V3_PLANNER.current_style)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="MetaTeacher runtime V3 preview backend: CosyVoice3 + TeacherStyleResidual V3.")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--no-tts", action="store_true")
    parser.add_argument("--llm-provider", choices=("ollama", "mock"), default="mock")
    parser.add_argument("--ollama-url", default=legacy.DEFAULT_OLLAMA_URL)
    parser.add_argument("--ollama-model", default=legacy.DEFAULT_OLLAMA_MODEL)
    parser.add_argument("--ollama-timeout", type=float, default=120.0)
    parser.add_argument("--max-history-turns", type=int, default=4)
    parser.add_argument("--style-profile", default=str(run_server_profiled.DEFAULT_STYLE_PROFILE_PATH))
    parser.add_argument("--v3-model", type=Path, default=DEFAULT_MODEL_PATH)
    parser.add_argument("--neutral-template", type=Path, default=DEFAULT_NEUTRAL_PATH)
    parser.add_argument("--cosyvoice-root", type=Path, default=DEFAULT_COSYVOICE_ROOT)
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    if not args.v3_model.exists():
        raise FileNotFoundError(f"V3 model not found: {args.v3_model}")
    if not args.neutral_template.exists():
        raise FileNotFoundError(f"Neutral template not found: {args.neutral_template}")
    if not args.cosyvoice_root.exists():
        raise FileNotFoundError(f"CosyVoice root not found: {args.cosyvoice_root}")

    run_server_profiled.ACTIVE_STYLE_PROFILE_PATH = Path(args.style_profile)
    legacy.write_behavior_plans = write_runtime_v3_behavior_plans
    V3_PLANNER.model_path = args.v3_model
    V3_PLANNER.neutral_path = args.neutral_template
    COSY_SYNTH.cosyvoice_root = args.cosyvoice_root

    legacy.TTS_OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    backend = RuntimeV3DialogueBackend(
        enable_tts=not args.no_tts,
        llm_provider=args.llm_provider,
        ollama_model=args.ollama_model,
        ollama_url=args.ollama_url,
        ollama_timeout_sec=args.ollama_timeout,
        max_history_turns=args.max_history_turns,
        tts_engine="cosyvoice3",
    )
    server = legacy.ThreadingHTTPServer((args.host, args.port), run_server_profiled.make_profiled_handler(backend))
    print(f"MetaTeacher runtime V3 preview backend listening on http://{args.host}:{args.port}")
    print(f"LLM: {args.llm_provider}")
    print(f"TTS: CosyVoice3 root={args.cosyvoice_root}")
    print(f"V3 model: {args.v3_model}")
    print(f"Neutral template: {args.neutral_template}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("Stopping backend.")
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
