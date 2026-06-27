from __future__ import annotations

import argparse
import base64
import json
import math
import re
import subprocess
import sys
import time
import urllib.error
import urllib.request
import wave
import struct
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any


PROJECT_ROOT = Path(__file__).resolve().parent
TTS_OUTPUT_DIR = PROJECT_ROOT / "outputs" / "tts"
UE_META_TEACHER_DIR = Path("D:/ue_proj/ccc/Saved/MetaTeacher")
UE_TEACHER_PLAN_PATH = UE_META_TEACHER_DIR / "teacher_behavior_plan.json"
UE_FACE_PLAN_PATH = UE_META_TEACHER_DIR / "ue_behavior_plan.json"
UE_HEAD_PLAN_PATH = Path("D:/ue_proj/ccc/Saved/MetaTeacher/head_motion_plan.json")
DEFAULT_OLLAMA_URL = "http://127.0.0.1:11434"
DEFAULT_OLLAMA_MODEL = "qwen2.5:32b"
DEFAULT_TTS_ENGINE = "edge"
DEFAULT_EDGE_TTS_VOICE = "zh-CN-XiaoyiNeural"
DEFAULT_EDGE_TTS_RATE = "+0%"
DEFAULT_EDGE_TTS_PITCH = "+0Hz"
DEFAULT_EDGE_TTS_SAMPLE_RATE = 48000

TEACHER_STYLE_PROMPTS: dict[str, str] = {
    "calm_explain": "Use a calm explanatory teacher tone. Be clear, steady, and neutral-warm.",
    "encouraging_smile": "Use an encouraging teacher tone. Give supportive feedback and keep the response warm.",
    "questioning_prompt": "Use a questioning teacher tone. Guide the student with one thoughtful prompt or check question.",
    "correction_serious": "Use a serious corrective teacher tone. Point out the misconception clearly but not harshly.",
    "thinking_pause": "Use a thoughtful teacher tone. Slow down the reasoning and make the steps explicit.",
}


def normalize_teacher_style(style: Any) -> str:
    value = str(style or "").strip()
    return value if value in TEACHER_STYLE_PROMPTS else "calm_explain"


def teacher_style_label(style: str) -> str:
    labels = {
        "calm_explain": "Calm Explain",
        "encouraging_smile": "Encouraging Smile",
        "questioning_prompt": "Questioning Prompt",
        "correction_serious": "Correction Serious",
        "thinking_pause": "Thinking Pause",
    }
    return labels.get(style, style)


def now_id() -> str:
    return time.strftime("%Y%m%d_%H%M%S")


def to_ue_path(path: Path) -> str:
    return path.resolve().as_posix()


def estimate_tokens(text: str) -> int:
    ascii_count = sum(1 for ch in text if ord(ch) < 128)
    non_ascii_count = max(0, len(text) - ascii_count)
    return max(1, math.ceil(ascii_count / 4.0) + non_ascii_count)


def build_mock_reply(user_text: str) -> str:
    text = user_text.strip()
    if not text:
        return "我在，请输入你想问的问题。"
    ending = "" if text.endswith(("。", ".", "！", "!", "？", "?")) else "。"
    return f"我收到你的问题了：{text}{ending}接下来我会把回答生成语音，并驱动数字人说出来。"


def build_system_prompt(teacher_style: str = "calm_explain") -> str:
    style = normalize_teacher_style(teacher_style)
    return (
        "你是 MetaTeacher AI，一个运行在 Unreal Engine 数字人里的中文教学助手。"
        "回答要自然、口语化、适合被 TTS 朗读。"
        "不要使用 Markdown 表格，不要输出代码块。"
        "除非用户要求详细解释，否则控制在 2 到 4 句话。"
        f"\nCurrent teacher style: {teacher_style_label(style)}. {TEACHER_STYLE_PROMPTS[style]}"
    )


def make_ollama_messages(history: list[dict[str, str]], user_text: str, teacher_style: str = "calm_explain") -> list[dict[str, str]]:
    messages = [{"role": "system", "content": build_system_prompt(teacher_style)}]
    messages.extend(history)
    messages.append({"role": "user", "content": user_text})
    return messages


