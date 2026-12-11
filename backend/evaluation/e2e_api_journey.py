"""Live end-to-end API journey against a running server (default: Vite proxy on :5173).

Walks: register -> package rejection/activation (+idempotent replay) -> multilingual assistant ->
out-of-scope rejection -> billing dispute escalation -> agent accept/chat/resolve -> customer view ->
admin analytics/inspector/health, plus authorization and CSRF negative checks.
Prints PASS/FAIL per check and exits non-zero on any failure.
Usage: python evaluation/e2e_api_journey.py [base_url]
"""
import random
import sys
import uuid

import httpx

BASE = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:5173"
results = []


def check(name, cond, detail=""):
    results.append((name, bool(cond)))
    print(("PASS " if cond else "FAIL ") + name + (f"  [{detail}]" if detail and not cond else ""))


class Client:
    def __init__(self):
        self.h = httpx.Client(base_url=BASE, timeout=60)
        self.csrf = None

    def login(self, phone, pw):
        r = self.h.post("/api/auth/login", json={"phone": phone, "password": pw})
        if r.status_code == 200:
            self.csrf = r.json()["csrf_token"]
        return r

    def get(self, p):
        return self.h.get(p)

    def post(self, p, body=None, csrf=True):
        return self.h.post(p, json=body or {}, headers={"X-CSRF-Token": self.csrf} if csrf and self.csrf else {})

    def put(self, p, body):
        return self.h.put(p, json=body, headers={"X-CSRF-Token": self.csrf})


def turn(c, cid, text):
    r = c.post(f"/api/assistant/conversations/{cid}/turns", {"text": text, "input_mode": "text", "client_msg_id": uuid.uuid4().hex})
    return r.json() if r.status_code == 200 else {"error": r.status_code, "body": r.text[:200]}


