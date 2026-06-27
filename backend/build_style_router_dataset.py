from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

from style_planner import TEACHER_STYLES, normalize_style, plan_reply_styles


DEFAULT_DATASET_ROOT = Path(r"E:\SyntheticTeacherExpressionDataset_EduChatV4")
DEFAULT_OUTPUT = Path(__file__).resolve().parent / "outputs" / "style_router" / "pseudo_labeled_style_segments.jsonl"


def iter_samples(samples_path: Path):
    with samples_path.open("r", encoding="utf-8") as reader:
        for line in reader:
            line = line.strip()
            if not line:
                continue
            yield json.loads(line)


def choose_segment_label(segment: dict[str, Any], template_style: str, confidence_threshold: float) -> tuple[str, float, str]:
    planner_style = normalize_style(segment.get("style_id"))
    planner_confidence = float(segment.get("confidence") or 0.0)
    template_style = normalize_style(template_style)
    if planner_confidence >= confidence_threshold:
        return planner_style, planner_confidence, "agreement_router"
    if template_style in TEACHER_STYLES:
        return template_style, max(0.55, planner_confidence), "template_style_fallback"
    return planner_style, planner_confidence, "low_confidence_router"


def build_dataset(dataset_root: Path, output_path: Path, confidence_threshold: float) -> dict[str, Any]:
    samples_path = dataset_root / "metadata" / "samples.jsonl"
    if not samples_path.exists():
        raise FileNotFoundError(f"samples.jsonl not found: {samples_path}")

    output_path.parent.mkdir(parents=True, exist_ok=True)
    counts: dict[str, int] = {style: 0 for style in TEACHER_STYLES}
    source_counts: dict[str, int] = {}
    total = 0
    with output_path.open("w", encoding="utf-8") as writer:
        for sample in iter_samples(samples_path):
            text = str(sample.get("chinese_text") or "").strip()
            if not text:
                continue
            template_style = normalize_style(sample.get("style_name"))
            plan = plan_reply_styles(text, fallback_style=template_style)
            for index, segment in enumerate(plan.get("segments") or []):
                segment_text = str(segment.get("text") or "").strip()
                if len(segment_text) < 2:
                    continue
                label, confidence, label_source = choose_segment_label(segment, template_style, confidence_threshold)
                row = {
                    "sample_id": sample.get("sample_id", ""),
                    "segment_index": index,
                    "text": segment_text,
                    "style_id": label,
                    "style_label_source": label_source,
                    "confidence": round(float(confidence), 3),
                    "template_style": template_style,
                    "router_style": segment.get("style_id", ""),
                    "router_confidence": segment.get("confidence", 0.0),
                    "intensity": segment.get("intensity", sample.get("intensity", 0.5)),
                    "votes": segment.get("votes", {}),
                    "reasons": segment.get("reasons", []),
                }
                writer.write(json.dumps(row, ensure_ascii=False) + "\n")
                counts[label] = counts.get(label, 0) + 1
                source_counts[label_source] = source_counts.get(label_source, 0) + 1
                total += 1
    report = {
        "dataset_root": str(dataset_root),
        "output_path": str(output_path),
        "confidence_threshold": confidence_threshold,
        "total_segments": total,
        "style_counts": counts,
        "label_source_counts": source_counts,
    }
    report_path = output_path.with_suffix(".report.json")
    report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description="Build pseudo-labeled data for the MetaTeacher style router.")
    parser.add_argument("--dataset-root", type=Path, default=DEFAULT_DATASET_ROOT)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--confidence-threshold", type=float, default=0.75)
    args = parser.parse_args()
    report = build_dataset(args.dataset_root, args.output, args.confidence_threshold)
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
