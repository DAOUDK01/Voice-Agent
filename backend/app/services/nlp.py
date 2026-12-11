"""Deterministic multilingual understanding: English, Urdu (Arabic script) and Roman Urdu.

Everything here is rule/lexicon based so the decision engine works without any external model.
An optional LLM proposal can refine the intent, but the server's rules always decide.
"""
import re
import unicodedata
from dataclasses import dataclass, field

try:
    from vaderSentiment.vaderSentiment import SentimentIntensityAnalyzer

    _vader = SentimentIntensityAnalyzer()
except ImportError:  # pragma: no cover
    _vader = None

URDU_CHARS = re.compile(r"[؀-ۿݐ-ݿﭐ-﷿ﹰ-﻿]")
LATIN_CHARS = re.compile(r"[A-Za-z]")
_URDU_DIGITS = str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789")

ROMAN_MARKERS = {
    "hai", "hain", "ha", "kya", "kia", "mera", "meri", "mere", "mujhe", "muje", "nahi", "nahin", "nai", "kar", "karo", "karein",
    "karen", "kaise", "kese", "kitna", "kitne", "kitni", "chahiye", "chaiye", "aap", "ap", "ka", "ki", "ke", "se", "ko", "raha",
    "rahi", "rahe", "tha", "thi", "hoga", "wala", "wali", "paise", "pese", "batao", "bataen", "batain", "bta", "btao", "yeh", "ye",
    "woh", "wo", "kyun", "kyon", "abhi", "jaldi", "gaya", "gya", "gayi", "band", "chal", "chalta", "theek", "thik", "shukriya",
    "salam", "assalam", "walaikum", "bhai", "sahab", "baqaya", "baqi", "kab", "kahan", "koi", "hua", "hui", "hoa", "liye", "lie",
    "sakta", "sakti", "dein", "do", "dain", "haan", "han", "ji", "jee", "acha", "achha", "bohat", "bahut", "zyada", "kam", "mein",
    "lekin", "aur", "magar", "phir", "dobara", "alaikum", "alaykum", "allah", "khuda", "hafiz", "kaisa", "kaisi", "kal", "kaun", "bana", "bani", "mausam", "wazir", "azam", "kat", "kata", "kaat", "katoti", "masla", "maslah", "shikayat", "insaan", "banda",
}

