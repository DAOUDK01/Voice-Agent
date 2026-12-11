"""Package catalog, deterministic search/resolution and recommendations.

The AI never invents packages or prices: everything here comes from the `packages` table, and
recommendations are ranked by deterministic rules. The assistant only explains the results.
"""
import re

from ..db import all_rows, one
from .accounts import rupees

PERIODS = ("daily", "weekly", "monthly", "other")
TYPES = ("internet", "calls", "sms", "hybrid")
SORTS = {"price_asc": "price_paisa ASC", "price_desc": "price_paisa DESC", "data_desc": "data_mb DESC",
         "validity_desc": "validity_days DESC", "name": "name ASC"}

# Urdu-script / Roman-Urdu words that commonly appear in package names → catalog tokens
_ALIAS = {
    "ویکلی": "weekly", "ہفتہ": "weekly", "ہفتے": "weekly", "haftawar": "weekly", "hafta": "weekly", "hafte": "weekly",
    "منتھلی": "monthly", "ماہانہ": "monthly", "mahana": "monthly", "mahine": "monthly", "mahina": "monthly",
    "روزانہ": "daily", "rozana": "daily", "din": "daily", "سپر": "super", "میکس": "max", "پلس": "plus",
    "فریڈم": "freedom", "ایکس": "x", "مہانہ": "monthly", "گپ": "gupshup", "گپ شپ": "gupshup",
}
_STOP = {"package", "bundle", "offer", "the", "jazz", "pkg", "پیکج", "پیکیج", "بنڈل", "offers", "plan", "sandbox"}


def format_mb(mb: int) -> str:
    if mb >= 1024:
        gb = mb / 1024
        return f"{gb:.0f} GB" if gb == int(gb) else f"{gb:.1f} GB"
    return f"{mb} MB"


def benefits_text(p: dict) -> str:
    parts = []
    if p["data_mb"]:
        parts.append(f"{format_mb(p['data_mb'])} data")
    if p["onnet_minutes"]:
        parts.append(f"{p['onnet_minutes']:,} Jazz minutes")
    if p["offnet_minutes"]:
        parts.append(f"{p['offnet_minutes']:,} other-network minutes")
    if p["sms"]:
        parts.append(f"{p['sms']:,} SMS")
    return ", ".join(parts) or "No bundled resources"


def present(p: dict) -> dict:
    out = dict(p)
    out["price_display"] = rupees(p["price_paisa"])
    out["benefits"] = benefits_text(p)
    out["validity_display"] = f"{p['validity_days']} day" + ("s" if p["validity_days"] != 1 else "")
    out["regional"] = p["eligibility"] not in ("prepaid", "", None)
    return out


def get(conn, package_id: int) -> dict | None:
    return one(conn, "SELECT * FROM packages WHERE id = ?", (package_id,))


def is_eligible(pkg: dict, account: dict | None) -> tuple[bool, str | None]:
    if pkg["eligibility"] in ("prepaid", "", None):
        return True, None
    if account and account["city"].lower() == pkg["eligibility"].lower():
        return True, None
    return False, f"Only available for customers in {pkg['eligibility']}"


def search(conn, q: str = "", period: str = "", type_: str = "", min_price: int | None = None,
           max_price: int | None = None, min_data_mb: int | None = None, sort: str = "price_asc",
           include_unavailable: bool = False) -> list[dict]:
    sql = "SELECT * FROM packages WHERE 1=1"
    params: list = []
    if not include_unavailable:
        sql += " AND is_available = 1"
    if q:
        sql += " AND (name LIKE ? OR code LIKE ? OR description LIKE ?)"
        like = f"%{q.strip()[:60]}%"
        params += [like, like, like]
    if period in PERIODS:
        sql += " AND period = ?"
        params.append(period)
    if type_ in TYPES:
        sql += " AND type = ?"
        params.append(type_)
    if min_price is not None:
        sql += " AND price_paisa >= ?"
        params.append(min_price)
    if max_price is not None:
        sql += " AND price_paisa <= ?"
        params.append(max_price)
    if min_data_mb is not None:
        sql += " AND data_mb >= ?"
        params.append(min_data_mb)
    sql += f" ORDER BY {SORTS.get(sort, SORTS['price_asc'])}, id"
    return [present(p) for p in all_rows(conn, sql, params)]


