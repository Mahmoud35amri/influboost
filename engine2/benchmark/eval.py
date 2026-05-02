"""Benchmark evaluation — accuracy, macro-F1, confusion matrix, per-language breakdown.

Usage:
    python -m engine2.benchmark.eval
    python -m engine2.benchmark.eval --gold engine2/benchmark/labeled_30.jsonl
    python -m engine2.benchmark.eval --gold engine2/benchmark/tunizi_subset.jsonl engine2/benchmark/labeled_30.jsonl
    python -m engine2.benchmark.eval --mock   # fast run with MockSentimentClient (no models)

Output: accuracy, macro-F1, 3x3 confusion matrix, per-language F1, latency histogram,
        Tier-1 vs Tier-2 escalation rate.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
from collections import defaultdict
from dataclasses import dataclass

sys.path.append(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))


LABELS = ["positive", "negative", "neutral"]
LABEL_IDX = {l: i for i, l in enumerate(LABELS)}


# ── Metrics ────────────────────────────────────────────────────────────────────

def _confusion_matrix(y_true: list[str], y_pred: list[str]) -> list[list[int]]:
    matrix = [[0] * 3 for _ in range(3)]
    for t, p in zip(y_true, y_pred):
        ti = LABEL_IDX.get(t, -1)
        pi = LABEL_IDX.get(p, -1)
        if ti >= 0 and pi >= 0:
            matrix[ti][pi] += 1
    return matrix


def _per_class_f1(matrix: list[list[int]]) -> dict[str, float]:
    f1s = {}
    for i, label in enumerate(LABELS):
        tp = matrix[i][i]
        fp = sum(matrix[r][i] for r in range(3)) - tp
        fn = sum(matrix[i][c] for c in range(3)) - tp
        precision = tp / (tp + fp) if (tp + fp) > 0 else 0.0
        recall = tp / (tp + fn) if (tp + fn) > 0 else 0.0
        f1s[label] = (2 * precision * recall / (precision + recall)) if (precision + recall) > 0 else 0.0
    return f1s


def _macro_f1(f1s: dict[str, float]) -> float:
    return sum(f1s.values()) / len(f1s)


def _accuracy(y_true: list[str], y_pred: list[str]) -> float:
    if not y_true:
        return 0.0
    return sum(t == p for t, p in zip(y_true, y_pred)) / len(y_true)


# ── Data loading ───────────────────────────────────────────────────────────────

@dataclass
class GoldItem:
    text_id: str
    text: str
    label: str
    language: str
    country: str


def _load_gold(paths: list[str]) -> list[GoldItem]:
    items = []
    for path in paths:
        with open(path, encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                d = json.loads(line)
                items.append(GoldItem(
                    text_id=d.get("text_id", ""),
                    text=d["text"],
                    label=d["label"],
                    language=d.get("language", "unknown"),
                    country=d.get("country", ""),
                ))
    return items


# ── Inference ─────────────────────────────────────────────────────────────────

def _predict_mock(items: list[GoldItem]) -> tuple[list[str], list[float], list[bool]]:
    """Use MockSentimentClient — no model loads. For fast CI validation."""
    from engine2.tests.conftest import MockSentimentClient
    client = MockSentimentClient()
    labels, confs, escalated = [], [], []
    for item in items:
        r = client.predict(item.text, item.text_id)
        labels.append(r.sentiment_label)
        confs.append(r.confidence)
        escalated.append(False)
    return labels, confs, escalated


def _predict_pipeline(items: list[GoldItem]) -> tuple[list[str], list[float], list[bool]]:
    """Use the real pipeline (loads models). Skips cache for cold latency measurement."""
    from engine2.sentiment import classify

    labels, confs, escalated = [], [], []
    atlas_model_prefix = "MBZUAI"

    for item in items:
        r = classify(
            text=item.text,
            text_id=item.text_id,
            country=item.country,
            skip_cache=True,
        )
        labels.append(r.sentiment_label)
        confs.append(r.confidence)
        escalated.append(atlas_model_prefix in getattr(r, "_model_id", ""))
    return labels, confs, escalated


# ── Report printing ────────────────────────────────────────────────────────────

def _print_report(
    gold: list[GoldItem],
    pred_labels: list[str],
    latencies_ms: list[float],
    escalated: list[bool],
) -> None:
    y_true = [g.label for g in gold]
    y_pred = pred_labels

    acc = _accuracy(y_true, y_pred)
    matrix = _confusion_matrix(y_true, y_pred)
    f1s = _per_class_f1(matrix)
    macro = _macro_f1(f1s)

    print("\n" + "=" * 60)
    print("ENGINE 2 BENCHMARK RESULTS")
    print("=" * 60)
    print(f"Total items : {len(gold)}")
    print(f"Accuracy    : {acc:.1%}")
    print(f"Macro-F1    : {macro:.3f}")
    print()

    print("Per-class F1:")
    for label in LABELS:
        print(f"  {label:10s}: {f1s[label]:.3f}")
    print()

    print("Confusion matrix (rows=true, cols=pred):")
    header = f"{'':12s}" + "".join(f"{l:10s}" for l in LABELS)
    print(header)
    for i, label in enumerate(LABELS):
        row = f"  {label:10s}" + "".join(f"{matrix[i][j]:10d}" for j in range(3))
        print(row)
    print()

    # Per-language breakdown
    lang_items: dict[str, list[tuple[str, str]]] = defaultdict(list)
    for g, p in zip(gold, y_pred):
        lang_items[g.language].append((g.label, p))

    print("Per-language breakdown:")
    for lang in sorted(lang_items):
        lt = [t for t, _ in lang_items[lang]]
        lp = [p for _, p in lang_items[lang]]
        lm = _confusion_matrix(lt, lp)
        lf1s = _per_class_f1(lm)
        lmacro = _macro_f1(lf1s)
        lacc = _accuracy(lt, lp)
        print(f"  {lang:20s}: n={len(lt):3d}  acc={lacc:.1%}  macro-F1={lmacro:.3f}")
    print()

    # Latency
    if latencies_ms:
        sorted_lat = sorted(latencies_ms)
        n = len(sorted_lat)
        p50 = sorted_lat[int(n * 0.50)]
        p95 = sorted_lat[min(int(n * 0.95), n - 1)]
        print(f"Latency (ms): p50={p50:.1f}  p95={p95:.1f}")

    # Escalation rate
    n_escalated = sum(escalated)
    esc_rate = n_escalated / len(escalated) if escalated else 0.0
    print(f"Tier-2 escalation rate: {esc_rate:.1%} ({n_escalated}/{len(escalated)})")
    print()

    # Demo targets
    print("Demo targets:")
    _ok = lambda v: "PASS" if v else "FAIL"
    print(f"  Overall macro-F1 >= 0.70 : {_ok(macro >= 0.70)} ({macro:.3f})")
    arabizi_items = lang_items.get("darija_arabizi", [])
    if arabizi_items:
        lt = [t for t, _ in arabizi_items]
        lp = [p for _, p in arabizi_items]
        lm = _confusion_matrix(lt, lp)
        lf1s = _per_class_f1(lm)
        arabizi_f1 = _macro_f1(lf1s)
        print(f"  Arabizi macro-F1 >= 0.60 : {_ok(arabizi_f1 >= 0.60)} ({arabizi_f1:.3f})")
    arabic_items = lang_items.get("arabic", [])
    if arabic_items:
        lt = [t for t, _ in arabic_items]
        lp = [p for _, p in arabic_items]
        lm = _confusion_matrix(lt, lp)
        lf1s = _per_class_f1(lm)
        arabic_f1 = _macro_f1(lf1s)
        print(f"  Arabic macro-F1 >= 0.80  : {_ok(arabic_f1 >= 0.80)} ({arabic_f1:.3f})")
    print(f"  Tier-2 escalation <= 30% : {_ok(esc_rate <= 0.30)} ({esc_rate:.1%})")
    print()


# ── CLI ────────────────────────────────────────────────────────────────────────

def _default_gold_paths() -> list[str]:
    base = os.path.dirname(os.path.abspath(__file__))
    paths = []
    for fname in ("tunizi_subset.jsonl", "labeled_30.jsonl"):
        p = os.path.join(base, fname)
        if os.path.exists(p):
            paths.append(p)
    return paths


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Engine 2 benchmark evaluation")
    parser.add_argument(
        "--gold", nargs="+", default=None,
        help="Path(s) to .jsonl gold file(s). Defaults to benchmark/tunizi_subset.jsonl + labeled_30.jsonl",
    )
    parser.add_argument(
        "--mock", action="store_true",
        help="Use MockSentimentClient (no model loads) — fast CI/dev run",
    )
    args = parser.parse_args(argv)

    gold_paths = args.gold or _default_gold_paths()
    if not gold_paths:
        print("No gold files found. Provide --gold or place *.jsonl files in engine2/benchmark/")
        sys.exit(1)

    print(f"Loading gold data from: {gold_paths}")
    gold = _load_gold(gold_paths)
    print(f"Loaded {len(gold)} items.")

    pred_labels: list[str] = []
    latencies_ms: list[float] = []
    escalated: list[bool] = []

    if args.mock:
        print("Running in --mock mode (no models loaded)…")
        t0 = time.perf_counter()
        pred_labels, confs, escalated = _predict_mock(gold)
        total_ms = (time.perf_counter() - t0) * 1000
        latencies_ms = [total_ms / len(gold)] * len(gold)
    else:
        print("Running full pipeline (models will be loaded on first call)…")
        for item in gold:
            t0 = time.perf_counter()
            labels_batch, confs_batch, esc_batch = _predict_pipeline([item])
            elapsed = (time.perf_counter() - t0) * 1000
            pred_labels.extend(labels_batch)
            latencies_ms.append(elapsed)
            escalated.extend(esc_batch)

    _print_report(gold, pred_labels, latencies_ms, escalated)


if __name__ == "__main__":
    main()
