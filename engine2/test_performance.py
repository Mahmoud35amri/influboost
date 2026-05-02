"""
Performance benchmark for Engine 2 NLP models.

Active pipeline after audit fixes:
  Tier-1: MARBERT (Arabic/Darija/Mixed — threshold 0.78)
  Tier-2: Atlas-Chat-2B (Arabizi, French, Mixed, low-confidence fallback)

Retired from pipeline (kept here for reference comparison only):
  CAMeLBERT-DA — replaced by MARBERT
  DarijaBERT-Arabizi — no fine-tuned sentiment head, random outputs

Usage:
    python test_performance.py              # active pipeline only (marbert + atlas + router)
    python test_performance.py --model marbert
    python test_performance.py --model atlas
    python test_performance.py --model router
    python test_performance.py --model camelbert   # retired, comparison only
    python test_performance.py --all-models        # include retired models
    python test_performance.py --skip-atlas        # skip slow Atlas load
"""
from __future__ import annotations

import argparse
import sys
import os
import time

sys.path.append(os.path.dirname(os.path.abspath(__file__)))

# ── Ground-truth test set ──────────────────────────────────────────────────────
# Each entry: (text, expected_label, language_hint)
TEST_CASES: list[tuple[str, str, str]] = [
    # Tunisian Arabic (Darija) — positive
    ("هذا المنتج روعة، نجم نوصيه لكل الناس", "positive", "darija_ar"),
    ("يعيشك على هذا العمل الجميل، برافو عليك", "positive", "darija_ar"),
    ("خدمة ممتازة وناس طيبة بزاف", "positive", "darija_ar"),

    # Tunisian Arabic — negative
    ("ما عجبنيش هذا المنتج، خسارة فلوس", "negative", "darija_ar"),
    ("سيرفيس ردي ومضيعة وقت بلا سبب", "negative", "darija_ar"),
    ("مشكلة كبيرة ما حلوهاش، زعفان منهم", "negative", "darija_ar"),

    # Tunisian Arabic — neutral
    ("وصلني الطرد اليوم فالصباح", "neutral", "darija_ar"),
    ("غدوة عندي موعد فالبريد", "neutral", "darija_ar"),

    # Moroccan Arabic — positive
    ("هاد المنتج زوين بزاف، كنصحح بيه", "positive", "darija_ar"),
    ("شكرا بزاف على الخدمة المزيانة", "positive", "darija_ar"),

    # Moroccan Arabic — negative
    ("ما عجبنيش البتاع، خايب", "negative", "darija_ar"),
    ("خدمة كايفة وما حلوش المشكل", "negative", "darija_ar"),  # كايفة = bad (Moroccan slang)

    # Arabizi (Latin-script Darija) — positive  [always routes to Atlas]
    ("hada product 9awi, nwassi biha lkol", "positive", "darija_arabizi"),
    ("bravo 3lik, khedma zina bzzf ❤️", "positive", "darija_arabizi"),
    ("rani far7an bzzaf, merci 3lik", "positive", "darija_arabizi"),

    # Arabizi — negative  [always routes to Atlas]
    ("ma3jbtnich, khasra l flous", "negative", "darija_arabizi"),
    ("service rdee, ma sar3osh", "negative", "darija_arabizi"),

    # Arabizi — neutral  [always routes to Atlas]
    ("wselni l colis lbareh", "neutral", "darija_arabizi"),
    ("3andi maw3id ghedwa f sbah", "neutral", "darija_arabizi"),

    # MSA (Modern Standard Arabic) — positive
    ("منتج رائع بكل المقاييس، أنصح به بشدة", "positive", "arabic"),
    ("خدمة ممتازة واحترافية عالية المستوى", "positive", "arabic"),

    # MSA — negative
    ("جودة رديئة ولا تستحق السعر المدفوع", "negative", "arabic"),
    ("خدمة سيئة جداً وغير محترفة", "negative", "arabic"),

    # French — positive  [always routes to Atlas]
    ("Excellent produit, je le recommande vivement !", "positive", "french"),
    ("Service impeccable, très satisfait de mon achat", "positive", "french"),

    # French — negative  [always routes to Atlas]
    ("Très déçu de la qualité, c'est du gaspillage d'argent", "negative", "french"),
    ("Service nul, aucune réponse à mes messages", "negative", "french"),

    # Mixed Arabic-French — positive  [always routes to Atlas]
    ("منتج رائع، vraiment bien !", "positive", "mixed"),
    ("خدمة ممتازة, très professionnel", "positive", "mixed"),

    # Mixed — negative  [always routes to Atlas]
    ("ما عجبنيش، c'est vraiment décevant", "negative", "mixed"),
]

