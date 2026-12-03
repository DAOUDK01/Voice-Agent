"""Seed data: default knowledge base and (optional) demo conversations for analytics.

Run demo seeding manually:  python -m app.seed --demo
"""
import random
import sys
from datetime import datetime, timedelta, timezone

from .db import connect, init_db
from .services import conversations as conv
from .services import knowledge
from .services.decision_engine import process_query
from .services.vector_store import knowledge_index

FAQS = [
    # Orders & Shipping
    ("How can I track my order?", "You can track your order by signing in to your NovaMart account and opening My Orders, then selecting Track Package. You will also find the tracking link in your shipping confirmation email. Tracking updates usually appear within 24 hours of dispatch.", "Orders & Shipping", "where is my order, package status, tracking number, shipment"),
    ("How long does delivery take?", "Standard delivery takes 3 to 5 business days within the country. Express delivery takes 1 to 2 business days. Orders placed before 2 PM are dispatched the same day.", "Orders & Shipping", "delivery time, shipping time, when will it arrive, how many days"),
    ("How much does shipping cost?", "Standard shipping is free on orders above 50 dollars. Below that, standard shipping costs 4.99 dollars and express shipping costs 9.99 dollars.", "Orders & Shipping", "shipping fee, delivery charges, free shipping"),
    ("Can I cancel or change my order?", "You can cancel or change your order within one hour of placing it from the My Orders page. After the order is dispatched it can no longer be changed, but you can return it once it arrives.", "Orders & Shipping", "cancel order, modify order, change items, edit order"),
    ("Can I change my delivery address?", "You can update the delivery address from My Orders as long as the order has not been dispatched. Once it is dispatched, please contact the courier using the tracking link to request a redirection.", "Orders & Shipping", "change address, wrong address, update shipping address"),
    ("Do you ship internationally?", "Yes, we ship to over 40 countries. International delivery takes 7 to 14 business days and customs fees may apply depending on the destination country.", "Orders & Shipping", "international shipping, overseas, abroad, other countries"),
    ("My order has not arrived yet, what should I do?", "If your order has not arrived within the estimated delivery window, please first check the tracking link for updates. If tracking shows delivered but you have not received it, check with neighbours and your building reception. If it is still missing after 48 hours, we will open an investigation with the courier and send a replacement or refund.", "Orders & Shipping", "late order, missing package, not received, delayed delivery, lost parcel"),
    # Returns & Refunds
    ("What is your return policy?", "You can return most items within 30 days of delivery as long as they are unused and in their original packaging. Start a return from My Orders by selecting Return Item, and print the free prepaid return label.", "Returns & Refunds", "return item, send back, exchange, return window"),
    ("How long does a refund take?", "Once we receive your return, refunds are processed within 3 business days. The money then takes 5 to 7 business days to appear on your original payment method, depending on your bank.", "Returns & Refunds", "refund time, money back, when will I get my refund, reimbursement"),
    ("I received a damaged or wrong item, what can I do?", "We're sorry about that. Please report the issue from My Orders within 7 days of delivery and upload a photo of the item. We will send a free replacement or issue a full refund, and you will not need to pay for the return shipping.", "Returns & Refunds", "broken item, defective, wrong product, damaged package, faulty"),
    ("Can I exchange an item for a different size?", "Yes, size and colour exchanges are free within 30 days. Choose Exchange instead of Return on the My Orders page and select the new size. We ship the replacement as soon as the original is scanned by the courier.", "Returns & Refunds", "exchange size, different colour, swap item"),
    # Billing & Payments
    ("What payment methods do you accept?", "We accept Visa, Mastercard, American Express, PayPal, Apple Pay, Google Pay and cash on delivery for orders under 200 dollars.", "Billing & Payments", "pay, payment options, credit card, debit card, cash on delivery"),
    ("I was charged twice for my order", "Sometimes a temporary authorisation hold appears in addition to the actual charge. Holds are released automatically by your bank within 3 to 5 business days. If both charges are still there after 5 days, we will refund the duplicate charge immediately.", "Billing & Payments", "double charged, duplicate charge, charged two times, overcharged"),
    ("How do I get an invoice for my order?", "You can download a PDF invoice from My Orders by opening the order and selecting Download Invoice. Business customers can add a company name and tax number in account settings before ordering.", "Billing & Payments", "receipt, invoice copy, bill, tax invoice"),
    ("How do I use a promo code?", "Enter your promo code in the Discount Code box on the checkout page and select Apply. Only one promo code can be used per order, and codes cannot be applied after the order is placed.", "Billing & Payments", "coupon, discount code, voucher, promotion"),
    # Account & Security
    ("How do I reset my password?", "Select Forgot Password on the sign in page and enter your registered email address. You will receive a reset link that is valid for 30 minutes. Check your spam folder if it does not arrive within a few minutes.", "Account & Security", "forgot password, can't log in, reset login, locked out"),
    ("How do I update my account details?", "Sign in and open Account Settings to update your name, email address, phone number and saved addresses. Changes to your email address require verification through a link sent to the new address.", "Account & Security", "change email, update phone number, edit profile"),
    ("How do I delete my account?", "You can request account deletion from Account Settings, Privacy, Delete Account. Your account and personal data will be permanently removed within 30 days, except records we must keep by law.", "Account & Security", "close account, remove my data, deactivate account"),
    ("How do I enable two-factor authentication?", "Go to Account Settings, Security, and turn on Two-Factor Authentication. You can receive codes by text message or an authenticator app. We strongly recommend enabling it to protect your account.", "Account & Security", "2fa, security code, verification, protect account"),
    # Technical Support
    ("The website or app is not working", "Please try refreshing the page, clearing your browser cache, or updating the NovaMart app to the latest version. If the problem continues, try a different browser or device. You can check our live service status at status dot novamart dot com.", "Technical Support", "app crash, error, site down, page not loading, bug, glitch"),
    ("I am not receiving emails from NovaMart", "Please check your spam or promotions folder and add support at novamart dot com to your contacts. Also confirm the email address in Account Settings is correct and that email notifications are enabled.", "Technical Support", "no email, confirmation email missing, notifications"),
    # Products & Store
    ("What are your customer support hours?", "Our virtual assistant is available 24 hours a day, 7 days a week. Human support agents are available Monday to Saturday from 9 AM to 9 PM.", "Products & Store", "opening hours, working hours, when are you open, contact time"),
    ("Do your products come with a warranty?", "All electronics come with a 12 month manufacturer warranty, and selected items can be covered for an extra 2 years with NovaCare. Warranty claims can be started from My Orders.", "Products & Store", "guarantee, warranty claim, repair"),
    ("How can I check if a product is in stock?", "Product availability is shown on each product page. If an item is out of stock, select Notify Me and we will email you as soon as it is available again.", "Products & Store", "availability, out of stock, restock, available"),
]