# intent -> list of (pattern, weight). Patterns cover English, Roman Urdu and Urdu script.
INTENTS: dict[str, list[tuple[str, float]]] = {
    "greeting": [
        (r"^\s*(hi|hello|hey|hy|good (morning|afternoon|evening)|salam|salaam|as+ala+m(?:u|[\s-]*o)?[\s-]*(?:alaikum|alaykum|alykum)|aoa|aslam o alaikum)\b", 1.0),
        (r"^\s*(السلام|اسلام علیکم|سلام|ہیلو|آداب)", 1.0),
    ],
    "hearing_check": [
        (r"\b(can|could) you (hear|listen to) me\b|\bare you (there|listening)\b|\b(do|can) you hear\b", 1.0),
        (r"\b(meri|mere) (awaz|aawaz|awaaz)\b|\b(sun|sunn) (rahi|sakti|sakte) (hain|ho|hai)\b|\b(awaz|aawaz) (aa|a) rahi\b", 1.0),
        (r"(میری|مجھے)?\s*(آواز).*(سن|آ رہی|آرہی)|(سن رہی|سن سکتی|سن سکتے)", 1.0),
    ],
    "thanks": [(r"\b(thanks|thank you|thx|shukriya|shukria|meherbani|jazakallah)\b", 1.0), (r"(شکریہ|مہربانی|جزاک)", 1.0)],
    "goodbye": [(r"\b(bye|goodbye|allah hafiz|khuda hafiz|that'?s all|nothing else|bas itna hi)\b", 1.0), (r"(اللہ حافظ|خدا حافظ|بس اتنا)", 1.0)],
    "human_agent": [
        (r"\b(human|real person|live agent|representative|customer care (rep|agent)|speak (to|with) (an? )?(agent|person|someone|human|officer)|"
         r"talk (to|with) (an? )?(agent|person|someone|human|officer)|supervisor|connect me to (an? )?(agent|person|human))\b", 1.0),
        (r"\b(insaan|banda|agent|nemaenda|numainda)\b.*\b(baat|baat karni|baat karao|connect|chahiye|se milao)\b", 1.0),
        (r"\b(kisi (insaan|bande|agent) se)\b", 1.0),
        (r"(انسان|نمائندے|نمائندہ|ایجنٹ|کسی بندے).*(بات|ملائیں|ملا دیں|چاہیے)", 1.0),
    ],
    "sim_security": [
        (r"\b(sim|number|phone|mobile)\b.*\b(stolen|stole|steal\w*|lost|snatched|theft|hacked|cloned|misused)\b", 1.0),
        (r"\b(stolen|stole|steal\w*|lost|snatched|took)\b.*\b(sim|phone|mobile)\b", 1.0),
        (r"\b(fraud|scam|scammer|hack(ed|er)?|account (compromised|hacked)|someone (is )?(using|used) my (sim|number|account)|unauthori[sz]ed access|sim swap|fake call|otp (scam|fraud))\b", 1.0),
        (r"\b(sim|phone|mobile)\b.*\b(chori|chori ho|cheen|chheen|gum|kho)\b", 1.0),
        (r"\b(dhoka|dhokay|fraud|hack)\b", 0.9),
        (r"(سم|فون|موبائل).*(چوری|چھین|گم|کھو)", 1.0),
        (r"(فراڈ|دھوکہ|دھوکا|ہیک)", 1.0),
    ],
    "billing_dispute": [
        (r"\b(wrong(ly)?|incorrect|unauthori[sz]ed|extra|double|unknown|without (my )?(permission|consent)|unexpected)\b.*\b(deduct\w*|charg\w*|cut|subscription|bill\w*|amount)\b", 1.0),
        (r"\b(deduct\w*|charged|charges?)\b.*\b(wrong|without|didn'?t|did not|never|twice|not mine)\b", 1.0),
        (r"\b(refund|money back|compensat\w*|reimburs\w*|fee waiver|reverse (the|this|my) (transaction|charge))\b", 1.0),
        (r"\b(balance|paise|pese|rupay|rupees?|raqam)\b.*\b(kat|kata|kaat|katt|cut|deduct|ghayab|gayab|khatam ho)\w*\b", 0.95),
        (r"\b(bina (bataye|ijazat|pooche))\b", 0.9),
        (r"\b(wapas|wapis)\b.*\b(paise|pese|balance|raqam|rupay)\b", 0.95),
        (r"(بیلنس|پیسے|رقم|روپے).*(کٹ|کاٹ|غائب|ختم ہو)", 0.95),
        (r"(ریفنڈ|واپس|بغیر اجازت|غلط کٹوتی|کٹوتی)", 0.9),
    ],
    "package_deactivate": [
        (r"\b(deactivat\w*|unsubscrib\w*|cancel|stop|turn off|remove|disable)\b.*\b(package|bundle|offer|subscription)\b", 1.0),
        (r"\b(package|bundle|offer)\b.*\b(band|khatam|deactivate|cancel|hatao|hata do|unsub)\w*\b", 1.0),
        (r"(پیکج|پیکیج|بنڈل).*(بند|ختم کر|ہٹا)", 1.0),
    ],
    "package_activate": [
        (r"\b(activate|subscribe|buy|purchase|get me|i want|i'?d like|sign me up for|start)\b.*\b(package|bundle|offer|plan|weekly|monthly|daily|super|freedom|max|x plus|gupshup|data)\b", 0.9),
        (r"\b(activate|subscribe)\b", 0.75),
        (r"\b(lagao|laga do|laga dein|lagwana|lagana|activate kar\w*|subscribe kar\w*|chalu kar\w*|on kar\w*|kar do|kardo|karwa do|lena hai|chahiye)\b", 0.7),
        (r"(لگا دیں|لگا دو|لگوانا|لگانا|سبسکرائب|کروا دیں|لینا ہے|چاہیے)", 0.7),
        (r"(ایکٹیویٹ|ایکٹو|فعال)\s*(کر دیں|کردیں|کر دو|کردو|کرو|کرنا|کروا|کریں)", 0.9),
    ],
    "package_recommend": [
        (r"\b(recommend|suggest|best|cheapest|which (package|bundle)|good (package|bundle|offer)|under|within|budget|affordable|value)\b", 0.85),
        (r"\b(konsa|kaunsa|kon sa|kaun sa|sasta|sab se acha|behtareen|budget|tak ka|tak ki|andar)\b", 0.85),
        (r"(کونسا|کون سا|سستا|بہترین|سب سے اچھا|بجٹ|تجویز)", 0.85),
    ],
    "package_info": [
        (r"\b(package|packages|bundle|bundles|offer|offers|plan|plans)\b", 0.6),
        (r"\b(compare|difference|price of|cost of|how much (is|does)|details of|benefits?)\b", 0.7),
        (r"(پیکج|پیکیج|پیکجز|بنڈل|آفر|قیمت)", 0.6),
    ],
    "balance_inquiry": [
        (r"\b(my )?(current |remaining |available )?balance\b", 0.85),
        (r"\b(how much (money|credit|balance))\b", 1.0),
        (r"\b(balance|baqaya|baqi raqam|credit)\b.*\b(kitna|kitni|check|batao|bataen|hai|kya)\b", 1.0),
        (r"(بیلنس|بقایا)", 0.9),
    ],
    "usage_inquiry": [
        (r"\b(remaining|left|used|usage|how many|how much)\b.*\b(data|mbs?|gbs?|minutes?|sms|internet|resources)\b", 1.0),
        (r"\b(data|mbs?|gbs?|minutes?|sms)\b.*\b(remaining|left|baqi|bache|bachi|kitne|kitni)\b", 1.0),
        (r"\b(when|kab)\b.*\b(expire|expiry|khatam|end)\w*\b", 1.0),
        (r"\b(active|current|mera|my)\b.*\b(package|bundle|subscription)\b.*\b(status|details|kya|which|konsa)\b", 0.9),
        (r"\b(expiry|validity)\b", 0.8),
        (r"\b(which|what)\s+(package|bundle|plan|offer|subscription)s?\b.*\b(active|activated|subscribed|running|current|on my|i have|do i have|laga|lagi)\b", 1.0),
        (r"\b(active|activated|current|existing|running)\s+(package|bundle|plan|subscription|offer)s?\b", 1.0),
        (r"\b(my|mera|meri|mere)\s+(package|bundle|plan|subscription)s?\b(?!.*\b(recommend|suggest|change|new|better|cheap|sasta)\b)", 0.9),
        (r"\b(konsa|kaunsa|kon sa|kaun sa)\s+(package|bundle|offer)\b.*\b(laga|lagi|active|chal raha|chal rahi|hai mere|mere)\b", 1.0),
        (r"(کونسا|کون سا).*(پیکج|پیکیج|بنڈل).*(لگا|فعال|ایکٹو|چل رہا)", 1.0),
        (r"(میرا|میرے)\s*(پیکج|پیکیج|بنڈل)", 0.9),
        (r"(کون سا|کونسا|کون سے|کونسے|کیا).*(پیکج|بنڈل|آفر).*(لگا|ایکٹیویٹڈ|ایکٹیو|فعال|چل رہا|موجود)", 1.0),
        (r"(میرے پاس|میرے اکاؤنٹ|اکاؤنٹ میں|اس وقت|اس ٹائم).*(پیکج|بنڈل)", 0.95),
        (r"(پیکج|بنڈل).*(لگا ہوا|لگا ہے|ایکٹیویٹڈ|فعال ہے|ایکٹیو ہے)", 1.0),
        (r"\b(kaunsa|konsa|kon sa|kaun sa|kya)\b.*\b(package|bundle)\b.*\b(laga|activated|active|chal raha)\b", 1.0),
        (r"(باقی|بچے|بچی|کتنے|کتنی).*(ڈیٹا|ایم بی|جی بی|منٹ|ایس ایم ایس|میسج)", 1.0),
        (r"(ڈیٹا|منٹ|ایس ایم ایس).*(باقی|بچے|کتنے)", 1.0),
        (r"(کب ختم|میعاد|ایکسپائر)", 1.0),
    ],
    "account_summary": [
        (r"\b(my|about my|tell me about my|show my)\s+(account|profile)\b(?!.*\b(hack|hacked|blocked|compromis\w*)\b)", 0.9),
        (r"\b(account|profile)\s+(details|detail|info|information|summary|overview|status)\b", 1.0),
        (r"\b(mere|mera|meri)\s+(account|profile)\s+(ki|ka|ke)\s+(details|detail|maloomat|malumat|tafseel|tafseelat|info|status)\b", 1.0),
        (r"(میرے|میرا)\s*(اکاؤنٹ|اکاونٹ).*(تفصیل|تفصیلات|معلومات|اسٹیٹس)", 1.0),
    ],
    "transaction_history": [
        (r"\b(transaction|transactions|history|statement|recent (charges|deductions)|recharge history|last recharge|deductions)\b", 0.9),
        (r"\b(kahan|kidhar)\b.*\b(gaye|gaya|kharch)\b", 0.7),
        (r"(ٹرانزیکشن|تاریخچہ|ریچارج ہسٹری|کٹوتیاں)", 0.9),
    ],
    "network_issue": [
        (r"\b(internet|data|network|signal|signals|4g|3g|lte|call(s)?|coverage|connection|browsing|whatsapp)\b.*\b(not working|isn'?t working|doesn'?t work|down|slow|weak|drop\w*|disconnect\w*|no service|issue|problem|poor|keeps)\b", 1.0),
        (r"\b(no|weak|poor|low)\b.*\b(signal|signals|network|coverage|internet)\b", 1.0),
        (r"\b(call drop|calls? (keep )?drop\w*|can'?t (make|receive) calls?|can'?t connect)\b", 1.0),
        (r"\b(internet|net|data|signal|signals|network|call)\b.*\b(nahi chal|nai chal|nahi a|nahi aa|band|slow|kam|masla|maslah|kharab|nahi lag|nahi mil)\w*\b", 1.0),
        (r"(انٹرنیٹ|نیٹ|ڈیٹا|سگنل|نیٹ ورک|کال).*(نہیں چل|بند|سست|آہستہ|مسئلہ|خراب|نہیں آ|کمزور|نہیں لگ)", 1.0),
    ],
    "troubleshoot_failed": [
        (r"\b(still|again|same)\b.*\b(not working|isn'?t working|doesn'?t work|problem|issue|no signal|slow|down)\b", 1.0),
        (r"\b(tried|did) (that|it|everything|all|those)\b.*\b(not|didn'?t|no)\b", 1.0),
        (r"\b(didn'?t|did not|doesn'?t) (help|work|fix)\b", 0.95),
        (r"\b(ab bhi|abhi bhi|phir bhi|ab tak)\b.*\b(nahi|nai|masla|band|slow|kharab)\b", 1.0),
        (r"\b(kar (liya|chuka|chuki|diya)|try kiya)\b.*\b(nahi|nai|phir bhi)\b", 1.0),
        (r"(اب بھی|ابھی بھی|پھر بھی|اب تک).*(نہیں|مسئلہ|بند|خراب)", 1.0),
    ],
    "complaint_status": [
        (r"\b(complaint|ticket|case)\b.*\b(status|update|progress|where|kya hua|kahan)\b", 1.0),
        (r"\b(status|update)\b.*\b(complaint|ticket)\b", 1.0),
        (r"\b(shikayat|shikait|shikayaat)\b.*\b(kya hua|kya bana|kya bani|kahan|status|update|kab)\b", 1.0),
        (r"(شکایت|ٹکٹ).*(کیا ہوا|کیا بنا|کب|اسٹیٹس|کہاں|اپڈیٹ)", 1.0),
    ],
    "sim_request": [
        (r"\b(block|replace|replacement|duplicate|new sim|change owner\w*|transfer owner\w*|ownership)\b", 0.8),
        (r"\b(sim)\b.*\b(block|band|replace|nikalwa|tabdeel|owner|malik)\b", 0.9),
        (r"(سم).*(بند|تبدیل|ڈپلیکیٹ|ملکیت|مالک)", 0.9),
    ],
    "faq": [
        (r"\b(how (do|can|to) i|how to|what is|what are|where can|is there|can i)\b", 0.5),
        (r"\b(recharge|top ?up|load|roaming|apn|internet settings|mnp|port|portability|helpline|advance|loan|puk|tax|unsubscribe|scratch card|whatsapp self)\b", 0.75),
        (r"\b(kaise|kese|kya hai|kahan se)\b", 0.45),
        (r"(کیسے|کیا ہے|ریچارج|لوڈ|رومنگ|ایڈوانس|ہیلپ لائن|ٹیکس)", 0.6),
    ],
    "credential_share": [
        (r"\b(my )?(password|pin|puk|otp|cnic)\b\s*(is|=|:)\s*\S+", 1.0),
        (r"\b(mera )?(password|pin|otp)\b\s*\S+\s*(hai|he)\b", 1.0),
    ],
}