def _tokens(text: str) -> list[str]:
    t = text.lower()
    for k, v in _ALIAS.items():
        t = t.replace(k, f" {v} ")
    return [w for w in re.findall(r"[a-z0-9]+|[؀-ۿ]+", t) if w not in _STOP]


def resolve(conn, text: str, only_available: bool = True) -> list[dict]:
    """Find packages referenced in free text. Returns best matches (possibly several = ambiguous)."""
    pkgs = all_rows(conn, "SELECT * FROM packages" + (" WHERE is_available = 1" if only_available else ""))
    words = set(_tokens(text))
    if not words:
        return []
    scored = []
    for p in pkgs:
        if p["code"].lower() in text.lower():
            return [p]
        name_tokens = [w for w in _tokens(p["name"]) if w]
        if not name_tokens:
            continue
        hit = sum(1 for w in name_tokens if w in words)
        # distinctive tokens: everything except the period words
        distinctive = [w for w in name_tokens if w not in ("daily", "weekly", "monthly", "day", "3")]
        dist_hit = sum(1 for w in distinctive if w in words)
        if dist_hit == 0:
            continue
        score = hit / len(name_tokens) + 0.25 * dist_hit
        scored.append((score, hit == len(name_tokens), p))
    if not scored:
        return []
    scored.sort(key=lambda s: (-s[0], s[2]["id"]))
    exact = [p for _, full, p in scored if full]
    if len(exact) == 1:
        return exact
    best = scored[0][0]
    return [p for s, _, p in scored if s >= best - 1e-9][:4]


def recommend(conn, account: dict | None, *, budget_paisa: int | None = None, focus: str = "",
              period: str = "", min_data_mb: int | None = None, active_package_ids: set | None = None,
              limit: int = 3, prefer_cheap: bool = False) -> dict:
    """Deterministic recommendation (lowest price first when the customer asks for something cheap). Returns {"matches": [...], "alternatives": [...], "criteria": {...}}."""
    active_package_ids = active_package_ids or set()
    pkgs = [p for p in all_rows(conn, "SELECT * FROM packages WHERE is_available = 1")]
    criteria = {"budget_paisa": budget_paisa, "focus": focus or "any", "period": period or "any", "min_data_mb": min_data_mb,
                "balance_paisa": account["balance_paisa"] if account else None, "ranking": "lowest price" if prefer_cheap else "best value"}

    def eligible(p):
        ok, _ = is_eligible(p, account)
        return ok and p["id"] not in active_package_ids

    def fits(p):
        if period and p["period"] != period:
            return False
        if focus == "data" and p["data_mb"] <= 100:
            return False
        if focus == "calls" and (p["onnet_minutes"] + p["offnet_minutes"]) == 0:
            return False
        if focus == "sms" and p["sms"] == 0:
            return False
        if min_data_mb and p["data_mb"] < min_data_mb:
            return False
        return True

    def value(p):
        price = p["price_paisa"] / 100
        if focus == "data":
            return p["data_mb"] / price
        if focus == "calls":
            return (p["onnet_minutes"] + 3 * p["offnet_minutes"]) / price
        if focus == "sms":
            return p["sms"] / price
        return (p["data_mb"] / 100 + p["onnet_minutes"] / 10 + p["offnet_minutes"] / 3 + p["sms"] / 50) / price

    def reason(p):
        bits = [f"{rupees(p['price_paisa'])} for {benefits_text(p)} ({p['validity_days']} days)"]
        if focus and focus != "any":
            bits.append(f"strong value for {focus}")
        if account and p["price_paisa"] > account["balance_paisa"]:
            bits.append("costs more than your current balance")
        return "; ".join(bits)

    candidates = [p for p in pkgs if eligible(p) and fits(p)]
    within = [p for p in candidates if budget_paisa is None or p["price_paisa"] <= budget_paisa]
    within.sort(key=(lambda p: (p["price_paisa"], -value(p))) if prefer_cheap else (lambda p: (-value(p), p["price_paisa"])))
    matches = [{**present(p), "reason": reason(p), "within_budget": True} for p in within[:limit]]
    alternatives = []
    if not matches:
        over = sorted(candidates, key=lambda p: abs(p["price_paisa"] - (budget_paisa or 0)))[:limit]
        alternatives = [{**present(p), "reason": reason(p), "within_budget": False} for p in over]
    return {"matches": matches, "alternatives": alternatives, "criteria": criteria}
