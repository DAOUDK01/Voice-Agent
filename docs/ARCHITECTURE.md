# Architecture

Modular monolith: one React single-page app with role-based routes and one Flask application
(application factory and blueprints). SQLite holds all account and financial truth. A FAISS
index on disk holds knowledge vectors only.

```mermaid
flowchart LR
  subgraph Browser["React 18 (frontend/src)"]
    PUB["/ /login /register"]
    CUS["/app customer portal<br/>voice call · packages · transactions · complaints"]
    AGT["/agent console<br/>queue · live chat · notes"]
    ADM["/admin<br/>analytics · inspector · health · KB · staff"]
    MIC["useVoiceCall<br/>getUserMedia + VAD + browser STT<br/>playback queue + mute"]
  end
  subgraph Flask["Flask (backend/app)"]
    BP["blueprints: auth · customer · assistant · agent · admin · system<br/>CSRF · session · role checks · rate limits · schema validation"]
    DE["decision_engine<br/>(hybrid rules + AI signals)"]
    SVC["services: packages · activation · accounts · verification<br/>tickets · notifications · analytics · knowledge"]
    AI["adapters: nlp · vector_store · llm (Groq/Ollama, optional)<br/>speech (Groq Whisper optional · Edge female TTS)"]
  end
  DB[("SQLite<br/>data/jazz_support.db")]
  VEC[("FAISS + meta.json<br/>data/vectors/")]
  Browser -- "JSON over /api (cookie session + CSRF header)" --> BP
  BP --> DE --> SVC --> DB
  DE --> AI --> VEC
  SVC -. "reindex on KB publish/edit/delete" .-> VEC
```

## Layers and boundaries

| Layer | Location | Responsibility |
|---|---|---|
| Presentation | `frontend/src/pages/{public,customer,agent,admin}`, `components/`, `voice/` | Role routes, design system (light/dark), call UI, charts |
| API | `backend/app/blueprints/*.py` | Auth, role checks, CSRF, rate limits, input validation, standard errors (`errors.py`) |
| Application services | `backend/app/services/` | Accounts, packages, activation, tickets, notifications, analytics, verification |
| AI orchestration | `decision_engine.py`, `nlp.py`, `knowledge.py`, `vector_store.py`, `llm.py`, `speech.py`, `replies.py` | Understanding, domain gate, RAG, structured proposal validation, replies, TTS |
| Persistence | `db.py`, `migrations/0001_initial.sql` | Migrations, transactions (`BEGIN IMMEDIATE`), foreign keys, constraints |
| Cross-cutting | `security.py`, `audit.py`, `phone.py` | Argon2id, sessions, limiter, redaction, audit and security events, phone normalisation |

Live updates use short polling (the brief allows it, and it is simple and reconnect-safe):
agent chat every 2.5 s, agent queue every 4 s, customer complaint thread every 3 s, decision
inspector every 2.5 s, notifications and health every 15 s. Messages carry a `client_msg_id`
with a `UNIQUE (conversation_id, client_msg_id)` constraint, so retries never duplicate.

## Database schema

Money is stored as integer **paisa**. Timestamps are stored in UTC ISO-8601 and displayed in
Pakistan time (Asia/Karachi).

```mermaid
erDiagram
  departments ||--o{ users : "agents belong to"
  users ||--|| accounts : "customer owns"
  users ||--o{ auth_sessions : has
  users ||--o| agent_status : "agent availability"
  accounts ||--o{ transactions : ledger
  accounts ||--o{ subscriptions : has
  packages ||--o{ subscriptions : "snapshot of benefits"
  packages ||--o{ activation_quotes : quoted
  activation_quotes ||--o| transactions : "UNIQUE quote_id"
  transactions ||--o| subscriptions : "UNIQUE transaction_id"
  users ||--o{ conversations : starts
  conversations ||--o{ messages : contains
  conversations ||--o{ decision_events : "one per turn"
  users ||--o{ tickets : raises
  departments ||--o{ tickets : routed
  tickets ||--o{ ticket_status_history : history
  tickets ||--o{ ticket_notes : "internal notes"
  users ||--o{ notifications : receives
  users ||--o{ feedback : gives
  kb_documents ||--o{ kb_versions : versions
  knowledge_gaps }o--o| kb_documents : "resolved by"
```

