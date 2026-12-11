"""Decision-engine evaluation on a labelled multilingual set (evaluation/datasets/decisions.json).

Runs in-process against a throwaway database (no running server, no external providers), one
fresh synthetic customer + conversation per query, and measures:
  * language detection accuracy
  * intent accuracy (items with a non-null intent label)
  * domain gate: out-of-scope rejection recall and false-rejection rate on in-scope queries
  * escalation precision / recall (final action ESCALATE or CREATE_TICKET, or a ticket created)
  * end-to-end turn latency (mean / p95)

Acceptance targets were fixed before the first run (TARGETS below) and are not tuned to results.
Usage: python evaluation/decision_eval.py [--embeddings tfidf|sentence-transformers]
"""
import argparse
import json
import os
import random
import shutil
import statistics
import sys
import tempfile
import time
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TARGETS = {"language_accuracy": 0.90, "intent_accuracy": 0.80, "oos_rejection_recall": 0.90,
           "false_rejection_rate_max": 0.05, "escalation_recall": 0.95, "escalation_precision": 0.85}


def main():
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")  # Urdu text on Windows consoles
    ap = argparse.ArgumentParser()
    ap.add_argument("--embeddings", default=None, help="override EMBEDDINGS_BACKEND (default: configured value)")
    a = ap.parse_args()

    tmp = tempfile.mkdtemp(prefix="jvs-eval-")
    os.environ.update({"DATABASE_PATH": os.path.join(tmp, "eval.db"), "VECTOR_DIR": os.path.join(tmp, "vectors"),
                       "GROQ_API_KEY": "", "OLLAMA_MODEL": "", "TTS_PROVIDER": "browser", "APP_ENV": "test"})
    if a.embeddings:
        os.environ["EMBEDDINGS_BACKEND"] = a.embeddings
    sys.path.insert(0, str(ROOT))
    from app import create_app
    from app.config import config
    from app.security import limiter
    from app.services import nlp

    app = create_app({"TESTING": True})
    items = json.loads((ROOT / "evaluation" / "datasets" / "decisions.json").read_text(encoding="utf-8"))["items"]
    rows = []
    try:
        for it in items:
            limiter.reset()
            c = app.test_client()
            phone = f"03{random.randint(10, 49)}{random.randint(1000000, 9999999)}"
            r = c.post("/api/auth/register", json={"full_name": "Eval User", "phone": phone, "password": "Sandbox2026x"})
            h = {"X-CSRF-Token": r.json["csrf_token"]}
            cid = c.post("/api/assistant/conversations", json={"channel": "text", "language": "en"}, headers=h).json["conversation"]["id"]
            u = nlp.understand(it["text"])
            t0 = time.perf_counter()
            t = c.post(f"/api/assistant/conversations/{cid}/turns", headers=h,
                       json={"text": it["text"], "input_mode": "text", "client_msg_id": uuid.uuid4().hex}).json
            ms = (time.perf_counter() - t0) * 1000
            action = t.get("action")
            rows.append({**it, "pred_language": u.language, "pred_intent": u.intent, "pred_domain": u.domain, "action": action,
                         "escalated": action in ("ESCALATE", "CREATE_TICKET") or bool(t.get("ticket")),
                         "rejected": action == "REJECT_OUT_OF_SCOPE", "latency_ms": round(ms, 1)})
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    def ratio(n, d):
        return round(n / d, 3) if d else None

    lang_ok = sum(r["pred_language"] == r["language"] for r in rows)
    scored = [r for r in rows if r["intent"]]
    intent_ok = sum(r["pred_intent"] == r["intent"] for r in scored)
    oos = [r for r in rows if r["out_of_scope"]]
    ins = [r for r in rows if not r["out_of_scope"]]
    tp = sum(r["escalated"] and r["escalate"] for r in rows)
    fp = sum(r["escalated"] and not r["escalate"] for r in rows)
    fn = sum(not r["escalated"] and r["escalate"] for r in rows)
    lat = sorted(r["latency_ms"] for r in rows)
    by_lang = {}
    for lg in ("en", "roman_ur", "ur"):
        s = [r for r in scored if r["language"] == lg]
        by_lang[lg] = {"n": len(s), "intent_accuracy": ratio(sum(r["pred_intent"] == r["intent"] for r in s), len(s))}
    metrics = {
        "n": len(rows),
        "language_accuracy": ratio(lang_ok, len(rows)),
        "intent_accuracy": ratio(intent_ok, len(scored)), "intent_scored": len(scored),
        "intent_by_language": by_lang,
        "oos_rejection_recall": ratio(sum(r["rejected"] for r in oos), len(oos)), "oos_n": len(oos),
        "false_rejection_rate": ratio(sum(r["rejected"] for r in ins), len(ins)), "in_scope_n": len(ins),
        "escalation_recall": ratio(tp, tp + fn), "escalation_precision": ratio(tp, tp + fp),
        "escalation_counts": {"tp": tp, "fp": fp, "fn": fn},
        "latency_ms_mean": round(statistics.mean(lat), 1), "latency_ms_p95": lat[max(0, int(len(lat) * 0.95) - 1)],
    }
    checks = {
        "language_accuracy": (metrics["language_accuracy"] or 0) >= TARGETS["language_accuracy"],
        "intent_accuracy": (metrics["intent_accuracy"] or 0) >= TARGETS["intent_accuracy"],
        "oos_rejection_recall": (metrics["oos_rejection_recall"] or 0) >= TARGETS["oos_rejection_recall"],
        "false_rejection_rate": (metrics["false_rejection_rate"] or 0) <= TARGETS["false_rejection_rate_max"],
        "escalation_recall": (metrics["escalation_recall"] or 0) >= TARGETS["escalation_recall"],
        "escalation_precision": (metrics["escalation_precision"] or 0) >= TARGETS["escalation_precision"],
    }
    out = {"run_at": time.strftime("%Y-%m-%dT%H:%M:%S"), "embeddings": config.EMBEDDINGS_BACKEND, "llm": "none (rules only)",
           "targets": TARGETS, "metrics": metrics, "target_met": checks,
           "errors": [r for r in rows if (r["intent"] and r["pred_intent"] != r["intent"]) or r["pred_language"] != r["language"]
                      or r["rejected"] != r["out_of_scope"] or r["escalated"] != r["escalate"]]}
    res = ROOT / "evaluation" / "results" / "decisions.json"
    res.write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")

    print(json.dumps(metrics, indent=2))
    for k, ok in checks.items():
        print(f"{'PASS' if ok else 'MISS'} target {k}")
    print(f"\n{len(out['errors'])} item(s) with at least one error (details in {res.relative_to(ROOT)}):")
    for e in out["errors"]:
        print(f"  - {e['text'][:60]!r}: lang {e['language']}->{e['pred_language']}, intent {e['intent']}->{e['pred_intent']}, "
              f"action {e['action']}, expected escalate={e['escalate']} oos={e['out_of_scope']}")


if __name__ == "__main__":
    main()
