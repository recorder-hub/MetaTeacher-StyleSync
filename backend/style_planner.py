from __future__ import annotations

import argparse
import json
import os
import re
from collections import Counter
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any


TEACHER_STYLES = (
    "calm_explain",
    "encouraging_smile",
    "questioning_prompt",
    "correction_serious",
    "thinking_pause",
)

STYLE_LABELS = {
    "calm_explain": "Calm Explain",
    "encouraging_smile": "Encouraging Smile",
    "questioning_prompt": "Questioning Prompt",
    "correction_serious": "Correction Serious",
    "thinking_pause": "Thinking Pause",
}

BASE_INTENSITY = {
    "calm_explain": 0.40,
    "encouraging_smile": 0.62,
    "questioning_prompt": 0.58,
    "correction_serious": 0.64,
    "thinking_pause": 0.52,
}

DEFAULT_MODEL_PATH = Path(__file__).resolve().parent / "outputs" / "style_router" / "style_router_tfidf_logreg.joblib"
_TRAINED_ROUTER_CACHE: dict[str, Any] | None = None
_TRAINED_ROUTER_CACHE_PATH = ""


@dataclass
class StyleSegment:
    text: str
    style_id: str
    style_label: str
    intensity: float
    confidence: float
    votes: dict[str, str]
    scores: dict[str, float]
    reasons: list[str]


KEYWORDS: dict[str, list[tuple[str, float]]] = {
    "encouraging_smile": [
        ("很好", 1.0),
        ("很棒", 1.0),
        ("不错", 1.0),
        ("对了", 0.9),
        ("做得对", 1.0),
        ("加油", 0.9),
        ("别担心", 0.9),
        ("可以的", 0.8),
        ("有进步", 0.9),
        ("继续保持", 0.8),
        ("值得肯定", 0.8),
    ],
    "questioning_prompt": [
        ("为什么", 1.0),
        ("你觉得", 0.9),
        ("想一想", 0.9),
        ("有没有", 0.9),
        ("能不能", 0.8),
        ("是不是", 0.8),
        ("如何", 0.7),
        ("哪", 0.7),
        ("吗", 0.7),
        ("呢", 0.6),
        ("？", 1.0),
        ("?", 1.0),
    ],
    "correction_serious": [
        ("注意", 1.0),
        ("不对", 1.0),
        ("错误", 1.0),
        ("错了", 1.0),
        ("不能", 0.9),
        ("不要", 0.9),
        ("应该", 0.8),
        ("更准确", 0.9),
        ("这里要", 0.8),
        ("关键是", 0.7),
        ("容易混淆", 0.9),
        ("纠正", 1.0),
        ("检查", 0.7),
        ("遗漏", 0.8),
    ],
    "thinking_pause": [
        ("分析", 0.9),
        ("推理", 0.9),
        ("假设", 0.8),
        ("先看", 0.7),
        ("一步步", 0.9),
        ("观察", 0.7),
        ("比较", 0.7),
        ("因为", 0.7),
        ("所以", 0.7),
        ("因此", 0.7),
        ("如果", 0.7),
        ("那么", 0.6),
        ("规律", 0.7),
        ("思路", 0.7),
        ("判断", 0.7),
    ],
    "calm_explain": [
        ("表示", 0.7),
        ("定义", 0.8),
        ("概念", 0.8),
        ("公式", 0.7),
        ("例如", 0.7),
        ("也就是", 0.8),
        ("说明", 0.7),
        ("等于", 0.6),
        ("函数", 0.6),
        ("直线", 0.6),
        ("可以理解为", 0.8),
    ],
}


def clamp(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))


def normalize_style(style: str | None) -> str:
    if not style:
        return "calm_explain"
    style = str(style).strip().lower()
    aliases = {
        "calm": "calm_explain",
        "smile": "encouraging_smile",
        "happy": "encouraging_smile",
        "question": "questioning_prompt",
        "serious": "correction_serious",
        "correction": "correction_serious",
        "thinking": "thinking_pause",
    }
    return aliases.get(style, style if style in TEACHER_STYLES else "calm_explain")


