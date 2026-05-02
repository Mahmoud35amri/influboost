import json, sys

with open('out_sentiment.json', encoding='utf-8') as f:
    s = json.load(f)
with open('out_authenticity.json', encoding='utf-8') as f:
    a = json.load(f)

print("=== SENTIMENT ===")
print(f"avg_post_sentiment:     {s['avg_post_sentiment']}")
print(f"avg_comment_sentiment:  {s['avg_comment_sentiment']}")
print(f"darija_ratio:           {s['darija_ratio']}")
print(f"consistency (stdev):    {s['sentiment_consistency']}")
print()
print("Post sentiments:")
for p in s['post_sentiments']:
    print(f"  [{p['sentiment_label']:8s} conf={p['confidence']:.2f} lang={p['language_detected']}] {p['text_snippet'][:60]}")
print()
print("Comment sentiments:")
for c in s['comment_sentiments']:
    print(f"  [{c['sentiment_label']:8s} conf={c['confidence']:.2f}] {c['text_snippet'][:55]}")

print()
print("=== AUTHENTICITY ===")
print(f"fake_comment_ratio:     {a['fake_comment_ratio']}")
print(f"suspicious_count:       {a['suspicious_comment_count']} / {a['total_comments']}")
print(f"rules_applied:          {a['rules_applied']}")
print(f"rules_skipped:          {a['rules_skipped']}")
print(f"per_post_ratios:        {a['per_post_ratios']}")
