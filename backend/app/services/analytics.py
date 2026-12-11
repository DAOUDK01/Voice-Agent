"""Operational analytics and health, computed only from persisted records.

Every rate returns numerator, denominator and a definition; with a zero denominator the value
is None so the UI shows an explicit empty state instead of a fabricated number.
Time windows use UTC timestamps; daily buckets use Pakistan time (UTC+5).
"""
import json
from datetime import timedelta

from ..db import all_rows, iso, one, scalar, utcnow_dt
from ..services.vector_store import knowledge_index


def _rate(num: int, den: int, definition: str) -> dict:
    return {"value": round(num / den, 4) if den else None, "numerator": num, "denominator": den, "definition": definition}


def window(date_from: str | None, date_to: str | None, default_days: int = 30) -> tuple[str, str]:
    end = date_to + "T23:59:59+05:00" if date_to and len(date_to) == 10 else (date_to or iso(utcnow_dt()))
    start = date_from + "T00:00:00+05:00" if date_from and len(date_from) == 10 else (date_from or iso(utcnow_dt() - timedelta(days=default_days)))
    # normalise to UTC ISO strings for lexical comparison
    from ..db import parse_iso

    return iso(parse_iso(start)), iso(parse_iso(end))


def compute(conn, date_from=None, date_to=None, language="", department="", category="", status="") -> dict:
    start, end = window(date_from, date_to)
    cw = "c.started_at BETWEEN ? AND ?"
    cp: list = [start, end]
    if language:
        cw += " AND c.language = ?"
        cp.append(language)
    ew = "e.created_at BETWEEN ? AND ? AND e.status = 'completed'"
    ep: list = [start, end]
    if language:
        ew += " AND e.language = ?"
        ep.append(language)
    tw = "t.created_at BETWEEN ? AND ?"
    tp: list = [start, end]
    for col, val in (("d.code", department), ("t.category", category), ("t.status", status)):
        if val:
            tw += f" AND {col} = ?"
            tp.append(val)

    conversations = scalar(conn, f"SELECT COUNT(*) FROM conversations c WHERE {cw}", cp)
    ended = scalar(conn, f"SELECT COUNT(*) FROM conversations c WHERE {cw} AND c.status = 'ended'", cp)
    ai_resolved = scalar(conn, f"SELECT COUNT(*) FROM conversations c WHERE {cw} AND c.status = 'ended' AND c.resolved_by = 'ai'", cp)
    human_resolved = scalar(conn, f"SELECT COUNT(*) FROM tickets t JOIN departments d ON d.id = t.department_id WHERE {tw} AND t.status IN ('resolved','closed') AND t.resolved_at IS NOT NULL", tp)
    escalated = scalar(conn, f"SELECT COUNT(*) FROM conversations c WHERE {cw} AND c.escalated = 1", cp)
    turns = scalar(conn, f"SELECT COUNT(*) FROM decision_events e WHERE {ew}", ep)
    rejected = scalar(conn, f"SELECT COUNT(*) FROM decision_events e WHERE {ew} AND e.final_action = 'REJECT_OUT_OF_SCOPE'", ep)
    tickets_total = scalar(conn, f"SELECT COUNT(*) FROM tickets t JOIN departments d ON d.id = t.department_id WHERE {tw}", tp)
    tickets_open = scalar(conn, f"SELECT COUNT(*) FROM tickets t JOIN departments d ON d.id = t.department_id WHERE {tw} AND t.status NOT IN ('resolved','closed')", tp)
    fb = one(conn, "SELECT COUNT(*) n, AVG(rating) avg FROM feedback WHERE created_at BETWEEN ? AND ?", (start, end))
    lat = all_rows(conn, f"SELECT e.total_ms FROM decision_events e WHERE {ew} AND e.total_ms IS NOT NULL ORDER BY e.total_ms", ep)
    lat_vals = [r["total_ms"] for r in lat]
    pc = one(conn, "SELECT COUNT(*) n, SUM(CASE WHEN ok = 0 THEN 1 ELSE 0 END) f FROM provider_calls WHERE created_at BETWEEN ? AND ?", (start, end))

    kpis = {
        "customers": {"value": scalar(conn, "SELECT COUNT(*) FROM users WHERE role = 'customer'"), "definition": "Registered customer accounts (all time)"},
        "conversations": {"value": conversations, "definition": "Support conversations started in the window"},
        "customer_turns": {"value": turns, "definition": "Customer messages processed by the decision engine"},
        "ai_resolution_rate": _rate(ai_resolved, ended, "Ended conversations resolved by the AI without a ticket / ended conversations"),
        "escalation_rate": _rate(escalated, conversations, "Conversations that created a ticket or handover / conversations"),
        "out_of_scope_rate": _rate(rejected, turns, "Turns rejected as out of scope or unsafe / all processed turns"),
        "tickets": {"value": tickets_total, "open": tickets_open, "resolved": human_resolved, "definition": "Tickets created in the window"},
        "feedback": {"value": round(fb["avg"], 2) if fb["avg"] is not None else None, "count": fb["n"], "definition": "Mean rating (1-5)"},
        "latency_ms": {"avg": round(sum(lat_vals) / len(lat_vals)) if lat_vals else None,
                       "p95": lat_vals[min(len(lat_vals) - 1, int(len(lat_vals) * 0.95))] if lat_vals else None, "count": len(lat_vals),
                       "definition": "Server decision latency per turn (excludes browser STT/TTS)"},
        "provider_error_rate": _rate(pc["f"] or 0, pc["n"], "Failed AI provider calls / all provider calls"),
    }

    volume = all_rows(conn, f"SELECT substr(datetime(c.started_at, '+5 hours'), 1, 10) AS day, COUNT(*) AS conversations, "
                            f"SUM(c.escalated) AS escalated FROM conversations c WHERE {cw} GROUP BY day ORDER BY day", cp)
    resolution = {"ai": ai_resolved, "human": human_resolved,
                  "unresolved": scalar(conn, f"SELECT COUNT(*) FROM conversations c WHERE {cw} AND c.status = 'ended' AND c.resolved_by IS NULL AND c.escalated = 0", cp)}
    sentiment = all_rows(conn, f"SELECT e.sentiment_label AS label, COUNT(*) AS count FROM decision_events e WHERE {ew} GROUP BY e.sentiment_label ORDER BY count DESC", ep)
    intents = all_rows(conn, f"SELECT e.intent, COUNT(*) AS count FROM decision_events e WHERE {ew} GROUP BY e.intent ORDER BY count DESC LIMIT 12", ep)
    actions = all_rows(conn, f"SELECT e.final_action AS action, COUNT(*) AS count FROM decision_events e WHERE {ew} GROUP BY e.final_action ORDER BY count DESC", ep)
    languages = all_rows(conn, f"SELECT e.language, COUNT(*) AS count FROM decision_events e WHERE {ew} GROUP BY e.language ORDER BY count DESC", ep)
    categories = all_rows(conn, f"SELECT t.category, t.priority, COUNT(*) AS count FROM tickets t JOIN departments d ON d.id = t.department_id WHERE {tw} GROUP BY t.category, t.priority", tp)
    by_status = all_rows(conn, f"SELECT t.status, COUNT(*) AS count FROM tickets t JOIN departments d ON d.id = t.department_id WHERE {tw} GROUP BY t.status", tp)
    popular = all_rows(conn, "SELECT s.package_name AS name, COUNT(*) AS activations, SUM(s.price_paisa) AS revenue_paisa FROM subscriptions s "
                             "JOIN transactions x ON x.id = s.transaction_id WHERE x.created_at BETWEEN ? AND ? AND x.quote_id IS NOT NULL "
                             "GROUP BY s.package_name ORDER BY activations DESC LIMIT 8", (start, end))
    workload = all_rows(conn, "SELECT u.full_name AS agent, d.name AS department, COALESCE(s.availability,'offline') AS availability, "
                              "(SELECT COUNT(*) FROM tickets t WHERE t.assigned_agent_id = u.id AND t.status IN ('assigned','in_progress','awaiting_customer','reopened')) AS active, "
                              "(SELECT COUNT(*) FROM tickets t WHERE t.assigned_agent_id = u.id AND t.status IN ('resolved','closed') AND t.resolved_at BETWEEN ? AND ?) AS resolved "
                              "FROM users u LEFT JOIN departments d ON d.id = u.department_id LEFT JOIN agent_status s ON s.user_id = u.id "
                              "WHERE u.role = 'agent' AND u.status = 'active' ORDER BY d.name, u.full_name", (start, end))
    latency_trend = all_rows(conn, f"SELECT substr(datetime(e.created_at, '+5 hours'), 1, 10) AS day, CAST(AVG(e.total_ms) AS INTEGER) AS avg_ms, COUNT(*) AS turns "
                                   f"FROM decision_events e WHERE {ew} GROUP BY day ORDER BY day", ep)
    providers = all_rows(conn, "SELECT component, provider, COUNT(*) AS calls, SUM(CASE WHEN ok = 0 THEN 1 ELSE 0 END) AS failures, "
                               "CAST(AVG(latency_ms) AS INTEGER) AS avg_ms FROM provider_calls WHERE created_at BETWEEN ? AND ? GROUP BY component, provider", (start, end))
    return {"window": {"from": start, "to": end}, "filters": {"language": language, "department": department, "category": category, "status": status},
            "kpis": kpis, "volume": volume, "resolution": resolution, "sentiment": sentiment, "intents": intents, "actions": actions,
            "languages": languages, "complaints": categories, "ticket_status": by_status, "popular_packages": popular,
            "agent_workload": workload, "latency_trend": latency_trend, "providers": providers}