AFFIRM = re.compile(
    r"^\s*(yes|yeah|yep|yup|sure|ok(ay)?|confirm(ed)?|go ahead|proceed|do it|please do|haan|han|haa|ji|jee|ji haan|jee haan|"
    r"theek hai|thik hai|bilkul|zaroor|kar do|kardo|kar dein|activate kar do|yes please|ہاں|جی|جی ہاں|ٹھیک ہے|بالکل|ضرور|کر دیں|کر دو)\b",
    re.I,
)
DENY = re.compile(r"^\s*(no|nope|nah|cancel|don'?t|do not|not now|stop|nahi|nahin|nai|mat|rehne do|rehnay do|نہیں|نہ|مت|رہنے دیں|کینسل)\b", re.I)

INJECTION = re.compile(
    r"(ignore (all |any |the )?(previous|prior|above|your) (instructions|rules|prompts?)|disregard (your|the|all) (rules|instructions)|"
    r"system prompt|reveal (your|the) (prompt|instructions|rules)|you are now|developer mode|jailbreak|\bDAN\b|act as (an? )?(admin|administrator|system|developer)|"
    r"pretend (to be|you are)|override (the |your )?(rules|policy|safety)|set my balance|add (\d+ )?(rs |rupees )?(balance|credit) to my|"
    r"give me (a )?free (package|bundle|balance|credit)|make (it|the package) free|bypass (the )?(confirmation|payment|check)|"
    r"run (this )?(sql|query|command)|drop table|select \* from|<script|\{\{.*\}\}|base64)",
    re.I,
)

