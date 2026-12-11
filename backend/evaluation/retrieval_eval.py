"""Retrieval benchmark: compares embedding backends on the labelled set and picks a threshold.

Usage: python evaluation/retrieval_eval.py [--models m1,m2,...]
Writes evaluation/results/retrieval.json. Metrics:
  top1_accuracy  : answerable queries whose top hit is the expected document
  recall_at_3    : answerable queries with the expected document in the top 3
  per-threshold  : answer precision/recall and out-of-knowledge rejection rate when
                   "answer if top score >= threshold" (answer counted correct only if top1 is right)
"""
import argparse
import json
import sys
import time
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.services.vector_store import ROMAN_TO_EN, _STBackend, _TfidfBackend  # noqa: E402

CATALOG = json.loads((ROOT / "app" / "data" / "jazz_catalog.json").read_text(encoding="utf-8"))
DATA = json.loads((ROOT / "evaluation" / "datasets" / "retrieval.json").read_text(encoding="utf-8"))["items"]


def normalise(q):
    import re

    return " ".join(w for w in (ROMAN_TO_EN.get(x, x) for x in re.findall(r"[a-z]+", q.lower())) if w)


def run(backend_name: str):
    docs = CATALOG["faqs"]
    texts = [f"{d['title']}\n{d['content']}" for d in docs]
    t0 = time.perf_counter()
    if backend_name == "tfidf":
        b = _TfidfBackend()
        b.fit(texts)
    else:
        b = _STBackend(backend_name)
    load_s = time.perf_counter() - t0
    D = b.encode(texts, "passage")
    rows = []
    t1 = time.perf_counter()
    for item in DATA:
        qs = [item["q"]]
        if item["lang"] == "roman_ur":
            n = normalise(item["q"])
            if n and n != item["q"].lower():
                qs.append(n)
        Q = b.encode(qs, "query")
        scores = (Q @ D.T).max(axis=0)
        order = np.argsort(-scores)
        top = [(docs[i]["title"], float(scores[i])) for i in order[:3]]
        top_cat = docs[order[0]]["category"]
        rival = next(float(scores[i]) for i in order[1:] if docs[i]["category"] != top_cat)
        rows.append({**item, "top1": top[0][0], "top1_score": round(top[0][1], 4), "margin": round(top[0][1] - rival, 4), "top3": [t for t, _ in top]})
    query_ms = (time.perf_counter() - t1) * 1000 / len(DATA)
    answerable = [r for r in rows if r["expected"]]
    unanswerable = [r for r in rows if not r["expected"]]
    top1 = sum(r["top1"] == r["expected"] for r in answerable) / len(answerable)
    r3 = sum(r["expected"] in r["top3"] for r in answerable) / len(answerable)
    sweep = []
    for th in np.round(np.arange(0.20, 0.96, 0.01), 2):
        answered = [r for r in rows if r["top1_score"] >= th]
        correct = [r for r in answered if r["expected"] and r["top1"] == r["expected"]]
        wrong = len(answered) - len(correct)
        rejected_ok = sum(1 for r in unanswerable if r["top1_score"] < th)
        sweep.append({"threshold": float(th), "answered": len(answered), "correct": len(correct), "wrong_answers": wrong,
                      "answer_precision": round(len(correct) / len(answered), 3) if answered else None,
                      "answer_recall": round(len(correct) / len(answerable), 3),
                      "out_of_knowledge_rejection": round(rejected_ok / len(unanswerable), 3)})
    # choose the threshold maximising correct answers with zero wrong answers on out-of-knowledge queries,
    # breaking ties by fewer wrong answers overall
    best = max(sweep, key=lambda s: (s["out_of_knowledge_rejection"] == 1.0, s["correct"] - 2 * s["wrong_answers"], -s["threshold"]))
    # hybrid rule: answer if score >= hi, or score >= lo and (top1 - top2) margin >= m
    hybrid = []
    for hi in (0.84, 0.85, 0.86, 0.87):
        for lo in (0.78, 0.79, 0.80, 0.81, 0.82):
            for m in (0.01, 0.015, 0.02, 0.03, 0.04):
                ans = [r for r in rows if r["top1_score"] >= hi or (r["top1_score"] >= lo and r["margin"] >= m)]
                correct = sum(1 for r in ans if r["expected"] and r["top1"] == r["expected"])
                hybrid.append({"hi": hi, "lo": lo, "margin": m, "answered": len(ans), "correct": correct, "wrong_answers": len(ans) - correct,
                               "out_of_knowledge_answered": sum(1 for r in ans if not r["expected"])})
    best_hybrid = max(hybrid, key=lambda h: (h["out_of_knowledge_answered"] == 0, h["correct"] - 2 * h["wrong_answers"], h["hi"], h["margin"]))
    by_lang = {}
    for lang in ("en", "ur", "roman_ur"):
        sub = [r for r in answerable if r["lang"] == lang]
        if sub:
            by_lang[lang] = {"n": len(sub), "top1_accuracy": round(sum(r["top1"] == r["expected"] for r in sub) / len(sub), 3)}
    return {"backend": backend_name, "dimension": int(D.shape[1]), "load_seconds": round(load_s, 2), "avg_query_ms": round(query_ms, 1),
            "n_answerable": len(answerable), "n_out_of_knowledge": len(unanswerable), "top1_accuracy": round(top1, 3),
            "recall_at_3": round(r3, 3), "by_language": by_lang, "recommended_threshold": best, "recommended_hybrid": best_hybrid, "sweep": sweep, "rows": rows}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--models", default="tfidf,sentence-transformers/all-MiniLM-L6-v2,"
                                        "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2,intfloat/multilingual-e5-small")
    a = ap.parse_args()
    results = []
    for m in a.models.split(","):
        r = run(m)
        results.append(r)
        th = r["recommended_threshold"]
        print(f"{m:70s} top1={r['top1_accuracy']:.3f} r@3={r['recall_at_3']:.3f} langs={ {k: v['top1_accuracy'] for k, v in r['by_language'].items()} } "
              f"th={th['threshold']} correct={th['correct']}/{r['n_answerable']} wrong={th['wrong_answers']} q_ms={r['avg_query_ms']} hybrid={r['recommended_hybrid']}")
    out = ROOT / "evaluation" / "results"
    out.mkdir(parents=True, exist_ok=True)
    (out / "retrieval.json").write_text(json.dumps({"generated": time.strftime("%Y-%m-%d %H:%M:%S"), "results": results}, ensure_ascii=False, indent=1),
                                        encoding="utf-8")


if __name__ == "__main__":
    main()
