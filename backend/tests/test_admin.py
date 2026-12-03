"""Module 6 (Admin dashboard): auth, conversations, tickets, analytics, settings (UC-05, UC-06, FR-ADM, FR-ESC)."""
from app.seed import seed_demo_conversations
from conftest import say


def test_login(client):
    assert client.post("/api/auth/login", json={"username": "admin", "password": "wrong"}).status_code == 401
    r = client.post("/api/auth/login", json={"username": "admin", "password": "admin123"})
    assert r.status_code == 200 and r.json()["token"]
    me = client.get("/api/auth/me", headers={"Authorization": f"Bearer {r.json()['token']}"})
    assert me.json()["user"]["username"] == "admin"


def test_all_admin_routes_protected(client):
    for path in ("/api/admin/dashboard", "/api/admin/analytics", "/api/admin/tickets", "/api/admin/conversations",
                 "/api/admin/settings"):
        assert client.get(path).status_code == 401, path


def test_analytics_empty_state(client, admin_headers):
    a = client.get("/api/admin/analytics", headers=admin_headers).json()
    assert a["has_data"] is False and a["totals"]["total_calls"] == 0
    assert len(a["trend"]) == 7


def test_analytics_after_conversations(client, admin_headers):
    s1 = client.post("/api/sessions", json={}).json()["session"]["id"]
    say(client, s1, "How do I reset my password?")
    client.post(f"/api/sessions/{s1}/end")
    s2 = client.post("/api/sessions", json={}).json()["session"]["id"]
    say(client, s2, "I want a human agent")
    client.post(f"/api/sessions/{s2}/end")
    s3 = client.post("/api/sessions", json={}).json()["session"]["id"]
    say(client, s3, "Do you repair bicycles? I am test@x.com")

    a = client.get("/api/admin/analytics", params={"days": 30}, headers=admin_headers).json()
    t = a["totals"]
    assert t["total_calls"] == 3 and t["ai_resolved"] == 1 and t["escalated"] == 1 and t["active_calls"] == 1
    assert t["resolution_rate"] == 33.3 and t["avg_response_ms"] is not None
    assert t["open_tickets"] == 1
    assert len(a["trend"]) == 30 and a["trend"][-1]["calls"] == 3
    assert any(c["name"] == "Account & Security" for c in a["categories"])
    assert {s["source"] for s in a["sources"]} >= {"kb", "escalation", "fallback"}
    unanswered = a["top_unanswered"][0]["query"]
    assert "bicycles" in unanswered and "test@x.com" not in unanswered  # BR-5 redaction


def test_dashboard_payload(client, admin_headers, conn):
    seed_demo_conversations(conn, days=6, per_day=(4, 6))
    d = client.get("/api/admin/dashboard", headers=admin_headers).json()
    assert d["has_data"] and d["recent_calls"] and d["recent_tickets"]
    assert d["system"]["llm"] == "local composer" and d["system"]["vector_index"]["entries_indexed"] > 0


def test_conversation_logs_filter_and_detail(client, admin_headers):
    sid = client.post("/api/sessions", json={}).json()["session"]["id"]
    say(client, sid, "How much does shipping cost?")
    client.post(f"/api/sessions/{sid}/end")
    lst = client.get("/api/admin/conversations", params={"search": "shipping cost"}, headers=admin_headers).json()["sessions"]
    assert [s["id"] for s in lst] == [sid]
    assert lst[0]["user_messages"] == 1 and lst[0]["first_query"] == "How much does shipping cost?"
    assert client.get("/api/admin/conversations", params={"status": "resolved"}, headers=admin_headers).json()["sessions"]
    assert client.get("/api/admin/conversations", params={"status": "escalated"}, headers=admin_headers).json()["sessions"] == []
    detail = client.get(f"/api/admin/conversations/{sid}", headers=admin_headers).json()
    assert len(detail["messages"]) == 3  # greeting + question + answer


def test_ticket_workflow(client, admin_headers):
    sid = client.post("/api/sessions", json={}).json()["session"]["id"]
    t = say(client, sid, "I need to speak to a manager")["ticket"]
    lst = client.get("/api/admin/tickets", headers=admin_headers).json()
    assert lst["tickets"][0]["id"] == t["id"] and lst["counts"]["open"] == 1

    r = client.patch(f"/api/admin/tickets/{t['id']}", json={"assigned_to": "Sara Khan"}, headers=admin_headers)
    assert r.json()["status"] == "assigned" and r.json()["assigned_to"] == "Sara Khan"
    for status in ("in_review", "pending", "resolved"):
        r = client.patch(f"/api/admin/tickets/{t['id']}", json={"status": status}, headers=admin_headers)
        assert r.json()["status"] == status
    assert r.json()["resolved_at"]
    r = client.patch(f"/api/admin/tickets/{t['id']}", json={"priority": "urgent", "notes": "Called back"}, headers=admin_headers)
    assert r.json()["priority"] == "urgent" and r.json()["notes"] == "Called back"
    assert client.patch(f"/api/admin/tickets/{t['id']}", json={"status": "closed"}, headers=admin_headers).status_code == 422
    assert client.get("/api/admin/tickets", params={"status": "resolved"}, headers=admin_headers).json()["tickets"]
    assert client.get("/api/admin/tickets", params={"search": t["reference"]}, headers=admin_headers).json()["tickets"]