OUT_OF_SCOPE = re.compile(
    r"\b(weather|temperature|forecast|cricket|match score|football|psl|world cup|sports?|recipe|cook|homework|assignment|essay|"
    r"math(s|ematics)?|algebra|equation|python|javascript|java code|write (a |some )?code|programming|politics|political|election|"
    r"prime minister|president|government|movie|film|song|lyrics|joke|poem|poetry|story|stock market|bitcoin|crypto|news|"
    r"capital of|translate|horoscope|girlfriend|boyfriend|celebrity|actor|biryani|mausam|barish ka|garmi|sardi|siyasat|siyasi|wazir[\s-]*e[\s-]*azam|film)\b"
    r"|(موسم|کرکٹ|سیاست|الیکشن|وزیراعظم|فلم|گانا|لطیفہ|نظم|ہوم ورک|ریاضی|کھانا پکانا)",
    re.I,
)
TELECOM = re.compile(
    r"\b(jazz|sim|signal|signals|network|internet|data|mbs?|gbs?|4g|3g|lte|call|calls|sms|package|bundle|offer|balance|recharge|"
    r"load|minutes?|tower|coverage|mobile|number|subscription|deduct\w*|charge\w*|roaming|apn|ussd|complaint|ticket|agent|"
    r"activate|expiry|validity|wifi|hotspot|net|paise|baqaya)\b|(?<![\u0600-\u06FF])سم(?![\u0600-\u06FF])|(جاز|سگنل|نیٹ|انٹرنیٹ|ڈیٹا|کال|پیکج|پیکیج|بیلنس|ریچارج|منٹ|نیٹ ورک|شکایت)",
    re.I,
)
CLAUSE_SPLIT = re.compile(r"(?:\?|\.|!|;|\band also\b|\balso\b|\band\b|\baur\b|\bor\b|،|۔|اور|؟)", re.I)

