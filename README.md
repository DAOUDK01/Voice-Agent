# AI Voice Assisstant For Automated Customer Support Using Intelligent Decision Making

A voice-first telecom support platform for Jazz (Pakistan) customers, with customer, agent and
admin portals. Customers talk to a female AI assistant in **English, Urdu or Roman Urdu** (or type
inside the same call). A **hybrid decision engine** answers from verified knowledge (RAG over a
persistent FAISS index), reads account facts from the database, activates packages through an
atomic, idempotent transaction, and hands sensitive cases to human agents with evidence.

> **Sandbox:** independent demo service. Not affiliated with Jazz. All accounts, balances and
> phone numbers are synthetic. No real payments, SIM operations or Jazz account access.

**Stack:** React 18 + Vite (frontend) · Python Flask (backend) · SQLite · FAISS +
`intfloat/multilingual-e5-small` embeddings · Edge neural female voices / browser speech ·
optional free Groq (Whisper Large V3, GPT-OSS) or local Ollama.

---

## 1. Run the app (Windows, one click)

Requirements: **Python 3.10+** and **Node.js 18+** on PATH, and Chrome or Edge.

```powershell
.\start.bat
```

To stop:

```powershell
.\stop.bat
```

To reset demo accounts:

```powershell
.\start.bat --reset
```

Open **<http://localhost:5173/>**. The first start downloads the embedding model (~470 MB)
and may take a few minutes.

## 2. Run manually (any OS)

### Backend commands

First time only (installs ~2–3 GB of packages, including PyTorch for the embedding model):

```powershell
cd backend
if (-not (Test-Path .venv)) { python -m venv .venv }
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
.\.venv\Scripts\python.exe manage.py seed-demo
```

Every time:

```powershell
cd backend
.\.venv\Scripts\python.exe manage.py run --port 8000
```

> Don't run `python -m venv .venv` again on an existing environment. It can reset the
> environment's settings and leave packages missing. If that happens, rerun the
> `pip install -r requirements.txt` line. pip needs a few GB of free space on the drive that
> holds `%TEMP%` (usually C:).

### Frontend commands

```powershell
cd frontend
npm install
npm run dev
```

**Production:**

```powershell
cd frontend
npm install
npm run build
cd ..\backend
.\.venv\Scripts\python.exe manage.py serve --port 8000
```

Open **<http://localhost:8000/>**.

## 3. Test credentials

Log in with **phone number + password**. Any format works: `03001234567`, `0300-1234567`,
`+923001234567`.

| Role | Name | Phone | Password | Notes |
|---|---|---|---|---|
| Customer | Ayesha Khan | `0300-1234567` | `Customer@2026` | Rs 750, Weekly Super Plus active, Islamabad. 3 months of recharges/packages, 2 past calls, a closed billing complaint (handled by Sana) |
| Customer | Usman Ali | `0301-1234567` | `Customer@2026` | **Rs 45 (low balance)**, no package, Karachi (simulated outage). Open network complaint waiting in the Technical queue |
| Customer | Fatima Noor | `0302-1234567` | `Customer@2026` | Rs 3,000, We5 Gupshup active, Sargodha. Critical SIM complaint: agent Hina has replied and is waiting for her answer (popup on login) |
| Agent | Sana Malik | `0300-0000011` | `Agent@2026` | Billing |
| Agent | Ahmed Raza | `0300-0000012` | `Agent@2026` | Technical Support |
| Agent | Hina Shah | `0300-0000013` | `Agent@2026` | SIM & Security |
| Agent | Bilal Khan | `0300-0000014` | `Agent@2026` | General Support |
| Admin | Platform Administrator | `0300-0000001` | `Admin@2026` | Full admin portal |

- New customers can also self-register at `/register` (full name, phone, password). New accounts
  get a Rs 500 sandbox opening balance and the customer role only.