Other tables: `ticket_reads` (unread state), `outages` (simulated only, `CHECK is_simulated = 1`),
`audit_log`, `security_events`, `provider_calls` (latency and errors for each AI component), `settings`.

Key integrity rules enforced **in the database**, not only in code:

- `accounts.balance_paisa CHECK (>= 0)` and `transactions.balance_after_paisa CHECK (>= 0)`: no negative balance can ever commit.
- `transactions.quote_id UNIQUE` and `subscriptions.transaction_id UNIQUE`: one quote → at most one charge → exactly one subscription.
- `users.phone UNIQUE` (canonical `923XXXXXXXXX`), `role CHECK IN (customer, agent, admin)`.
- `messages UNIQUE (conversation_id, client_msg_id)`, `decision_events.turn_id UNIQUE`, `notifications.dedupe_key UNIQUE`.
- `kb_documents.content_hash` is unique among non-archived documents, which prevents duplicate knowledge.
- Subscriptions store the price and allowances at purchase, so later package edits never change history.

## Core API contracts

All routes are under `/api`. JSON bodies. The session is an HttpOnly cookie. Every
state-changing request must send `X-CSRF-Token`. Errors always have the shape
`{"error": {"code", "message", "fields?"}}`.

| Area | Endpoints | Access |
|---|---|---|
| Auth | `POST /auth/register` `POST /auth/login` `POST /auth/logout` `GET /auth/me` `POST /auth/password` `POST /auth/recovery` | public / signed in |
| Customer | `GET /customer/summary` `GET /customer/packages[/<id>]` `POST /customer/packages/recommend` `POST /customer/activation/{quote,confirm,cancel}` `GET /customer/transactions` `GET,POST /customer/tickets` `GET /customer/tickets/<id>` `POST /customer/tickets/<id>/{messages,reopen,close}` `POST /customer/feedback` `GET /customer/conversations[/<id>]` `GET,POST /customer/notifications[/read]` | customer (own records only) |
| Assistant | `POST /assistant/conversations` `GET /assistant/conversations/<id>` `POST /assistant/conversations/<id>/{turns,voice,end}` `POST /assistant/tts` `GET /assistant/capabilities` | customer (own conversation) |
| Agent | `GET /agent/me` `PUT /agent/availability` `GET /agent/tickets[/<id>]` `POST /agent/tickets/<id>/{claim,accept,status,reassign,notes,messages,read,handback}` `GET /agent/agents` | agent (own department / assigned tickets) |
| Admin | `/admin/customers` `/admin/staff` `/admin/users/<id>` `/admin/accounts/<id>/topup` `/admin/packages` `/admin/kb…` (CRUD, status, versions, restore, upload, search-test, reindex) `/admin/gaps` `/admin/outages` `/admin/tickets` `/admin/analytics` `/admin/inspector/events` `/admin/health` `/admin/audit` `/admin/evaluation` | admin only (blueprint-wide guard; denials are recorded as security events) |
| System | `GET /health` `GET /public/info` | public |

`POST /customer/packages/<id>/deactivate` exists only to return **403**: customer-initiated
deactivation is not offered. There are no report-export endpoints.

## Decision flow (one customer turn)