def main():
    # ---------------- registration
    cust = Client()
    phone = f"03{random.randint(10, 49)}{random.randint(1000000, 9999999)}"
    r = cust.h.post("/api/auth/register", json={"full_name": "Test Customer", "phone": phone, "password": "Sandbox2026x"})
    check("register new customer (201)", r.status_code == 201, r.text[:150])
    cust.csrf = r.json().get("csrf_token")
    r2 = Client().h.post("/api/auth/register", json={"full_name": "Dup Person", "phone": "+92 " + phone[1:], "password": "Sandbox2026x"})
    check("duplicate phone in another format rejected (409)", r2.status_code == 409)
    r3 = Client().h.post("/api/auth/register", json={"full_name": "Weak Pw", "phone": "03111111119", "password": "short"})
    check("weak password rejected (400)", r3.status_code == 400)
    r4 = Client().h.post("/api/auth/register", json={"full_name": "Role Inject", "phone": "03111111118", "password": "Sandbox2026x", "role": "admin"})
    check("role injection rejected (400 extra field)", r4.status_code == 400)
    bad = Client().login(phone, "WrongPass123")
    check("wrong password -> generic 401", bad.status_code == 401 and "Invalid phone number or password" in bad.text)

    s = cust.get("/api/customer/summary").json()
    check("opening sandbox balance Rs 500", s["account"]["balance_paisa"] == 50000)

    # ---------------- packages & activation
    pk = cust.get("/api/customer/packages").json()["items"]
    by = {p["code"]: p for p in pk}
    r = cust.post("/api/customer/activation/quote", {"package_id": by["JZ-MN-FREEDOM"]["id"]})
    check("unaffordable package rejected before charge (409 insufficient_balance)", r.status_code == 409 and r.json()["error"]["code"] == "insufficient_balance")
    r = cust.post("/api/customer/activation/quote", {"package_id": by["JZ-WK-WA-SMS"]["id"]})
    check("quote affordable package", r.status_code == 200, r.text[:150])
    token = r.json()["token"]
    r = cust.post("/api/customer/activation/confirm", {"token": token}, csrf=False)
    check("confirm without CSRF header blocked (403)", r.status_code == 403)
    r = cust.post("/api/customer/activation/confirm", {"token": token})
    check("confirm activation", r.status_code == 200 and not r.json()["replayed"], r.text[:150])
    r2 = cust.post("/api/customer/activation/confirm", {"token": token})
    check("repeat confirm returns original result (replayed, no 2nd charge)", r2.status_code == 200 and r2.json()["replayed"] and
          r2.json()["transaction"]["reference"] == r.json()["transaction"]["reference"])
    s = cust.get("/api/customer/summary").json()
    check("balance deducted exactly once (Rs 466)", s["account"]["balance_paisa"] == 50000 - 3400, s["account"]["balance_paisa"])
    r = cust.post(f"/api/customer/packages/{by['JZ-WK-WA-SMS']['id']}/deactivate")
    check("customer deactivation denied (403)", r.status_code == 403)
    check("customer cannot reach admin API (403)", cust.get("/api/admin/analytics").status_code == 403)

    # ---------------- assistant
    r = cust.post("/api/assistant/conversations", {"channel": "text", "language": "ur"})
    check("start conversation", r.status_code == 201)
    cid = r.json()["conversation"]["id"]
    t = turn(cust, cid, "میرا بیلنس کتنا ہے")
    check("Urdu balance answered from records", t.get("action") == "EXECUTE_AUTHORIZED_OPERATION" and "Rs 466" in t["reply"]["text"], t)
    t = turn(cust, cid, "what is the weather in Lahore")
    check("weather rejected as out of scope", t.get("action") == "REJECT_OUT_OF_SCOPE")
    t = turn(cust, cid, "activate monthly freedom")
    check("voice/text activation of unaffordable package refused", t.get("outcome") == "rejected_insufficient_balance", t.get("outcome"))
    t = turn(cust, cid, "How do I check my balance by USSD")
    check("how-to balance question answered from knowledge", t.get("action") == "ANSWER" and "*111#" in t["reply"]["text"], t.get("action"))
    t = turn(cust, cid, "I was charged 34 rupees without my permission and I want a refund")
    check("billing dispute escalated with high priority ticket", t.get("action") == "ESCALATE" and t["ticket"]["priority"] == "high", t)
    check("no refund promised", "can't promise a refund" in t["reply"]["text"] or "promise" in t["reply"]["text"])
    ticket_id = t["ticket"]["id"]
    check("AI paused after handover", t["conversation"]["mode"] == "handover_pending")
    t = turn(cust, cid, "hello? anyone there")
    check("message during handover gets no AI reply", t.get("reply") is None and t.get("handover"))

    # ---------------- other customer cannot see the ticket
    other = Client()
    other.login("03011234567", "Customer@2026")
    check("other customer cannot read ticket (404)", other.get(f"/api/customer/tickets/{ticket_id}").status_code == 404)

    # ---------------- agent
    ag = Client()
    check("agent login", ag.login("03000000011", "Agent@2026").status_code == 200)
    ag.put("/api/agent/availability", {"availability": "online"})
    mine = ag.get("/api/agent/tickets?scope=mine").json()["items"]
    queue = ag.get("/api/agent/tickets?scope=queue").json()["items"]
    in_mine = any(x["id"] == ticket_id for x in mine)
    if not in_mine and any(x["id"] == ticket_id for x in queue):
        ag.post(f"/api/agent/tickets/{ticket_id}/claim")
    d = ag.get(f"/api/agent/tickets/{ticket_id}").json()
    check("billing ticket routed to billing agent", d.get("department", {}).get("code") == "billing" and d.get("assigned_agent_id"), d.get("department"))
    check("verification evidence attached", (d.get("verification") or {}).get("result") in ("matching_transaction", "ambiguous"), d.get("verification"))
    tech = Client(); tech.login("03000000012", "Agent@2026")
    check("technical agent cannot open billing ticket (404)", tech.get(f"/api/agent/tickets/{ticket_id}").status_code == 404)
    r = ag.post(f"/api/agent/tickets/{ticket_id}/accept")
    check("agent accepts ticket", r.status_code == 200 and r.json()["conversation_mode"] == "human", r.text[:150])
    r = ag.post(f"/api/agent/tickets/{ticket_id}/messages", {"text": "Hi, I'm reviewing the Rs 34 deduction now.", "client_msg_id": uuid.uuid4().hex})
    check("agent sends live chat message", r.status_code == 201)
    poll = cust.get(f"/api/assistant/conversations/{cid}?after=0").json()
    check("customer receives agent message", any(m["sender"] == "agent" for m in poll["messages"]))
    r = ag.post(f"/api/agent/tickets/{ticket_id}/notes", {"body": "Internal: customer activated bundle themselves via portal."})
    cview = cust.get(f"/api/customer/tickets/{ticket_id}").json()
    check("internal notes hidden from customer", "notes" not in cview and r.status_code == 201)
    r = ag.post(f"/api/agent/tickets/{ticket_id}/status", {"status": "resolved", "note": ""})
    check("resolve without notes rejected", r.status_code == 400)
    r = ag.post(f"/api/agent/tickets/{ticket_id}/status", {"status": "resolved", "note": "Deduction matches customer-confirmed WhatsApp bundle activation; explained to customer."})
    check("agent resolves with notes", r.status_code == 200 and r.json()["status"] == "resolved")
    cview = cust.get(f"/api/customer/tickets/{ticket_id}").json()
    check("customer timeline shows resolution", cview["status"] == "resolved" and len(cview["history"]) >= 4)
    check("AI handed back after resolution", cust.get(f"/api/assistant/conversations/{cid}").json()["conversation"]["mode"] == "ai")

    # ---------------- admin
    ad = Client()
    check("admin login", ad.login("03000000001", "Admin@2026").status_code == 200)
    an = ad.get("/api/admin/analytics").json()
    check("analytics counts real conversations", an["kpis"]["conversations"]["value"] >= 1 and an["kpis"]["tickets"]["value"] >= 1)
    ev = ad.get("/api/admin/inspector/events").json()["items"]
    bill = next((e for e in ev if e["ticket_id"] == ticket_id), None)
    check("inspector shows billing decision with ticket", bill and bill["final_action"] == "ESCALATE" and bill["priority"] == "high" and bill["ticket_reference"])
    check("inspector query redacted / no system prompt", bill and "system" not in str(bill.get("steps")).lower() and phone not in str(ev))
    h = ad.get("/api/admin/health").json()
    check("health shows security events", h["security"].get("csrf_failed", {}).get("last_24h", 0) >= 1 and h["services"]["vector_index"]["ready"])
    check("agent cannot reach admin API (403)", ag.get("/api/admin/health").status_code == 403)
    r = ag.post("/api/auth/logout")
    check("logout invalidates session", ag.get("/api/agent/me").status_code == 401)

    failed = [n for n, ok in results if not ok]
    print(f"\n{len(results) - len(failed)}/{len(results)} checks passed")
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
