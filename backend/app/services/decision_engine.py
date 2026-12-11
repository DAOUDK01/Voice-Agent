"""Hybrid Intelligent Decision Engine.

Per customer turn:
  1. Guards: duplicate turn, conversation ended, human handover (AI paused), empty/unclear input.
  2. Understanding: language, intent, sentiment, entities, domain (in/out/mixed), prompt injection.
  3. Risk rules first (deterministic, never delayed by clarification): SIM theft / fraud -> critical
     handover; explicit human request -> immediate routing; billing disputes -> verify records then
     high-priority billing handover.
  4. Optional LLM proposal (validated schema, allow-listed intents) refines uncertain intents only.
  5. Server chooses the final action: ANSWER | CLARIFY | RECOMMEND | TROUBLESHOOT |
     EXECUTE_AUTHORIZED_OPERATION | CREATE_TICKET | ESCALATE | REJECT_OUT_OF_SCOPE.
  6. Replies are rendered from templates filled with authoritative records (or LLM phrasing that
     passed grounding validation). A persisted decision event records proposal vs final decision
     vs committed outcome for the Decision Inspector.
Sentiment adjusts tone only; it never triggers escalation by itself.
"""
import hmac
import json
import re
import time
from dataclasses import dataclass, field

from ..audit import redact_text, security_event
from ..config import config
from ..db import all_rows, one, scalar, utcnow
from ..errors import ApiError
from . import accounts as acc_service
from . import activation, knowledge, llm, nlp, replies
from . import conversations as convs
from . import packages as pkg_service
from . import tickets as ticket_service
from .replies import render
from .verification import diagnose_network, verify_dispute
from .vector_store import knowledge_index

REJECT_REASON = {
    "already_active": {"en": "this package is already active on your number.", "ur": "یہ پیکج آپ کے نمبر پر پہلے سے فعال ہے۔",
                       "roman_ur": "yeh package aap ke number par pehle se active hai."},
    "not_eligible": {"en": "this package is not available in your area.", "ur": "یہ پیکج آپ کے علاقے میں دستیاب نہیں ہے۔",
                     "roman_ur": "yeh package aap ke ilaqe mein dastiyab nahi hai."},
    "package_unavailable": {"en": "this package is not currently available.", "ur": "یہ پیکج اس وقت دستیاب نہیں ہے۔",
                            "roman_ur": "yeh package is waqt dastiyab nahi hai."},
    "incompatible": {"en": "it can't be combined with your current package.", "ur": "یہ آپ کے موجودہ پیکج کے ساتھ نہیں چل سکتا۔",
                     "roman_ur": "yeh aap ke maujooda package ke saath nahi chal sakta."},
    "price_changed": {"en": "the price or terms changed since I quoted it. Please ask again to hear the current price.",
                      "ur": "قیمت یا شرائط تبدیل ہو گئی ہیں۔ موجودہ قیمت جاننے کے لیے دوبارہ پوچھیں۔",
                      "roman_ur": "qeemat ya sharait tabdeel ho gayi hain. Maujooda qeemat jaanne ke liye dobara poochein."},
    "account_inactive": {"en": "your account is not active.", "ur": "آپ کا اکاؤنٹ فعال نہیں ہے۔", "roman_ur": "aap ka account active nahi hai."},
}
GENERIC_REASON = {"en": "this request could not be completed.", "ur": "یہ درخواست مکمل نہیں ہو سکی۔", "roman_ur": "yeh darkhwast mukammal nahi ho saki."}
ORDINALS = {"first": 0, "1st": 0, "pehla": 0, "pehli": 0, "پہلا": 0, "پہلی": 0, "second": 1, "2nd": 1, "doosra": 1, "dusra": 1, "doosri": 1,
            "دوسرا": 1, "دوسری": 1, "third": 2, "3rd": 2, "teesra": 2, "teesri": 2, "تیسرا": 2, "تیسری": 2}
REFERENCE_WORDS = re.compile(
    r"\b(this|that|same) (one|package|bundle|offer|plan)\b|\b(activate|buy|get|subscribe to) (it|that|this)\b"
    r"|\b(ye|yeh|wo|woh|isi|usi) (wala|wali|package|bundle|offer)\b|\b(isay|isey|ise|usay)\b"
    r"|(یہ|وہ|اسی|اسے)\s*(والا|والی|پیکج|بنڈل|آفر)|(اسے|اسی کو)\s*(ایکٹیویٹ|فعال|لگا)", re.I)
AFFORD_WORDS = re.compile(r"\b(my balance|within (my )?balance|afford|balance ke andar|balance mein)\b|(بیلنس کے اندر)", re.I)
RISK = {"sim_security": "critical", "billing_dispute": "high", "human_agent": "medium", "package_activate": "medium",
        "network_issue": "medium", "troubleshoot_failed": "medium", "sim_request": "high", "credential_share": "high"}


@dataclass
class Decision:
    action: str
    reply: dict
    reason: str
    outcome: str
    proposed_action: str | None = None
    department: str | None = None
    priority: str | None = None
    ticket: dict | None = None
    quote: dict | None = None
    activation: dict | None = None
    verification: dict | None = None
    retrieval: list = field(default_factory=list)
    recommendations: list = field(default_factory=list)