def split_text_segments(text: str) -> list[str]:
    text = re.sub(r"\s+", " ", str(text or "")).strip()
    if not text:
        return []
    parts = re.findall(r"[^。！？!?；;，,]+[。！？!?；;，,]?", text)
    segments: list[str] = []
    carry = ""
    for raw in parts:
        item = raw.strip()
        if not item:
            continue
        plain_len = len(re.sub(r"[。！？!?；;，,\s]", "", item))
        if plain_len <= 3 and segments:
            segments[-1] += item
            continue
        if carry:
            item = carry + item
            carry = ""
        if plain_len <= 2:
            carry = item
            continue
        segments.append(item)
    if carry:
        if segments:
            segments[-1] += carry
        else:
            segments.append(carry)
    return segments or [text]


def keyword_label(text: str) -> tuple[str | None, float, str]:
    scores = {style: 0.0 for style in TEACHER_STYLES}
    hits: list[str] = []
    for style, keywords in KEYWORDS.items():
        for keyword, weight in keywords:
            if keyword in text:
                scores[style] += weight
                hits.append(f"{style}:{keyword}")
    style, score = max(scores.items(), key=lambda item: item[1])
    if score <= 0.0:
        return None, 0.0, "no keyword hit"
    return style, clamp(score / 2.2, 0.35, 1.0), "keywords=" + ",".join(hits[:6])


def pattern_label(text: str) -> tuple[str | None, float, str]:
    if any(mark in text for mark in ("？", "?")) or re.search(r"(为什么|你觉得|能不能|有没有|是不是|哪|吗|呢)", text):
        return "questioning_prompt", 0.95, "question form"
    if re.search(r"(注意|不对|错误|错了|不能|不要|应该|更准确|纠正)", text):
        return "correction_serious", 0.90, "correction/reminder form"
    if re.search(r"(很好|很棒|不错|对了|加油|别担心|可以的)", text):
        return "encouraging_smile", 0.90, "encouragement form"
    if re.search(r"(分析|推理|假设|因为|所以|因此|如果|那么|观察|比较)", text):
        return "thinking_pause", 0.82, "reasoning form"
    if re.search(r"(表示|定义|概念|公式|例如|也就是|说明|等于|函数|直线)", text):
        return "calm_explain", 0.72, "explanation form"
    return None, 0.0, "no strong pattern"


def intent_label(text: str) -> tuple[str | None, float, str]:
    if re.search(r"(我们一起|继续|已经|很好|很棒|别担心|加油)", text):
        return "encouraging_smile", 0.78, "supportive teaching intent"
    if re.search(r"(想一想|试着|你能|你会|请你|能否|为什么)", text):
        return "questioning_prompt", 0.80, "elicitation intent"
    if re.search(r"(注意|检查|改|修正|纠正|不能|不要|容易混淆)", text):
        return "correction_serious", 0.80, "corrective intent"
    if re.search(r"(先|再|然后|一步|推理|分析|判断|关系|规律)", text):
        return "thinking_pause", 0.72, "reasoning guidance intent"
    if text:
        return "calm_explain", 0.55, "default explanatory intent"
    return None, 0.0, "empty text"


def trained_model_label(text: str) -> tuple[str | None, float, str]:
    global _TRAINED_ROUTER_CACHE, _TRAINED_ROUTER_CACHE_PATH
    model_path = Path(os.environ.get("METATEACHER_STYLE_ROUTER_MODEL") or DEFAULT_MODEL_PATH)
    if not model_path.exists():
        return None, 0.0, "trained router unavailable"
    try:
        if _TRAINED_ROUTER_CACHE is None or _TRAINED_ROUTER_CACHE_PATH != str(model_path):
            import joblib

            _TRAINED_ROUTER_CACHE = joblib.load(model_path)
            _TRAINED_ROUTER_CACHE_PATH = str(model_path)
        vectorizer = _TRAINED_ROUTER_CACHE["vectorizer"]
        classifier = _TRAINED_ROUTER_CACHE["classifier"]
        labels = list(_TRAINED_ROUTER_CACHE["labels"])
        x = vectorizer.transform([text])
        pred = str(classifier.predict(x)[0])
        if hasattr(classifier, "predict_proba"):
            probs = classifier.predict_proba(x)[0]
            label_index = labels.index(pred) if pred in labels else int(probs.argmax())
            confidence = float(probs[label_index])
        else:
            confidence = 0.70
        return normalize_style(pred), clamp(confidence, 0.0, 1.0), f"trained router={model_path.name}"
    except Exception as exc:  # noqa: BLE001 - runtime should fall back to rules.
        return None, 0.0, f"trained router failed: {exc}"


