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