def call_ollama_chat(
    user_text: str,
    history: list[dict[str, str]],
    model: str,
    base_url: str,
    timeout_sec: float,
    teacher_style: str = "calm_explain",
) -> tuple[bool, str, str]:
    payload = {
        "model": model,
        "messages": make_ollama_messages(history, user_text, teacher_style),
        "stream": False,
        "options": {
            "temperature": 0.6,
            "top_p": 0.9,
            "num_predict": 220,
        },
    }
    request = urllib.request.Request(
        base_url.rstrip("/") + "/api/chat",
        data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
        headers={"Content-Type": "application/json; charset=utf-8"},
        method="POST",
    )
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(request, timeout=timeout_sec) as response:
            data = json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        details = exc.read().decode("utf-8", errors="replace") if exc.fp else ""
        return False, "", f"Ollama HTTP {exc.code}: {details or exc.reason}"
    except Exception as exc:
        return False, "", f"Ollama request failed: {exc}"

    message = data.get("message") or {}
    reply_text = str(message.get("content") or data.get("response") or "").strip()
    if not reply_text:
        return False, "", f"Ollama returned empty content: {data}"
    return True, reply_text, f"ollama:{model}"


def synthesize_with_windows_sapi(text: str, output_path: Path) -> tuple[bool, str]:
    output_path.parent.mkdir(parents=True, exist_ok=True)
    safe_text = json.dumps(text, ensure_ascii=False)
    safe_path = json.dumps(str(output_path), ensure_ascii=False)
    script = f"""
Add-Type -AssemblyName System.Speech
$synth = New-Object System.Speech.Synthesis.SpeechSynthesizer
$synth.Rate = 0
$synth.Volume = 100
$synth.SetOutputToWaveFile({safe_path})
$synth.Speak({safe_text})
$synth.Dispose()
"""
    encoded = base64.b64encode(script.encode("utf-16le")).decode("ascii")
    try:
        result = subprocess.run(
            ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-EncodedCommand", encoded],
            check=False,
            capture_output=True,
            text=True,
            timeout=30,
        )
    except Exception as exc:
        return False, f"Windows SAPI TTS exception: {exc}"

    if result.returncode != 0 or not output_path.exists():
        message = result.stderr.strip() or result.stdout.strip() or f"PowerShell exited with {result.returncode}"
        return False, f"Windows SAPI TTS failed: {message}"

    return True, "windows_sapi"


def synthesize_with_edge_tts(
    text: str,
    output_path: Path,
    voice: str = DEFAULT_EDGE_TTS_VOICE,
    rate: str = DEFAULT_EDGE_TTS_RATE,
    pitch: str = DEFAULT_EDGE_TTS_PITCH,
    sample_rate: int = DEFAULT_EDGE_TTS_SAMPLE_RATE,
) -> tuple[bool, str]:
    output_path.parent.mkdir(parents=True, exist_ok=True)
    temp_mp3 = output_path.with_suffix(".edge.mp3")
    if temp_mp3.exists():
        temp_mp3.unlink()
    if output_path.exists():
        output_path.unlink()

    command = [
        sys.executable,
        "-m",
        "edge_tts",
        "--voice",
        voice,
        f"--rate={rate}",
        f"--pitch={pitch}",
        "--text",
        text,
        "--write-media",
        str(temp_mp3),
    ]
    last_message = ""
    for attempt in range(3):
        try:
            result = subprocess.run(
                command,
                check=False,
                capture_output=True,
                text=True,
                timeout=90,
            )
        except Exception as exc:
            last_message = f"Edge TTS exception: {exc}"
            time.sleep(0.8)
            continue

        if result.returncode == 0 and temp_mp3.exists() and temp_mp3.stat().st_size > 0:
            break
        last_message = result.stderr.strip() or result.stdout.strip() or f"edge_tts exited with {result.returncode}"
        time.sleep(0.8)
    else:
        return False, f"Edge TTS failed after retries: {last_message}"

    if not temp_mp3.exists() or temp_mp3.stat().st_size <= 0:
        return False, f"Edge TTS failed: {last_message or 'empty media output'}"

    ffmpeg_command = [
        "ffmpeg",
        "-y",
        "-hide_banner",
        "-loglevel",
        "error",
        "-i",
        str(temp_mp3),
        "-ac",
        "1",
        "-ar",
        str(sample_rate),
        "-acodec",
        "pcm_s16le",
        str(output_path),
    ]
    try:
        convert = subprocess.run(
            ffmpeg_command,
            check=False,
            capture_output=True,
            text=True,
            timeout=60,
        )
    except Exception as exc:
        return False, f"Edge TTS ffmpeg conversion exception: {exc}"
    finally:
        try:
            temp_mp3.unlink(missing_ok=True)
        except Exception:
            pass

    if convert.returncode != 0 or not output_path.exists() or output_path.stat().st_size <= 0:
        message = convert.stderr.strip() or convert.stdout.strip() or f"ffmpeg exited with {convert.returncode}"
        return False, f"Edge TTS ffmpeg conversion failed: {message}"

    return True, f"edge_tts:{voice}:rate={rate}:pitch={pitch}:sample_rate={sample_rate}"


