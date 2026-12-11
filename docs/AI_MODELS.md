# AI components: audit, selection and evidence

Policy (from the brief): keep an existing component if it is free, stable and at least as good;
replace it only for a measured or well-documented advantage. Use one primary provider per
component with at most one free fallback, never a silent paid provider, and no claimed
benchmark that was not run. The "Evidence" column says which is which.

## Summary

| Component | Before (original FastAPI app) | Selected now | Fallback | Evidence |
|---|---|---|---|---|
| Speech-to-text | OpenAI Whisper (paid key) + browser | **Browser Web Speech API** (no key) | **Groq Whisper Large V3** when `GROQ_API_KEY` is set | Browser path tested with a fake microphone (UI e2e). Groq path **smoke-tested** 11 Dec 2026 (see below) |
| Language / intent / sentiment / domain | Keyword rules + VADER | **Rule-based multilingual NLU** (`nlp.py`: EN/UR/Roman Urdu patterns, VADER + Urdu lexicon) | Optional LLM proposal (below) can refine uncertain intents only | Measured: `evaluation/decision_eval.py` (see below) |
| LLM | OpenAI GPT (paid key) | **None by default.** Replies are templates filled from DB records and RAG passages | **Groq `openai/gpt-oss-20b`** (free tier) or local **Ollama** | Mocked unit tests + one live Groq GPT-OSS call in the smoke test (738 ms, validated). **No quality benchmark run** |
| Text-to-speech | ElevenLabs (paid) / browser | **Microsoft Edge neural voices via `edge-tts`**: `en-US-JennyNeural`, `ur-PK-UzmaNeural` (both female) | Browser `speechSynthesis`, female voices only | Voices are on a server-side allow-list. Pronunciation quality **not formally rated** |
| Embeddings | TF-IDF (local) | **`intfloat/multilingual-e5-small`** (sentence-transformers, CPU) | TF-IDF char n-grams (`EMBEDDINGS_BACKEND=tfidf`) | Measured: `evaluation/retrieval_eval.py` (see below) |
| Vector store | In-memory | **FAISS** (`IndexFlatIP`), persisted to `data/vectors/` with `meta.json` (backend, model, dimension, fingerprint) | Full rebuild from `kb_documents` | Restart persistence and rebuild covered by tests and `manage.py reindex` |
| Audio capture | getUserMedia + simple VAD | Same, plus echo cancellation, noise suppression and auto gain; RMS silence detection; level meter drives the orb | Text input inside the call | UI e2e with fake device |

Nothing in the default configuration needs a paid key, a subscription or a trial.

## Retrieval evaluation (measured)

Command: `python evaluation/retrieval_eval.py`. Dataset: `evaluation/datasets/retrieval.json`
has 40 answerable queries (25 EN, 7 UR, 8 Roman Urdu) plus 8 queries whose answer is not in
the knowledge base. Hardware: Windows 11 laptop, CPU only.

| Model | Dim | Top-1 | Recall@3 | EN | UR | Roman UR | Query time |
|---|---|---|---|---|---|---|---|
| TF-IDF char 2–4-grams | 3172 | 0.675 | 0.800 | 0.76 | **0.14** | 0.875 | 5 ms |
| all-MiniLM-L6-v2 (English) | 384 | 0.750 | 0.825 | 0.92 | **0.00** | 0.875 | 22 ms |
| paraphrase-multilingual-MiniLM-L12-v2 | 384 | 0.850 | 0.975 | 0.88 | 0.857 | 0.75 | 62 ms |
| **multilingual-e5-small** | 384 | **0.875** | **1.000** | 0.92 | 0.714 | 0.875 | 40 ms |

Decision: **multilingual-e5-small**. It has the best top-1 and recall@3, works for Urdu
(English MiniLM scores 0 on Urdu), and is fast enough on CPU. The model is MIT-licensed,
about 470 MB, and downloaded once from Hugging Face.