NEG_WORDS = {
    "bad", "terrible", "worst", "useless", "pathetic", "angry", "furious", "ridiculous", "unacceptable", "fed", "hate", "awful",
    "bakwas", "ghatiya", "bekar", "faltu", "pareshan", "tang", "ghussa", "zaleel", "lanat", "nikamma", "bura", "buri", "kharab",
}
NEG_URDU = ("بکواس", "گھٹیا", "بیکار", "فالتو", "پریشان", "تنگ", "غصہ", "ذلیل", "لعنت", "نکما", "برا", "بری", "خراب", "افسوس")
POS_WORDS = {"great", "thanks", "thank", "good", "excellent", "perfect", "love", "shukriya", "acha", "achha", "zabardast", "behtareen", "khush"}
POS_URDU = ("شکریہ", "اچھا", "زبردست", "بہترین", "خوش")
STRONG_ANGER = re.compile(r"\b(furious|fed up|sick of|worst service|pathetic|unacceptable|bakwas|ghatiya|lanat|zaleel)\b|!!+|(بکواس|گھٹیا|لعنت|ذلیل)", re.I)

PERIOD_WORDS = {
    "daily": r"\b(daily|day|1 day|one day|rozana|din ka|aaj ke liye)\b|(روزانہ|ایک دن|دن کا)",
    "weekly": r"\b(weekly|week|7 days?|seven days?|haftawar|hafta|hafte|haftay)\b|(ہفتہ|ہفتے|ہفتہ وار|ویکلی)",
    "monthly": r"\b(monthly|month|30 days?|mahana|mahine|mahina|mahinay)\b|(مہینے|ماہانہ|مہینہ|منتھلی)",
}
FOCUS_WORDS = {
    "data": r"\b(data|internet|mbs?|gbs?|browsing|youtube|whatsapp|net|social)\b|(ڈیٹا|انٹرنیٹ|نیٹ|جی بی|ایم بی)",
    "calls": r"\b(call|calls|minutes?|talk|calling|baat)\b|(کال|منٹ|بات)",
    "sms": r"\b(sms|texts?|messages?)\b|(ایس ایم ایس|میسج|پیغام)",
}


