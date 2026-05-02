"""One-shot analysis script — print per-item predictions and error analysis."""
import json
import sys
import os

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
from engine2.sentiment import classify

gold = []
for path in [
    "engine2/benchmark/tunizi_subset.jsonl",
    "engine2/benchmark/labeled_30.jsonl",
]:
    with open(path, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                gold.append(json.loads(line))

rows = []
for item in gold:
    r = classify(item["text"], item["text_id"], country=item.get("country", ""), skip_cache=False)
    rows.append({
        "id": item["text_id"],
        "lang": item["language"],
        "country": item.get("country", ""),
        "true": item["label"],
        "pred": r.sentiment_label,
        "conf": round(r.confidence, 3),
        "correct": r.sentiment_label == item["label"],
        "text": item["text"],
    })

# All errors
errors = [r for r in rows if not r["correct"]]
print(f"\n=== ERRORS ({len(errors)}/{len(rows)}) ===\n")
for e in errors:
    status = "WRONG"
    print(f"[{status}] {e['id']:12s}  lang={e['lang']:18s}  true={e['true']:8s}  pred={e['pred']:8s}  conf={e['conf']:.2f}")
    text_ascii = e["text"].encode("ascii", errors="replace").decode("ascii")
    print(f"         text: {text_ascii[:80]}")
    print()

# Per-language error breakdown
from collections import defaultdict
lang_correct = defaultdict(lambda: [0, 0])  # [correct, total]
for r in rows:
    lang_correct[r["lang"]][1] += 1
    if r["correct"]:
        lang_correct[r["lang"]][0] += 1

print("\n=== PER-LANGUAGE ACCURACY ===\n")
for lang in sorted(lang_correct):
    c, t = lang_correct[lang]
    print(f"  {lang:22s}: {c}/{t}  ({100*c/t:.0f}%)")

# Neutral confusion analysis
print("\n=== NEUTRAL CONFUSION (hardest class) ===")
neutral_true = [r for r in rows if r["true"] == "neutral"]
neutral_pred = [r for r in rows if r["pred"] == "neutral"]
print(f"  True neutral:  {len(neutral_true)} items")
print(f"  Pred neutral:  {len(neutral_pred)} items")
correct_neutral = [r for r in neutral_true if r["correct"]]
print(f"  Correctly identified neutral: {len(correct_neutral)}/{len(neutral_true)}")

# False neutrals (predicted neutral but were pos/neg)
false_neutral = [r for r in rows if r["pred"] == "neutral" and r["true"] != "neutral"]
print(f"  False neutrals (wrongly called neutral): {len(false_neutral)}")
for r in false_neutral:
    text_ascii = r["text"].encode("ascii", errors="replace").decode("ascii")
    print(f"    {r['id']:12s}  true={r['true']:8s}  conf={r['conf']:.2f}  {text_ascii[:60]}")

# Missed neutrals (were neutral but called pos/neg)
missed_neutral = [r for r in rows if r["true"] == "neutral" and r["pred"] != "neutral"]
print(f"  Missed neutrals (neutral predicted as pos/neg): {len(missed_neutral)}")
for r in missed_neutral:
    text_ascii = r["text"].encode("ascii", errors="replace").decode("ascii")
    print(f"    {r['id']:12s}  pred={r['pred']:8s}  conf={r['conf']:.2f}  {text_ascii[:60]}")

print()