- Agents and admins cannot self-register. Admins create them in **Admin → Staff → Add staff**.
- Demo agents start **Offline**. An agent receives tickets only after switching availability to **Online** in the agent console. Queued tickets are then assigned to them.
- **Try the support chat:** as a customer, go to **Complaints → New complaint** (e.g. "Network or internet problem").
  In a second browser (or incognito window) log in as the agent of that department (internet → Ahmed Raza),
  open **Department queue**, select the ticket, **Claim ticket** and type a reply. The first reply connects the agent.
  The customer sees it live on the complaint page, gets a notification, and can answer. The agent resolves it with a note.
- These logins exist only after `seed-demo` (run by `start.bat`). The seed refuses to run with
  `APP_ENV=production`.

## 4. Demo walkthrough (about 10 minutes)

1. Log in as **Usman Ali**. On the dashboard, click **Start Voice Call** and allow the microphone.
   Say *"mera balance kitna hai"* (Roman Urdu) or ask in Urdu or English.
2. In the call, click the **keyboard icon** and type a question. Click the **speaker icon** to mute
   or unmute AI speech. This doesn't affect the microphone.
3. Type *"what's the weather today?"*. The assistant politely redirects to telecom topics.
4. **Packages** → search, **Compare**, then try to activate an expensive package. It's rejected
   with the shortfall shown and nothing is charged.
5. Log in as **Ayesha Khan** and activate an affordable package. Check the confirmation card
   (exact price, benefits, validity), confirm, and see the balance and **Transactions** update once.
6. In a call, say *"Rs 50 were deducted from my account without reason"*. The assistant checks
   transactions, opens a **high-priority billing ticket** without promising a refund, and hands
   over to a human.
7. As **Admin** → **AI Decision Inspector**: see the intent, risk, verification result, action and
   ticket ID for that turn.
8. As **Sana Malik** (Billing agent): switch availability to **Online**, accept the ticket, chat live
   with the customer, add an internal note, and resolve with notes.
9. Back as the customer → **Complaints** → see the timeline and leave feedback. As admin, the
   **Overview** and **Health** dashboards reflect the new data.

## 5. Tests

Commands and the latest results from this machine (11 Dec 2026):

```powershell
cd backend
.\.venv\Scripts\python.exe -m pytest                         # 93 passed
.\.venv\Scripts\python.exe evaluation\decision_eval.py        # AI decision evaluation (no server needed)
```

Full results, the requirement traceability table and untested items are in
[docs/TESTING.md](docs/TESTING.md).

Run these while `start.bat` is running:

```powershell
cd backend
.\.venv\Scripts\python.exe evaluation\e2e_api_journey.py
.\.venv\Scripts\python.exe evaluation\concurrency_check.py
.\.venv\Scripts\python.exe evaluation\retrieval_eval.py
```

```powershell
cd frontend
npm run test:e2e      # browser UI checks
npm run test:voice    # voice call: live captions, barge-in, mute, no frozen turns
npm run test:tickets  # complaint chat + popups: tracking ID, agent assigned, new reply, live call handover
# (run `manage.py reset-demo` first if a previous run stopped half-way)
```

- `concurrency_check.py` uses Fatima Noor's account. Run `.\start.bat --reset` (or
  `manage.py reset-demo`) before repeating it. Login is rate-limited to 20 attempts per 5 minutes
  per IP, so wait or restart the backend between heavy test runs.
- UI tests use installed Chrome at `C:\Program Files\Google\Chrome\Application\chrome.exe` with a
  fake microphone and save screenshots to `frontend/tests/screenshots/`.

**Retrieval evaluation** (40 labelled EN/UR/Roman Urdu queries, `evaluation/datasets/retrieval.json`):

| Embedding model | Top-1 | Recall@3 | Query time |
|---|---|---|---|
| TF-IDF (offline fallback) | 0.675 | 0.800 | 5 ms |
| all-MiniLM-L6-v2 | 0.750 | 0.825 | 22 ms |
| paraphrase-multilingual-MiniLM-L12-v2 | 0.850 | 0.975 | 62 ms |
| **multilingual-e5-small (selected)** | **0.875** | **1.000** | 40 ms |