def label_segment(text: str, fallback_style: str = "calm_explain") -> StyleSegment:
    fallback_style = normalize_style(fallback_style)
    labelers = {
        "keyword": keyword_label,
        "pattern": pattern_label,
        "teaching_intent": intent_label,
        "trained_model": trained_model_label,
    }
    votes: dict[str, str] = {}
    scores = {style: 0.0 for style in TEACHER_STYLES}
    reasons: list[str] = []
    total_weight = 0.0
    for name, fn in labelers.items():
        style, strength, reason = fn(text)
        if not style:
            continue
        strength = clamp(float(strength), 0.0, 1.0)
        votes[name] = style
        scores[style] += strength
        total_weight += strength
        reasons.append(f"{name}:{reason}")
    if total_weight <= 0.0:
        votes["fallback"] = fallback_style
        scores[fallback_style] += 0.5
        total_weight = 0.5
        reasons.append("fallback:no weak labeler matched")
    style_id, style_score = max(scores.items(), key=lambda item: item[1])
    confidence = style_score / max(total_weight, 1e-6)
    intensity = BASE_INTENSITY[style_id] + (confidence - 0.5) * 0.22
    if any(mark in text for mark in ("！", "!", "？", "?")):
        intensity += 0.06
    if len(text) <= 8:
        intensity -= 0.04
    intensity = clamp(intensity, 0.30, 0.90)
    return StyleSegment(
        text=text,
        style_id=style_id,
        style_label=STYLE_LABELS[style_id],
        intensity=round(float(intensity), 3),
        confidence=round(float(confidence), 3),
        votes=votes,
        scores={style: round(float(value), 3) for style, value in scores.items()},
        reasons=reasons,
    )


def merge_adjacent_segments(segments: list[StyleSegment]) -> list[StyleSegment]:
    if not segments:
        return []
    merged: list[StyleSegment] = [segments[0]]
    for segment in segments[1:]:
        last = merged[-1]
        if segment.style_id != last.style_id:
            merged.append(segment)
            continue
        total_len = max(1, len(last.text) + len(segment.text))
        last_weight = len(last.text) / total_len
        seg_weight = len(segment.text) / total_len
        last.text += segment.text
        last.intensity = round(last.intensity * last_weight + segment.intensity * seg_weight, 3)
        last.confidence = round(last.confidence * last_weight + segment.confidence * seg_weight, 3)
        last.reasons = (last.reasons + segment.reasons)[:8]
        for key, value in segment.votes.items():
            last.votes[f"{key}_{len(last.votes)}"] = value
        for style, value in segment.scores.items():
            last.scores[style] = round(max(last.scores.get(style, 0.0), value), 3)
    return merged


def plan_reply_styles(reply_text: str, fallback_style: str = "calm_explain") -> dict[str, Any]:
    fallback_style = normalize_style(fallback_style)
    raw_segments = split_text_segments(reply_text)
    labeled = [label_segment(segment, fallback_style=fallback_style) for segment in raw_segments]
    segments = merge_adjacent_segments(labeled)
    if not segments and reply_text:
        segments = [label_segment(reply_text, fallback_style=fallback_style)]
    char_counts = Counter()
    for segment in segments:
        char_counts[segment.style_id] += max(1, len(segment.text))
    dominant_style = char_counts.most_common(1)[0][0] if char_counts else fallback_style
    mean_confidence = sum(item.confidence for item in segments) / max(1, len(segments))
    return {
        "schema_version": "auto_style_plan_v1",
        "source": "agreement_based_weak_style_router",
        "fallback_style": fallback_style,
        "dominant_style": dominant_style,
        "dominant_style_label": STYLE_LABELS[dominant_style],
        "mean_confidence": round(float(mean_confidence), 3),
        "segment_count": len(segments),
        "segments": [asdict(segment) for segment in segments],
        "style_char_counts": dict(char_counts),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Plan teacher expression styles from reply text.")
    parser.add_argument("text", nargs="*", help="Reply text to segment and label.")
    parser.add_argument("--fallback-style", default="calm_explain")
    args = parser.parse_args()
    text = " ".join(args.text).strip()
    if not text:
        text = "这个思路很好，不过这里有一个小错误，我们一起想一想为什么。"
    print(json.dumps(plan_reply_styles(text, args.fallback_style), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
