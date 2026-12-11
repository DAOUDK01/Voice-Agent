"""Reference data (departments, package catalog, knowledge base) and synthetic demo accounts.

* `seed_reference_data` runs at start-up and is idempotent.
* `seed_demo` creates fictional customers/agents/admin for local demonstration only. It refuses
  to run when APP_ENV=production. All phone numbers and balances are synthetic.
"""
import json
from datetime import timedelta
from pathlib import Path

from .config import config
from .db import iso, one, scalar, transaction, utcnow, utcnow_dt
from .security import hash_password

CATALOG = Path(__file__).resolve().parent / "data" / "jazz_catalog.json"
DEPARTMENTS = [("sim_security", "SIM & Security"), ("billing", "Billing"), ("technical", "Technical Support"), ("general", "General Support")]

DEMO_OUTAGE = "Mobile internet is degraded in parts of Karachi"
DEMO_PASSWORDS = {"admin": "Admin@2026", "agent": "Agent@2026", "customer": "Customer@2026"}
DEMO_ADMIN = ("Platform Administrator", "923000000001")
DEMO_AGENTS = [
    ("Sana Malik", "923000000011", "billing"),
    ("Ahmed Raza", "923000000012", "technical"),
    ("Hina Shah", "923000000013", "sim_security"),
    ("Bilal Khan", "923000000014", "general"),
]
# name, phone, balance_paisa, city, active package code (or None), data used fraction
DEMO_CUSTOMERS = [
    ("Ayesha Khan", "923001234567", 75_000, "Islamabad", "JZ-WK-SUPER-PLUS", 0.35),
    ("Usman Ali", "923011234567", 4_500, "Karachi", None, 0),
    ("Fatima Noor", "923021234567", 300_000, "Sargodha", "JZ-MN-WE5", 0.2),
]


def _load_catalog() -> dict:
    return json.loads(CATALOG.read_text(encoding="utf-8"))


def seed_reference_data(conn) -> None:
    now = utcnow()
    cat = _load_catalog()
    collected = cat["_meta"]["collected"]
    with transaction(conn):
        for code, name in DEPARTMENTS:
            conn.execute("INSERT OR IGNORE INTO departments (code, name) VALUES (?, ?)", (code, name))
        for p in cat["packages"]:
            if scalar(conn, "SELECT 1 FROM packages WHERE code = ?", (p["code"],)):
                continue
            sandbox = bool(p.get("is_sandbox"))
            conn.execute(
                "INSERT INTO packages (code, name, period, type, price_paisa, data_mb, onnet_minutes, offnet_minutes, sms, validity_days, "
                "eligibility, description, ussd_code, is_available, is_sandbox, source_url, effective_date, last_verified, version, created_at, updated_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1, ?, ?, ?, NULL, 1, ?, ?)",
                (p["code"], p["name"], p["period"], p["type"], int(round(p["price_pkr"] * 100)), p["data_mb"], p["onnet_minutes"],
                 p["offnet_minutes"], p["sms"], p["validity_days"], p.get("eligibility", "prepaid"), p.get("description", ""),
                 p.get("ussd_code"), int(sandbox), p.get("source_url"), None if sandbox else collected, now, now),
            )
        if not scalar(conn, "SELECT COUNT(*) FROM kb_documents"):
            from .services.knowledge import content_hash

            for f in cat["faqs"]:
                verification = f.get("verification", "unverified")
                conn.execute(
                    "INSERT INTO kb_documents (title, content, category, language, source_url, effective_date, verification, status, "
                    "content_hash, version, created_at, updated_at) VALUES (?, ?, ?, 'en', ?, ?, ?, 'published', ?, 1, ?, ?)",
                    (f["title"], f["content"], f["category"], f.get("source_url"), collected if f.get("source_url") else None,
                     verification, content_hash(f["title"], f["content"]), now, now),
                )
                doc_id = scalar(conn, "SELECT last_insert_rowid()")
                conn.execute("INSERT INTO kb_versions (document_id, version, snapshot_json, created_at) VALUES (?, 1, ?, ?)",
                             (doc_id, json.dumps({"title": f["title"], "content": f["content"], "category": f["category"],
                                                  "source_url": f.get("source_url"), "verification": verification}, ensure_ascii=False), now))
        # Provisioned administrator from environment (never self-registered).
        if config.ADMIN_PASSWORD and not scalar(conn, "SELECT COUNT(*) FROM users WHERE role = 'admin'"):
            from .phone import normalize_phone

            phone = normalize_phone(config.ADMIN_PHONE)
            if phone:
                conn.execute("INSERT INTO users (role, full_name, phone, password_hash, created_at, updated_at) VALUES ('admin', ?, ?, ?, ?, ?)",
                             (config.ADMIN_NAME, phone, hash_password(config.ADMIN_PASSWORD), now, now))