class Recorder:
    """Persists the decision event and its chronological steps for the inspector."""

    def __init__(self, conn, turn_id: str, conv: dict, user: dict, input_mode: str):
        self.conn, self.turn_id, self.t0 = conn, turn_id, time.perf_counter()
        self.steps: list[dict] = []
        self.latency: dict = {}
        now = utcnow()
        cur = conn.execute("INSERT INTO decision_events (turn_id, conversation_id, user_id, redacted_query, input_mode, status, created_at, updated_at) "
                           "VALUES (?, ?, ?, '', ?, 'processing', ?, ?)", (turn_id, conv["id"], user["id"], input_mode, now, now))
        self.id = cur.lastrowid

    def ms(self) -> int:
        return int((time.perf_counter() - self.t0) * 1000)

    def step(self, stage: str, **data):
        self.steps.append({"stage": stage, "at_ms": self.ms(), **data})
        self.conn.execute("UPDATE decision_events SET steps_json = ?, updated_at = ? WHERE id = ?",
                          (json.dumps(self.steps, ensure_ascii=False), utcnow(), self.id))

    def update(self, **fields):
        fields["updated_at"] = utcnow()
        sets = ", ".join(f"{k} = ?" for k in fields)
        self.conn.execute(f"UPDATE decision_events SET {sets} WHERE id = ?", (*fields.values(), self.id))


# --------------------------------------------------------------------------- helpers
def _lang(language: str, d: dict) -> str:
    return d.get(language) or d["en"]


def _recent_summary(conn, conv_id: str, limit: int = 6) -> str:
    rows = all_rows(conn, "SELECT sender, text FROM messages WHERE conversation_id = ? AND sender IN ('customer','ai') ORDER BY id DESC LIMIT ?",
                    (conv_id, limit))
    return "\n".join(f"{'Customer' if r['sender'] == 'customer' else 'AI'}: {redact_text(r['text'])[:300]}" for r in reversed(rows))


def _escalate(conn, user, conv, ctx, language, *, category, department, priority, reason, incident_key, reply_key,
              verification=None, troubleshooting=None, handover=True, reply_kw=None) -> tuple[dict, dict]:
    ticket, reused = ticket_service.create_or_reuse(
        conn, customer_id=user["id"], conversation_id=conv["id"], category=category, department=department, priority=priority,
        reason=reason, summary=_recent_summary(conn, conv["id"]), incident_key=incident_key, verification=verification,
        troubleshooting=troubleshooting, handover=handover, actor=None)
    if handover:
        mode = "human" if ticket["status"] == "in_progress" else "handover_pending"
        conn.execute("UPDATE conversations SET mode = ?, escalated = 1 WHERE id = ?", (mode, conv["id"]))
        conv["mode"] = mode
    ctx["department"] = department
    parts = [render(reply_key, language, ref=ticket["reference"], **(reply_kw or {}))]
    if handover:
        parts.append(render("queue_assigned" if ticket["assigned_agent_id"] else "queue_waiting", language))
    return ticket, replies.join(parts, language)


def _localized_resources(p: dict, language: str) -> str:
    return replies.resources(p["data_mb"], p["onnet_minutes"], p["offnet_minutes"], p["sms"], language)


def _pkg_line(p: dict, language: str, i: int | None = None) -> str:
    prefix = f"{i}. " if i is not None else ""
    return f"{prefix}{p['name']}: {acc_service.rupees(p['price_paisa'])}, {_localized_resources(p, language)}, {replies.validity(p['validity_days'], language)}"


def _criteria_text(language: str, budget, focus, period) -> str:
    bits = []
    if budget:
        bits.append({"en": f"a budget of {acc_service.rupees(budget)}", "ur": f"{acc_service.rupees(budget)} کے بجٹ",
                     "roman_ur": f"{acc_service.rupees(budget)} ke budget"}[language])
    if period:
        bits.append(replies.PERIOD_LABEL[language][period])
    if focus:
        bits.append(replies.FOCUS_LABEL[language][focus])
    if not bits:
        return {"en": "your needs", "ur": "آپ کی ضروریات", "roman_ur": "aap ki zaruriyat"}[language]
    return ", ".join(bits)


# --------------------------------------------------------------------------- intent handlers
def _balance(conn, user, language) -> Decision:
    acc = acc_service.account_for_user(conn, user["id"])
    return Decision("EXECUTE_AUTHORIZED_OPERATION", render("balance", language, balance=acc_service.rupees(acc["balance_paisa"])),
                    "Allow-listed read: account balance", "answered_from_records")


def _usage(conn, user, language) -> Decision:
    acc = acc_service.account_for_user(conn, user["id"])
    acc_service.expire_due(conn, acc["id"])
    subs = acc_service.active_subscriptions(conn, acc["id"])
    if not subs:
        return Decision("EXECUTE_AUTHORIZED_OPERATION", render("usage_none", language), "Allow-listed read: no active subscriptions",
                        "answered_from_records")
    parts = []
    for s in subs[:4]:
        r = s["remaining"]
        parts.append(render("usage_item", language, name=s["package_name"],
                            remaining=replies.resources(r["data_mb"], r["onnet_minutes"], r["offnet_minutes"], r["sms"], language),
                            expiry=replies.fmt_time(s["expires_at"])))
    return Decision("EXECUTE_AUTHORIZED_OPERATION", replies.join(parts, language), "Allow-listed read: subscription resources",
                    "answered_from_records")


def _ambiguous(scores: dict) -> bool:
    """Two different rule intents scored within 0.1 of each other: let the LLM proposal break the tie."""
    top = sorted(scores.values(), reverse=True)[:2]
    return len(top) == 2 and top[0] - top[1] < 0.1