def prepare_text_for_a2f_tts(text: str) -> str:
    """Reduce tiny TTS pauses that make A2F mouth curves look stuttery."""
    prepared = str(text or "").strip()
    # Keep sentence-ending punctuation, but remove small intra-sentence pause marks.
    for mark in ("，", "、", "；", "：", ",", ";", ":"):
        prepared = prepared.replace(mark, "")
    # Avoid repeated punctuation creating long silent gaps in neural TTS.
    prepared = re.sub(r"([。！？!?]){2,}", r"\1", prepared)
    prepared = re.sub(r"\s+", "", prepared)
    return prepared or text


def synthesize_fallback_beep(output_path: Path, duration_sec: float = 1.6, sample_rate: int = 16000) -> None:
    output_path.parent.mkdir(parents=True, exist_ok=True)
    total_samples = int(duration_sec * sample_rate)
    amplitude = 6000
    frequency = 220.0
    with wave.open(str(output_path), "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(sample_rate)
        frames = bytearray()
        for i in range(total_samples):
            envelope = min(1.0, i / (0.08 * sample_rate), (total_samples - i) / (0.12 * sample_rate))
            sample = int(amplitude * envelope * math.sin(2.0 * math.pi * frequency * i / sample_rate))
            frames += sample.to_bytes(2, byteorder="little", signed=True)
        wav.writeframes(bytes(frames))


def fade_pcm16_in_place(
    frames: bytearray,
    channels: int,
    sample_width: int,
    sample_rate: int,
    fade_sec: float,
    fade_in: bool = False,
    fade_out: bool = False,
) -> None:
    if sample_width != 2 or channels < 1 or sample_rate <= 0 or fade_sec <= 0:
        return
    bytes_per_frame = channels * sample_width
    frame_count = len(frames) // bytes_per_frame
    fade_frames = min(frame_count, max(1, int(sample_rate * fade_sec)))
    if fade_frames <= 1:
        return

    def scale_frame(frame_index: int, gain: float) -> None:
        offset = frame_index * bytes_per_frame
        for channel_index in range(channels):
            sample_offset = offset + channel_index * sample_width
            sample = int.from_bytes(frames[sample_offset : sample_offset + 2], byteorder="little", signed=True)
            sample = int(max(-32768, min(32767, sample * gain)))
            frames[sample_offset : sample_offset + 2] = sample.to_bytes(2, byteorder="little", signed=True)

    if fade_in:
        for idx in range(fade_frames):
            gain = idx / float(fade_frames - 1)
            scale_frame(idx, gain)
    if fade_out:
        for idx in range(fade_frames):
            gain = 1.0 - (idx / float(fade_frames - 1))
            scale_frame(frame_count - fade_frames + idx, gain)


def smooth_wav_silence_for_a2f(
    wav_path: Path,
    max_internal_silence_sec: float = 0.055,
    max_leading_silence_sec: float = 0.03,
    max_trailing_silence_sec: float = 0.06,
    window_sec: float = 0.005,
    splice_fade_sec: float = 0.006,
) -> tuple[bool, str]:
    if not wav_path.exists():
        return False, "wav_missing"
    try:
        with wave.open(str(wav_path), "rb") as src:
            channels = src.getnchannels()
            sample_width = src.getsampwidth()
            sample_rate = src.getframerate()
            frame_count = src.getnframes()
            frames = src.readframes(frame_count)
            params = src.getparams()
    except Exception as exc:
        return False, f"read_failed:{exc}"

    if sample_width != 2 or channels < 1 or frame_count <= 0:
        return False, f"unsupported_wav:channels={channels},sample_width={sample_width},frames={frame_count}"

    bytes_per_frame = channels * sample_width
    window_frames = max(1, int(sample_rate * window_sec))
    total_windows = math.ceil(frame_count / window_frames)
    window_levels: list[int] = []
    for idx in range(total_windows):
        start_frame = idx * window_frames
        end_frame = min(frame_count, start_frame + window_frames)
        start_byte = start_frame * bytes_per_frame
        end_byte = end_frame * bytes_per_frame
        chunk = frames[start_byte:end_byte]
        if not chunk:
            window_levels.append(0)
            continue
        sample_count = len(chunk) // 2
        samples = struct.unpack("<" + "h" * sample_count, chunk[: sample_count * 2])
        if channels > 1:
            frame_levels = []
            for frame_idx in range(0, len(samples), channels):
                frame_levels.append(max(abs(value) for value in samples[frame_idx : frame_idx + channels]))
            level = int(sum(frame_levels) / max(1, len(frame_levels)))
        else:
            level = int(sum(abs(value) for value in samples) / max(1, len(samples)))
        window_levels.append(level)

    max_level = max(window_levels) if window_levels else 0
    if max_level <= 0:
        return False, "silent_wav"
    silence_threshold = max(80, int(max_level * 0.018))
    groups: list[tuple[bool, int, int]] = []
    group_start = 0
    current_silent = window_levels[0] <= silence_threshold
    for idx, level in enumerate(window_levels[1:], start=1):
        silent = level <= silence_threshold
        if silent != current_silent:
            groups.append((current_silent, group_start, idx))
            group_start = idx
            current_silent = silent
    groups.append((current_silent, group_start, len(window_levels)))

    out = bytearray()
    kept_frames = 0
    changed = False
    previous_silence_truncated = False
    for group_idx, (is_silent, start_win, end_win) in enumerate(groups):
        start_frame = start_win * window_frames
        end_frame = min(frame_count, end_win * window_frames)
        group_frames = max(0, end_frame - start_frame)
        keep_frames = group_frames
        if is_silent:
            if group_idx == 0:
                max_keep = int(sample_rate * max_leading_silence_sec)
            elif group_idx == len(groups) - 1:
                max_keep = int(sample_rate * max_trailing_silence_sec)
            else:
                max_keep = int(sample_rate * max_internal_silence_sec)
            keep_frames = min(group_frames, max_keep)
            if keep_frames < group_frames:
                changed = True
        start_byte = start_frame * bytes_per_frame
        end_byte = (start_frame + keep_frames) * bytes_per_frame
        chunk = bytearray(frames[start_byte:end_byte])
        if previous_silence_truncated and not is_silent:
            fade_pcm16_in_place(
                chunk,
                channels=channels,
                sample_width=sample_width,
                sample_rate=sample_rate,
                fade_sec=splice_fade_sec,
                fade_in=True,
            )
        out += chunk
        kept_frames += keep_frames
        previous_silence_truncated = is_silent and keep_frames < group_frames

    if not changed or kept_frames <= 0:
        return False, "no_change"

    temp_path = wav_path.with_suffix(".a2f_smooth.tmp.wav")
    try:
        with wave.open(str(temp_path), "wb") as dst:
            dst.setparams(params)
            dst.writeframes(bytes(out))
        temp_path.replace(wav_path)
    except Exception as exc:
        try:
            temp_path.unlink(missing_ok=True)
        except Exception:
            pass
        return False, f"write_failed:{exc}"

    old_duration = frame_count / sample_rate
    new_duration = kept_frames / sample_rate
    return True, f"a2f_silence_smooth:{old_duration:.3f}s->{new_duration:.3f}s,threshold={silence_threshold}"


def get_wav_duration_sec(wav_path: Path) -> float:
    try:
        with wave.open(str(wav_path), "rb") as wav:
            frames = wav.getnframes()
            rate = wav.getframerate()
            if rate > 0:
                return max(0.1, frames / float(rate))
    except Exception:
        pass
    return 4.0


def split_text_units(text: str) -> list[str]:
    units: list[str] = []
    current: list[str] = []
    separators = set("，。！？；,.!?;：:\n")
    for ch in text.strip():
        current.append(ch)
        if ch in separators:
            unit = "".join(current).strip()
            if unit:
                units.append(unit)
            current = []
    tail = "".join(current).strip()
    if tail:
        units.append(tail)
    return units or [text.strip() or "reply"]


def build_head_motion_plan(reply_text: str, duration_sec: float) -> dict[str, Any]:
    duration_sec = max(1.0, float(duration_sec))
    units = split_text_units(reply_text)
    event_count = min(6, max(2, len(units)))
    usable_end = max(0.8, duration_sec - 0.35)
    step = usable_end / float(event_count + 1)
    events: list[dict[str, Any]] = []

    for index in range(event_count):
        start_sec = round(max(0.15, step * (index + 1) - 0.25), 3)
        duration = round(min(1.15, max(0.55, step * 0.85)), 3)
        yaw_deg = 0.0
        pitch_deg = 0.0
        event_type = "speech_turn_micro"
        if index in (1, event_count - 2) and duration_sec > 2.5:
            pitch_deg = 0.45
            event_type = "speech_emphasis_nod"

        events.append(
            {
                "event_type": event_type,
                "start_sec": start_sec,
                "duration_sec": duration,
                "strength": 1.0,
                "yaw_deg": yaw_deg,
                "pitch_deg": pitch_deg,
                "roll_deg": 0.0,
                "attack_sec": round(min(0.22, duration * 0.30), 3),
                "release_sec": round(min(0.35, duration * 0.45), 3),
            }
        )

    events.append(
        {
            "event_type": "speech_return_center",
            "start_sec": round(max(0.1, duration_sec - 0.85), 3),
            "duration_sec": round(min(0.8, duration_sec), 3),
            "strength": 1.0,
            "yaw_deg": 0.0,
            "pitch_deg": 0.0,
            "roll_deg": 0.0,
            "attack_sec": 0.1,
            "release_sec": 0.35,
        }
    )

    return {
        "schema_version": "1.0",
        "duration_sec": round(duration_sec, 3),
        "source": "MetaTeacherDialogueBackend",
        "reply_text_preview": reply_text[:80],
        "events": events,
    }


def build_face_behavior_plan(reply_text: str, duration_sec: float) -> dict[str, Any]:
    duration_sec = max(1.0, float(duration_sec))
    units = split_text_units(reply_text)
    events: list[dict[str, Any]] = []

    blink_times: list[float] = []
    first_blink = 0.7 if duration_sec > 1.2 else duration_sec * 0.45
    blink_interval = 2.6
    current = first_blink
    while current < duration_sec - 0.35 and len(blink_times) < 5:
        blink_times.append(round(current, 3))
        current += blink_interval

    for index, start_sec in enumerate(blink_times):
        events.append(
            {
                "event_type": "blink",
                "curve_names": ["EyeBlinkLeft", "EyeBlinkRight"],
                "start_sec": start_sec,
                "duration_sec": 0.22,
                "peak_value": 1.0,
                "attack_sec": 0.07,
                "release_sec": 0.12,
                "source_reason": "dialogue generated blink event",
            }
        )

    if duration_sec > 2.0:
        smile_peak = 0.16 if len(reply_text) < 80 else 0.12
        events.append(
            {
                "event_type": "smile",
                "curve_names": ["MouthSmileLeft", "MouthSmileRight"],
                "start_sec": 0.35,
                "duration_sec": round(min(3.2, max(1.2, duration_sec * 0.45)), 3),
                "peak_value": smile_peak,
                "attack_sec": 0.35,
                "release_sec": 0.45,
                "source_reason": "dialogue friendly response smile",
            }
        )

    if len(units) > 1 or any(ch in reply_text for ch in "！？!?"):
        brow_start = round(min(max(1.0, duration_sec * 0.38), max(0.2, duration_sec - 1.0)), 3)
        events.append(
            {
                "event_type": "brow_raise",
                "curve_names": ["BrowInnerUp"],
                "start_sec": brow_start,
                "duration_sec": 0.85,
                "peak_value": 0.18,
                "attack_sec": 0.20,
                "release_sec": 0.30,
                "source_reason": "dialogue emphasis brow event",
            }
        )

    return {
        "schema_version": "1.0",
        "duration_sec": round(duration_sec, 3),
        "source": "MetaTeacherDialogueBackend",
        "target_system": "Unreal Engine MetaHuman ARKit curves",
        "events": events,
        "warnings": [],
    }


def build_teacher_behavior_plan(reply_text: str, duration_sec: float) -> dict[str, Any]:
    face_plan = build_face_behavior_plan(reply_text, duration_sec)
    head_plan = build_head_motion_plan(reply_text, duration_sec)
    face_events = face_plan["events"]
    head_events = head_plan["events"]
    all_events = []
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
        "source": "MetaTeacherDialogueBackend",
        "target_system": "Unreal Engine MetaHuman A2F plus ARKit behavior curves plus body head look",
        "reply_text_preview": reply_text[:80],
        "face_events": face_events,
        "head_events": head_events,
        "events": all_events,
        "warnings": [
            "Rule-based dialogue behavior plan; later replace parameters with extracted teacher style profile."
        ],
    }


