"""Realistic synthetic history for the three demo customers.

Each customer gets ~3 months of activity that is internally consistent:
recharges and package purchases in the ledger (running balance never negative and ending at the
documented demo balance), the matching expired/active subscriptions, past support calls with
transcripts and summaries, complaints handled by the demo agents (with agent replies, status
history and resolution), and notifications. Everything is fictional sandbox data.
"""
import uuid
from datetime import timedelta

from .db import iso, one, scalar

# (days_ago, kind, value, description)
#   kind: open | recharge | balance (recharge sized so the final balance is exact) | usage | pkg | active
TIMELINES = {
    "923001234567": [  # Ayesha Khan, Islamabad, Rs 750, Weekly Super Plus active
        (-90, "open", 200_00, "Sandbox opening balance"),
        (-88, "recharge", 1_000_00, "Recharge via JazzCash"),
        (-86, "pkg", "JZ-WK-SUPER-PLUS", None),
        (-71, "recharge", 500_00, "Easyload recharge (retailer)"),
        (-69, "pkg", "JZ-WK-SUPER-PLUS", None),
        (-55, "usage", 18_00, "Pay-as-you-go calls (no active bundle)"),
        (-46, "recharge", 1_000_00, "Recharge via JazzCash"),
        (-44, "pkg", "JZ-WK-SUPER-MAX", None),
        (-30, "pkg", "JZ-WK-WA-SMS", None),
        (-21, "recharge", 500_00, "Scratch card recharge"),
        (-17, "pkg", "JZ-WK-SUPER-PLUS", None),
        (-10, "usage", 6_00, "Pay-as-you-go mobile data"),
        (-6, "balance", None, "Recharge via JazzCash"),
        (-3, "active", "JZ-WK-SUPER-PLUS", None),
    ],
    "923011234567": [  # Usman Ali, Karachi, Rs 45 (low balance), no active package
        (-80, "open", 150_00, "Sandbox opening balance"),
        (-78, "pkg", "JZ-3DAY-MAX", None),
        (-60, "recharge", 100_00, "Easyload recharge (retailer)"),
        (-59, "pkg", "JZ-WK-WA-SMS", None),
        (-40, "recharge", 100_00, "Easyload recharge (retailer)"),
        (-39, "pkg", "JZ-3DAY-MAX", None),
        (-25, "usage", 23_00, "Pay-as-you-go calls (no active bundle)"),
        (-12, "balance", None, "Easyload recharge (retailer)"),
        (-11, "pkg", "JZ-3DAY-MAX", None),
        (-4, "usage", 19_00, "Pay-as-you-go mobile data"),
    ],
    "923021234567": [  # Fatima Noor, Sargodha, Rs 3,000, We5 Gupshup active
        (-89, "open", 500_00, "Sandbox opening balance"),
        (-88, "recharge", 2_000_00, "Recharge via JazzCash"),
        (-87, "pkg", "JZ-MN-WE5", None),
        (-60, "recharge", 1_000_00, "Bank app recharge"),
        (-58, "pkg", "JZ-WK-SARGODHA", None),
        (-50, "pkg", "JZ-WK-SARGODHA", None),
        (-34, "recharge", 2_000_00, "Recharge via JazzCash"),
        (-33, "pkg", "JZ-MN-WE5", None),
        (-15, "usage", 15_00, "Pay-as-you-go mobile data"),
        (-6, "balance", None, "Recharge via JazzCash"),
        (-3, "active", "JZ-MN-WE5", None),
    ],
}

USED_FRACTION_EXPIRED = (0.92, 0.67, 0.81, 0.55, 0.74)


def rs(paisa: int) -> str:
    return f"Rs {paisa / 100:,.0f}" if paisa % 100 == 0 else f"Rs {paisa / 100:,.2f}"


def _ts(now_dt, days_ago, hour=11, minute=0):
    return now_dt.replace(hour=hour, minute=minute, second=0, microsecond=0) + timedelta(days=days_ago)