```mermaid
flowchart TD
  T[turn: text or browser/Groq transcript + turn_id + client_msg_id] --> G{guards}
  G -- duplicate client_msg_id --> R0[return original result]
  G -- conversation in human handover --> R1[store message, no AI reply]
  G -- empty / unintelligible --> CL[CLARIFY · not counted as a failed attempt]
  G --> U[understand: language · intent · sentiment · entities · domain · injection]
  U --> RISK{deterministic risk rules first}
  RISK -- SIM theft / fraud / hacked --> E1[ESCALATE critical · SIM & Security · immediate]
  RISK -- asks for a human --> E2[ESCALATE · immediate routing]
  RISK -- billing dispute / refund --> V[verify_dispute on transactions] --> E3[ESCALATE high · Billing · evidence attached · no promise]
  RISK -- out of scope --> REJ[REJECT_OUT_OF_SCOPE · polite redirect]
  RISK -- mixed --> MIX[answer only the telecom part]
  RISK --> LLM{{optional LLM proposal<br/>pydantic-validated, allow-listed intents<br/>refines uncertain intent only}}
  LLM --> ACT{server picks action}
  ACT --> A1[ANSWER from DB records or RAG passages above threshold]
  ACT --> A2[RECOMMEND: deterministic ranking of real, available, eligible packages]
  ACT --> A3[TROUBLESHOOT: outage + subscription check, then guided steps; 2 failures → ESCALATE medium]
  ACT --> A4[EXECUTE_AUTHORIZED_OPERATION: activation quote → explicit confirmation]
  ACT --> A5[CREATE_TICKET / knowledge gap logged when evidence is missing]
  A1 & A2 & A3 & A4 & A5 & E1 & E2 & E3 & REJ --> EV[(decision_events: redacted query, proposal vs final, evidence, latency, outcome)]
```

Sentiment changes tone only. It never triggers escalation on its own.

## Activation flow (financial integrity)

1. `quote`: the server resolves the package and checks availability, eligibility, compatibility
   (already active), balance and any pending operation. It returns a token bound to the
   customer, package version, price, auth session, conversation and a 5-minute expiry.
2. The UI or voice call shows the exact name, price, benefits and validity. The customer
   confirms explicitly. An ambiguous "yes" with no live quote gets "nothing pending".
3. `confirm`: inside `BEGIN IMMEDIATE`, the server re-checks everything. If the price changed it
   requires fresh confirmation. It then runs a conditional `UPDATE accounts SET balance = balance - price WHERE balance >= price`,
   inserts a transaction (`UNIQUE quote_id`), inserts a subscription with snapshot benefits,
   writes an audit row and a deduplicated notification, then commits.
4. Any failure rolls back everything (tested by fault injection at each write). Replaying a
   completed quote returns the original transaction (`replayed: true`) with no second charge.
5. The AI announces success only from the committed result.

## Handover flow

`ESCALATE` → ticket (deduplicated per customer + incident key) → `try_assign` gives it to the
least-loaded **online** agent in the department under the workload cap, or puts it in the
queue (`waiting`). The conversation moves to `handover_pending`: AI speech and automatic answers
stop and the transcript is kept. The customer is told an agent has joined only after the agent
**accepts** (`in_progress`). Agent and customer chat over the ticket thread. Internal notes are
never returned to customers. Resolving requires notes, and the agent's handback returns the
conversation to AI mode. Every status change is checked against `TRANSITIONS` and recorded in
`ticket_status_history`.

## Security summary

Argon2id passwords · random session tokens stored only as hashes · idle and absolute expiry ·
HttpOnly SameSite=Lax cookies (`Secure` when `COOKIE_SECURE=1`) · CSRF header on writes · per-IP and per-user
rate limits · account lockout after 5 failures · generic login errors · recovery never grants
access · role checks on every endpoint and ownership checks on every record (other users'
records return 404) · parameterised SQL only · restricted CORS · security headers ·
audio/document type, magic-byte and size checks · redaction of phones, CNIC, cards and PINs in
logs and the inspector · LLM output treated as untrusted (schema, allow-list, grounding checks) ·
no LLM access to SQL, shell, files or network.