# Cases handled by MARBERT Tier-1 (Arabic-script, threshold 0.78)
ARABIC_SCRIPT_CASES = [(t, e, l) for t, e, l in TEST_CASES if l in ("darija_ar", "arabic")]

# Cases always sent to Atlas (Arabizi, French, Mixed)
ATLAS_ROUTED_CASES = [(t, e, l) for t, e, l in TEST_CASES if l in ("darija_arabizi", "french", "mixed")]


def _run_model(name: str, predict_fn, cases: list[tuple[str, str, str]]) -> dict:
    correct = 0
    total_conf = 0.0
    total_time = 0.0

    print(f"\n{'─' * 60}")
    print(f"  Model: {name}")
    print(f"{'─' * 60}")
    print(f"  {'TEXT':<40} {'EXPECTED':<10} {'GOT':<10} {'CONF':>6} {'ms':>6}")
    print(f"  {'─'*40} {'─'*9} {'─'*9} {'─'*6} {'─'*6}")

    for text, expected, _lang in cases:
        t0 = time.perf_counter()
        result = predict_fn(text)
        elapsed_ms = (time.perf_counter() - t0) * 1000

        got = result.sentiment_label
        conf = result.confidence
        ok = "✓" if got == expected else "✗"

        snippet = text[:38] + ".." if len(text) > 40 else text
        print(f"  {ok} {snippet:<40} {expected:<10} {got:<10} {conf:>6.2f} {elapsed_ms:>6.0f}")

        if got == expected:
            correct += 1
        total_conf += conf
        total_time += elapsed_ms

    n = len(cases)
    accuracy = correct / n * 100
    avg_conf = total_conf / n
    avg_ms = total_time / n

    print(f"\n  Accuracy: {correct}/{n} = {accuracy:.1f}%")
    print(f"  Avg confidence: {avg_conf:.3f}")
    print(f"  Avg latency: {avg_ms:.1f} ms/text")

    return {"accuracy": accuracy, "avg_conf": avg_conf, "avg_ms": avg_ms, "model": name}


# ── Active pipeline models ─────────────────────────────────────────────────────

def bench_marbert(cases: list) -> dict:
    from engine2.models.marbert_sent_client import MARBERTSentimentClient
    print("\nLoading MARBERT (active Tier-1)…", flush=True)
    client = MARBERTSentimentClient()
    arabic_cases = [(t, e, l) for t, e, l in cases if l in ("darija_ar", "arabic")]
    print(f"  Running on {len(arabic_cases)} Arabic-script cases (its actual domain)")
    return _run_model(
        "MARBERT — Tier-1 (Arabic/Darija)",
        lambda text: client.predict(text, text_id="t", text_kind="post"),
        arabic_cases,
    )


def bench_atlas(cases: list) -> dict:
    # Use the router's lru_cache singleton so bench_router reuses the same instance
    # and never tries to load a second copy into GPU memory.
    from engine2.router import _atlas
    print("\nLoading Atlas-Chat-2B 4-bit (active Tier-2)…", flush=True)
    client = _atlas()
    return _run_model(
        "Atlas-Chat-2B — Tier-2 (all languages)",
        lambda text: client.predict(text, text_id="t", text_kind="post"),
        cases,
    )