def _notify(conn, user_id, type_, title, body, link, at, read=True):
    conn.execute("INSERT INTO notifications (user_id, type, title, body, link, dedupe_key, read_at, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                 (user_id, type_, title, body, link, f"demo:{uuid.uuid4().hex}", iso(at) if read else None, iso(at)))


def build_ledger(conn, i, user_id, acc_id, phone, target_balance, used_active, now_dt) -> None:
    events = TIMELINES[phone]
    pkgs = {code: one(conn, "SELECT * FROM packages WHERE code = ?", (code,)) for _, k, code, _ in events if k in ("pkg", "active")}
    # Size the balancing recharge so the ledger ends exactly at the documented demo balance.
    delta = 0
    for _, kind, value, _ in events:
        if kind in ("open", "recharge"):
            delta += value
        elif kind == "usage":
            delta -= value
        elif kind in ("pkg", "active"):
            delta -= pkgs[value]["price_paisa"]
    balancing = target_balance - delta
    assert balancing > 0, (phone, balancing)

    running = 0
    n_expired = 0
    for n, (days_ago, kind, value, desc) in enumerate(events):
        at = _ts(now_dt, days_ago, hour=9 + (n * 3) % 11, minute=(n * 17) % 60)
        ref = f"DEMO-{i}-{n:02d}"
        if kind in ("open", "recharge", "balance"):
            amount = balancing if kind == "balance" else value
            running += amount
            conn.execute("INSERT INTO transactions (reference, account_id, type, amount_paisa, balance_after_paisa, description, created_at) "
                         "VALUES (?, ?, 'recharge', ?, ?, ?, ?)", (ref, acc_id, amount, running, desc, iso(at)))
            if kind != "open":
                _notify(conn, user_id, "system", f"Recharge of {rs(amount)} received", f"{desc}. New balance {rs(running)}.", "/app/transactions", at)
        elif kind == "usage":
            running -= value
            conn.execute("INSERT INTO transactions (reference, account_id, type, amount_paisa, balance_after_paisa, description, created_at) "
                         "VALUES (?, ?, 'usage_charge', ?, ?, ?, ?)", (ref, acc_id, -value, running, desc, iso(at)))
        else:
            p = pkgs[value]
            running -= p["price_paisa"]
            assert running >= 0, (phone, ref, running)
            cur = conn.execute("INSERT INTO transactions (reference, account_id, type, amount_paisa, balance_after_paisa, description, package_id, created_at) "
                               "VALUES (?, ?, 'package_purchase', ?, ?, ?, ?, ?)",
                               (ref, acc_id, -p["price_paisa"], running, f"{p['name']} activation", p["id"], iso(at)))
            active = kind == "active"
            used = used_active if active else USED_FRACTION_EXPIRED[n_expired % len(USED_FRACTION_EXPIRED)]
            if not active:
                n_expired += 1
            expires = at + timedelta(days=p["validity_days"])
            conn.execute("INSERT INTO subscriptions (account_id, package_id, transaction_id, package_name, price_paisa, data_total_mb, data_used_mb, "
                         "onnet_total, onnet_used, offnet_total, offnet_used, sms_total, sms_used, activated_at, expires_at, status, expiry_notified) "
                         "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                         (acc_id, p["id"], cur.lastrowid, p["name"], p["price_paisa"], p["data_mb"], int(p["data_mb"] * used),
                          p["onnet_minutes"], int(p["onnet_minutes"] * used), p["offnet_minutes"], int(p["offnet_minutes"] * used),
                          p["sms"], int(p["sms"] * used * 0.3), iso(at), iso(expires), "active" if active else "expired", 0 if active else 1))
            _notify(conn, user_id, "activation", f"{p['name']} activated", f"{rs(p['price_paisa'])} deducted. Valid for {p['validity_days']} day(s).",
                    "/app/packages", at, read=not active)
            if not active:
                _notify(conn, user_id, "expiry", f"{p['name']} expired", "Your bundle validity ended. Ask the assistant for a new package.",
                        "/app/packages", expires)
        assert running >= 0, (phone, ref, running)
    assert running == target_balance, (phone, running, target_balance)
    conn.execute("UPDATE accounts SET balance_paisa = ? WHERE id = ?", (running, acc_id))