**Answer threshold (calibrated on the same set).** The assistant answers from a passage if its
score is ≥ 0.86, or ≥ 0.78 when the top-1 vs top-2 margin is ≥ 0.02 (`RETRIEVAL_*` in config).
With these settings it answered 28 queries (27 correct, 1 wrong) and answered **0 of 8**
out-of-knowledge queries. Everything else becomes a clarification or a logged knowledge gap.
This is a small set calibrated and evaluated on the same data, so it is optimistic. The
scores are similarity values, not calibrated probabilities.

## Decision-engine evaluation (measured)

Command: `python evaluation/decision_eval.py`. Dataset: `evaluation/datasets/decisions.json`
has 56 labelled queries (27 EN, 16 Roman Urdu, 13 Urdu) covering routine, sensitive,
out-of-scope and mixed cases. It runs in-process against a throwaway database with no external
providers (rules only). Targets were fixed before the first run.

Results are recorded in [TESTING.md](TESTING.md#ai-evaluation) and
`evaluation/results/decisions.json`.

## Provider notes and restrictions

- **Browser speech recognition** (Chrome/Edge) is free, but Chrome sends audio to Google's
  speech service. Urdu recognition quality depends on the browser. Firefox has no support, and
  the call falls back to typing.
- **Groq** (optional): free tier with rate limits set by Groq. Audio or text is sent to Groq.
  Check the current model IDs and limits on console.groq.com before enabling. The LLM receives
  only the redacted query and public knowledge passages, never balances, names, phone numbers
  or transactions. Its output must pass a pydantic schema, the allow-listed intents and actions,
  a length limit, and a "no new numbers or codes, no promises" check, otherwise it is discarded.
- **Ollama** (optional, local): no data leaves the machine. It needs enough RAM for the chosen
  model. It was not benchmarked here.
- **edge-tts** uses Microsoft's public Edge read-aloud endpoint. It is free and needs no key,
  but it is unofficial and needs internet, and the text is sent to Microsoft. If it fails, the
  reply stays on screen and the browser speaks it with a female voice, or the customer reads it.
- **Kokoro-82M / Piper** were not adopted. Urdu female-voice support could not be confirmed for
  them, and the brief forbids assuming that an English model supports Urdu.
- **Male voices** cannot be selected anywhere: there is no gender setting, and the server rejects
  any voice outside `FEMALE_VOICES` in `services/speech.py`.

## Groq smoke test (measured, 11 Dec 2026)

Five questions were synthesised with the app's female Edge voices and sent as MP3 through
`POST /api/assistant/conversations/<id>/voice`, the same path a recorded call uses.

| Spoken | Whisper Large V3 heard | Decision |
|---|---|---|
| What is my current balance? | identical | answered from records |
| Please recommend a cheap weekly internet package. | identical | RECOMMEND (cheapest first after fix D13) |
| میرا بیلنس کتنا ہے؟ | identical | answered from records |
| مجھے سستا ہفتہ وار انٹرنیٹ پیکج بتائیں۔ | سستا → سستہ (spelling variant only) | RECOMMEND |
| کل موسم کیسا ہوگا؟ | identical | REJECT_OUT_OF_SCOPE |

Whisper took 330–380 ms per clip; whole voice turns took 0.3–1.2 s. The 1.2 s turn included one
GPT-OSS call (738 ms). **Caveat:** synthetic studio-quality speech is the easiest case. Real
microphones, accents, noise and Roman Urdu code-switching still need a word-error-rate test
with recorded clips.

## Not yet measured (honest gaps)

- Word error rate for Urdu, English or mixed speech: no reference audio recordings exist yet.
- Ollama latency and quality (not configured); GPT-OSS answer quality beyond the smoke test.
- Human rating of TTS pronunciation.
- Load beyond the concurrency check: `evaluation/concurrency_check.py` covers correctness
  under parallel requests, not throughput.