def test_settings_validation_and_br6(client, admin_headers):
    s = client.get("/api/admin/settings", headers=admin_headers).json()
    assert s["escalation"]["enabled"] is True

    bad = {**s, "escalation": {**s["escalation"], "enabled": False}}
    r = client.put("/api/admin/settings", json=bad, headers=admin_headers)
    assert r.status_code == 422 and "BR-6" in r.json()["detail"]

    assert client.put("/api/admin/settings", json={**s, "tone": "rude"}, headers=admin_headers).status_code == 422
    assert client.put("/api/admin/settings", json={**s, "assistant_name": " "}, headers=admin_headers).status_code == 422
    bad_thr = {**s, "escalation": {**s["escalation"], "confidence_threshold": 2}}
    assert client.put("/api/admin/settings", json=bad_thr, headers=admin_headers).status_code == 422

    good = {**s, "assistant_name": "Max", "company_name": "Acme", "greeting": "Hi, I'm Max from Acme!", "tone": "friendly"}
    r = client.put("/api/admin/settings", json=good, headers=admin_headers)
    assert r.status_code == 200 and r.json()["assistant_name"] == "Max"
    # applied to future sessions
    assert client.post("/api/sessions", json={}).json()["greeting"] == "Hi, I'm Max from Acme!"
    assert client.get("/api/public/config").json()["company_name"] == "Acme"


def test_custom_sensitive_keyword_applies(client, admin_headers):
    s = client.get("/api/admin/settings", headers=admin_headers).json()
    s["escalation"]["sensitive_keywords"].append("medical")
    client.put("/api/admin/settings", json=s, headers=admin_headers)
    sid = client.post("/api/sessions", json={}).json()["session"]["id"]
    assert say(client, sid, "I have a medical question about the product")["action"] == "escalated"


def test_preview_does_not_log(client, admin_headers, conn):
    s = client.get("/api/admin/settings", headers=admin_headers).json()
    r = client.post("/api/admin/settings/preview", json={"settings": s, "query": "I want to sue you"}, headers=admin_headers)
    assert r.status_code == 200 and r.json()["action"] == "escalated" and r.json()["ticket"]["reference"] == "TKT-PREVIEW"
    assert conn.execute("SELECT COUNT(*) FROM tickets").fetchone()[0] == 0
    assert conn.execute("SELECT COUNT(*) FROM messages").fetchone()[0] == 0


def test_assigning_agent_with_unchanged_status_moves_to_assigned(client, admin_headers):
    """Regression: the UI sends the full form (status='open' + assigned_to) in one PATCH."""
    sid = client.post("/api/sessions", json={}).json()["session"]["id"]
    t = say(client, sid, "let me speak to a human")["ticket"]
    r = client.patch(f"/api/admin/tickets/{t['id']}", json={"status": "open", "assigned_to": "Ali Raza", "priority": t["priority"], "notes": ""}, headers=admin_headers)
    assert r.json()["status"] == "assigned"
    # an explicit different status choice wins
    t2 = say(client, client.post("/api/sessions", json={}).json()["session"]["id"], "I want a manager")["ticket"]
    r = client.patch(f"/api/admin/tickets/{t2['id']}", json={"status": "in_review", "assigned_to": "Ali Raza"}, headers=admin_headers)
    assert r.json()["status"] == "in_review"


def test_demo_login_hint_only_with_default_credentials(client, monkeypatch):
    from app.config import config
    assert client.get("/api/public/config").json()["demo_login"] == {"username": "admin", "password": "admin123"}
    monkeypatch.setattr(config, "ADMIN_PASSWORD", "S3cure-pass!")
    assert client.get("/api/public/config").json()["demo_login"] is None


def test_admin_password_synced_from_env_on_startup(client, conn, monkeypatch):
    """Changing ADMIN_PASSWORD in backend/.env takes effect on the next start (no stale password)."""
    from app.auth import ensure_default_admin
    from app.config import config
    monkeypatch.setattr(config, "ADMIN_PASSWORD", "N3w-password")
    ensure_default_admin(conn)
    assert client.post("/api/auth/login", json={"username": "admin", "password": "admin123"}).status_code == 401
    assert client.post("/api/auth/login", json={"username": "admin", "password": "N3w-password"}).status_code == 200