DEMO_CONVERSATIONS = [
    ["Hi", "Where is my package? I ordered it last week", "How long does delivery take?", "Thanks"],
    ["How do I reset my password?", "thank you"],
    ["What is your return policy?", "how long does a refund take", "bye"],
    ["I was charged twice for my order", "Thanks, that helps"],
    ["This is ridiculous, my order is late again and nobody helps! Worst service ever!"],
    ["Can I speak to a human agent please?"],
    ["Do you sell gift cards for restaurants?", "yes"],
    ["What payment methods do you accept?", "Do you ship internationally?", "bye"],
    ["I will take legal action and contact my lawyer about this refund"],
    ["How do I use a promo code?", "thanks"],
    ["My item arrived broken", "Can I exchange an item for a different size?", "thank you"],
    ["What are your support hours?"],
    ["The app is not working, it keeps crashing", "ok thanks"],
    ["Do you offer student discounts on furniture assembly?", "no"],
    ["How much does shipping cost?", "goodbye"],
    ["Someone used my stolen card on your site, this is fraud"],
]


def seed_knowledge_base(conn) -> int:
    count = conn.execute("SELECT COUNT(*) FROM kb_entries").fetchone()[0]
    if count == 0:
        for q, a, c, k in FAQS:
            knowledge.create_entry(conn, {"question": q, "answer": a, "category": c, "keywords": k}, reindex=False)
    knowledge_index.rebuild(conn)
    return conn.execute("SELECT COUNT(*) FROM kb_entries").fetchone()[0]


def seed_demo_conversations(conn, days: int = 14, per_day: tuple[int, int] = (2, 6)) -> int:
    """Run real conversations through the decision engine, back-dated across the last N days."""
    rng = random.Random(42)
    created = 0
    now = datetime.now(timezone.utc)
    for day in range(days, -1, -1):
        for _ in range(rng.randint(*per_day)):
            script = rng.choice(DEMO_CONVERSATIONS)
            session = conv.start_session(conn, channel=rng.choice(["voice", "voice", "text"]), user_agent="demo-seed")
            for utterance in script:
                process_query(conn, session["id"], utterance, input_mode="voice")
            conv.end_session(conn, session["id"])
            if rng.random() < 0.6:
                conv.set_feedback(conn, session["id"], resolved=not bool(conv.get_session(conn, session["id"])["escalated"]) and rng.random() > 0.1)
            # back-date the session and its messages
            start = now - timedelta(days=day, hours=rng.randint(0, 10), minutes=rng.randint(0, 59))
            msgs = conv.get_messages(conn, session["id"])
            for i, m in enumerate(msgs):
                ts = (start + timedelta(seconds=8 * i + rng.randint(0, 4))).isoformat(timespec="seconds")
                conn.execute("UPDATE messages SET created_at = ?, response_ms = CASE WHEN role='assistant' THEN ? ELSE NULL END WHERE id = ?",
                             (ts, rng.randint(650, 2600), m["id"]))
            end = start + timedelta(seconds=8 * len(msgs) + 10)
            conn.execute("UPDATE sessions SET started_at = ?, ended_at = ? WHERE id = ?",
                         (start.isoformat(timespec="seconds"), end.isoformat(timespec="seconds"), session["id"]))
            conn.execute("UPDATE tickets SET created_at = ?, updated_at = ? WHERE session_id = ?",
                         (end.isoformat(timespec="seconds"), end.isoformat(timespec="seconds"), session["id"]))
            created += 1
    # Move some older tickets along the workflow so the ticket panel shows every status
    rows = conn.execute("SELECT id FROM tickets ORDER BY id").fetchall()
    agents = ["Sara Khan", "Ali Raza", "Hina Malik"]
    for i, r in enumerate(rows[:-4]):
        status = ["resolved", "assigned", "in_review", "pending", "resolved"][i % 5]
        conn.execute("UPDATE tickets SET status = ?, assigned_to = ?, resolved_at = CASE WHEN ? = 'resolved' THEN updated_at END WHERE id = ?",
                     (status, agents[i % 3] if status != "pending" else None, status, r["id"]))
    conn.commit()
    return created


if __name__ == "__main__":
    init_db()
    c = connect()
    from .auth import ensure_default_admin

    ensure_default_admin(c)
    print("Knowledge base entries:", seed_knowledge_base(c))
    if "--demo" in sys.argv:
        print("Demo conversations created:", seed_demo_conversations(c))
    c.close()