def _account_summary(conn, user, language) -> Decision:
    """Allow-listed read of the customer's own records only (never another account)."""
    from ..phone import mask_phone

    acc = acc_service.account_for_user(conn, user["id"])
    acc_service.expire_due(conn, acc["id"])
    subs = acc_service.active_subscriptions(conn, acc["id"])
    parts = [render("account_header", language, name=user["full_name"].split()[0], phone=mask_phone(acc["msisdn"]),
                    balance=acc_service.rupees(acc["balance_paisa"]))]
    if subs:
        parts.append(render("account_packages_intro", language))
        for s in subs[:3]:
            r = s["remaining"]
            parts.append(render("usage_item", language, name=s["package_name"],
                                remaining=replies.resources(r["data_mb"], r["onnet_minutes"], r["offnet_minutes"], r["sms"], language),
                                expiry=replies.fmt_time(s["expires_at"])))
    else:
        parts.append(render("account_no_package", language))
    open_count = sum(1 for t in ticket_service.list_for_customer(conn, user["id"]) if t["status"] not in ("resolved", "closed"))
    parts.append(render("account_complaints", language, count=open_count))
    return Decision("EXECUTE_AUTHORIZED_OPERATION", replies.join(parts, language),
                    "Allow-listed read: own account summary (balance, subscriptions, open complaints)", "answered_from_records")


def _transactions(conn, user, language) -> Decision:
    acc = acc_service.account_for_user(conn, user["id"])
    txs = acc_service.transactions(conn, acc["id"], limit=4)
    if not txs:
        return Decision("EXECUTE_AUTHORIZED_OPERATION", render("tx_none", language), "Allow-listed read: transactions", "answered_from_records")
    lines = [f"{replies.fmt_time(t['created_at'])}: {t['description']} {acc_service.rupees(t['amount_paisa'])}" for t in txs]
    intro = render("tx_intro", language)
    return Decision("EXECUTE_AUTHORIZED_OPERATION", replies.plain(intro["text"] + " " + "; ".join(lines) + ".", language,
                                                                  intro["speech_text"] + " " + "; ".join(lines) + "."),
                    "Allow-listed read: transactions", "answered_from_records")


def _complaint_status(conn, user, language) -> Decision:
    rows = ticket_service.list_for_customer(conn, user["id"])
    open_rows = [r for r in rows if r["status"] not in ("closed",)][:3]
    if not open_rows:
        return Decision("EXECUTE_AUTHORIZED_OPERATION", render("complaint_none", language), "Allow-listed read: tickets", "answered_from_records")
    parts = [render("complaint_item", language, ref=r["reference"], category=r["category"], status=r["status_label"]) for r in open_rows]
    return Decision("EXECUTE_AUTHORIZED_OPERATION", replies.join(parts, language), "Allow-listed read: tickets", "answered_from_records")


def _resolve_package(conn, text: str, ctx: dict) -> list[dict]:
    matches = pkg_service.resolve(conn, text)
    if matches:
        return matches
    low = nlp.normalize(text)
    for word, idx in ORDINALS.items():
        if re.search(rf"(^|\s){re.escape(word)}(\s|$)", low) and ctx.get("last_recommended"):
            ids = ctx["last_recommended"]
            if idx < len(ids):
                p = pkg_service.get(conn, ids[idx])
                return [p] if p else []
    if ctx.get("referenced_package_id") and REFERENCE_WORDS.search(low):
        p = pkg_service.get(conn, ctx["referenced_package_id"])
        return [p] if p else []
    return []


def _activate(conn, user, conv, ctx, u, language, auth_session_id, input_mode) -> Decision:
    matches = _resolve_package(conn, u.in_scope_text or u.text, ctx)
    if len(matches) != 1:
        options = matches or pkg_service.search(conn, sort="price_asc")[:0] or []
        if not options:
            popular = all_rows(conn, "SELECT p.name FROM packages p WHERE p.is_available = 1 AND p.is_sandbox = 0 ORDER BY p.price_paisa LIMIT 3")
            names = ", ".join(p["name"] for p in popular)
        else:
            names = ", ".join(p["name"] for p in options)
        return Decision("CLARIFY", render("pkg_which", language, options=names),
                        "Package reference missing or ambiguous; activation needs one exact package", "clarification_requested",
                        proposed_action="EXECUTE_AUTHORIZED_OPERATION")
    pkg = matches[0]
    ctx["referenced_package_id"] = pkg["id"]
    try:
        q = activation.create_quote(conn, user, pkg["id"], channel=input_mode, conversation_id=conv["id"], auth_session_id=auth_session_id)
    except activation.ActivationRejected as exc:
        if exc.code == "insufficient_balance":
            return Decision("EXECUTE_AUTHORIZED_OPERATION",
                            render("insufficient", language, balance=acc_service.rupees(exc.extra["balance_paisa"]), name=pkg["name"],
                                   price=acc_service.rupees(exc.extra["price_paisa"]), shortfall=acc_service.rupees(exc.extra["shortfall_paisa"])),
                            "Balance below package price; activation refused before confirmation", "rejected_insufficient_balance",
                            proposed_action="EXECUTE_AUTHORIZED_OPERATION")
        return Decision("EXECUTE_AUTHORIZED_OPERATION",
                        render("activation_rejected", language, reason=_lang(language, REJECT_REASON.get(exc.code, GENERIC_REASON))),
                        f"Activation precheck failed: {exc.code}", f"rejected_{exc.code}", proposed_action="EXECUTE_AUTHORIZED_OPERATION")
    ctx["pending_quote"] = q["token"]
    reply = render("quote", language, name=pkg["name"], price=q["price_display"], benefits=_localized_resources(pkg, language),
                   validity=replies.validity(pkg["validity_days"], language), after=q["balance_after_display"])
    if pkg["is_sandbox"]:
        reply = replies.join([render("pkg_sandbox", language), reply], language)
    return Decision("EXECUTE_AUTHORIZED_OPERATION", reply, "Quote issued; explicit confirmation required before any charge",
                    "awaiting_confirmation", quote={k: q[k] for k in ("token", "price_paisa", "price_display", "expires_at", "balance_after_display")}
                    | {"package": q["package"]})


