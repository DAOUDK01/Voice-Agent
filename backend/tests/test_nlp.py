"""Module 3/4 unit tests: intent detection, sentiment, sensitive topics, unclear speech, PII redaction."""
import pytest

from app.services import nlp


@pytest.mark.parametrize("text,intent", [
    ("Where is my package?", "order_status"),
    ("I want my money back for this jacket", "returns_refunds"),
    ("I was charged twice on my card", "billing"),
    ("I forgot my password and can't log in", "account"),
    ("Can I talk to a real person?", "human_agent"),
    ("Hello", "greeting"),
    ("thank you so much", "thanks"),
    ("bye", "goodbye"),
    ("The app keeps crashing with an error", "technical_support"),
    ("Can I cancel my order?", "order_change"),
])
def test_detect_intent(text, intent):
    assert nlp.detect_intent(text).intent == intent


def test_unknown_intent_is_general():
    r = nlp.detect_intent("purple elephants dancing")
    assert r.intent == "general_inquiry" and r.category == "General"


def test_sentiment_labels():
    assert nlp.analyze_sentiment("Thanks, this is great, I love it").label == "positive"
    assert nlp.analyze_sentiment("How do I reset my password?").label == "neutral"
    angry = nlp.analyze_sentiment("This is ridiculous! Worst service ever, I am furious!!")
    assert angry.label == "angry" and angry.score <= -0.55


def test_sensitive_keyword_detection_whole_words():
    kws = ["lawyer", "sue", "fraud"]
    assert nlp.find_sensitive("I will call my lawyer", kws) == ["lawyer"]
    assert nlp.find_sensitive("I want to pursue a refund", kws) == []  # 'sue' inside 'pursue' must not match
    assert nlp.find_sensitive("This is FRAUD", kws) == ["fraud"]


@pytest.mark.parametrize("text,unclear", [("", True), ("   ", True), ("uh", True), ("%%% ###", True),
                                          ("hi", False), ("where is my order", False)])
def test_unclear_speech(text, unclear):
    assert nlp.is_unclear(text) is unclear


def test_affirmative_negative():
    assert nlp.is_affirmative("yes please") and nlp.is_affirmative("Sure, go ahead")
    assert nlp.is_negative("no thanks") and not nlp.is_affirmative("no")


def test_pii_redaction():
    out = nlp.redact_pii("email me at john.doe@mail.com or call +92 300 1234567, card 4111 1111 1111 1111")
    assert "john.doe" not in out and "4111" not in out and "1234567" not in out
    assert "[email]" in out and "[card]" in out