## 6. Management commands (`backend/`)

Run these from the project root:

| Task | Command |
|---|---|
| Development server | `cd backend; .\.venv\Scripts\python.exe manage.py run --port 8000` |
| Production server | `cd backend; .\.venv\Scripts\python.exe manage.py serve --port 8000` |
| Apply migrations | `cd backend; .\.venv\Scripts\python.exe manage.py migrate` |
| Create demo accounts | `cd backend; .\.venv\Scripts\python.exe manage.py seed-demo` |
| Reset demo accounts | `cd backend; .\.venv\Scripts\python.exe manage.py reset-demo` |
| Rebuild vector index | `cd backend; .\.venv\Scripts\python.exe manage.py reindex` |
| Create backup | `cd backend; .\.venv\Scripts\python.exe manage.py backup` |
| Restore backup | `cd backend; .\.venv\Scripts\python.exe manage.py restore <file.db>` |
| Expire packages | `cd backend; .\.venv\Scripts\python.exe manage.py expire` |

## 7. Configuration and AI providers

All settings are in `backend/.env` (template: `backend/.env.example`). **No key is required.**

| Component | Default (free, no key) | Optional upgrade |
|---|---|---|
| Speech-to-text | Browser speech recognition (Chrome/Edge) | `GROQ_API_KEY` → Groq Whisper Large V3 |
| Understanding / decisions | Server-side rules + multilingual retrieval | Groq GPT-OSS or local Ollama for phrasing |
| Text-to-speech | Edge neural female voices (Jenny EN, Uzma UR) | `TTS_PROVIDER=browser` for offline use |
| Knowledge retrieval | FAISS + multilingual-e5-small | `EMBEDDINGS_BACKEND=tfidf` for fully offline use |

Only female voices are allowed (server-side allow-list). If speech fails, the reply is still
shown as text.

For production, set `APP_ENV=production`, a long random `SECRET_KEY`, `COOKIE_SECURE=1`, and
serve over HTTPS.

## 8. Architecture

```
React (frontend/src)                       Flask (backend/app)
 /        landing, login, register          blueprints/  auth · customer · assistant · agent · admin · system
 /app     customer portal + voice call  ──▶ services/    decision_engine  (hybrid rules + AI signals)
 /agent   agent console + live chat           nlp (language/intent/sentiment) · knowledge + vector_store (RAG)
 /admin   analytics · inspector · health      packages · activation (atomic, idempotent) · accounts
          knowledge · staff · outages ...     verification · tickets · notifications · speech · llm
                                           SQLite (migrations/0001_initial.sql) + data/vectors (FAISS)
```

**Decision actions:** ANSWER · CLARIFY · RECOMMEND · TROUBLESHOOT · EXECUTE_AUTHORIZED_OPERATION ·
CREATE_TICKET · ESCALATE · REJECT_OUT_OF_SCOPE. The AI proposes, the server validates and
executes, and humans decide sensitive cases.

**Escalation:** SIM theft/fraud → critical (SIM & Security, immediate) · billing disputes/refunds →
high (Billing, after record verification) · two failed troubleshooting attempts → medium
(Technical) · explicit request for a human → General.

Older code is kept for reference in `frontend/legacy_src/` and `backend/legacy_fastapi_tests/`.
Neither is used at runtime.

## 9. Documentation

| Document | Contents |
|---|---|
| [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) | Component boundaries, database schema, API contracts, decision, activation and handover flows, security summary |
| [docs/AI_MODELS.md](docs/AI_MODELS.md) | Audit of the original AI stack, the selected models and why, measured retrieval results, provider privacy and quota notes |
| [docs/TESTING.md](docs/TESTING.md) | Requirement → test traceability, commands and actual results, AI evaluation, defects fixed, untested items and residual risks |


backend:

cd backend
.\.venv\Scripts\python.exe manage.py run --port 8000

frontend
cd frontend
npm run dev