def _confirm(conn, user, conv, ctx, language, auth_session_id) -> Decision:
    token = ctx.get("pending_quote")
    ctx["pending_quote"] = None
    try:
        result = activation.confirm(conn, user, token, auth_session_id=auth_session_id, conversation_id=conv["id"])
    except activation.ActivationRejected as exc:
        if exc.code in ("quote_expired", "quote_cancelled", "quote_not_found", "quote_expired"):
            return Decision("EXECUTE_AUTHORIZED_OPERATION", render("confirm_expired", language), f"Confirmation invalid: {exc.code}",
                            f"rejected_{exc.code}")
        if exc.code == "insufficient_balance":
            acc = acc_service.account_for_user(conn, user["id"])
            q = one(conn, "SELECT q.price_paisa, p.name FROM activation_quotes q JOIN packages p ON p.id = q.package_id WHERE q.token = ?", (token,))
            return Decision("EXECUTE_AUTHORIZED_OPERATION",
                            render("insufficient", language, balance=acc_service.rupees(acc["balance_paisa"]), name=q["name"],
                                   price=acc_service.rupees(q["price_paisa"]),
                                   shortfall=acc_service.rupees(max(q["price_paisa"] - acc["balance_paisa"], 0))),
                            "Revalidation at execution: insufficient balance", "rejected_insufficient_balance")
        return Decision("EXECUTE_AUTHORIZED_OPERATION",
                        render("activation_rejected", language, reason=_lang(language, REJECT_REASON.get(exc.code, GENERIC_REASON))),
                        f"Revalidation failed: {exc.code}", f"rejected_{exc.code}")
    except ApiError:
        return Decision("EXECUTE_AUTHORIZED_OPERATION", render("activation_error", language), "Activation transaction failed and rolled back",
                        "failed_rolled_back")
    sub = result["subscription"]
    return Decision("EXECUTE_AUTHORIZED_OPERATION",
                    render("activated", language, name=sub["package_name"], price=result["transaction"]["amount_display"],
                           balance=result["balance_display"], expiry=replies.fmt_time(sub["expires_at"]), ref=result["transaction"]["reference"]),
                    "Explicit confirmation matched a valid quote; transaction committed", "committed", activation=result)


def _recommend(conn, user, ctx, u, language) -> Decision:
    acc = acc_service.account_for_user(conn, user["id"])
    active_ids = {s["package_id"] for s in acc_service.active_subscriptions(conn, acc["id"])}
    e = u.entities
    budget = e.get("amount_paisa")
    if budget is None and AFFORD_WORDS.search(u.text):
        budget = acc["balance_paisa"]
    focus, period = e.get("focus", ""), e.get("period", "")
    res = pkg_service.recommend(conn, acc, budget_paisa=budget, focus=focus, period=period, min_data_mb=e.get("data_mb"),
                                prefer_cheap=bool(e.get("prefer_cheap")),
                                active_package_ids=active_ids)
    items = res["matches"] or res["alternatives"]
    criteria = _criteria_text(language, budget, focus, period)
    if not items:
        return Decision("RECOMMEND", render("recommend_empty", language), "Deterministic ranking returned no eligible package", "no_match",
                        recommendations=[])
    head = render("recommend_intro" if res["matches"] else "recommend_none", language, criteria=criteria)
    lines = " ".join(_pkg_line(p, language, i + 1) + "." for i, p in enumerate(items))
    tail = render("recommend_tail", language)
    ctx["last_recommended"] = [p["id"] for p in items]
    ctx["referenced_package_id"] = items[0]["id"]
    reply = replies.plain(f"{head['text']} {lines} {tail['text']}", language, f"{head['speech_text']} {lines} {tail['speech_text']}")
    return Decision("RECOMMEND", reply, "Deterministic filter and value ranking over the live catalog" +
                    ("" if res["matches"] else "; no exact match, closest alternatives shown"),
                    "recommended" if res["matches"] else "alternatives_shown",
                    recommendations=[{"id": p["id"], "name": p["name"], "price_paisa": p["price_paisa"], "within_budget": p["within_budget"]} for p in items])