def write_behavior_plans(reply_text: str, wav_path: Path) -> tuple[bool, dict[str, str], float]:
    duration_sec = get_wav_duration_sec(wav_path)
    teacher_plan = build_teacher_behavior_plan(reply_text, duration_sec)
    face_plan = {
        "schema_version": "1.0",
        "duration_sec": teacher_plan["duration_sec"],
        "source": teacher_plan["source"],
        "target_system": "Unreal Engine MetaHuman ARKit curves",
        "events": teacher_plan["face_events"],
        "warnings": teacher_plan["warnings"],
    }
    head_plan = {
        "schema_version": "1.0",
        "duration_sec": teacher_plan["duration_sec"],
        "source": teacher_plan["source"],
        "reply_text_preview": teacher_plan["reply_text_preview"],
        "events": teacher_plan["head_events"],
    }

    try:
        UE_META_TEACHER_DIR.mkdir(parents=True, exist_ok=True)
        UE_TEACHER_PLAN_PATH.write_text(json.dumps(teacher_plan, ensure_ascii=False, indent=2), encoding="utf-8")
        UE_FACE_PLAN_PATH.write_text(json.dumps(face_plan, ensure_ascii=False, indent=2), encoding="utf-8")
        UE_HEAD_PLAN_PATH.write_text(json.dumps(head_plan, ensure_ascii=False, indent=2), encoding="utf-8")
        return True, {
            "teacher_behavior_plan_path": to_ue_path(UE_TEACHER_PLAN_PATH),
            "face_behavior_plan_path": to_ue_path(UE_FACE_PLAN_PATH),
            "head_motion_plan_path": to_ue_path(UE_HEAD_PLAN_PATH),
        }, duration_sec
    except Exception:
        return False, {}, duration_sec


