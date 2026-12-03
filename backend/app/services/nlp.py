"""Natural-language understanding helpers (FR-AI-01).

- Intent detection (rule-based, weighted patterns) with confidence
- Sentiment analysis (VADER, lexicon fallback) with anger cues
- Sensitive-topic detection driven by admin-configured keywords
- PII redaction used before analytics display (BR-5)
"""
import re
from dataclasses import dataclass

try:
    from vaderSentiment.vaderSentiment import SentimentIntensityAnalyzer

    _vader = SentimentIntensityAnalyzer()
except ImportError:  # pragma: no cover - fallback path
    _vader = None

# intent -> (category label, list of (regex, weight))
INTENT_PATTERNS: dict[str, tuple[str, list[tuple[str, float]]]] = {
    "greeting": ("Small talk", [(r"^(hi|hello|hey|good (morning|afternoon|evening)|salam|assalam)\b", 1.0)]),
    "thanks": ("Small talk", [(r"\b(thanks|thank you|thx|appreciate it|that helps|that helped)\b", 1.0)]),
    "goodbye": ("Small talk", [(r"\b(bye|goodbye|see you|that'?s all|nothing else|no more questions)\b", 1.0)]),
    "human_agent": ("Human agent request", [
        (r"\b(human|real person|live agent|representative|speak to (an? )?(agent|person|someone|manager)|talk to (an? )?(agent|person|someone|manager)|supervisor|manager)\b", 1.0),
    ]),
    "order_status": ("Orders & Shipping", [
        (r"\b(where is|track|tracking|status of)\b.*\b(order|package|parcel|delivery|shipment)\b", 1.0),
        (r"\b(order|package|parcel|shipment)\b.*\b(late|delayed|not (arrived|received)|missing|hasn'?t arrived)\b", 1.0),
        (r"\b(track|tracking number)\b", 0.6),
    ]),
    "shipping": ("Orders & Shipping", [
        (r"\b(shipping|delivery|deliver|ship)\b", 0.7),
        (r"\b(how long|when will).*\b(arrive|deliver|ship)", 0.9),
        (r"\binternational\b", 0.4),
    ]),
    "order_change": ("Orders & Shipping", [
        (r"\b(cancel|change|modify|update)\b.*\border\b", 1.0),
        (r"\b(change|update)\b.*\b(address|shipping address)\b", 0.9),
    ]),
    "returns_refunds": ("Returns & Refunds", [
        (r"\b(refund|money back|reimburse)", 1.0),
        (r"\b(return|exchange|send (it )?back)\b", 0.8),
        (r"\b(damaged|broken|defective|wrong item|faulty)\b", 0.7),
    ]),
    "billing": ("Billing & Payments", [
        (r"\b(bill|billing|invoice|charged|charge|payment|pay|card|installment|receipt)\b", 0.8),
        (r"\b(double charged|charged twice|overcharged|wrong amount)\b", 1.0),
        (r"\b(promo|coupon|discount|voucher)\b", 0.6),
    ]),
    "account": ("Account & Security", [
        (r"\b(password|log ?in|sign ?in|account|username|email address|verify|verification|2fa|two.factor)\b", 0.8),
        (r"\b(locked out|can'?t (log|sign) ?in|reset)\b", 1.0),
        (r"\b(delete|close)\b.*\baccount\b", 1.0),
    ]),
    "technical_support": ("Technical Support", [
        (r"\b(app|website|site|page|error|bug|crash|not working|doesn'?t work|loading|slow|glitch)\b", 0.7),
    ]),
    "product_info": ("Products & Store", [
        (r"\b(in stock|available|availability|price|size|warranty|specification|product)\b", 0.7),
        (r"\b(store hours|opening hours|open|location|branch|contact|phone number)\b", 0.6),
    ]),
    "complaint": ("Complaints", [
        (r"\b(complain|complaint|terrible|worst|horrible|unacceptable|disgusting|ridiculous|angry|furious|fed up)\b", 1.0),
    ]),
}