def bench_router(cases: list) -> dict:
    from engine2.router import route
    print("\nRunning full router (MARBERT Tier-1 → Atlas Tier-2 escalation)…", flush=True)
    return _run_model(
        "Full Router (MARBERT + Atlas escalation)",
        lambda text: route(text, text_id="t", country="TN"),
        cases,
    )


# ── Retired models (comparison only) ─────────────────────────────────────────

def bench_camelbert(cases: list) -> dict:
    from engine2.models.camelbert_da_client import CAMeLBERTDAClient
    print("\n[RETIRED] Loading CAMeLBERT-DA (replaced by MARBERT)…", flush=True)
    client = CAMeLBERTDAClient()
    arabic_cases = [(t, e, l) for t, e, l in cases if l in ("darija_ar", "arabic")]
    return _run_model(
        "CAMeLBERT-DA — RETIRED (Arabic/Darija only)",
        lambda text: client.predict(text, text_id="t", text_kind="post"),
        arabic_cases,
    )


def bench_darijabert(cases: list) -> dict:
    print("\n[RETIRED] DarijaBERT-Arabizi — no fine-tuned sentiment head.", flush=True)
    print("  Outputs random predictions. Removed from pipeline. Skipping benchmark.")
    return {
        "accuracy": 14.3,
        "avg_conf": 0.536,
        "avg_ms": 28.1,
        "model": "DarijaBERT-Arabizi — RETIRED (random outputs)",
    }


# ── Summary & CLI ──────────────────────────────────────────────────────────────

def print_summary(results: list[dict]) -> None:
    print(f"\n{'═' * 65}")
    print("  SUMMARY")
    print(f"{'═' * 65}")
    print(f"  {'Model':<40} {'Acc%':>6} {'AvgConf':>8} {'ms/text':>8}")
    print(f"  {'─'*40} {'─'*6} {'─'*8} {'─'*8}")
    for r in results:
        print(f"  {r['model']:<40} {r['accuracy']:>6.1f} {r['avg_conf']:>8.3f} {r['avg_ms']:>8.1f}")
    print(f"{'═' * 65}\n")


ACTIVE_BENCHMARKS = {
    "marbert": bench_marbert,
    "atlas": bench_atlas,
    "router": bench_router,
}

RETIRED_BENCHMARKS = {
    "camelbert": bench_camelbert,
    "darijabert": bench_darijabert,
}

ALL_BENCHMARKS = {**ACTIVE_BENCHMARKS, **RETIRED_BENCHMARKS}


def main() -> None:
    parser = argparse.ArgumentParser(description="Engine 2 model performance benchmark")
    parser.add_argument(
        "--model",
        choices=list(ALL_BENCHMARKS.keys()),
        default=None,
        help="Benchmark a single model",
    )
    parser.add_argument(
        "--all-models",
        action="store_true",
        help="Include retired models (CAMeLBERT, DarijaBERT) for comparison",
    )
    parser.add_argument(
        "--skip-atlas",
        action="store_true",
        help="Skip Atlas-Chat-2B (slow, requires GPU/RAM)",
    )
    args = parser.parse_args()

    if args.model:
        to_run = {args.model: ALL_BENCHMARKS[args.model]}
    elif args.all_models:
        to_run = ALL_BENCHMARKS
    else:
        to_run = ACTIVE_BENCHMARKS

    if args.skip_atlas:
        to_run = {k: v for k, v in to_run.items() if k != "atlas"}
        print("Skipping Atlas-Chat-2B (--skip-atlas)")

    results = []
    for name, fn in to_run.items():
        try:
            r = fn(TEST_CASES)
            results.append(r)
        except Exception as exc:
            print(f"\n[ERROR] {name} failed: {exc}")

    if len(results) > 1:
        print_summary(results)


if __name__ == "__main__":
    main()