def write_head_motion_plan(reply_text: str, wav_path: Path, output_path: Path = UE_HEAD_PLAN_PATH) -> tuple[bool, str, float]:
    duration_sec = get_wav_duration_sec(wav_path)
    plan = build_head_motion_plan(reply_text, duration_sec)
    try:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(json.dumps(plan, ensure_ascii=False, indent=2), encoding="utf-8")
        return True, to_ue_path(output_path), duration_sec
    except Exception:
        return False, "", duration_sec


class DialogueBackend:
    def __init__(
        self,
        enable_tts: bool = True,
        llm_provider: str = "ollama",
        ollama_model: str = DEFAULT_OLLAMA_MODEL,
        ollama_url: str = DEFAULT_OLLAMA_URL,
        ollama_timeout_sec: float = 120.0,
        max_history_turns: int = 4,
        tts_engine: str = DEFAULT_TTS_ENGINE,
        edge_tts_voice: str = DEFAULT_EDGE_TTS_VOICE,
        edge_tts_rate: str = DEFAULT_EDGE_TTS_RATE,
        edge_tts_pitch: str = DEFAULT_EDGE_TTS_PITCH,
        edge_tts_sample_rate: int = DEFAULT_EDGE_TTS_SAMPLE_RATE,
    ):
        self.enable_tts = enable_tts
        self.llm_provider = llm_provider
        self.ollama_model = ollama_model
        self.ollama_url = ollama_url
        self.ollama_timeout_sec = ollama_timeout_sec
        self.max_history_turns = max(0, max_history_turns)
        self.tts_engine = tts_engine
        self.edge_tts_voice = edge_tts_voice
        self.edge_tts_rate = edge_tts_rate
        self.edge_tts_pitch = edge_tts_pitch
        self.edge_tts_sample_rate = edge_tts_sample_rate
        self.total_tokens_by_session: dict[str, int] = {}
        self.history_by_session: dict[str, list[dict[str, str]]] = {}
        self.teacher_style_by_session: dict[str, str] = {}

    def build_reply(self, session_id: str, user_text: str, warnings: list[str], teacher_style: str = "calm_explain") -> tuple[str, str]:
        if self.llm_provider == "mock":
            return build_mock_reply(user_text), "mock"

        history = self.history_by_session.get(session_id, [])
        ok, reply_text, source_or_warning = call_ollama_chat(
            user_text=user_text,
            history=history,
            model=self.ollama_model,
            base_url=self.ollama_url,
            timeout_sec=self.ollama_timeout_sec,
            teacher_style=teacher_style,
        )
        if ok:
            return reply_text, source_or_warning

        warnings.append(source_or_warning)
        return build_mock_reply(user_text), "mock_fallback"

    def remember_turn(self, session_id: str, user_text: str, reply_text: str) -> None:
        if not user_text or not reply_text:
            return
        history = self.history_by_session.setdefault(session_id, [])
        history.append({"role": "user", "content": user_text})
        history.append({"role": "assistant", "content": reply_text})
        max_messages = self.max_history_turns * 2
        if max_messages > 0 and len(history) > max_messages:
            del history[:-max_messages]

    def synthesize_speech(self, text: str, wav_path: Path, warnings: list[str]) -> str:
        engine = (self.tts_engine or "sapi").lower()
        tts_text = prepare_text_for_a2f_tts(text)
        if tts_text != text:
            warnings.append("TTS text normalized for smoother A2F playback.")
        if engine == "edge":
            ok, engine_or_warning = synthesize_with_edge_tts(
                tts_text,
                wav_path,
                voice=self.edge_tts_voice,
                rate=self.edge_tts_rate,
                pitch=self.edge_tts_pitch,
                sample_rate=self.edge_tts_sample_rate,
            )
            if ok:
                smooth_ok, smooth_message = smooth_wav_silence_for_a2f(wav_path)
                if smooth_ok:
                    return f"{engine_or_warning}_{smooth_message}"
                warnings.append(f"TTS smoothing skipped: {smooth_message}")
                return engine_or_warning
            warnings.append(engine_or_warning)
            ok, engine_or_warning = synthesize_with_windows_sapi(tts_text, wav_path)
            if ok:
                smooth_ok, smooth_message = smooth_wav_silence_for_a2f(wav_path)
                if smooth_ok:
                    return f"{engine_or_warning}_fallback_after_edge_{smooth_message}"
                warnings.append(f"TTS smoothing skipped: {smooth_message}")
                return f"{engine_or_warning}_fallback_after_edge"
            warnings.append(engine_or_warning)
        else:
            ok, engine_or_warning = synthesize_with_windows_sapi(tts_text, wav_path)
            if ok:
                smooth_ok, smooth_message = smooth_wav_silence_for_a2f(wav_path)
                if smooth_ok:
                    return f"{engine_or_warning}_{smooth_message}"
                warnings.append(f"TTS smoothing skipped: {smooth_message}")
                return engine_or_warning
            warnings.append(engine_or_warning)

        synthesize_fallback_beep(wav_path)
        return "fallback_beep"

    def handle_chat(self, payload: dict[str, Any]) -> dict[str, Any]:
        session_id = str(payload.get("session_id") or "default")
        user_text = str(payload.get("user_text") or payload.get("text") or "").strip()
        teacher_style = normalize_teacher_style(
            payload.get("teacher_style") or payload.get("teacher_style_name") or self.teacher_style_by_session.get(session_id)
        )
        self.teacher_style_by_session[session_id] = teacher_style
        warnings: list[str] = []
        reply_text, llm_engine = self.build_reply(session_id, user_text, warnings, teacher_style)
        self.remember_turn(session_id, user_text, reply_text)

        last_tokens = estimate_tokens(user_text) + estimate_tokens(reply_text)
        total_tokens = self.total_tokens_by_session.get(session_id, 0) + last_tokens
        self.total_tokens_by_session[session_id] = total_tokens

        wav_path = TTS_OUTPUT_DIR / f"reply_{now_id()}_{int(time.time() * 1000) % 1000:03d}.wav"
        tts_engine = "disabled"

        if self.enable_tts:
            tts_engine = self.synthesize_speech(reply_text, wav_path, warnings)

        plans_ok, plan_paths, audio_duration_sec = write_behavior_plans(reply_text, wav_path)
        if not plans_ok:
            warnings.append(f"Failed to write teacher behavior plans: {to_ue_path(UE_TEACHER_PLAN_PATH)}")

        return {
            "ok": True,
            "session_id": session_id,
            "reply_text": reply_text,
            "wav_path": to_ue_path(wav_path),
            "audio_duration_sec": round(audio_duration_sec, 3),
            "teacher_behavior_plan_path": plan_paths.get("teacher_behavior_plan_path", ""),
            "face_behavior_plan_path": plan_paths.get("face_behavior_plan_path", ""),
            "head_motion_plan_path": plan_paths.get("head_motion_plan_path", ""),
            "total_tokens": total_tokens,
            "last_tokens": last_tokens,
            "llm_engine": llm_engine,
            "tts_engine": tts_engine,
            "teacher_style": teacher_style,
            "teacher_style_label": teacher_style_label(teacher_style),
            "warnings": warnings,
        }

    def handle_style_select(self, payload: dict[str, Any]) -> dict[str, Any]:
        session_id = str(payload.get("session_id") or "default")
        teacher_style = normalize_teacher_style(payload.get("teacher_style") or payload.get("teacher_style_name"))
        self.teacher_style_by_session[session_id] = teacher_style
        return {
            "ok": True,
            "session_id": session_id,
            "teacher_style": teacher_style,
            "teacher_style_label": teacher_style_label(teacher_style),
            "style_notice": f"Teacher style selected: {teacher_style_label(teacher_style)}",
        }