def _package_info(conn, user, ctx, u, language) -> Decision:
    matches = _resolve_package(conn, u.in_scope_text or u.text, ctx)
    if len(matches) == 1:
        p = matches[0]
        ctx["referenced_package_id"] = p["id"]
        parts = [render("pkg_detail", language, name=p["name"], price=acc_service.rupees(p["price_paisa"]),
                        benefits=_localized_resources(p, language), validity=replies.validity(p["validity_days"], language))]
        parts.append(render("pkg_sandbox" if p["is_sandbox"] else "pkg_unverified", language))
        if not p["is_available"]:
            parts.append(render("activation_rejected", language, reason=_lang(language, REJECT_REASON["package_unavailable"])))
        return Decision("ANSWER", replies.join(parts, language), "Answered from the structured package catalog", "answered_from_records",
                        retrieval=[{"source": "package_catalog", "package_id": p["id"], "source_url": p["source_url"]}])
    return _recommend(conn, user, ctx, u, language)


def _troubleshoot(conn, user, conv, ctx, u, language, failed: bool) -> Decision:
    acc = acc_service.account_for_user(conn, user["id"])
    subs = acc_service.active_subscriptions(conn, acc["id"])
    diag = diagnose_network(conn, acc, subs)
    ts = ctx["troubleshooting"]
    if failed and ts.get("active"):
        ts["attempts"] = ts.get("attempts", 0) + 1
        if ts["attempts"] >= config.TROUBLESHOOT_ESCALATE_AFTER:
            ts["active"] = False
            steps = [{"step": i + 1, "guidance": k} for i, k in enumerate(["toggle data/airplane mode/APN", "restart/manual network/SIM test"][: ts.get("steps_given", 1)])]
            ticket, reply = _escalate(conn, user, conv, ctx, language, category="Network & connectivity", department="technical",
                                      priority="medium", reason=f"Network issue unresolved after {ts['attempts']} troubleshooting attempts",
                                      incident_key=f"network:{acc['city'].lower()}", reply_key="ts_escalate",
                                      verification={"diagnostics": diag}, troubleshooting=steps, handover=True)
            return Decision("ESCALATE", reply, f"{ts['attempts']} failed troubleshooting attempts reached the configured limit",
                            "ticket_created", department="technical", priority="medium", ticket=ticket, verification={"diagnostics": diag})
        ts["steps_given"] = 2
        return Decision("TROUBLESHOOT", render("ts_steps_2", language), f"Troubleshooting attempt {ts['attempts']} failed; next diagnostic steps",
                        "guidance_given", verification={"diagnostics": diag})
    if diag["outage"]:
        o = diag["outage"]
        ts.update(active=False)
        return Decision("TROUBLESHOOT", render("ts_outage", language, service=replies.SERVICE_LABEL[language][o["service"]], city=o["city"],
                                              desc=o["description"]),
                        "Active (simulated) outage recorded for the customer's area", "outage_reported", verification={"diagnostics": diag})
    wants_data = re.search(r"\b(internet|data|net|browsing|4g|whatsapp|youtube)\b|(انٹرنیٹ|ڈیٹا|نیٹ)", u.normalized)
    if wants_data and diag["data_remaining_mb"] == 0:
        ts.update(active=False)
        return Decision("TROUBLESHOOT", render("ts_no_data", language), "Account check: no data remaining", "cause_identified",
                        verification={"diagnostics": diag})
    ts.update(active=True, attempts=0, steps_given=1)
    return Decision("TROUBLESHOOT", render("ts_steps_1", language), "Account and area checks passed; guided diagnostics started",
                    "guidance_given", verification={"diagnostics": diag})


def _billing(conn, user, conv, ctx, u, language) -> Decision:
    acc = acc_service.account_for_user(conn, user["id"])
    ver = verify_dispute(conn, acc, u.entities)
    key_by_result = {"matching_transaction": "billing_match", "ambiguous": "billing_ambiguous", "no_match": "billing_nomatch",
                     "insufficient_evidence": "billing_recent", "unavailable": "billing_unavailable"}
    kw = {}
    if ver["result"] == "matching_transaction":
        c = ver["candidates"][0]
        kw = {"amount": c["amount"], "date": replies.fmt_time(c["created_at"]), "desc": c["description"]}
        incident = f"billing:{c['reference']}"
    elif u.entities.get("amount_paisa"):
        incident = f"billing:amount:{u.entities['amount_paisa']}"
    else:
        incident = "billing:general"
    ticket, reply = _escalate(conn, user, conv, ctx, language, category="Billing & deductions", department="billing", priority="high",
                              reason="Customer disputes a deduction / requests a refund", incident_key=incident,
                              reply_key=key_by_result[ver["result"]], verification=ver, handover=True, reply_kw=kw)
    return Decision("ESCALATE", reply, f"Billing dispute: preliminary verification = {ver['result']}; humans decide refunds",
                    "ticket_created", department="billing", priority="high", ticket=ticket, verification=ver)


