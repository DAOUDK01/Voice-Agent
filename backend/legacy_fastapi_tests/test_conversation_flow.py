"""Modules 1-4 end-to-end: sessions (UC-01), query->answer (UC-02), decision engine & escalation (UC-03)."""
from conftest import say


def test_start_session_returns_greeting(client):
    r = client.post("/api/sessions", json={"channel": "voice"})
    assert r.status_code == 201
    body = r.json()
    assert body["session"]["status"] == "active"
    assert "Ava" in body["greeting"]


def test_public_config_reports_browser_fallbacks(client):
    cfg = client.get("/api/public/config").json()
    assert cfg["server_stt"] is False and cfg["stt_provider"] == "browser"
    assert cfg["voice"]["server_tts"] is False
    assert cfg["company_name"] == "NovaMart"


def test_kb_answer_with_metadata_and_timestamps(client, session_id):
    r = say(client, session_id, "How can I track my order?")
    assert r["action"] == "answer" and r["source"] == "kb"
    assert "My Orders" in r["reply"]
    assert r["intent"] == "order_status" and r["confidence"] > 0.3
    assert r["kb_entry_id"] and r["matches"]
    assert r["response_ms"] >= 0
    msgs = client.get(f"/api/sessions/{session_id}").json()["messages"]
    user = [m for m in msgs if m["role"] == "user"][0]
    assert user["created_at"] and user["intent"] == "order_status"  # FR-STT-05
    assert user["input_mode"] == "voice"


def test_smalltalk(client, session_id):
    assert say(client, session_id, "Hello")["source"] == "smalltalk"
    assert "welcome" in say(client, session_id, "thanks")["reply"].lower()
    bye = say(client, session_id, "bye")
    assert bye["action"] == "end"


def test_unclear_speech_asks_to_repeat(client, session_id):
    r = say(client, session_id, "")
    assert r["action"] == "clarify" and "repeat" in r["reply"].lower()


def test_follow_up_uses_context(client, session_id):
    say(client, session_id, "What is your return policy?")
    r = say(client, session_id, "how long does that take for the money?")
    assert r["action"] == "answer"
    assert "refund" in r["reply"].lower() or "business days" in r["reply"].lower()


def test_low_confidence_offers_escalation_then_customer_accepts(client, session_id):
    r = say(client, session_id, "Do you sell tickets for the cinema in Lahore?")
    assert r["action"] == "offer_escalation" and r["source"] == "fallback"
    r = say(client, session_id, "yes please")
    assert r["action"] == "escalated" and r["ticket"]["reference"].startswith("TKT-")
    assert r["ticket"]["reference"] in r["reply"]  # FR-ESC-05 customer notified
    ticket = r["ticket"]
    assert "cinema" in ticket["transcript"]  # FR-ESC-02 transcript attached
    assert ticket["status"] == "open"


def test_low_confidence_customer_declines(client, session_id):
    say(client, session_id, "Do you sell tickets for the cinema in Lahore?")
    r = say(client, session_id, "no")
    assert r["action"] == "answer" and "rephras" in r["reply"].lower()
    s = client.get(f"/api/sessions/{session_id}").json()
    assert s["ticket"] is None and s["session"]["pending_escalation"] == 0


def test_repeated_failures_escalate(client, session_id):
    say(client, session_id, "Do you sell tickets for the cinema in Lahore?")
    r = say(client, session_id, "What is the weather on Mars today?")
    assert r["action"] == "escalated" and "attempts" in r["escalation_reason"]


def test_sensitive_topic_escalates_urgent(client, session_id):
    r = say(client, session_id, "Someone used my stolen card on your website, this is fraud")
    assert r["action"] == "escalated"
    assert r["ticket"]["priority"] == "urgent"
    assert "Sensitive" in r["escalation_reason"]


def test_legal_threat_escalates(client, session_id):
    r = say(client, session_id, "I am going to contact my lawyer about this refund")
    assert r["action"] == "escalated" and r["ticket"]["priority"] in ("high", "urgent")


def test_human_request_escalates(client, session_id):
    r = say(client, session_id, "Can I speak to a human agent please")
    assert r["action"] == "escalated" and r["escalation_reason"] == "Customer requested a human agent"


def test_angry_customer_gets_answer_and_ticket(client, session_id):
    r = say(client, session_id, "This is ridiculous! My order is late again, worst service ever!!")
    assert r["action"] == "escalated"
    assert r["sentiment_label"] == "angry" and r["ticket"]["priority"] == "high"
    assert "sorry" in r["reply"].lower()


def test_no_duplicate_tickets_per_session(client, session_id):
    first = say(client, session_id, "I want to talk to a manager")
    second = say(client, session_id, "this is fraud")
    assert second["ticket"]["id"] == first["ticket"]["id"]
    assert "already escalated" in second["reply"]


def test_end_session_summary_and_resolution(client, session_id):
    say(client, session_id, "How do I reset my password?")
    r = client.post(f"/api/sessions/{session_id}/end")
    s = r.json()["session"]
    assert s["status"] == "ended" and s["ended_at"] and s["resolved"] == 1
    assert "resolved by AI" in s["summary"] and s["primary_intent"] == "account"
    # ended sessions reject further queries
    assert client.post(f"/api/sessions/{session_id}/message", json={"text": "hi"}).status_code == 409


def test_escalated_session_status_and_ticket_transcript_refresh(client, session_id):
    say(client, session_id, "connect me to a real person")
    say(client, session_id, "My order number is 5521")
    s = client.post(f"/api/sessions/{session_id}/end").json()
    assert s["session"]["status"] == "escalated" and s["session"]["resolved"] == 0
    assert "5521" in s["ticket"]["transcript"]


def test_feedback(client, session_id):
    say(client, session_id, "How do I reset my password?")
    client.post(f"/api/sessions/{session_id}/end")
    r = client.post(f"/api/sessions/{session_id}/feedback", json={"resolved": False})
    assert r.json()["session"]["feedback"] == "not_resolved" and r.json()["session"]["resolved"] == 0


def test_unknown_session_404(client):
    assert client.post("/api/sessions/nope/message", json={"text": "hi"}).status_code == 404


def test_ticket_category_comes_from_conversation_topic(client, session_id):
    """Regression (found in browser): an angry message with no clear topic took the category of a weak KB match."""
    say(client, session_id, "how long does delivery take?")
    r = say(client, session_id, "This is ridiculous! It's late again, worst service ever!!")
    assert r["action"] == "escalated" and r["ticket"]["category"] == "Orders & Shipping"


def test_escalation_confirmation_not_counted_as_query_category(client, session_id, admin_headers):
    say(client, session_id, "Do you sell tickets for the cinema in Lahore?")
    say(client, session_id, "yes")
    cats = {c["name"] for c in client.get("/api/admin/analytics", headers=admin_headers).json()["categories"]}
    assert "Escalation" not in cats