# --------------------------------------------------------------------------- conversations & complaints
def _conversation(conn, user_id, started, turns, *, channel="voice", language="en", summary="", intent=None, escalated=0,
                  resolved_by="ai", status="ended", mode="ai", feedback=None):
    cid = uuid.uuid4().hex
    t = started
    conn.execute("INSERT INTO conversations (id, user_id, channel, status, mode, language, context_json, summary, primary_intent, resolved_by, "
                 "escalated, started_at, ended_at, last_activity_at) VALUES (?, ?, ?, ?, ?, ?, '{}', ?, ?, ?, ?, ?, ?, ?)",
                 (cid, user_id, channel, status, mode, language, summary, intent, resolved_by, escalated, iso(started), None, iso(started)))
    for sender, text in turns:
        t += timedelta(seconds=9 if sender == "ai" else 14)
        conn.execute("INSERT INTO messages (conversation_id, sender, text, language, input_mode, created_at) VALUES (?, ?, ?, ?, ?, ?)",
                     (cid, sender, text, language, channel if sender == "customer" else None, iso(t)))
    end = t + timedelta(seconds=20)
    conn.execute("UPDATE conversations SET ended_at = ?, last_activity_at = ? WHERE id = ?",
                 (iso(end) if status == "ended" else None, iso(t), cid))
    if feedback:
        conn.execute("INSERT INTO feedback (user_id, conversation_id, rating, comment, created_at) VALUES (?, ?, ?, ?, ?)",
                     (user_id, cid, feedback, None, iso(end)))
    return cid, t


def _ticket(conn, *, customer_id, conversation_id, category, dept, priority, status, reason, summary, incident_key, created, agent_id=None,
            history=(), messages=(), resolution=None, feedback=None, handover=1, verification=None):
    import json

    dept_id = scalar(conn, "SELECT id FROM departments WHERE code = ?", (dept,))
    cur = conn.execute(
        "INSERT INTO tickets (reference, customer_id, conversation_id, category, department_id, priority, status, reason, summary, incident_key, "
        "verification_json, assigned_agent_id, handover, resolution_notes, created_at, updated_at, accepted_at, resolved_at, closed_at) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (f"tmp-{uuid.uuid4().hex}", customer_id, conversation_id, category, dept_id, priority, status, reason, summary, incident_key,
         json.dumps(verification) if verification else None, agent_id, handover, resolution, iso(created), iso(created), None, None, None))
    tid = cur.lastrowid
    ref = f"JZ-{created:%y%m%d}-{tid:04d}"
    conn.execute("UPDATE tickets SET reference = ? WHERE id = ?", (ref, tid))
    last = created
    prev = None
    for minutes, to_status, actor, note in history:
        last = created + timedelta(minutes=minutes)
        conn.execute("INSERT INTO ticket_status_history (ticket_id, from_status, to_status, actor_user_id, note, created_at) VALUES (?, ?, ?, ?, ?, ?)",
                     (tid, prev, to_status, actor, note, iso(last)))
        if to_status == "in_progress" and prev == "assigned":
            conn.execute("UPDATE tickets SET accepted_at = ? WHERE id = ?", (iso(last), tid))
        if to_status == "resolved":
            conn.execute("UPDATE tickets SET resolved_at = ? WHERE id = ?", (iso(last), tid))
        if to_status == "closed":
            conn.execute("UPDATE tickets SET closed_at = ? WHERE id = ?", (iso(last), tid))
        prev = to_status
    for minutes, sender, sender_id, text in messages:
        at = created + timedelta(minutes=minutes)
        conn.execute("INSERT INTO messages (conversation_id, sender, sender_user_id, text, input_mode, created_at) VALUES (?, ?, ?, ?, ?, ?)",
                     (conversation_id, sender, sender_id, text, "text" if sender == "customer" else None, iso(at)))
        last = max(last, at)
    conn.execute("UPDATE tickets SET updated_at = ? WHERE id = ?", (iso(last), tid))
    if feedback:
        conn.execute("INSERT INTO feedback (user_id, ticket_id, rating, comment, created_at) VALUES (?, ?, ?, ?, ?)",
                     (customer_id, tid, feedback[0], feedback[1], iso(last)))
    if agent_id:  # the handling agent has read the conversation up to its last message
        last_msg = scalar(conn, "SELECT COALESCE(MAX(id), 0) FROM messages WHERE conversation_id = ?", (conversation_id,))
        conn.execute("INSERT INTO ticket_reads (ticket_id, user_id, last_read_message_id) VALUES (?, ?, ?)", (tid, agent_id, last_msg))
    return tid, ref


