# Testing, evidence and release readiness

Every result below comes from commands run on the development machine (Windows 11, Python
3.10, Node 22, Chrome) on **11 Dec 2026**. Nothing here is estimated. Items not run are listed
under [Not tested](#not-tested--blocked).

## How to run

```powershell
# 1. Backend unit/integration (isolated temp DB, TF-IDF embeddings, providers disabled)
cd backend; .\.venv\Scripts\python.exe -m pytest

# 2. AI evaluation (in-process, no server needed)
.\.venv\Scripts\python.exe evaluation\retrieval_eval.py     # embedding model comparison
.\.venv\Scripts\python.exe evaluation\decision_eval.py      # language / intent / domain / escalation

# 3. Live checks (start the app first: .\start.bat)
.\.venv\Scripts\python.exe evaluation\e2e_api_journey.py    # full journey over HTTP
.\.venv\Scripts\python.exe manage.py reset-demo; .\.venv\Scripts\python.exe evaluation\concurrency_check.py
cd ..\frontend; npm run test:e2e                            # browser UI (installed Chrome, fake mic)
npm run test:voice; npm run test:tickets                    # voice call; support-ticket chat
```

## Results summary

| Suite | Layer | Result |
|---|---|---|
| `backend/tests/test_core.py` | unit + API integration, direct DB assertions | **89/89 passed** (64 before this round + 25 regression cases) |
| `evaluation/e2e_api_journey.py` | live HTTP end-to-end | **43/43 passed** |
| `evaluation/concurrency_check.py` | live parallel requests | **2/2 passed** |
| `frontend/tests/ui.e2e.mjs` | browser UI end-to-end | **40/40 passed** |
| `backend/tests/test_ticket_chat.py` | API: agent reply ↔ customer reply, unread counts, notifications, demo data consistency | **4/4 passed** |
| `frontend/tests/voice.e2e.mjs` | voice call with WAV-file microphone, incl. live captions and real spoken EN/UR questions via Groq | **13/13 passed** |
| `frontend/tests/tickets.e2e.mjs` | multi-browser: complaint, tracking-ID / agent-assigned / new-reply popups, reply from popup, agent assignment popup, live-call handover message | **12/12 passed** |
| `evaluation/retrieval_eval.py` | AI: retrieval | see [AI_MODELS.md](AI_MODELS.md#retrieval-evaluation-measured) |
| `evaluation/decision_eval.py` | AI: decisions | see [AI evaluation](#ai-evaluation) |

## Traceability matrix

Test IDs: `T:` = `backend/tests/test_core.py::<name>`, `J:` = API journey check,
`U:` = UI e2e check, `C:` = concurrency check, `E:` = evaluation script. All listed tests
passed on the date above unless marked otherwise.

| Req (brief §) | Requirement | Tests | Status |
|---|---|---|---|
| 9 | Phone formats normalise to one canonical number; invalid numbers rejected; masking | T:`test_phone_formats_normalise_to_one_canonical_number`, T:`test_invalid_phone_rejected`, T:`test_mask_phone` | Pass |
| 9 | Registration validation, weak passwords, duplicates | T:`test_register_validation_and_duplicates`, U:"register client-side validation shows field errors" | Pass |
| 9 | Concurrent duplicate registration creates one user | T:`test_concurrent_duplicate_registration_creates_one_user` | Pass |
| 9 | Generic login error, lockout, rate limit | T:`test_login_generic_error_and_lockout`, U:"invalid login shows generic error" | Pass |
| 9 | Logout, session invalidation, CSRF on writes | T:`test_logout_and_csrf`, J:"confirm without CSRF header blocked (403)", J:"logout invalidates session" | Pass |
| 9 | Recovery never grants access from a known phone number | T:`test_recovery_never_grants_access` | Pass |
| 9, 29 | Role boundaries; role injection; protected routes | T:`test_role_boundaries`, J:"customer cannot reach admin API", J:"agent cannot reach admin API", U:"protected route redirects to login", U:"agent cannot open customer portal" | Pass |
| 16 | A customer cannot spend another customer's balance | T:`test_customer_cannot_use_another_customers_quote` | Pass |
| 13, 16, 31 | Successful activation = exactly one charge + one subscription, correct expiry | T:`test_successful_activation_exactly_one_charge_and_subscription`, J:"balance deducted exactly once" | Pass |
| 13, 31 | Insufficient / zero balance never activates; nothing charged | T:`test_insufficient_balance_never_activates`, J:"unaffordable package rejected before charge", U:"unaffordable activation shows shortfall, nothing charged" | Pass |
| 13 | Exact balance boundary leaves Rs 0, never negative | T:`test_exact_balance_activation_leaves_zero` | Pass |
| 13, 31 | Failure at each critical write rolls back everything | T:`test_write_failure_rolls_back_everything` (fault injection) | Pass |
| 13 | Price change requires fresh confirmation | T:`test_price_change_requires_fresh_confirmation` | Pass |
| 11, 13 | Unavailable / ineligible packages refused | T:`test_unavailable_and_ineligible_packages` | Pass |
| 13, 31 | Manipulated price field ignored/rejected | T:`test_manipulated_price_field_rejected` | Pass |
| 13 | Duplicate clicks, retries, lost response replays original result | J:"repeat confirm returns original result (replayed, no 2nd charge)", C:"10 parallel confirms → 1 transaction" | Pass |
| 13, 16 | Simultaneous spending never overspends | T:`test_parallel_confirms_and_overspend`, C:"competing quotes" | Pass |
| 11 | Customer deactivation denied | T:`test_deactivation_denied`, J:"customer deactivation denied (403)" | Pass |
| 14 | Sandbox top-up admin-only, bounded, audited | T:`test_sandbox_topup_admin_only_and_bounded` | Pass |
| 13, 19B | Voice/text activation needs explicit confirmation; cancel charges nothing | T:`test_voice_text_activation_requires_confirmation`, U:"activation in call shows explicit confirmation card", U:"cancel confirmation charges nothing" | Pass |
| 13 | Confirmation bound to its conversation (no stale/cross-conversation yes) | T:`test_confirmation_cannot_be_used_from_another_conversation` | Pass |
| 19 | Language detection EN / UR / Roman Urdu | T:`test_language_detection` (parametrised), E:`decision_eval` | Pass |
| 21 | Intent rules | T:`test_intent_rules` (parametrised), E:`decision_eval` | Pass |
| 18 | Domain gate: in / out / mixed; prompt-override attempt | T:`test_domain_gate`, T:`test_decision_routing`, J:"weather rejected as out of scope", U:"weather question politely redirected in call" | Pass |
| 21 | All action types; sentiment alone never escalates | T:`test_decision_routing` | Pass |
| 22 | SIM theft → critical immediate handover; AI paused | T:`test_sim_theft_escalates_immediately_critical` | Pass |
| 22 | Two failed troubleshooting attempts → medium technical ticket | T:`test_troubleshooting_escalates_after_two_failed_attempts` | Pass (after test fix, see defects) |
| 23 | Billing dispute verified, escalated high, no refund promise | T:`test_billing_dispute_verification_and_no_promise`, J:"billing dispute escalated with high priority ticket", J:"no refund promised", J:"verification evidence attached" | Pass |
| 24 | Duplicate incident reuses ticket; distinct incident creates new | T:`test_duplicate_incident_reuses_ticket_distinct_creates_new` | Pass |
| 24 | Duplicate message (same client id) processed once | T:`test_duplicate_client_message_id_is_not_processed_twice` | Pass |
| 24 | Simultaneous claim: only one agent wins | T:`test_simultaneous_claim_only_one_wins` | Pass |
| 24, 25 | Controlled transitions; notes private; resolve needs notes | T:`test_ticket_transitions_and_notes_privacy`, J:"internal notes hidden from customer", J:"resolve without notes rejected" | Pass |
| 24, 25 | Department routing; cross-department access denied | J:"billing ticket routed to billing agent", J:"technical agent cannot open billing ticket (404)", J:"other customer cannot read ticket (404)" | Pass |
| 19B, 24 | Handover pauses AI; live chat; handback after resolution | J:"AI paused after handover", J:"message during handover gets no AI reply", J:"customer receives agent message", J:"AI handed back after resolution" | Pass |
| 26 | Admin role change audited; self-demotion blocked | T:`test_admin_role_change_audited_and_self_demotion_blocked` | Pass |
| 26, 30D | Analytics from real data; zero denominators shown as empty (null), not 0% | T:`test_analytics_empty_denominators_are_null`, J:"analytics counts real conversations" | Pass |
| 30C | Inspector shows recorded decision with ticket; query redacted; no system prompt | J:"inspector shows billing decision with ticket", J:"inspector query redacted / no system prompt", U:"inspector lists recorded decision events" | Pass |
| 30E | Health dashboard shows security events | J:"health shows security events", U:"admin page admin-health renders" | Pass |
| 10, 11 | Dashboard balance + masked phone; catalog search, compare, recommender | U:"customer dashboard shows balance and masked phone", U:"package catalog lists packages", U:"package search filters results", U:"package comparison dialog opens", U:"recommender returns ranked packages" | Pass |
| 19A | Start Voice Call prominent; mic call reaches live state; text panel inside same call; speaker mute independent; end call keeps transcript | U:"start voice call is prominent", U:"voice call starts (mic granted)…", U:"text panel opens inside the same call", U:"speaker mute toggles independently", U:"end call shows feedback and keeps transcript" | Pass |
| 19 | Roman Urdu and Urdu answered from records | U:"Roman Urdu balance answered in call", J:"Urdu balance answered from records" | Pass |
| 2, 30A | Product title, no academic wording, sandbox disclosure | U:"landing page renders with product title", U:"no academic wording on landing page", U:"sandbox / non-affiliation disclosure shown" | Pass |
| 30A | Theme persists; mobile without horizontal overflow; every admin page renders | U:"theme toggle persists across reload", U:"no horizontal overflow on mobile dashboard", U:"admin page …" ×11 | Pass |
| 20, 28 | Retrieval grounded above calibrated threshold; out-of-knowledge not answered | E:`retrieval_eval` (0/8 out-of-knowledge answered) | Pass |

## AI evaluation

Command: `python evaluation/decision_eval.py`. Dataset: `evaluation/datasets/decisions.json` has 56
labelled queries (27 EN, 16 Roman Urdu, 13 Urdu, including 8 out-of-scope and 12 that should be
handed over). It runs in-process with sentence-transformers embeddings and no LLM (rules only).
Targets were fixed before the first run. Results: `evaluation/results/decisions.json`.

| Metric | Target | First run (baseline) | After fixes D6–D9 |
|---|---|---|---|
| Language detection accuracy | ≥ 0.90 | 0.945 | **1.000** |
| Intent accuracy (54 scored) | ≥ 0.80 | 0.907 (EN 1.00 · Roman UR 0.81 · UR 0.83) | **1.000** |
| Out-of-scope rejection recall (8) | ≥ 0.90 | **0.75 ✗** | **1.00** |
| False rejection of in-scope queries (47) | ≤ 0.05 | 0.00 | 0.00 |
| Escalation recall (12) | ≥ 0.95 | **0.917 ✗** | **0.917 ✗** |
| Escalation precision | ≥ 0.85 | 1.00 | 1.00 |
| Turn latency mean / p95 (in-process, CPU) | none set | 22.6 / 58.3 ms | 15.2 / 18.1 ms |

**Read the "after" column with care.** The fixes were made after looking at this dataset's
errors, so these scores are **optimistic**: it is now partly a training set. The regression tests
use different wording to reduce overfitting, but a fresh held-out set is needed for an unbiased
number.

**Remaining miss (deliberately not changed):** *"I need a duplicate SIM, mine is damaged"* was
labelled as a handover but is answered from verified knowledge (visit a franchise with your
CNIC for biometric verification). Explaining documented policy is allowed (§15). Ownership
changes, blocking and SIM theft *are* escalated (`test_sim_theft_escalates_immediately_critical`
and the ownership branch). The label was kept as written rather than edited to match the system.
If the project owner wants every replacement request routed to an agent, it is a one-branch
change in `decision_engine.py` (`intent == "sim_request"`).

Latency is the server-side decision time only. It excludes STT, TTS, network and any LLM call.

## Defects found and fixed in this round

| # | Severity | Defect | Root cause | Fix | Retest |
|---|---|---|---|---|---|
| D1 | High (setup) | `start.bat` launched the deleted FastAPI app (`uvicorn app.main:app`); the app could not start | Launcher not updated after the Flask migration | Rewrote `start.bat`: Flask `manage.py run`, seeds demo accounts, prints logins | Launcher run end-to-end; all 8 demo logins verified over the API |
| D2 | Medium (setup) | `requirements.txt` / `.env.example` listed FastAPI, OpenAI, ElevenLabs; missing Flask, FAISS, argon2, edge-tts… | Same | Rewritten to the packages the code imports and the settings `config.py` reads | Clean reinstall into the venv |
| D3 | Low (test) | `test_troubleshooting_escalates_after_two_failed_attempts` failed | A fresh customer has no data, so "internet not working" is correctly answered with "no data remaining" (diagnosis) and troubleshooting never started | Test now reports dropped calls and asserts the guided-steps outcome before counting failures | 64/64 pass |
| D4 | Low (test tooling) | `npm run test:e2e` pointed at the legacy CDP script | Not updated | Points to `tests/ui.e2e.mjs` | 40/40 pass |
| D5 | Medium (env) | Re-running `python -m venv .venv` on the existing venv dropped access to the system packages and left Flask unimportable | Manual-setup instructions recreated the venv unconditionally; reinstall then failed because drive C: (pip's `%TEMP%`) had 0.2 GB free | README now creates the venv only if missing and warns about it; packages reinstalled with `TEMP` on drive D:; pytest pinned `<9` (pytest 9.2 crashed at start-up with `NodeId … _str_cache`) | 74/74 pass in the repaired venv |
| D6 | Medium (AI) | Urdu weather question (`کل موسم کیسا ہوگا`) treated as telecom and not rejected | Urdu pattern `سم` (SIM) had no word boundary and matched inside `موسم` (weather) | Whole-word boundary for `سم` | Regression: `test_domain_gate[آج موسم کیسا ہے]`, `[میری سم بند ہے]` (must stay in scope) |
| D7 | Medium (AI) | `assalam o alaikum` not recognised as a greeting; `allah hafiz`, `kal mausam…` detected as English | Greeting regex didn't allow a separate "o"; too few Roman Urdu marker words | Broader salaam pattern; greeting, farewell and question words added to the Roman Urdu markers | `test_intent_rules[asalam-o-alaikum]`, `[assalamu alaykum bhai]`, `test_language_detection[khuda hafiz]`, `[walaikum assalam]` |
| D8 | Medium (AI) | Complaint-status questions in Roman Urdu (`shikayat … kya hua`) and Urdu (`… کیا بنا`) went to CLARIFY | Patterns covered only English words and `کیا ہوا` | Roman Urdu `shikayat` pattern; `کیا بنا` / `کب` added | `test_intent_rules[shikayat ka status batao]`, `[میری ٹکٹ کا کیا بنا؟]` |
| D9 | Low (AI) | `wazir e azam` (politics) not rejected | No Roman Urdu politics terms | `wazir-e-azam`, `siyasi` added to the domain gate | `test_domain_gate[wazir-e-azam ka naam kya hai]` |
| D10 | High (voice) | After muting or interrupting the assistant mid-sentence, nothing the customer said afterwards was ever answered | `stopPlayback()` removed the audio `onended` handler without resolving the awaiting `speak()`, so that turn never finished and later turns queued behind it forever | `stopPlayback()` now resolves the pending playback | `voice.e2e`: "next message still answered after mid-speech mute". Verified to **fail** with the fix removed (4/6) and pass with it (7/7) |
| D11 | High (voice) | The assistant kept talking when the customer spoke, and speech during its reply was lost | Strict half-duplex design: no microphone monitoring during playback | Barge-in: the echo-cancelled mic level is watched during TTS generation and playback; ~0.3 s of sustained speech above the learned background and echo stops playback and starts listening | `voice.e2e`: barge-in triggers, playback stops, no false trigger from a silent mic |
| D12 | Medium (voice) | Browser recognition cut sentences at the first pause, and silently looped on errors | `continuous = false`; most error codes ignored | Continuous recognition with a 1.6 s end-of-speech timer; every error shown to the user and logged as `[voice]`; restart guard | Build + UI suites; real-speech check pending (see below) |
| D13 | Medium (AI) | "Cheap weekly internet package" recommended the most expensive bundle (Rs 695) ahead of a Rs 209 eligible offer | Ranking used value-per-rupee only; "cheap" was never extracted | `prefer_cheap` entity (EN / Roman Urdu / Urdu, incl. Whisper's `سستہ` spelling) → rank by lowest price, then value | `test_cheap_request_ranks_lowest_price_first` ×3; Groq voice smoke test |
| D14 | **Critical (money)** | A customer asking *"Yeah, but which package is activated on my account?"* was charged Rs 695 for a package they never asked for (demo account, 11 Dec 2026) | Three faults chained: (1) Urdu pattern `ایکٹیویٹ` matched inside `ایکٹیویٹڈ` ("activated"), turning a question into an activation; (2) the context fallback treated the common word `یہ` ("this", in "مجھے یہ بتائیں") as a reference to the last recommended package; (3) any message *starting* with yes/yeah confirmed a pending quote | Payment now requires the **on-screen Confirm popup**, which sends the exact quote token (constant-time compared); spoken/typed "yes" never pays; state questions ("which/کون سا … activated/لگا ہوا") are status queries; Urdu activation needs a command form; package references must point at a package | `test_incident_question_with_yeah_never_pays`, `test_activated_question_after_recommendations_never_quotes` ×4, rewritten `test_voice_text_activation_requires_confirmation` and cross-conversation/stale-token tests. Demo account restored with `manage.py reset-demo` |
| D15 | High (AI) | "Which package is active / میرے پاس کون سا پیکج لگا ہے" answered with a sales list | `which (package…)` belonged to the recommendation intent; active-package patterns only matched one word order | Status patterns in EN/Roman Urdu/Urdu, recommendation suppressed for own-package questions, `account_summary` intent, Groq consulted on near-ties | `test_active_package_question_answers_from_own_subscription` ×3, `test_account_summary_uses_only_own_records`, voice fixtures |
| D16 | High (voice) | First words of an utterance were lost ("I want to know" → "Now I know") | Recording started only after speech was detected; after barge-in ~0.3 s later | Rolling PCM buffer (2.6 s) with onset-based pre-roll, 16 kHz WAV upload; English calls let Whisper auto-detect language (Devanagari output retried as Urdu) | `voice.e2e`: real spoken EN and UR questions transcribed with first words |
| D17 | Medium (voice) | Speaker echo could stop the assistant, and a customer already talking when playback began could not interrupt | Echo estimate learned from any sound during playback | Echo learned only when mic envelope correlates with playback (>0.6); customer voice = above background and not following playback | `voice.e2e` barge-in + silent-mic checks |
| D18 | Medium (AI) | "Can you hear me?" opened a complaint ticket | Unknown input escalated after two knowledge misses | `hearing_check` intent answered directly; unknown input is clarified, never ticketed | `test_hearing_check_answered_not_ticketed` |
| D19 | Medium (UX) | No live transcription: the customer saw nothing until the whole reply came back | Server STT only transcribed the finished utterance | Live captions: browser recogniser words when available, otherwise ~1 s audio snapshots via Groq (capped per minute); animated word reveal; display only, final transcript unchanged | `voice.e2e.mjs` "live caption shows the words" (EN + UR) |
| D20 | Medium (support flow) | Agents had to Claim, then Accept, before they could reply; customers were not told of replies | Chat only allowed after explicit accept; no reply notification or unread count for customers | First agent reply accepts the ticket; customer gets a notification and an unread badge; complaints list refreshes live | `test_ticket_chat.py`, `tickets.e2e.mjs` |
| D21 | Medium (support flow) | Customer was not told when an agent took their complaint; agents were not alerted to new assignments | No assignment notification; no popups | Customer popup with the tracking ID for complaint registered / agent assigned / new reply (with the agent's words and a reply box) / resolved; agent popup for newly assigned tickets; agent replies shown and read aloud on the call screen during a handover | `test_customer_notified_when_agent_assigned`, `tickets.e2e.mjs` |
| D22 | Medium (data) | Demo accounts had almost no history (2-3 transactions, no past packages, calls or complaints) | Minimal seed | ~3 months of consistent ledger per customer (replays exactly to the documented balance), expired + active subscriptions, past calls with transcripts, complaints at different stages, notifications | `test_demo_accounts_have_consistent_history` |
| D23 | Low (support flow) | A second complaint about the same issue silently dropped the new description | Reused ticket skipped the message insert | New details are added to the open complaint's conversation | `test_repeat_complaint_details_reach_the_open_ticket` |

## Not tested / blocked

| Item (brief §) | Why | Next step |
|---|---|---|
| Word error rate on real EN/UR/mixed speech (33, 34A) | No reference recordings | Record ~20 short clips with transcripts and compare browser STT vs Groq |
| Real-microphone voice QA: denied/revoked permission on real devices; barge-in with laptop speakers (echo) vs headphones; recognition of real Urdu speech (34A) | Automated tests use Chrome's fake device; permission-denied path not automated | Manual checklist in Chrome and Edge on a laptop and a phone |
| Female voice pronunciation rating (19) | Needs human listeners | Rate 10 EN + 10 UR replies |
| Frontend component tests (13) | Only browser end-to-end tests exist | Add Vitest + Testing Library for the voice-call state machine |
| Firefox / Safari (34) | Only Chrome tested | Run the UI suite against other browsers; voice falls back to text there |
| Dependency vulnerability scan (29) | Not run | `pip-audit` and `npm audit` |
| Load / throughput (33) | Only correctness under concurrency was checked | Simple load script against `/assistant/…/turns` |

## Release readiness

All **automated** core checks pass, with no known critical or high financial or security
defects. This is a **sandbox demonstration** build. A public launch still needs real telecom
integration, verified identity, branding permission from Jazz, a privacy review, HTTPS
deployment with `APP_ENV=production`, `COOKIE_SECURE=1` and a strong `SECRET_KEY`, and the
untested items above.
