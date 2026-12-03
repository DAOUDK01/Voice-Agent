# AI Voice Assistant for Automated Customer Support (Intelligent Decision-Making)

Final Year Project, COMSATS University Islamabad, Abbottabad Campus (BSCS 2023–2027).
Muhammad Ilyas (SP23-BCS-107) · Muhammad Daniyal Inam (SP23-BCS-086)

A web-based voice support agent. A customer speaks a question, the system converts
speech to text, the **Intelligent Decision Engine** classifies the request, retrieves
knowledge from a **vector database**, generates an answer, and speaks it back. Sensitive,
emotional, or unresolved issues are **escalated to human agents** as tickets. Admins
manage the knowledge base, tickets, analytics, and assistant behaviour from a dashboard.

The system runs **fully offline without any API keys**: it uses browser speech recognition
and synthesis, local TF-IDF vectors, and a local response composer. When keys are added it
upgrades automatically to **OpenAI Whisper**, **GPT (RAG)** and **ElevenLabs**.

---

## Start the app (one click)

Double-click **`start.bat`** in the project folder, or run it from PowerShell:

```powershell
.\start.bat
```

To start with two weeks of sample conversations for the analytics dashboard:

```powershell
.\start.bat --demo
```

On the first run, the launcher will:

1. Check that Python 3.10+ and Node.js 18+ are installed.
2. Install missing backend/frontend packages and create `backend\.env` if needed.
3. Start the backend API (port 8000) and the web app (port 5173) in minimized windows.
4. Wait until both are ready, open the browser, and print:

```
 ===============================================================
   VoiceDesk AI is running
 ---------------------------------------------------------------
   Customer voice support : http://localhost:5173/
   Admin portal           : http://localhost:5173/admin
       Username           : admin
       Password           : admin123
   API docs               : http://127.0.0.1:8000/docs
 ===============================================================
```

- `start.bat --demo` also generates two weeks of sample conversations, so the analytics have data (first start only).
- Running `start.bat` again while the app is up just reprints the links and login.
- Double-click **`stop.bat`** or run `.\stop.bat` from PowerShell to stop both servers.

### Admin portal credentials

| | |
|---|---|
| URL | <http://localhost:5173/admin> |
| Username | `admin` |
| Password | `admin123` |

To change them, set `ADMIN_USERNAME` / `ADMIN_PASSWORD` in `backend\.env` and restart.
The account is updated automatically on startup. The login page only shows the
demo-login hint while the default `admin` / `admin123` credentials are still in use.

## Manual start

Open two PowerShell terminals in the project folder.

**Backend** (Python 3.10+), in the first terminal:
```powershell
Set-Location backend
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
.\.venv\Scripts\python.exe -m uvicorn app.main:app --reload --port 8000
```

**Frontend** (Node 18+), in the second terminal:
```powershell
Set-Location frontend
npm install
npm run dev
```

- Customer voice support: <http://localhost:5173/>. Use **Chrome or Edge** for voice input.
- Admin console: <http://localhost:5173/admin>. Login `admin` / `admin123`.

**Production build:** `npm run build` in `frontend/`. FastAPI then serves `frontend/dist`
at <http://localhost:8000>, so you only need one server.

---

## Architecture

```
Browser (React 18)                         Backend (FastAPI, Python)
┌──────────────────────────┐   REST/JSON   ┌──────────────────────────────────────────┐
│ M1 Voice Input           │──────────────▶│ /api/sessions/*   customer API           │
│  getUserMedia + noise    │  audio (opt.) │  M2 STT ──── OpenAI Whisper (if key)     │
│  suppression, high-pass  │               │  M4 Decision Engine                      │
│  filter, level meter,    │               │    ├ unclear speech → ask to repeat      │
│  silence detection (VAD) │               │    ├ sensitive / angry / human request   │
│ M2 STT (browser fallback)│               │    │    → escalate → ticket (M7)         │
│ M5 TTS (browser fallback)│◀──────────────│    ├ small talk                          │
│  status · transcript ·   │  reply + meta │    ├ KB retrieval (vector index)         │
│  mute · end · text mode  │               │    │    → M3 GPT RAG or local composer   │
├──────────────────────────┤               │    └ low confidence → fallback + offer   │
│ M6 Admin console         │──────────────▶│  M5 TTS ── ElevenLabs / OpenAI (if key)  │
│  Dashboard · Calls · KB  │   JWT auth    │ /api/admin/*  KB · tickets · analytics · │
│  Tickets · Analytics ·   │               │               settings (+ preview)       │
│  Settings                │               │ SQLite: sessions, messages, kb, tickets  │
└──────────────────────────┘               └──────────────────────────────────────────┘
```

| SRS module | Implementation |
|---|---|
| 4.1 Customer Voice Interaction | `frontend/src/pages/CustomerCall.jsx`, `frontend/src/voice/useVoiceEngine.js` |
| 4.2 Speech-to-Text | `backend/app/services/speech.py` (Whisper) + browser SpeechRecognition |
| 4.3 AI/NLP Response Generation | `backend/app/services/llm.py`, `nlp.py` (intent, sentiment) |
| Intelligent Decision Engine | `backend/app/services/decision_engine.py` |
| 4.4 Knowledge Base & Vector DB | `backend/app/services/knowledge.py`, `vector_store.py` |
| 4.5 Text-to-Speech | `backend/app/services/speech.py` (ElevenLabs/OpenAI) + browser speechSynthesis |
| 4.6 Admin Dashboard & Analytics | `backend/app/routers/admin.py`, `services/analytics.py`, `frontend/src/pages/admin/*` |
| 4.7 Escalation & Tickets | `backend/app/services/tickets.py`, `frontend/src/pages/admin/Tickets.jsx` |

### Decision engine rules

| Condition | Action | Ticket priority |
|---|---|---|
| Empty or garbled transcript | Ask the customer to repeat (FR-STT-04) | none |
| Sensitive keyword (lawyer, fraud, stolen card…), configurable | Escalate immediately (BR-3) | urgent for fraud, theft or emergency; otherwise high |
| Customer asks for a human | Escalate | medium, or high for billing |
| Sentiment ≤ threshold (angry) | Answer what's possible **and** escalate | high |
| Retrieval confidence ≥ threshold | Answer from the KB (GPT RAG when enabled) | none |
| Low confidence | Safe fallback + offer a ticket; on "yes", create one | low/medium |
| Repeated low-confidence answers (configurable) | Escalate automatically | medium |

---

## Testing

```bash
# Backend: 70 tests covering every module (NLP, retrieval, decision flows, STT/LLM/TTS
# with mocked providers, KB CRUD, tickets, analytics, settings, auth)
cd backend && .venv\Scripts\python -m pytest -q

# UI end-to-end: 14 flows in headless Chrome (both servers must be running)
cd frontend && npm run test:e2e   # screenshots saved to frontend/tests/screenshots
```

## Configuration

All provider keys are optional. See `backend/.env.example`. Assistant behaviour (name,
tone, response length, knowledge source, escalation thresholds, sensitive topics and voice)
is edited live in **Admin → Settings**, which includes a preview. Escalation cannot be disabled (BR-6).
