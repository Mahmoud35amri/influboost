"""Threshold calibration — sweep τ_lang to maximise macro-F1 while keeping Tier-2 ≤ 30%.

Usage:
    python -m engine2.benchmark.calibrate
    python -m engine2.benchmark.calibrate --gold engine2/benchmark/labeled_30.jsonl
    python -m engine2.benchmark.calibrate --mock   # fast run, writes mock-derived thresholds

After running, overwrites engine2/thresholds.py with the chosen per-language values.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from collections import defaultdict

sys.path.append(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))


THRESHOLD_SWEEP = [round(0.50 + i * 0.05, 2) for i in range(10)]  # 0.50 … 0.95
MAX_ESCALATION_RATE = 0.30
LABELS = ["positive", "negative", "neutral"]
LABEL_IDX = {l: i for i, l in enumerate(LABELS)}


# ── Metric helpers (same as eval.py, kept self-contained) ─────────────────────

def _confusion_matrix(y_true: list[str], y_pred: list[str]) -> list[list[int]]:
    matrix = [[0] * 3 for _ in range(3)]
    for t, p in zip(y_true, y_pred):
        ti = LABEL_IDX.get(t, -1)
        pi = LABEL_IDX.get(p, -1)
        if ti >= 0 and pi >= 0:
            matrix[ti][pi] += 1
    return matrix


def _macro_f1(matrix: list[list[int]]) -> float:
    f1s = []
    for i in range(3):
        tp = matrix[i][i]
        fp = sum(matrix[r][i] for r in range(3)) - tp
        fn = sum(matrix[i][c] for c in range(3)) - tp
        precision = tp / (tp + fp) if (tp + fp) > 0 else 0.0
        recall = tp / (tp + fn) if (tp + fn) > 0 else 0.0
        f1s.append((2 * precision * recall / (precision + recall)) if (precision + recall) > 0 else 0.0)
    return sum(f1s) / len(f1s)


# ── Data loading ───────────────────────────────────────────────────────────────

def _load_gold(paths: list[str]) -> list[dict]:
    items = []
    for path in paths:
        with open(path, encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                items.append(json.loads(line))
    return items


# ── Inference helpers ──────────────────────────────────────────────────────────

def _get_tier1_result(text: str, text_id: str, country: str, mock: bool):
    """Return (tier1_label, tier1_confidence, detected_language)."""
    if mock:
        from engine2.tests.conftest import MockSentimentClient
        from engine2.lang_detect import detect as detect_language
        client = MockSentimentClient()
        r = client.predict(text, text_id)
        lang = detect_language(text)
        return r.sentiment_label, r.confidence, lang
    else:
        from engine2.lang_detect import detect as detect_language
        from engine2.router import _marbert
        lang = detect_language(text)
        client = _marbert()
        r = client.predict(text=text, text_id=text_id, language_detected=lang.value)
        return r.sentiment_label, r.confidence, lang


def _get_tier2_label(text: str, text_id: str, country: str, mock: bool) -> str:
    """Return tier2 (Atlas-Chat) label."""
    if mock:
        from engine2.tests.conftest import MockSentimentClient
        client = MockSentimentClient()
        r = client.predict(text, text_id)
        return r.sentiment_label
    else:
        from engine2.router import _atlas
        client = _atlas()
        r = client.predict(text=text, text_id=text_id)
        return r.sentiment_label


# ── Calibration sweep ─────────────────────────────────────────────────────────

def calibrate(gold: list[dict], mock: bool) -> dict[str, float]:
    """For each language, sweep τ and pick value maximising macro-F1 with ≤30% escalation.

    Returns a dict: language_str → best_threshold.
    """
    from engine2.lang_detect import Language

    # Pre-compute tier1 results and detect languages (expensive if real models)
    print("Pre-computing Tier-1 predictions…")
    tier1_labels: list[str] = []
    tier1_confs: list[float] = []
    detected_langs: list[str] = []

    for item in gold:
        label, conf, lang = _get_tier1_result(item["text"], item["text_id"], item.get("country", ""), mock)
        tier1_labels.append(label)
        tier1_confs.append(conf)
        detected_langs.append(lang.value if hasattr(lang, "value") else str(lang))

    print("Pre-computing Tier-2 predictions…")
    tier2_labels: list[str] = []
    for item in gold:
        tier2_labels.append(_get_tier2_label(item["text"], item["text_id"], item.get("country", ""), mock))

    # Group items by detected language
    lang_indices: dict[str, list[int]] = defaultdict(list)
    for i, lang in enumerate(detected_langs):
        lang_indices[lang].append(i)

    best_thresholds: dict[str, float] = {}

    for lang, indices in lang_indices.items():
        gold_labels = [gold[i]["label"] for i in indices]
        t1_labels = [tier1_labels[i] for i in indices]
        t1_confs = [tier1_confs[i] for i in indices]
        t2_labels = [tier2_labels[i] for i in indices]

        best_tau = 0.78  # fallback default
        best_f1 = -1.0

        for tau in THRESHOLD_SWEEP:
            preds = []
            n_escalated = 0
            for t1_l, t1_c, t2_l in zip(t1_labels, t1_confs, t2_labels):
                if t1_c >= tau:
                    preds.append(t1_l)
                else:
                    preds.append(t2_l)
                    n_escalated += 1

            esc_rate = n_escalated / len(indices)
            if esc_rate > MAX_ESCALATION_RATE:
                continue  # skip: too much escalation

            matrix = _confusion_matrix(gold_labels, preds)
            f1 = _macro_f1(matrix)
            if f1 > best_f1:
                best_f1 = f1
                best_tau = tau

        best_thresholds[lang] = best_tau
        print(f"  {lang:25s}: best tau = {best_tau:.2f}  (macro-F1 = {best_f1:.3f}  n={len(indices)})")

    # Fill in any Language values not seen in gold with defaults
    defaults = {
        Language.ARABIC.value: 0.78,
        Language.DARIJA_AR.value: 0.78,
        Language.DARIJA_ARABIZI.value: 0.99,
        Language.FRENCH.value: 0.99,
        Language.ENGLISH.value: 0.85,
        Language.MIXED.value: 0.99,
        Language.UNKNOWN.value: 0.99,
    }
    for lang_val, default in defaults.items():
        if lang_val not in best_thresholds:
            best_thresholds[lang_val] = default

    return best_thresholds


# ── Write thresholds.py ────────────────────────────────────────────────────────

def _write_thresholds(thresholds: dict[str, float]) -> None:
    engine2_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    out_path = os.path.join(engine2_dir, "thresholds.py")

    lines = [
        '"""Per-language calibrated confidence thresholds.',
        "",
        "Auto-generated by engine2/benchmark/calibrate.py.",
        "Seeds live here as DEFAULT_THRESHOLDS. Router imports from here.",
        '"""',
        "from __future__ import annotations",
        "",
        "from .lang_detect import Language",
        "",
        "",
        "DEFAULT_THRESHOLDS: dict[Language, float] = {",
    ]

    lang_map = {
        "arabic": "Language.ARABIC",
        "darija_ar": "Language.DARIJA_AR",
        "darija_arabizi": "Language.DARIJA_ARABIZI",
        "french": "Language.FRENCH",
        "english": "Language.ENGLISH",
        "mixed": "Language.MIXED",
        "unknown": "Language.UNKNOWN",
    }

    for lang_val, enum_name in lang_map.items():
        tau = thresholds.get(lang_val, 0.78)
        lines.append(f"    {enum_name}: {tau},")

    lines.append("}")
    lines.append("")

    content = "\n".join(lines)
    with open(out_path, "w", encoding="utf-8") as f:
        f.write(content)

    print(f"\nWrote calibrated thresholds → {out_path}")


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
    parser = argparse.ArgumentParser(description="Calibrate per-language confidence thresholds")
    parser.add_argument("--gold", nargs="+", default=None)
    parser.add_argument("--mock", action="store_true", help="Use MockSentimentClient (no model loads)")
    args = parser.parse_args(argv)

    gold_paths = args.gold or _default_gold_paths()
    if not gold_paths:
        print("No gold files found.")
        sys.exit(1)

    print(f"Loading gold data from: {gold_paths}")
    gold = _load_gold(gold_paths)
    print(f"Loaded {len(gold)} items.\n")

    best_thresholds = calibrate(gold, mock=args.mock)

    print("\nFinal calibrated thresholds:")
    for lang, tau in sorted(best_thresholds.items()):
        print(f"  {lang:25s}: {tau:.2f}")

    _write_thresholds(best_thresholds)


if __name__ == "__main__":
    main()