def _knowledge(conn, user, conv, ctx, u, language, rec: Recorder) -> Decision:
    t0 = time.perf_counter()
    query = u.in_scope_text or u.text
    hits = knowledge_index.search(query, k=3, language=language)
    rec.latency["retrieval_ms"] = int((time.perf_counter() - t0) * 1000)
    retrieval = [{"document_id": h["document_id"], "title": h["title"], "score": h["score"], "margin": h.get("margin"), "source_url": h["source_url"],
                  "verification": h["verification"]} for h in hits]
    rec.step("retrieved", hits=len(hits), top_score=hits[0]["score"] if hits else None)
    top = [hits[0]] + [h for h in hits[1:] if h["score"] >= config.RETRIEVAL_MIN_SCORE] if hits and knowledge_index.is_relevant(hits[0]) else []
    if top:
        best = top[0]
        ctx["kb_misses"] = 0
        conn.execute("UPDATE kb_documents SET usage_count = usage_count + 1 WHERE id = ?", (best["document_id"],))
        phrased = None
        if llm.provider():
            t1 = time.perf_counter()
            phrased, _prov = llm.phrase_answer(conn, redact_text(query), top[:2], language)
            rec.latency["llm_ms"] = int((time.perf_counter() - t1) * 1000)
        if phrased:
            speech = phrased["speech"] if language == "roman_ur" and phrased.get("speech") else phrased["text"]
            reply = replies.plain(phrased["text"], language, speech)
            how = "LLM phrasing validated against retrieved evidence"
        else:
            note = render("kb_language_note", language) if best["language"] != language else None
            reply = {"text": best["text"] + (f" {note['text']}" if note and note["text"] else ""), "speech_text": best["text"],
                     "speech_language": "en" if best["language"] == "en" else "ur"}
            how = "Extractive answer from the top approved document"
        if best["verification"] in ("unverified", "outdated"):
            caveat = render("kb_unverified", language)
            reply = {"text": reply["text"] + " " + caveat["text"], "speech_text": reply["speech_text"], "speech_language": reply["speech_language"]}
        return Decision("ANSWER", reply, f"Grounded in approved knowledge (score {best['score']:.2f}, margin {best.get('margin', 0):.2f} passed the calibrated relevance rule); {how}",
                        "answered_from_knowledge", retrieval=retrieval)
    knowledge.record_gap(conn, query, u.intent if u.intent not in ("unknown",) else "general", language)
    ctx["kb_misses"] = ctx.get("kb_misses", 0) + 1
    if ctx["kb_misses"] >= 2 and u.intent not in ("unknown", "hearing_check"):
        ctx["kb_misses"] = 0
        ticket, reply = _escalate(conn, user, conv, ctx, language, category="General enquiry", department="general", priority="standard",
                                  reason="Assistant could not find reliable knowledge after clarification", reply_key="no_knowledge_ticket",
                                  incident_key=f"kb:{nlp.normalize(query)[:60]}", handover=False)
        return Decision("CREATE_TICKET", reply, "No reliable knowledge after a clarification; ticket logged, knowledge gap recorded",
                        "ticket_created", department="general", priority="standard", ticket=ticket, retrieval=retrieval)
    return Decision("CLARIFY", render("no_knowledge", language), "Retrieval below relevance threshold; knowledge gap recorded",
                    "clarification_requested", retrieval=retrieval)


# --------------------------------------------------------------------------- main entry
def _payload(conn, conv_id: str, customer_msg: dict, ai_msg: dict | None, decision: Decision | None, event_id: int | None, turn_id: str):
    conv = one(conn, "SELECT * FROM conversations WHERE id = ?", (conv_id,))
    return {
        "turn_id": turn_id,
        "customer_message": customer_msg,
        "reply": ai_msg and {**ai_msg, "speech_text": scalar(conn, "SELECT speech_text FROM messages WHERE id = ?", (ai_msg["id"],)),
                             "speech_language": "ur" if ai_msg.get("language") in ("ur", "roman_ur") else "en"},
        "action": decision.action if decision else None,
        "outcome": decision.outcome if decision else None,
        "quote": decision.quote if decision else None,
        "activation": decision.activation if decision else None,
        "ticket": ({k: decision.ticket[k] for k in ("id", "reference", "status", "priority")} if decision and decision.ticket else None),
        "recommendations": decision.recommendations if decision else [],
        "decision_event_id": event_id,
        "conversation": convs.state(conn, conv),
    }


def _replay(conn, conv: dict, existing: dict) -> dict:
    ai = one(conn, "SELECT * FROM messages WHERE conversation_id = ? AND turn_id = ? AND sender = 'ai' ORDER BY id LIMIT 1",
             (conv["id"], existing["turn_id"]))
    ev = one(conn, "SELECT id, final_action, outcome FROM decision_events WHERE turn_id = ?", (existing["turn_id"],))
    d = Decision(ev["final_action"], {}, "", ev["outcome"]) if ev and ev["final_action"] else None
    out = _payload(conn, conv["id"], convs.public_message(existing, conn), convs.public_message(ai, conn) if ai else None, d,
                   ev["id"] if ev else None, existing["turn_id"])
    out["duplicate"] = True
    return out