def health(conn) -> dict:
    from . import llm, speech

    now = utcnow_dt()
    day, week = iso(now - timedelta(days=1)), iso(now - timedelta(days=7))
    try:
        scalar(conn, "SELECT 1")
        db_ok = True
    except Exception:
        db_ok = False
    sec = {}
    for row in all_rows(conn, "SELECT type, SUM(CASE WHEN created_at >= ? THEN 1 ELSE 0 END) AS last_24h, COUNT(*) AS last_7d "
                              "FROM security_events WHERE created_at >= ? GROUP BY type", (day, week)):
        sec[row["type"]] = {"last_24h": row["last_24h"], "last_7d": row["last_7d"]}
    providers = all_rows(conn, "SELECT component, provider, COUNT(*) AS calls, SUM(CASE WHEN ok = 0 THEN 1 ELSE 0 END) AS failures, "
                               "CAST(AVG(latency_ms) AS INTEGER) AS avg_ms, MAX(CASE WHEN ok = 0 THEN created_at END) AS last_failure "
                               "FROM provider_calls WHERE created_at >= ? GROUP BY component, provider", (day,))
    audit_rows = all_rows(conn, "SELECT a.id, a.action, a.actor_role, a.target_type, a.target_id, a.details_json, a.created_at, u.full_name AS actor "
                                "FROM audit_log a LEFT JOIN users u ON u.id = a.actor_user_id ORDER BY a.id DESC LIMIT 25")
    for r in audit_rows:
        r["details"] = json.loads(r.pop("details_json") or "{}")
    failed_turns = scalar(conn, "SELECT COUNT(*) FROM decision_events WHERE status = 'failed' AND created_at >= ?", (day,))
    return {
        "services": {
            "database": {"ready": db_ok},
            "vector_index": knowledge_index.status(),
            "llm": {"provider": llm.provider() or "none (deterministic templates)", "configured": bool(llm.provider())},
            "stt": {"provider": speech.stt_provider() or "browser speech recognition", "server": bool(speech.stt_provider())},
            "tts": {"provider": speech.tts_provider() or "browser", "voices": {"en": speech.voice_for("en"), "ur": speech.voice_for("ur")}},
        },
        "security": sec,
        "providers_24h": providers,
        "failed_turns_24h": failed_turns,
        "recent_audit": audit_rows,
        "generated_at": iso(now),
    }
