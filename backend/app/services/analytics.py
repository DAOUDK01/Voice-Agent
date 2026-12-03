"""Analytics & dashboard metrics (UC-05, FR-ADM-02, PER-5). Aggregates only; PII redacted (BR-5)."""
from collections import Counter
from datetime import datetime, timedelta, timezone

from .nlp import redact_pii


def _since(days: int) -> tuple[str, list[str]]:
    today = datetime.now(timezone.utc).date()
    start = today - timedelta(days=days - 1)
    day_list = [(start + timedelta(days=i)).isoformat() for i in range(days)]
    return start.isoformat(), day_list


def overview(conn, days: int = 7) -> dict:
    days = max(1, min(int(days), 365))
    since, day_list = _since(days)

    s = conn.execute(
        "SELECT COUNT(*) total, COALESCE(SUM(resolved),0) resolved, COALESCE(SUM(escalated),0) escalated, "
        "COALESCE(SUM(CASE WHEN status='active' THEN 1 ELSE 0 END),0) active, "
        "COALESCE(SUM(CASE WHEN feedback='resolved' THEN 1 ELSE 0 END),0) fb_yes, "
        "COALESCE(SUM(CASE WHEN feedback IS NOT NULL THEN 1 ELSE 0 END),0) fb_total, "
        "AVG(CASE WHEN ended_at IS NOT NULL THEN (julianday(ended_at) - julianday(started_at)) * 86400 END) avg_duration "
        "FROM sessions WHERE substr(started_at,1,10) >= ?", (since,)
    ).fetchone()
    total = s["total"] or 0
    rt = conn.execute(
        "SELECT AVG(m.response_ms) avg_ms, COUNT(*) n FROM messages m JOIN sessions s ON s.id = m.session_id "
        "WHERE m.role='assistant' AND m.response_ms IS NOT NULL AND substr(s.started_at,1,10) >= ?", (since,)
    ).fetchone()
    open_tickets = conn.execute("SELECT COUNT(*) FROM tickets WHERE status != 'resolved'").fetchone()[0]
    urgent_tickets = conn.execute(
        "SELECT COUNT(*) FROM tickets WHERE status != 'resolved' AND priority IN ('urgent','high')").fetchone()[0]

    # Daily trend
    trend_rows = conn.execute(
        "SELECT substr(started_at,1,10) d, COUNT(*) calls, SUM(resolved) resolved, SUM(escalated) escalated "
        "FROM sessions WHERE substr(started_at,1,10) >= ? GROUP BY d", (since,)
    ).fetchall()
    rt_rows = conn.execute(
        "SELECT substr(m.created_at,1,10) d, AVG(m.response_ms) ms FROM messages m "
        "WHERE m.role='assistant' AND m.response_ms IS NOT NULL AND substr(m.created_at,1,10) >= ? GROUP BY d", (since,)
    ).fetchall()
    by_day = {r["d"]: r for r in trend_rows}
    rt_by_day = {r["d"]: r["ms"] for r in rt_rows}
    trend = []
    for d in day_list:
        r = by_day.get(d)
        trend.append({
            "date": d,
            "calls": r["calls"] if r else 0,
            "resolved": (r["resolved"] or 0) if r else 0,
            "escalated": (r["escalated"] or 0) if r else 0,
            "avg_response_ms": round(rt_by_day[d]) if d in rt_by_day else None,
        })

    # Query categories, sentiment, response sources
    cat_rows = conn.execute(
        "SELECT m.category c, COUNT(*) n FROM messages m JOIN sessions s ON s.id=m.session_id "
        "WHERE m.role='user' AND m.category IS NOT NULL AND m.category NOT IN ('Small talk') "
        "AND substr(s.started_at,1,10) >= ? GROUP BY c ORDER BY n DESC", (since,)
    ).fetchall()
    sent_rows = conn.execute(
        "SELECT m.sentiment_label l, COUNT(*) n FROM messages m JOIN sessions s ON s.id=m.session_id "
        "WHERE m.role='user' AND m.sentiment_label IS NOT NULL AND substr(s.started_at,1,10) >= ? GROUP BY l", (since,)
    ).fetchall()
    src_rows = conn.execute(
        "SELECT m.source src, COUNT(*) n FROM messages m JOIN sessions s ON s.id=m.session_id "
        "WHERE m.role='assistant' AND m.source IS NOT NULL AND substr(s.started_at,1,10) >= ? GROUP BY src", (since,)
    ).fetchall()

    # Unanswered queries: the user message right before each fallback/escalation-for-failure reply
    unanswered = Counter()
    fb_rows = conn.execute(
        "SELECT m.session_id, m.id FROM messages m JOIN sessions s ON s.id=m.session_id "
        "WHERE m.role='assistant' AND m.source='fallback' AND substr(s.started_at,1,10) >= ?", (since,)
    ).fetchall()
    for r in fb_rows:
        prev = conn.execute(
            "SELECT text FROM messages WHERE session_id=? AND id<? AND role='user' ORDER BY id DESC LIMIT 1",
            (r["session_id"], r["id"]),
        ).fetchone()
        if prev:
            unanswered[redact_pii(prev["text"].strip().rstrip("?.!").lower())] += 1

    escalation_reasons = conn.execute(
        "SELECT CASE WHEN reason LIKE 'Sensitive%' THEN 'Sensitive topic' "
        "WHEN reason LIKE 'Customer requested%' THEN 'Human requested' "
        "WHEN reason LIKE 'Customer highly%' THEN 'Negative sentiment' "
        "WHEN reason LIKE 'Unable%' THEN 'Low confidence' ELSE 'Accepted offer' END r, COUNT(*) n "
        "FROM tickets WHERE substr(created_at,1,10) >= ? GROUP BY r ORDER BY n DESC", (since,)
    ).fetchall()
    top_kb = conn.execute(
        "SELECT id, question, category, usage_count FROM kb_entries WHERE usage_count > 0 "
        "ORDER BY usage_count DESC LIMIT 5"
    ).fetchall()

    return {
        "range_days": days,
        "totals": {
            "total_calls": total,
            "ai_resolved": s["resolved"],
            "escalated": s["escalated"],
            "active_calls": s["active"],
            "resolution_rate": round(s["resolved"] / total * 100, 1) if total else 0.0,
            "escalation_rate": round(s["escalated"] / total * 100, 1) if total else 0.0,
            "avg_response_ms": round(rt["avg_ms"]) if rt["avg_ms"] is not None else None,
            "avg_call_duration_s": round(s["avg_duration"]) if s["avg_duration"] is not None else None,
            "satisfaction_rate": round(s["fb_yes"] / s["fb_total"] * 100, 1) if s["fb_total"] else None,
            "open_tickets": open_tickets,
            "high_priority_tickets": urgent_tickets,
        },
        "trend": trend,
        "categories": [{"name": r["c"], "count": r["n"]} for r in cat_rows],
        "sentiment": [{"label": r["l"], "count": r["n"]} for r in sent_rows],
        "sources": [{"source": r["src"], "count": r["n"]} for r in src_rows],
        "escalation_reasons": [{"reason": r["r"], "count": r["n"]} for r in escalation_reasons],
        "top_unanswered": [{"query": q, "count": n} for q, n in unanswered.most_common(8)],
        "top_kb_entries": [dict(r) for r in top_kb],
        "has_data": total > 0,
    }