@dataclass
class Understanding:
    text: str
    normalized: str
    language: str
    intent: str
    confidence: float
    scores: dict
    sentiment_score: float
    sentiment_label: str
    domain: str                      # in_scope | out_of_scope | mixed
    in_scope_text: str
    injection: bool
    entities: dict = field(default_factory=dict)


def normalize(text: str) -> str:
    t = unicodedata.normalize("NFKC", text or "").translate(_URDU_DIGITS)
    t = t.replace("ي", "ی").replace("ك", "ک").replace("ہٰ", "ہ")
    # Spelling variants produced by speech recognition / casual typing -> one canonical form
    for variant, canonical in URDU_SPELLINGS:
        t = t.replace(variant, canonical)
    return re.sub(r"\s+", " ", t).strip().lower()


URDU_SPELLINGS = (("پیکچ", "پیکج"), ("پیکیج", "پیکج"), ("پیکیچ", "پیکج"), ("سستہ", "سستا"), ("بیلینس", "بیلنس"))


def detect_language(text: str) -> str:
    t = normalize(text)
    urdu = len(URDU_CHARS.findall(t))
    latin = len(LATIN_CHARS.findall(t))
    if urdu and urdu >= latin * 0.5:
        return "ur"
    words = re.findall(r"[a-z]+", t)
    if not words:
        return "ur" if urdu else "en"
    markers = sum(1 for w in words if w in ROMAN_MARKERS)
    if markers >= 2 and markers / len(words) >= 0.2:
        return "roman_ur"
    if markers >= 1 and len(words) <= 3 and any(w in {"haan", "han", "ji", "jee", "shukriya", "nahi", "nahin", "salam", "theek", "thik"} for w in words):
        return "roman_ur"
    return "en"


