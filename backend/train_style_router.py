from __future__ import annotations

import argparse
import json
from collections import Counter
from pathlib import Path
from typing import Any

import joblib
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import accuracy_score, classification_report, confusion_matrix
from sklearn.model_selection import train_test_split
from sklearn.pipeline import Pipeline

from style_planner import TEACHER_STYLES


DEFAULT_INPUT = Path(__file__).resolve().parent / "outputs" / "style_router" / "pseudo_labeled_style_segments.jsonl"
DEFAULT_OUTPUT = Path(__file__).resolve().parent / "outputs" / "style_router" / "style_router_tfidf_logreg.joblib"


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    with path.open("r", encoding="utf-8") as reader:
        for line in reader:
            line = line.strip()
            if line:
                rows.append(json.loads(line))
    return rows


def train_router(input_path: Path, output_path: Path, min_confidence: float) -> dict[str, Any]:
    rows = [
        row
        for row in read_jsonl(input_path)
        if row.get("style_id") in TEACHER_STYLES and float(row.get("confidence") or 0.0) >= min_confidence
    ]
    if len(rows) < 50:
        raise ValueError(f"Not enough pseudo-labeled rows after filtering: {len(rows)}")

    texts = [str(row["text"]) for row in rows]
    labels = [str(row["style_id"]) for row in rows]
    label_counts = Counter(labels)
    stratify = labels if min(label_counts.values()) >= 2 else None
    x_train, x_val, y_train, y_val = train_test_split(
        texts,
        labels,
        test_size=0.20,
        random_state=42,
        stratify=stratify,
    )

    vectorizer = TfidfVectorizer(
        analyzer="char",
        ngram_range=(1, 4),
        min_df=1,
        max_features=12000,
        sublinear_tf=True,
    )
    classifier = LogisticRegression(
        max_iter=1200,
        class_weight="balanced",
        solver="liblinear",
        random_state=42,
    )
    pipeline = Pipeline([("vectorizer", vectorizer), ("classifier", classifier)])
    pipeline.fit(x_train, y_train)
    y_pred = pipeline.predict(x_val)
    labels_order = list(TEACHER_STYLES)
    report = {
        "input_path": str(input_path),
        "output_path": str(output_path),
        "min_confidence": min_confidence,
        "train_rows": len(x_train),
        "validation_rows": len(x_val),
        "label_counts": dict(label_counts),
        "validation_accuracy": float(accuracy_score(y_val, y_pred)),
        "classification_report": classification_report(y_val, y_pred, labels=labels_order, zero_division=0, output_dict=True),
        "confusion_matrix": confusion_matrix(y_val, y_pred, labels=labels_order).tolist(),
        "labels": labels_order,
        "model_type": "char_tfidf_logistic_regression",
    }
    output_path.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "vectorizer": pipeline.named_steps["vectorizer"],
        "classifier": pipeline.named_steps["classifier"],
        "labels": labels_order,
        "metadata": report,
    }
    joblib.dump(payload, output_path)
    output_path.with_suffix(".report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description="Train a lightweight pseudo-supervised teacher style router.")
    parser.add_argument("--input", type=Path, default=DEFAULT_INPUT)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--min-confidence", type=float, default=0.60)
    args = parser.parse_args()
    report = train_router(args.input, args.output, args.min_confidence)
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