def build_support_history(conn, customers: dict, agents: dict, now_dt) -> None:
    """customers / agents: phone -> user id."""
    ay, us, fa = customers["923001234567"], customers["923011234567"], customers["923021234567"]
    sana, ahmed, hina = agents["923000000011"], agents["923000000012"], agents["923000000013"]

    # ---- Ayesha: a recommendation + activation call, and a resolved billing complaint
    start = _ts(now_dt, -17, 20, 5)
    _conversation(conn, ay, start, [
        ("ai", "Assalam o Alaikum! I'm your Jazz support assistant. How can I help you today?"),
        ("customer", "Which weekly package gives the most data under 600 rupees?"),
        ("ai", "Within Rs 600 the best weekly option is Weekly Super Plus: 10 GB, 1,000 on-net minutes, 120 other-network minutes and 1,000 SMS for Rs 521, valid 7 days."),
        ("customer", "Activate Weekly Super Plus."),
        ("ai", "Weekly Super Plus costs Rs 521 and is valid for 7 days. To activate it, please tap Confirm on your screen, or say no to cancel."),
        ("customer", "Confirmed on screen"),
        ("ai", "Done. Weekly Super Plus is now active until next week. Rs 521 was deducted from your balance."),
        ("customer", "Thank you"),
        ("ai", "You're welcome. Have a good day!"),
    ], summary="4 customer turn(s) about package recommend, package activate. 1 package activation(s) committed.", intent="package_activate",
        feedback=5)

    start = _ts(now_dt, -29, 13, 40)
    cid, t = _conversation(conn, ay, start, [
        ("ai", "Assalam o Alaikum! I'm your Jazz support assistant. How can I help you today?"),
        ("customer", "I was charged 34 rupees yesterday that I did not approve. I want a refund."),
        ("ai", "I found a Rs 34 deduction on your account for the Weekly WhatsApp & SMS Bundle. Refund decisions are made by our billing team, so I've "
               "created a complaint for you and a billing agent will review it."),
    ], summary="1 customer turn(s) about billing dispute.", intent="billing_dispute", escalated=1, resolved_by="human")
    _, ref = _ticket(conn, customer_id=ay, conversation_id=cid, category="Billing & deductions", dept="billing", priority="high", status="closed",
                     reason="Customer disputes a deduction / requests a refund", summary="Customer disputes a Rs 34 deduction from yesterday.",
                     incident_key="billing:3400", created=t, agent_id=sana,
                     verification={"result": "matching_transaction", "claimed_amount_paisa": 3400},
                     history=[(0, "open", None, "Customer disputes a deduction / requests a refund"), (0, "waiting", None, "Placed in the department queue"),
                              (6, "assigned", sana, "Claimed by Sana Malik"), (7, "in_progress", sana, "Sana Malik accepted the ticket"),
                              (31, "resolved", sana, "The Rs 34 was the Weekly WhatsApp & SMS Bundle activated from the self-care portal. Explained to the customer; no refund due."),
                              (60 * 20, "closed", ay, "Closed by customer")],
                     messages=[(7, "system", None, "Sana from customer support has joined the chat."),
                               (8, "agent", sana, "Hi Ayesha, I'm Sana from billing. I'm checking the Rs 34 deduction now."),
                               (12, "agent", sana, "The Rs 34 was for the Weekly WhatsApp & SMS Bundle, activated from the self-care portal yesterday at 9:42 pm. Do you remember subscribing to it?"),
                               (16, "customer", ay, "Oh yes, I did that from the website. My mistake, thanks for checking."),
                               (18, "agent", sana, "No problem! The bundle stays active for 7 days. I'll mark this as resolved."),
                               (31, "system", None, "The agent has handed the conversation back to the AI assistant.")],
                     resolution="The Rs 34 was the Weekly WhatsApp & SMS Bundle activated from the self-care portal. Explained to the customer; no refund due.",
                     feedback=(4, "Quick answer"))
    conn.execute("UPDATE tickets SET resolution_notes = ? WHERE reference = ?",
                 ("The Rs 34 was the Weekly WhatsApp & SMS Bundle activated from the self-care portal. Explained to the customer; no refund due.", ref))
    _notify(conn, ay, "ticket", f"Complaint {ref} created", "We logged your billing & deductions issue. Track it under Complaints.",
            f"/app/complaints/{scalar(conn, 'SELECT id FROM tickets WHERE reference = ?', (ref,))}", t)
    _notify(conn, ay, "ticket", f"Complaint {ref}: Resolved", "The Rs 34 was the Weekly WhatsApp & SMS Bundle activated from the self-care portal.",
            f"/app/complaints/{scalar(conn, 'SELECT id FROM tickets WHERE reference = ?', (ref,))}", t + timedelta(minutes=31))

    # ---- Usman: balance check call, and an open network complaint waiting in the Technical queue
    _conversation(conn, us, _ts(now_dt, -24, 18, 12), [
        ("ai", "Assalam o Alaikum! Main aap ki Jazz support assistant hoon. Main aap ki kya madad kar sakti hoon?"),
        ("customer", "mera balance kitna hai"),
        ("ai", "Aap ka mojooda balance Rs 87 hai. Is waqt koi active package nahi hai."),
        ("customer", "shukriya"),
        ("ai", "Koi baat nahi! Allah Hafiz."),
    ], language="roman_ur", summary="2 customer turn(s) about balance inquiry.", intent="balance_inquiry", feedback=4)

    start = _ts(now_dt, -1, 21, 30)
    cid, t = _conversation(conn, us, start, [
        ("ai", "Assalam o Alaikum! Main aap ki Jazz support assistant hoon. Main aap ki kya madad kar sakti hoon?"),
        ("customer", "Karachi mein do din se mera internet nahi chal raha"),
        ("ai", "Karachi ke kuch ilaqon mein mobile internet ki service mein masla chal raha hai. Meherbani karke mobile data band karke dobara on karein."),
        ("customer", "kar liya, phir bhi nahi chal raha"),
        ("ai", "Phone ko ek dafa restart kar ke dekhein aur yaqeeni banayein ke Airplane mode band hai."),
        ("customer", "restart bhi kiya, ab bhi internet nahi hai"),
        ("ai", "Maazrat, masla hal nahi hua. Main ne aap ke liye shikayat darj kar di hai aur hamari technical team aap se rabta karegi."),
    ], language="roman_ur", summary="3 customer turn(s) about network troubleshooting.", intent="network_issue", escalated=1, resolved_by=None,
        mode="handover_pending")
    tid, ref = _ticket(conn, customer_id=us, conversation_id=cid, category="Network & connectivity", dept="technical", priority="medium",
                       status="waiting", reason="Network issue unresolved after 2 troubleshooting attempts",
                       summary="Mobile internet not working for 2 days in Karachi; data toggle and restart did not help. Area has an active outage.",
                       incident_key="network:karachi", created=t,
                       history=[(0, "open", None, "Network issue unresolved after 2 troubleshooting attempts"), (0, "waiting", None, "Placed in the department queue")])
    _notify(conn, us, "ticket", f"Complaint {ref} created", "We logged your network & connectivity issue. Track it under Complaints.",
            f"/app/complaints/{tid}", t, read=False)
    _notify(conn, us, "outage", "Service issue in Karachi", "Mobile internet is degraded in parts of Karachi. Our engineers are working on it.",
            "/app", _ts(now_dt, -2, 8, 0), read=False)
    _notify(conn, us, "system", "Low balance", "Your balance is Rs 45. Recharge to keep using calls, SMS and internet.", "/app/transactions",
            _ts(now_dt, -1, 9, 0), read=False)

    # ---- Fatima: Urdu activation call, and a critical SIM complaint where the agent is waiting for her reply
    _conversation(conn, fa, _ts(now_dt, -33, 10, 20), [
        ("ai", "السلام علیکم! میں آپ کی جاز سپورٹ اسسٹنٹ ہوں۔ میں آپ کی کیا مدد کر سکتی ہوں؟"),
        ("customer", "مجھے وی فائیو گپ شپ پیکج دوبارہ لگانا ہے"),
        ("ai", "We5 Gupshup کی قیمت Rs 1,738 ہے اور یہ 30 دن کے لیے ہے۔ فعال کرنے کے لیے اسکرین پر تصدیق کا بٹن دبائیں، یا منسوخ کرنے کے لیے نہیں کہیں۔"),
        ("customer", "Confirmed on screen"),
        ("ai", "We5 Gupshup فعال ہو گیا ہے۔ آپ کے بیلنس سے Rs 1,738 کاٹ لیے گئے ہیں۔"),
    ], language="ur", summary="2 customer turn(s) about package activate. 1 package activation(s) committed.", intent="package_activate", feedback=5)

    start = _ts(now_dt, 0, 1, 0) - timedelta(hours=5)
    cid, t = _conversation(conn, fa, start, [
        ("ai", "السلام علیکم! میں آپ کی جاز سپورٹ اسسٹنٹ ہوں۔ میں آپ کی کیا مدد کر سکتی ہوں؟"),
        ("customer", "میری سم گم ہو گئی ہے، کوئی اسے غلط استعمال نہ کرے"),
        ("ai", "یہ ایک سنگین معاملہ ہے۔ میں آپ کو فوراً ہماری سیکیورٹی ٹیم سے ملا رہی ہوں۔ براہ کرم اپنا پن یا پاس ورڈ کسی کو نہ بتائیں۔"),
    ], language="ur", summary="1 customer turn(s) about sim security.", intent="sim_security", escalated=1, resolved_by=None, status="ended", mode="human")
    tid, ref = _ticket(conn, customer_id=fa, conversation_id=cid, category="SIM & security", dept="sim_security", priority="critical",
                       status="awaiting_customer", reason="Suspected SIM theft, fraud or account compromise",
                       summary="Customer reports a lost SIM and wants to prevent misuse.", incident_key="sim_security", created=t, agent_id=hina,
                       history=[(0, "open", None, "Suspected SIM theft, fraud or account compromise"), (0, "waiting", None, "Placed in the department queue"),
                                (2, "assigned", None, "Automatically assigned to Hina Shah"), (4, "in_progress", hina, "Hina Shah accepted the ticket"),
                                (12, "awaiting_customer", hina, "Waiting for customer reply")],
                       messages=[(4, "system", None, "Hina from customer support has joined the chat."),
                                 (5, "agent", hina, "السلام علیکم فاطمہ جی، میں ہنا ہوں۔ میں نے آپ کی سم پر عارضی بلاک لگا دیا ہے تاکہ کوئی اسے استعمال نہ کر سکے۔"),
                                 (8, "customer", fa, "شکریہ۔ اب نئی سم کیسے ملے گی؟"),
                                 (12, "agent", hina, "اپنا اصل شناختی کارڈ لے کر قریبی جاز فرنچائز جائیں، بائیومیٹرک تصدیق کے بعد اسی نمبر پر نئی سم مل جائے گی۔ کیا آپ کو قریبی فرنچائز کا پتہ چاہیے؟")])
    _notify(conn, fa, "ticket", f"Complaint {ref} created", "We logged your SIM & security issue. Track it under Complaints.", f"/app/complaints/{tid}", t)
    _notify(conn, fa, "ticket", f"Agent assigned to complaint {ref}", "Hina Shah from SIM & Security is handling your complaint.", f"/app/complaints/{tid}",
            t + timedelta(minutes=2))
    _notify(conn, fa, "ticket", f"New reply on complaint {ref}", "Hina from customer support: اپنا اصل شناختی کارڈ لے کر قریبی جاز فرنچائز جائیں…",
            f"/app/complaints/{tid}", t + timedelta(minutes=12), read=False)
    # Fatima has read the first reply but not the latest one.
    first_reply = scalar(conn, "SELECT MIN(id) FROM messages WHERE conversation_id = ? AND sender = 'agent'", (cid,))
    conn.execute("INSERT INTO ticket_reads (ticket_id, user_id, last_read_message_id) VALUES (?, ?, ?)", (tid, fa, first_reply))