def _create_user(conn, role, name, phone, password, dept_code=None) -> int:
    now = utcnow()
    dept = scalar(conn, "SELECT id FROM departments WHERE code = ?", (dept_code,)) if dept_code else None
    conn.execute("INSERT INTO users (role, full_name, phone, password_hash, department_id, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
                 (role, name, phone, hash_password(password), dept, now, now))
    return scalar(conn, "SELECT id FROM users WHERE phone = ?", (phone,))


def seed_demo(conn, reset: bool = False) -> dict:
    """Create the synthetic demo dataset. With reset=True, remove previous demo data first."""
    if config.is_production:
        raise RuntimeError("Refusing to seed demo data in production")
    # Only demo *customers* are removed and recreated. Demo staff are reset in place (password,
    # status, availability) because other records (e.g. tickets they handled) may reference them.
    demo_phones = [c[1] for c in DEMO_CUSTOMERS]
    with transaction(conn):
        if reset:
            marks = ",".join("?" * len(demo_phones))
            ids = [r[0] for r in conn.execute(f"SELECT id FROM users WHERE phone IN ({marks})", demo_phones)]
            if ids:
                im = ",".join("?" * len(ids))
                acc_ids = [r[0] for r in conn.execute(f"SELECT id FROM accounts WHERE user_id IN ({im})", ids)]
                am = ",".join("?" * len(acc_ids)) or "NULL"
                conv_ids = [r[0] for r in conn.execute(f"SELECT id FROM conversations WHERE user_id IN ({im})", ids)]
                cm = ",".join("?" * len(conv_ids)) or "NULL"
                ticket_ids = [r[0] for r in conn.execute(f"SELECT id FROM tickets WHERE customer_id IN ({im})", ids)]
                tm = ",".join("?" * len(ticket_ids)) or "NULL"
                conn.execute(f"DELETE FROM feedback WHERE user_id IN ({im}) OR ticket_id IN ({tm})", ids + ticket_ids)
                conn.execute(f"DELETE FROM decision_events WHERE ticket_id IN ({tm})", ticket_ids)
                conn.execute(f"DELETE FROM tickets WHERE id IN ({tm})", ticket_ids)
                conn.execute(f"DELETE FROM decision_events WHERE conversation_id IN ({cm}) OR user_id IN ({im})", conv_ids + ids)
                conn.execute(f"DELETE FROM subscriptions WHERE account_id IN ({am})", acc_ids)
                conn.execute(f"DELETE FROM transactions WHERE account_id IN ({am})", acc_ids)
                conn.execute(f"DELETE FROM activation_quotes WHERE account_id IN ({am})", acc_ids)
                conn.execute(f"DELETE FROM messages WHERE conversation_id IN ({cm})", conv_ids)
                conn.execute(f"DELETE FROM conversations WHERE id IN ({cm})", conv_ids)
                conn.execute(f"DELETE FROM notifications WHERE user_id IN ({im})", ids)
                conn.execute(f"DELETE FROM ticket_notes WHERE ticket_id IN ({tm})", ticket_ids)
                conn.execute(f"DELETE FROM ticket_status_history WHERE ticket_id IN ({tm})", ticket_ids)
                conn.execute(f"DELETE FROM ticket_reads WHERE ticket_id IN ({tm})", ticket_ids)
                conn.execute(f"DELETE FROM ticket_reads WHERE user_id IN ({im})", ids)
                conn.execute(f"UPDATE outages SET created_by = NULL WHERE created_by IN ({im})", ids)
                conn.execute(f"UPDATE kb_documents SET created_by = NULL WHERE created_by IN ({im})", ids)
                conn.execute(f"UPDATE kb_documents SET approved_by = NULL WHERE approved_by IN ({im})", ids)
                conn.execute(f"UPDATE kb_versions SET changed_by = NULL WHERE changed_by IN ({im})", ids)
                conn.execute(f"UPDATE audit_log SET actor_user_id = NULL WHERE actor_user_id IN ({im})", ids)
                conn.execute(f"UPDATE security_events SET user_id = NULL WHERE user_id IN ({im})", ids)
                conn.execute(f"UPDATE ticket_status_history SET actor_user_id = NULL WHERE actor_user_id IN ({im})", ids)
                conn.execute(f"DELETE FROM accounts WHERE id IN ({am})", acc_ids)
                conn.execute(f"DELETE FROM users WHERE id IN ({im})", ids)
            conn.execute("DELETE FROM outages WHERE description = ?", (DEMO_OUTAGE,))
        if scalar(conn, "SELECT 1 FROM users WHERE phone = ?", (DEMO_CUSTOMERS[0][1],)):
            return {"created": False}
        now_dt = utcnow_dt()
        staff = [("admin", DEMO_ADMIN[0], DEMO_ADMIN[1], None)] + [("agent", n, p, d) for n, p, d in DEMO_AGENTS]
        for role, name, phone, dept in staff:
            uid = scalar(conn, "SELECT id FROM users WHERE phone = ?", (phone,))
            if uid is None:
                uid = _create_user(conn, role, name, phone, DEMO_PASSWORDS[role], dept)
            else:
                conn.execute("UPDATE users SET role = ?, status = 'active', password_hash = ?, failed_logins = 0, locked_until = NULL, "
                             "department_id = (SELECT id FROM departments WHERE code = ?) WHERE id = ?",
                             (role, hash_password(DEMO_PASSWORDS[role]), dept, uid))
            if role == "agent":
                conn.execute("INSERT INTO agent_status (user_id, availability, updated_at) VALUES (?, 'offline', ?) "
                             "ON CONFLICT(user_id) DO UPDATE SET availability = 'offline'", (uid, utcnow()))
        for i, (name, phone, balance, city, pkg_code, used) in enumerate(DEMO_CUSTOMERS):
            uid = _create_user(conn, "customer", name, phone, DEMO_PASSWORDS["customer"])
            conn.execute("INSERT INTO accounts (user_id, msisdn, balance_paisa, city, created_at, updated_at) VALUES (?, ?, 0, ?, ?, ?)",
                         (uid, phone, city, iso(now_dt - timedelta(days=90)), utcnow()))
            acc_id = scalar(conn, "SELECT id FROM accounts WHERE user_id = ?", (uid,))
            running = 0
            pkg = one(conn, "SELECT * FROM packages WHERE code = ?", (pkg_code,)) if pkg_code else None
            opening = balance + (pkg["price_paisa"] if pkg else 0) + 20_000
            history = [(-20, opening, "Sandbox opening balance")]
            if pkg:
                history.append((-3, -pkg["price_paisa"], f"{pkg['name']} activation"))
            for days_ago, amount, desc in history:
                running += amount
                conn.execute("INSERT INTO transactions (reference, account_id, type, amount_paisa, balance_after_paisa, description, package_id, created_at) "
                             "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                             (f"DEMO-{i}{abs(days_ago):02d}{'P' if amount < 0 else 'R'}", acc_id, "package_purchase" if amount < 0 else "recharge",
                              amount, running, desc, pkg["id"] if (pkg and amount < 0) else None, iso(now_dt + timedelta(days=days_ago))))
            adjust = balance - running
            if adjust:
                running += adjust
                conn.execute("INSERT INTO transactions (reference, account_id, type, amount_paisa, balance_after_paisa, description, created_at) "
                             "VALUES (?, ?, ?, ?, ?, ?, ?)",
                             (f"DEMO-{i}ADJ", acc_id, "recharge" if adjust > 0 else "usage_charge", adjust, running,
                              "Sandbox recharge" if adjust > 0 else "Pay-as-you-go usage", iso(now_dt - timedelta(days=1))))
            conn.execute("UPDATE accounts SET balance_paisa = ? WHERE id = ?", (running, acc_id))
            if pkg:
                tx_id = scalar(conn, "SELECT id FROM transactions WHERE account_id = ? AND amount_paisa < 0 AND package_id = ?", (acc_id, pkg["id"]))
                act = now_dt - timedelta(days=3)
                conn.execute("INSERT INTO subscriptions (account_id, package_id, transaction_id, package_name, price_paisa, data_total_mb, data_used_mb, "
                             "onnet_total, onnet_used, offnet_total, offnet_used, sms_total, sms_used, activated_at, expires_at, status) "
                             "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'active')",
                             (acc_id, pkg["id"], tx_id, pkg["name"], pkg["price_paisa"], pkg["data_mb"], int(pkg["data_mb"] * used),
                              pkg["onnet_minutes"], int(pkg["onnet_minutes"] * used), pkg["offnet_minutes"], int(pkg["offnet_minutes"] * used),
                              pkg["sms"], int(pkg["sms"] * used * 0.2), iso(act), iso(act + timedelta(days=pkg["validity_days"]))))
        conn.execute("INSERT INTO outages (city, service, severity, status, description, is_simulated, starts_at, created_at) "
                     "VALUES ('Karachi', 'data', 'major', 'active', ?, 1, ?, ?)",
                     (DEMO_OUTAGE, utcnow(), utcnow()))
    return {"created": True}