def make_handler(backend: DialogueBackend):
    class MetaTeacherRequestHandler(BaseHTTPRequestHandler):
        server_version = "MetaTeacherDialogueBackend/0.1"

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

        def do_OPTIONS(self) -> None:
            self._send_json(200, {"ok": True})

        def do_GET(self) -> None:
            if self.path in ("/", "/health"):
                self._send_json(
                    200,
                    {
                        "ok": True,
                        "service": "MetaTeacher dialogue backend",
                        "chat_endpoint": "/chat",
                        "style_select_endpoint": "/style/select",
                        "llm_provider": backend.llm_provider,
                        "ollama_model": backend.ollama_model,
                    },
                )
                return
            self._send_json(404, {"ok": False, "error": f"Unknown path: {self.path}"})

        def do_POST(self) -> None:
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

            if self.path != "/chat":
                self._send_json(404, {"ok": False, "error": f"Unknown path: {self.path}"})
                return

            try:
                content_length = int(self.headers.get("Content-Length", "0"))
                raw_body = self.rfile.read(content_length).decode("utf-8")
                payload = json.loads(raw_body) if raw_body else {}
            except Exception as exc:
                self._send_json(400, {"ok": False, "error": f"Invalid JSON request: {exc}"})
                return

            try:
                response = backend.handle_chat(payload)
            except Exception as exc:
                self._send_json(500, {"ok": False, "error": str(exc)})
                return

            self._send_json(200, response)

        def log_message(self, fmt: str, *args: Any) -> None:
            message = fmt % args
            if "GET /style/current" in message:
                return
            print(f"[{time.strftime('%H:%M:%S')}] {self.address_string()} - {message}")

    return MetaTeacherRequestHandler