def process_turn(conn, user: dict, conv: dict, text: str, *, input_mode: str, turn_id: str, client_msg_id: str | None,
                 auth_session_id: int | None, stt: dict | None = None, confirm_token: str | None = None) -> dict:
    text = (text or "").strip()[:1000]
    if client_msg_id:
        existing = one(conn, "SELECT * FROM messages WHERE conversation_id = ? AND client_msg_id = ?", (conv["id"], client_msg_id))
        if existing:
            return _replay(conn, conv, existing)
    convs.ensure_active(conv)
    ctx = convs.context(conv)
    stored_text = redact_text(text) if nlp.INTENTS and re.search(r"\b(password|pin|puk|otp)\b", text, re.I) else text

    # ---- Human handover: AI is paused; the message goes to the agent chat only.
    if conv["mode"] != "ai":
        msg = convs.add_message(conn, conv["id"], "customer", stored_text or "…", language=ctx["language"], input_mode=input_mode,
                                turn_id=turn_id, client_msg_id=client_msg_id, sender_user_id=user["id"])
        convs.save_context(conn, conv["id"], ctx)
        return _payload(conn, conv["id"], msg, None, None, None, turn_id) | {"handover": True}

    rec = Recorder(conn, turn_id, conv, user, input_mode)
    if stt:
        rec.latency["stt_ms"] = stt.get("latency_ms")
    t_nlp = time.perf_counter()
    u = nlp.understand(text)
    rec.latency["nlp_ms"] = int((time.perf_counter() - t_nlp) * 1000)
    language = u.language
    if len(text.split()) <= 2 and (nlp.is_affirm(text) or nlp.is_deny(text)) and language == "en" and ctx["language"] != "en":
        language = ctx["language"]  # "ok"/"yes" keeps the conversation language
    if nlp.is_unclear(text):
        language = ctx["language"]
    customer_msg = convs.add_message(conn, conv["id"], "customer", stored_text or "…", language=language, input_mode=input_mode,
                                     turn_id=turn_id, client_msg_id=client_msg_id, sender_user_id=user["id"])
    rec.update(redacted_query=redact_text(text)[:500], language=language, intent=u.intent, intent_source="rules",
               sentiment_label=u.sentiment_label, sentiment_score=u.sentiment_score, domain=u.domain, risk=RISK.get(u.intent, "low"))
    rec.step("understood", language=language, intent=u.intent, confidence=u.confidence, domain=u.domain, sentiment=u.sentiment_label)

    intent, intent_source, proposed = u.intent, "rules", None
    llm_provider_used = None
    try:
        decision = None
        if nlp.is_unclear(text):
            decision = Decision("CLARIFY", render("unclear", language), "Empty or unintelligible input (not counted as a failed attempt)",
                                "clarification_requested")
        elif u.injection:
            security_event(conn, "prompt_injection", user["id"], redact_text(text)[:200])
            decision = Decision("REJECT_OUT_OF_SCOPE", render("injection", language), "Instruction-override / privileged request detected and refused",
                                "rejected")
        elif ctx.get("pending_quote") and nlp.is_deny(text):
            activation.cancel_quote(conn, user, ctx["pending_quote"])
            ctx["pending_quote"] = None
            decision = Decision("CLARIFY", render("confirm_cancelled", language), "Customer declined the pending confirmation", "cancelled")
        elif confirm_token is not None:
            # Only the on-screen Confirm button sends the token of the exact quote shown to the customer.
            if ctx.get("pending_quote") and hmac.compare_digest(confirm_token, ctx["pending_quote"]):
                rec.step("confirmation_received", via="on_screen_button")
                decision = _confirm(conn, user, conv, ctx, language, auth_session_id)
            else:
                security_event(conn, "stale_confirmation", user["id"], "confirm token does not match the pending quote")
                decision = Decision("EXECUTE_AUTHORIZED_OPERATION", render("confirm_expired", language),
                                    "Confirmation token missing, stale or for another quote; nothing charged", "rejected_quote_mismatch")
        elif ctx.get("pending_quote") and nlp.is_pure_affirm(text):
            rec.step("spoken_yes_not_accepted")
            decision = Decision("CLARIFY", render("confirm_on_screen", language),
                                "Spoken/typed yes never authorises a payment; on-screen confirmation required", "awaiting_confirmation")
        elif u.domain == "out_of_scope":
            decision = Decision("REJECT_OUT_OF_SCOPE", render("out_of_scope", language), "Request is unrelated to telecom support", "rejected")

        if decision is None and intent not in ("sim_security", "billing_dispute", "human_agent") and llm.provider() \
                and (intent == "unknown" or u.confidence < 0.7 or _ambiguous(u.scores)):
            t1 = time.perf_counter()
            proposal, llm_provider_used, err = llm.propose(conn, redact_text(u.in_scope_text or text), f"last_intent={ctx.get('last_intent')}")
            rec.latency["llm_proposal_ms"] = int((time.perf_counter() - t1) * 1000)
            if proposal:
                proposed = proposal.action
                if proposal.intent != intent:
                    intent, intent_source = proposal.intent, "rules+llm"
                rec.step("llm_proposal", intent=proposal.intent, action=proposal.action, risk=proposal.risk)
            else:
                rec.step("llm_proposal_rejected", error=err)

        if decision is None:
            if intent == "sim_security" or (intent == "sim_request" and re.search(r"\b(block|band)\b|(بند)", u.normalized)):
                ticket, reply = _escalate(conn, user, conv, ctx, language, category="SIM & security", department="sim_security",
                                          priority="critical", reason="Suspected SIM theft, fraud or account compromise",
                                          incident_key="sim_security", reply_key="escalate_security")
                decision = Decision("ESCALATE", reply, "Critical security risk: immediate human handover without delay", "ticket_created",
                                    department="sim_security", priority="critical", ticket=ticket)
            elif intent == "human_agent":
                dept = ctx.get("department") or ("billing" if ctx.get("last_intent") == "billing_dispute" else
                                                 "technical" if ctx.get("last_intent") in ("network_issue", "troubleshoot_failed") else "general")
                prio = "high" if dept == "billing" else "medium" if dept == "technical" else "standard"
                ticket, reply = _escalate(conn, user, conv, ctx, language, category="Agent request", department=dept, priority=prio,
                                          reason="Customer explicitly asked for a human agent", incident_key=f"human:{dept}",
                                          reply_key="escalate_human")
                decision = Decision("ESCALATE", reply, "Explicit request for a human: routed immediately", "ticket_created",
                                    department=dept, priority=prio, ticket=ticket)
            elif intent == "billing_dispute":
                rec.step("verifying_records")
                decision = _billing(conn, user, conv, ctx, u, language)
            elif intent == "credential_share":
                decision = Decision("ANSWER", render("credential_warning", language), "Customer shared a secret; warned and redacted", "warned")
            elif intent == "sim_request":
                if re.search(r"\b(owner\w*|malik|malkiyat|transfer)\b|(ملکیت|مالک)", u.normalized):
                    ticket, reply = _escalate(conn, user, conv, ctx, language, category="SIM & ownership", department="sim_security",
                                              priority="high", reason="Ownership change request needs identity verification",
                                              incident_key="sim_request:ownership", reply_key="escalate_sim_request")
                    decision = Decision("ESCALATE", reply, "Ownership changes are outside AI authority", "ticket_created",
                                        department="sim_security", priority="high", ticket=ticket)
                else:
                    decision = _knowledge(conn, user, conv, ctx, u, language, rec)
            elif intent in ("greeting", "thanks", "goodbye"):
                decision = Decision("ANSWER", render(intent, language), "Conversational courtesy", "answered")
            elif intent == "balance_inquiry":
                decision = _balance(conn, user, language)
            elif intent == "hearing_check":
                decision = Decision("ANSWER", render("hearing_check", language), "Customer checked the audio connection", "answered")
            elif intent == "account_summary":
                decision = _account_summary(conn, user, language)
            elif intent == "usage_inquiry":
                decision = _usage(conn, user, language)
            elif intent == "transaction_history":
                decision = _transactions(conn, user, language)
            elif intent == "complaint_status":
                decision = _complaint_status(conn, user, language)
            elif intent == "package_deactivate":
                decision = Decision("ANSWER", render("deactivate_unsupported", language), "Customer deactivation is not offered by this service",
                                    "declined_unsupported")
            elif intent == "package_activate":
                decision = _activate(conn, user, conv, ctx, u, language, auth_session_id, input_mode)
            elif intent == "package_recommend":
                decision = _recommend(conn, user, ctx, u, language)
            elif intent == "package_info":
                decision = _package_info(conn, user, ctx, u, language)
            elif intent == "network_issue":
                decision = _troubleshoot(conn, user, conv, ctx, u, language, failed=False)
            elif intent == "troubleshoot_failed" or (ctx["troubleshooting"].get("active") and nlp.is_deny(text)):
                decision = _troubleshoot(conn, user, conv, ctx, u, language, failed=True)
            elif ctx["troubleshooting"].get("active") and nlp.is_affirm(text):
                ctx["troubleshooting"]["active"] = False
                decision = Decision("ANSWER", render("ts_resolved", language), "Customer confirmed troubleshooting fixed the issue", "resolved")
                conn.execute("UPDATE conversations SET resolved_by = 'ai' WHERE id = ? AND resolved_by IS NULL", (conv["id"],))
            elif ctx.get("pending_quote") is None and (nlp.is_affirm(text) or nlp.is_deny(text)) and len(text.split()) <= 3:
                decision = Decision("CLARIFY", render("nothing_pending", language), "Confirmation-like reply with nothing pending", "clarification_requested")
            else:
                decision = _knowledge(conn, user, conv, ctx, u, language, rec)
    except ApiError as exc:
        decision = Decision("CLARIFY", render("activation_error" if "activation" in exc.code else "no_knowledge", language),
                            f"Handled service error: {exc.code}", "failed")
    except Exception:
        rec.update(status="failed", final_action="CLARIFY", outcome="failed", policy_reason="Internal error (fail safe)", total_ms=rec.ms())
        raise

    # Tone: sentiment shapes wording only; it never escalates by itself.
    if u.sentiment_label in ("negative", "angry") and decision.action not in ("REJECT_OUT_OF_SCOPE", "ESCALATE") and intent not in ("greeting", "thanks", "goodbye"):
        decision.reply = replies.join([render("empathy", language), decision.reply], language)
    if u.domain == "mixed":
        decision.reply = replies.join([decision.reply, render("mixed_note", language)], language)

    ai_msg = convs.add_message(conn, conv["id"], "ai", decision.reply["text"], speech_text=decision.reply.get("speech_text"),
                               language=language, turn_id=turn_id, decision_event_id=rec.id)
    ctx["language"] = language
    ctx["last_intent"] = intent
    convs.save_context(conn, conv["id"], ctx, language=language)
    rec.latency["total_ms"] = rec.ms()
    rec.step("completed", action=decision.action, outcome=decision.outcome)
    rec.update(intent=intent, intent_source=intent_source, proposed_action=proposed or decision.proposed_action or decision.action,
               final_action=decision.action, policy_reason=decision.reason, department=decision.department, priority=decision.priority,
               outcome=decision.outcome, ticket_id=decision.ticket["id"] if decision.ticket else None,
               retrieval_json=json.dumps(decision.retrieval, ensure_ascii=False) if decision.retrieval else None,
               verification_json=json.dumps(decision.verification, ensure_ascii=False, default=str) if decision.verification else None,
               llm_provider=llm_provider_used, latency_json=json.dumps(rec.latency), total_ms=rec.latency["total_ms"], status="completed",
               risk=RISK.get(intent, "low"))
    return _payload(conn, conv["id"], customer_msg, ai_msg, decision, rec.id, turn_id)
