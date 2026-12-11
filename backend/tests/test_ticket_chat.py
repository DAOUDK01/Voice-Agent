"""Customer <-> support agent ticket conversation, end to end through the API."""
from tests.conftest import Session


def test_agent_and_customer_exchange_replies(app, new_customer):
    s = new_customer()
    tk = s.post("/api/customer/tickets", {"category": "technical", "description": "Internet not working since morning"}).json["ticket"]
    ag = Session(app, "03000000012", "Agent@2026")
    ag.put("/api/agent/availability", {"availability": "online"})
    try:
        t = ag.get(f"/api/agent/tickets/{tk['id']}").json
        if t.get("assigned_agent_id") is None:
            assert ag.post(f"/api/agent/tickets/{tk['id']}/claim").status_code == 200
        # No separate "accept" step: the agent's first reply accepts the ticket and connects them.
        r = ag.post(f"/api/agent/tickets/{tk['id']}/messages", {"text": "Hello, please restart your phone.", "client_msg_id": "agentmsg0001"})
        assert r.status_code == 201, r.json
        assert ag.get(f"/api/agent/tickets/{tk['id']}").json["status"] == "in_progress"
        lst = s.get("/api/customer/tickets").json["items"]
        assert next(i for i in lst if i["id"] == tk["id"])["unread"] == 1
        notes = s.get("/api/customer/notifications").json["items"]
        assert any("New reply" in n["title"] and "restart your phone" in n["body"] for n in notes)
        view = s.get(f"/api/customer/tickets/{tk['id']}").json
        texts = [(m["sender"], m["text"]) for m in view["messages"]]
        assert ("agent", "Hello, please restart your phone.") in texts, texts
        assert next(i for i in s.get("/api/customer/tickets").json["items"] if i["id"] == tk["id"])["unread"] == 0  # read on open
        r = s.post(f"/api/customer/tickets/{tk['id']}/messages", {"text": "Done, still not working", "client_msg_id": "custmsg00001"})
        assert r.status_code == 201, r.json
        staff = ag.get(f"/api/agent/tickets/{tk['id']}").json
        assert ("customer", "Done, still not working") in [(m["sender"], m["text"]) for m in staff["messages"]]
        mine = ag.get("/api/agent/tickets?scope=mine").json["items"]
        assert any(i["id"] == tk["id"] and i["unread"] >= 1 for i in mine)
    finally:
        ag.put("/api/agent/availability", {"availability": "offline"})


def test_customer_notified_when_agent_assigned(app, new_customer):
    s = new_customer()
    tk = s.post("/api/customer/tickets", {"category": "billing", "description": "Please check a deduction from last week"}).json["ticket"]
    ag = Session(app, "03000000011", "Agent@2026")
    if ag.get(f"/api/agent/tickets/{tk['id']}").json.get("assigned_agent_id") is None:
        assert ag.post(f"/api/agent/tickets/{tk['id']}/claim").status_code == 200
    notes = s.get("/api/customer/notifications").json["items"]
    hit = [n for n in notes if n["title"] == f"Agent assigned to complaint {tk['reference']}"]
    assert hit and "Sana Malik" in hit[0]["body"] and tk["reference"] in hit[0]["body"] and hit[0]["link"] == f"/app/complaints/{tk['id']}"


def test_repeat_complaint_details_reach_the_open_ticket(new_customer):
    s = new_customer()
    a = s.post("/api/customer/tickets", {"category": "technical", "description": "Internet is very slow at home"}).json
    b = s.post("/api/customer/tickets", {"category": "technical", "description": "Now calls are also dropping"}).json
    assert b["reused"] and b["ticket"]["id"] == a["ticket"]["id"]
    texts = [m["text"] for m in s.get(f"/api/customer/tickets/{a['ticket']['id']}").json["messages"]]
    assert "Now calls are also dropping" in texts


def test_demo_accounts_have_consistent_history(db):
    for phone, balance in (("923001234567", 75_000), ("923011234567", 4_500), ("923021234567", 300_000)):
        acc_id, bal = db.execute("SELECT a.id, a.balance_paisa FROM accounts a JOIN users u ON u.id = a.user_id WHERE u.phone = ?", (phone,)).fetchone()
        rows = db.execute("SELECT amount_paisa, balance_after_paisa FROM transactions WHERE account_id = ? ORDER BY id", (acc_id,)).fetchall()
        assert len(rows) >= 9
        running = 0
        for amount, after in rows:
            running += amount
            assert after == running >= 0  # ledger replays exactly, never negative
        assert running == bal == balance
        assert db.execute("SELECT COUNT(*) FROM subscriptions WHERE account_id = ? AND status = 'expired'", (acc_id,)).fetchone()[0] >= 3
        uid = db.execute("SELECT id FROM users WHERE phone = ?", (phone,)).fetchone()[0]
        assert db.execute("SELECT COUNT(*) FROM conversations WHERE user_id = ?", (uid,)).fetchone()[0] >= 2
        assert db.execute("SELECT COUNT(*) FROM tickets WHERE customer_id = ?", (uid,)).fetchone()[0] >= 1