AFFIRMATIVE = re.compile(r"^\s*(yes|yeah|yep|sure|ok(ay)?|please( do)?|go ahead|do it|create (it|a ticket)|of course|absolutely|y)\b", re.I)
NEGATIVE = re.compile(r"^\s*(no|nope|nah|not now|don'?t|no thanks|cancel|never mind|nevermind|n)\b", re.I)

ANGER_CUES = re.compile(
    r"\b(angry|furious|ridiculous|unacceptable|worst|terrible|useless|pathetic|disgusting|scam|fed up|sick of|hate)\b|!!+",
    re.I,
)

_PII_PATTERNS = [
    (re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+"), "[email]"),
    (re.compile(r"\b(?:\d[ -]?){13,19}\b"), "[card]"),
    (re.compile(r"\+?\d[\d\s().-]{7,}\d"), "[phone]"),
]


@dataclass
class IntentResult:
    intent: str
    category: str
    confidence: float
    scores: dict


@dataclass
class SentimentResult:
    score: float          # -1 .. 1
    label: str            # positive | neutral | negative | angry


def normalize(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "").strip().lower())


def detect_intent(text: str) -> IntentResult:
    t = normalize(text)
    scores: dict[str, float] = {}
    for intent, (_, patterns) in INTENT_PATTERNS.items():
        score = 0.0
        for pattern, weight in patterns:
            if re.search(pattern, t):
                score = max(score, weight) + (0.1 if score else 0.0)
        if score:
            scores[intent] = round(min(score, 1.0), 3)

    # Small talk only wins when the utterance is short; otherwise prefer the support intent.
    if len(t.split()) > 6:
        for st in ("greeting", "thanks"):
            if st in scores and len(scores) > 1:
                scores[st] *= 0.3

    if not scores:
        return IntentResult("general_inquiry", "General", 0.3, {})
    intent = max(scores, key=scores.get)
    return IntentResult(intent, INTENT_PATTERNS[intent][0], scores[intent], scores)


def analyze_sentiment(text: str) -> SentimentResult:
    if _vader is not None:
        score = _vader.polarity_scores(text or "")["compound"]
    else:  # tiny lexicon fallback
        pos = len(re.findall(r"\b(good|great|thanks|love|happy|perfect|excellent)\b", text, re.I))
        neg = len(re.findall(r"\b(bad|terrible|hate|angry|awful|worst|problem|broken)\b", text, re.I))
        score = max(-1.0, min(1.0, (pos - neg) * 0.35))
    anger_hits = len(ANGER_CUES.findall(text or ""))
    if anger_hits:
        score = min(score, 0.0) - 0.2 * anger_hits
    if (text or "").isupper() and len(text) > 12:  # shouting
        score -= 0.25
    score = max(-1.0, min(1.0, score))
    if score <= -0.55:
        label = "angry"
    elif score <= -0.15:
        label = "negative"
    elif score >= 0.3:
        label = "positive"
    else:
        label = "neutral"
    return SentimentResult(round(score, 3), label)


def find_sensitive(text: str, keywords: list[str]) -> list[str]:
    t = normalize(text)
    hits = []
    for kw in keywords:
        kw_n = normalize(kw)
        if kw_n and re.search(r"(?<![a-z])" + re.escape(kw_n) + r"(?![a-z])", t):
            hits.append(kw_n)
    return hits


def is_affirmative(text: str) -> bool:
    return bool(AFFIRMATIVE.search(text or ""))


def is_negative(text: str) -> bool:
    return bool(NEGATIVE.search(text or ""))


def is_unclear(text: str) -> bool:
    """Heuristic for unusable transcripts (FR-STT-04)."""
    t = normalize(text)
    if not t:
        return True
    letters = re.sub(r"[^a-z]", "", t)
    if len(letters) < 2:
        return True
    words = t.split()
    if len(words) == 1 and len(letters) <= 2 and t not in ("hi", "ok", "no"):
        return True
    # mostly non-alphabetic noise
    return len(letters) / max(len(t.replace(" ", "")), 1) < 0.5


def redact_pii(text: str) -> str:
    out = text or ""
    for pattern, repl in _PII_PATTERNS:
        out = pattern.sub(repl, out)
    return out