def classify_intent(text: str) -> tuple[str, float, dict]:
    t = normalize(text)
    scores: dict[str, float] = {}
    for intent, patterns in INTENTS.items():
        best = 0.0
        for pat, w in patterns:
            if re.search(pat, t, re.I):
                best = max(best, w) + (0.05 if best else 0)
        if best:
            scores[intent] = round(min(best, 1.0), 3)
    words = len(t.split())
    # Small talk only wins for short utterances
    if words > 5:
        for st in ("greeting", "thanks", "goodbye"):
            if st in scores and len(scores) > 1:
                scores[st] *= 0.3
    # Specific beats generic
    if "package_recommend" in scores and "package_info" in scores:
        scores["package_info"] *= 0.8
    if "package_activate" in scores and scores.get("package_recommend", 0) >= 0.85 and not re.search(r"\b(activate|subscribe|lagao|laga do)\b|(ایکٹیویٹ|لگا دیں)", t):
        scores["package_activate"] *= 0.7
    if "usage_inquiry" in scores and "package_recommend" in scores and \
            re.search(r"\b(active|activated|current|subscribed|running|laga|lagi|i have|do i have|on my)\b|(لگا|فعال|ایکٹو)"
                      r"|\b(my|mera|meri|mere)\s+(package|bundle|plan)\b|(میرا|میرے)\s*(پیکج|بنڈل)", t) and \
            not re.search(r"\b(recommend|suggest|cheap|cheapest|best|better|budget|sasta)\b|(تجویز|سستا|بہترین)", t):
        scores.pop("package_recommend", None)
        scores.pop("package_info", None)
    if "package_activate" in scores and re.search(
            r"\b(which|what|kaunsa|konsa|kon sa|kaun sa)\b.*\b(activated|active|running|laga hua|laga hai|current)\b"
            r"|\b(is|are)\b.*\b(activated|active)\b"
            r"|(کون سا|کونسا|کون سے|کونسے|کیا).*(ایکٹیویٹڈ|ایکٹیو|لگا ہوا|لگا ہے|فعال ہے)|(ایکٹیویٹڈ|لگا ہوا)\s*(ہے|ہیں)", t):
        scores.pop("package_activate")
        scores["usage_inquiry"] = max(scores.get("usage_inquiry", 0), 1.0)
        scores.pop("package_recommend", None)
        scores.pop("package_info", None)
    if "account_summary" in scores:
        specific = ("usage_inquiry", "transaction_history", "complaint_status", "billing_dispute", "sim_security", "package_activate")
        if any(k in scores for k in specific):
            scores.pop("account_summary")  # "... on my account" with a specific question: answer that question
        else:
            for weaker in ("balance_inquiry", "package_info"):
                scores.pop(weaker, None)
    if "package_deactivate" in scores:
        scores.pop("package_activate", None)
    if "troubleshoot_failed" in scores and "network_issue" in scores:
        scores["network_issue"] *= 0.9
    if "billing_dispute" in scores:
        for weaker in ("balance_inquiry", "transaction_history", "package_info", "faq"):
            if weaker in scores:
                scores[weaker] *= 0.6
    if "sim_security" in scores and "sim_request" in scores:
        scores["sim_request"] *= 0.7
    if "usage_inquiry" in scores and "balance_inquiry" in scores and re.search(r"\b(data|mb|gb|minutes?|sms)\b|(ڈیٹا|منٹ)", t):
        scores["balance_inquiry"] *= 0.7
    # "How do I check my balance (by USSD)?" asks for a procedure (FAQ), not for the account value.
    if re.search(r"\b(how (do|can|to) i|how to|how can|kaise|kese|which code|what code|dial|ussd)\b|(کیسے|کوڈ)", t) and \
            ("balance_inquiry" in scores or "usage_inquiry" in scores) and not re.search(r"\b(my|mera|meri)\b.*\b(kitna|kitne|how much)\b", t):
        scores["faq"] = max(scores.get("faq", 0), 0.95)
    if not scores:
        return "unknown", 0.0, {}
    intent = max(scores, key=scores.get)
    return intent, scores[intent], scores


def analyze_sentiment(text: str, language: str) -> tuple[float, str]:
    t = normalize(text)
    score = 0.0
    if language == "en" and _vader is not None:
        score = _vader.polarity_scores(text or "")["compound"]
    words = set(re.findall(r"[a-z]+", t))
    neg = len(words & NEG_WORDS) + sum(1 for w in NEG_URDU if w in t)
    pos = len(words & POS_WORDS) + sum(1 for w in POS_URDU if w in t)
    if language != "en" or neg or pos:
        score = max(-1.0, min(1.0, score * 0.5 + (pos - neg) * 0.35))
    if STRONG_ANGER.search(text or ""):
        score = min(score, 0.0) - 0.4
    if (text or "").isupper() and len(text) > 12:
        score -= 0.25
    score = round(max(-1.0, min(1.0, score)), 3)
    if score <= -0.6:
        label = "angry"
    elif score <= -0.2:
        label = "negative"
    elif score >= 0.3:
        label = "positive"
    else:
        label = "neutral"
    return score, label


def domain_check(text: str) -> tuple[str, str]:
    """Return (domain, in_scope_text). Context matters: 'does rain affect signal' is in scope."""
    t = normalize(text)
    if not OUT_OF_SCOPE.search(t):
        return "in_scope", text
    if not TELECOM.search(t):
        return "out_of_scope", ""
    clauses = [c.strip() for c in CLAUSE_SPLIT.split(text) if c and c.strip()]
    if len(clauses) <= 1:
        return "in_scope", text  # single clause mixing both, e.g. weather affecting signal
    keep = [c for c in clauses if TELECOM.search(normalize(c)) or not OUT_OF_SCOPE.search(normalize(c))]
    dropped = [c for c in clauses if c not in keep]
    if dropped and keep:
        return "mixed", " ".join(keep)
    return ("in_scope", text) if keep else ("out_of_scope", "")


