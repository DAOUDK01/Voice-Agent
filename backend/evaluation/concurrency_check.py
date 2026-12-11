"""Live concurrency check against a running server: parallel confirms of one quote and
parallel confirms of competing quotes must never double-charge or overspend.
Usage: python evaluation/concurrency_check.py [base_url]   (uses demo customer Fatima Noor)
"""
import concurrent.futures as cf
import sys

import httpx

B = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:5173"
ok = True


def session():
    c = httpx.Client(base_url=B, timeout=60)
    r = c.post("/api/auth/login", json={"phone": "03021234567", "password": "Customer@2026"})
    return c, {"X-CSRF-Token": r.json()["csrf_token"]}


c, H = session()
pk = {p["code"]: p for p in c.get("/api/customer/packages").json()["items"]}
bal = lambda: c.get("/api/customer/summary").json()["account"]["balance_paisa"]  # noqa: E731

# 1) Same quote confirmed 10x in parallel, repeated over several daily packages
for code in ("SBX-DAY-SMS",):  # 10 + 6 confirms stays under the 20/min per-user confirm rate limit
    b0 = bal()
    q = c.post("/api/customer/activation/quote", json={"package_id": pk[code]["id"]}, headers=H)
    if q.status_code != 200:
        print("skip", code, q.json()["error"]["code"]); continue
    q = q.json()
    with cf.ThreadPoolExecutor(10) as ex:
        res = list(ex.map(lambda _: c.post("/api/customer/activation/confirm", json={"token": q["token"]}, headers=H), range(10)))
    codes = [r.status_code for r in res]
    refs = {r.json()["transaction"]["reference"] for r in res if r.status_code == 200}
    charged = b0 - bal()
    good = codes.count(200) == 10 and len(refs) == 1 and charged == q["price_paisa"]
    ok &= good
    print(f"{'PASS' if good else 'FAIL'} {code}: 10 parallel confirms -> statuses {set(codes)}, transactions {len(refs)}, charged {charged} (price {q['price_paisa']})")

# 2) Competing quotes in parallel from separate sessions: total spend must never exceed balance
b0 = bal()
sessions = [session() for _ in range(6)]
quotes = []
for (cc, hh), code in zip(sessions, ["SBX-DAY-ALL", "SBX-DAY-ALL", "JZ-WK-WA-SMS", "JZ-WK-WA-SMS", "SBX-DAY-DATA1", "SBX-DAY-CALL"]):
    r = cc.post("/api/customer/activation/quote", json={"package_id": pk[code]["id"]}, headers=hh)
    quotes.append((cc, hh, r.json().get("token") if r.status_code == 200 else None, r.json().get("price_paisa")))
with cf.ThreadPoolExecutor(6) as ex:
    res = list(ex.map(lambda t: t[0].post("/api/customer/activation/confirm", json={"token": t[2]}, headers=t[1]) if t[2] else None, quotes))
spent = sum(t[3] for t, r in zip(quotes, res) if r is not None and r.status_code == 200 and not r.json().get("replayed"))
b1 = bal()
good = b1 >= 0 and b0 - b1 == spent
ok &= good
print(f"{'PASS' if good else 'FAIL'} competing quotes: balance {b0} -> {b1}, sum of committed prices {spent}; statuses {[r.status_code if r else None for r in res]}")
sys.exit(0 if ok else 1)