def main() -> None:
    parser = argparse.ArgumentParser(description="MetaTeacher local dialogue backend.")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--no-tts", action="store_true", help="Return JSON without generating a wav file.")
    parser.add_argument("--llm-provider", choices=("ollama", "mock"), default="ollama")
    parser.add_argument("--ollama-url", default=DEFAULT_OLLAMA_URL)
    parser.add_argument("--ollama-model", default=DEFAULT_OLLAMA_MODEL)
    parser.add_argument("--ollama-timeout", type=float, default=120.0)
    parser.add_argument("--max-history-turns", type=int, default=4)
    parser.add_argument("--tts-engine", choices=("edge", "sapi"), default=DEFAULT_TTS_ENGINE)
    parser.add_argument("--edge-tts-voice", default=DEFAULT_EDGE_TTS_VOICE)
    parser.add_argument("--edge-tts-rate", default=DEFAULT_EDGE_TTS_RATE)
    parser.add_argument("--edge-tts-pitch", default=DEFAULT_EDGE_TTS_PITCH)
    parser.add_argument("--edge-tts-sample-rate", type=int, default=DEFAULT_EDGE_TTS_SAMPLE_RATE)
    args = parser.parse_args()

    TTS_OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    backend = DialogueBackend(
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
    server = ThreadingHTTPServer((args.host, args.port), make_handler(backend))

    print(f"MetaTeacher dialogue backend listening on http://{args.host}:{args.port}")
    print(f"LLM provider: {args.llm_provider}")
    if args.llm_provider == "ollama":
        print(f"Ollama: {args.ollama_model} at {args.ollama_url}")
    print(f"TTS: {args.tts_engine}")
    if args.tts_engine == "edge":
        print(f"Edge voice: {args.edge_tts_voice}, rate={args.edge_tts_rate}, pitch={args.edge_tts_pitch}, sample_rate={args.edge_tts_sample_rate}")
    print("POST /chat with JSON: {\"session_id\":\"default\", \"user_text\":\"hello\"}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopping backend.")
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