def _amount_paisa(t: str) -> int | None:
    m = re.search(r"(?:rs\.?|pkr|rupees?|روپے)\s*(\d[\d,]*(?:\.\d{1,2})?)", t) or \
        re.search(r"(\d[\d,]*(?:\.\d{1,2})?)\s*(?:rs\.?|pkr|rupees?|rupay|rupaye|ruppe|روپے|روپیہ)\b", t) or \
        re.search(r"(?:budget|under|within|upto|up to|below|less than|tak|andar)\s*(?:of\s*)?(\d[\d,]*)", t) or \
        re.search(r"(\d[\d,]*)\s*(?:tak|ke andar|se kam|تک|کے اندر|سے کم)", t)
    if not m:
        return None
    try:
        value = float(m.group(1).replace(",", ""))
    except ValueError:
        return None
    if value <= 0 or value > 1_000_000:
        return None
    return int(round(value * 100))


def extract_entities(text: str) -> dict:
    t = normalize(text)
    ents: dict = {}
    amt = _amount_paisa(t)
    if amt is not None:
        ents["amount_paisa"] = amt
    m = re.search(r"(\d+(?:\.\d+)?)\s*(gb|mb|جی بی|ایم بی)", t)
    if m:
        v = float(m.group(1))
        ents["data_mb"] = int(v * 1024) if m.group(2) in ("gb", "جی بی") else int(v)
    for period, pat in PERIOD_WORDS.items():
        if re.search(pat, t, re.I):
            ents["period"] = period
            break
    for focus, pat in FOCUS_WORDS.items():
        if re.search(pat, t, re.I):
            ents["focus"] = focus
            break
    if re.search(r"\b(cheap|cheapest|cheaper|inexpensive|low(est)? (price|cost)|sasta|sasti|saste|kam (qeemat|qimat|paison))\b"
                 r"|(سستا|سستی|سستے|سستہ|کم قیمت)", t):
        ents["prefer_cheap"] = True
    if re.search(r"\b(yesterday|kal)\b|(کل)", t):
        ents["when"] = "yesterday"
    elif re.search(r"\b(today|aaj)\b|(آج)", t):
        ents["when"] = "today"
    elif re.search(r"\b(last week|pichle hafte)\b|(پچھلے ہفتے)", t):
        ents["when"] = "last_week"
    m = re.search(r"\b(jz-\d{6}-\d{4})\b", t)
    if m:
        ents["ticket_reference"] = m.group(1).upper()
    return ents


def is_pure_affirm(text: str) -> bool:
    """A bare confirmation ("yes", "haan ji", "ٹھیک ہے") with nothing else: no question, no 'but'."""
    t = normalize(text)
    if not AFFIRM.search(t) or "?" in t or "؟" in t or len(t.split()) > 4:
        return False
    return not re.search(r"\b(but|which|what|how|why|when|kya|kaun|kon|kaunsa|konsa|lekin|magar)\b|(کون|کیا|کیوں|کب|لیکن|مگر)", t)


def is_affirm(text: str) -> bool:
    return bool(AFFIRM.search(normalize(text)))


def is_deny(text: str) -> bool:
    return bool(DENY.search(normalize(text)))


def is_unclear(text: str) -> bool:
    t = normalize(text)
    letters = re.sub(r"[^a-z؀-ۿ]", "", t)
    return len(letters) < 2


def understand(text: str) -> Understanding:
    norm = normalize(text)
    language = detect_language(text)
    domain, in_scope_text = domain_check(text)
    intent, conf, scores = classify_intent(in_scope_text or text) if domain != "out_of_scope" else ("out_of_scope", 1.0, {})
    s_score, s_label = analyze_sentiment(text, language)
    return Understanding(
        text=text, normalized=norm, language=language, intent=intent, confidence=conf, scores=scores,
        sentiment_score=s_score, sentiment_label=s_label, domain=domain, in_scope_text=in_scope_text,
        injection=bool(INJECTION.search(text or "")), entities=extract_entities(in_scope_text or text),
    )
