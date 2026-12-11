-- 0001: Jazz telecom support platform schema.
-- Money is stored as integer paisa (1 PKR = 100 paisa). Timestamps are UTC ISO-8601.

CREATE TABLE departments (
    id INTEGER PRIMARY KEY,
    code TEXT NOT NULL UNIQUE,                       -- sim_security | billing | technical | general
    name TEXT NOT NULL
);

CREATE TABLE users (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    role TEXT NOT NULL CHECK (role IN ('customer', 'agent', 'admin')),
    full_name TEXT NOT NULL,
    phone TEXT NOT NULL UNIQUE,                      -- canonical 923XXXXXXXXX
    password_hash TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'disabled')),
    department_id INTEGER REFERENCES departments(id),
    failed_logins INTEGER NOT NULL DEFAULT 0,
    locked_until TEXT,
    last_login_at TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE INDEX idx_users_role ON users(role);

CREATE TABLE auth_sessions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    token_hash TEXT NOT NULL UNIQUE,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    csrf_token TEXT NOT NULL,
    created_at TEXT NOT NULL,
    expires_at TEXT NOT NULL,
    last_seen_at TEXT NOT NULL,
    revoked_at TEXT
);
CREATE INDEX idx_auth_sessions_user ON auth_sessions(user_id);

CREATE TABLE agent_status (
    user_id INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
    availability TEXT NOT NULL DEFAULT 'offline' CHECK (availability IN ('online', 'busy', 'offline')),
    updated_at TEXT NOT NULL
);

CREATE TABLE accounts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL UNIQUE REFERENCES users(id) ON DELETE CASCADE,
    msisdn TEXT NOT NULL UNIQUE,
    connection_type TEXT NOT NULL DEFAULT 'prepaid' CHECK (connection_type IN ('prepaid')),
    balance_paisa INTEGER NOT NULL DEFAULT 0 CHECK (balance_paisa >= 0),
    city TEXT NOT NULL DEFAULT 'Islamabad',
    status TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'suspended')),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE packages (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    code TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL,
    period TEXT NOT NULL CHECK (period IN ('daily', 'weekly', 'monthly', 'other')),
    type TEXT NOT NULL CHECK (type IN ('internet', 'calls', 'sms', 'hybrid')),
    price_paisa INTEGER NOT NULL CHECK (price_paisa > 0),
    data_mb INTEGER NOT NULL DEFAULT 0 CHECK (data_mb >= 0),
    onnet_minutes INTEGER NOT NULL DEFAULT 0 CHECK (onnet_minutes >= 0),
    offnet_minutes INTEGER NOT NULL DEFAULT 0 CHECK (offnet_minutes >= 0),
    sms INTEGER NOT NULL DEFAULT 0 CHECK (sms >= 0),
    validity_days INTEGER NOT NULL CHECK (validity_days > 0),
    eligibility TEXT NOT NULL DEFAULT 'prepaid',
    compatibility_group TEXT,                        -- one active package per group, if set
    description TEXT NOT NULL DEFAULT '',
    ussd_code TEXT,                                  -- only when verified from a public source
    is_available INTEGER NOT NULL DEFAULT 1,
    is_sandbox INTEGER NOT NULL DEFAULT 0,           -- 1 = fictional sandbox values
    source_url TEXT,
    effective_date TEXT,
    last_verified TEXT,
    version INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE INDEX idx_packages_filter ON packages(is_available, period, type);

CREATE TABLE transactions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    reference TEXT NOT NULL UNIQUE,
    account_id INTEGER NOT NULL REFERENCES accounts(id),
    type TEXT NOT NULL CHECK (type IN ('recharge', 'package_purchase', 'usage_charge', 'tax')),
    amount_paisa INTEGER NOT NULL,                   -- negative = deduction
    balance_after_paisa INTEGER NOT NULL CHECK (balance_after_paisa >= 0),
    description TEXT NOT NULL,
    package_id INTEGER REFERENCES packages(id),
    quote_id INTEGER UNIQUE REFERENCES activation_quotes(id),
    created_by INTEGER REFERENCES users(id),
    created_at TEXT NOT NULL
);
CREATE INDEX idx_transactions_account ON transactions(account_id, created_at);

CREATE TABLE activation_quotes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    token TEXT NOT NULL UNIQUE,
    user_id INTEGER NOT NULL REFERENCES users(id),
    account_id INTEGER NOT NULL REFERENCES accounts(id),
    package_id INTEGER NOT NULL REFERENCES packages(id),
    package_version INTEGER NOT NULL,
    price_paisa INTEGER NOT NULL,
    conversation_id TEXT,
    auth_session_id INTEGER,
    channel TEXT NOT NULL DEFAULT 'portal',          -- portal | voice | text
    status TEXT NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'processing', 'completed', 'failed', 'cancelled', 'expired')),
    failure_code TEXT,
    result_json TEXT,
    created_at TEXT NOT NULL,
    expires_at TEXT NOT NULL,
    completed_at TEXT
);
CREATE INDEX idx_quotes_user ON activation_quotes(user_id, status);

CREATE TABLE subscriptions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    account_id INTEGER NOT NULL REFERENCES accounts(id),
    package_id INTEGER NOT NULL REFERENCES packages(id),
    transaction_id INTEGER UNIQUE REFERENCES transactions(id),
    package_name TEXT NOT NULL,
    price_paisa INTEGER NOT NULL,
    data_total_mb INTEGER NOT NULL DEFAULT 0,
    data_used_mb INTEGER NOT NULL DEFAULT 0 CHECK (data_used_mb >= 0),
    onnet_total INTEGER NOT NULL DEFAULT 0,
    onnet_used INTEGER NOT NULL DEFAULT 0,
    offnet_total INTEGER NOT NULL DEFAULT 0,
    offnet_used INTEGER NOT NULL DEFAULT 0,
    sms_total INTEGER NOT NULL DEFAULT 0,
    sms_used INTEGER NOT NULL DEFAULT 0,
    activated_at TEXT NOT NULL,
    expires_at TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'expired')),
    expiry_notified INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX idx_subscriptions_account ON subscriptions(account_id, status);

CREATE TABLE conversations (
    id TEXT PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id),
    channel TEXT NOT NULL DEFAULT 'voice' CHECK (channel IN ('voice', 'text')),
    status TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'ended')),
    mode TEXT NOT NULL DEFAULT 'ai' CHECK (mode IN ('ai', 'handover_pending', 'human')),
    language TEXT NOT NULL DEFAULT 'en',
    context_json TEXT NOT NULL DEFAULT '{}',
    summary TEXT,
    primary_intent TEXT,
    resolved_by TEXT CHECK (resolved_by IN ('ai', 'human') OR resolved_by IS NULL),
    escalated INTEGER NOT NULL DEFAULT 0,
    started_at TEXT NOT NULL,
    ended_at TEXT,
    last_activity_at TEXT NOT NULL
);
CREATE INDEX idx_conversations_user ON conversations(user_id, started_at);

CREATE TABLE messages (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    conversation_id TEXT NOT NULL REFERENCES conversations(id) ON DELETE CASCADE,
    sender TEXT NOT NULL CHECK (sender IN ('customer', 'ai', 'agent', 'system')),
    sender_user_id INTEGER REFERENCES users(id),
    text TEXT NOT NULL,
    speech_text TEXT,
    language TEXT,
    input_mode TEXT,                                 -- voice | text
    turn_id TEXT,
    client_msg_id TEXT,
    decision_event_id INTEGER,
    created_at TEXT NOT NULL,
    UNIQUE (conversation_id, client_msg_id)
);
CREATE INDEX idx_messages_conversation ON messages(conversation_id, id);

CREATE TABLE tickets (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    reference TEXT NOT NULL UNIQUE,
    customer_id INTEGER NOT NULL REFERENCES users(id),
    conversation_id TEXT REFERENCES conversations(id),
    category TEXT NOT NULL,
    department_id INTEGER NOT NULL REFERENCES departments(id),
    priority TEXT NOT NULL CHECK (priority IN ('critical', 'high', 'medium', 'standard')),
    status TEXT NOT NULL CHECK (status IN ('open', 'waiting', 'assigned', 'in_progress', 'awaiting_customer', 'resolved', 'closed', 'reopened')),
    reason TEXT NOT NULL,
    summary TEXT NOT NULL DEFAULT '',
    incident_key TEXT NOT NULL,
    verification_json TEXT,
    troubleshooting_json TEXT,
    assigned_agent_id INTEGER REFERENCES users(id),
    handover INTEGER NOT NULL DEFAULT 0,             -- 1 = live human handover requested
    resolution_notes TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    accepted_at TEXT,
    resolved_at TEXT,
    closed_at TEXT
);
CREATE INDEX idx_tickets_queue ON tickets(status, department_id, priority);
CREATE INDEX idx_tickets_customer ON tickets(customer_id, incident_key, status);
CREATE INDEX idx_tickets_agent ON tickets(assigned_agent_id, status);

CREATE TABLE ticket_status_history (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ticket_id INTEGER NOT NULL REFERENCES tickets(id) ON DELETE CASCADE,
    from_status TEXT,
    to_status TEXT NOT NULL,
    actor_user_id INTEGER REFERENCES users(id),
    note TEXT,
    created_at TEXT NOT NULL
);
CREATE INDEX idx_ticket_history ON ticket_status_history(ticket_id, id);

CREATE TABLE ticket_notes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ticket_id INTEGER NOT NULL REFERENCES tickets(id) ON DELETE CASCADE,
    author_id INTEGER NOT NULL REFERENCES users(id),
    body TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE TABLE ticket_reads (
    ticket_id INTEGER NOT NULL REFERENCES tickets(id) ON DELETE CASCADE,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    last_read_message_id INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (ticket_id, user_id)
);

CREATE TABLE feedback (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL REFERENCES users(id),
    conversation_id TEXT REFERENCES conversations(id),
    ticket_id INTEGER REFERENCES tickets(id),
    rating INTEGER NOT NULL CHECK (rating BETWEEN 1 AND 5),
    comment TEXT,
    created_at TEXT NOT NULL,
    UNIQUE (user_id, conversation_id),
    UNIQUE (user_id, ticket_id)
);

CREATE TABLE notifications (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    type TEXT NOT NULL,                              -- activation | expiry | ticket | outage | system
    title TEXT NOT NULL,
    body TEXT NOT NULL,
    link TEXT,
    dedupe_key TEXT UNIQUE,
    read_at TEXT,
    created_at TEXT NOT NULL
);
CREATE INDEX idx_notifications_user ON notifications(user_id, read_at);

CREATE TABLE outages (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    city TEXT NOT NULL,
    service TEXT NOT NULL CHECK (service IN ('data', 'voice', 'sms', 'all')),
    severity TEXT NOT NULL CHECK (severity IN ('minor', 'major')),
    status TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'resolved')),
    description TEXT NOT NULL,
    is_simulated INTEGER NOT NULL DEFAULT 1 CHECK (is_simulated = 1),
    starts_at TEXT NOT NULL,
    ends_at TEXT,
    created_by INTEGER REFERENCES users(id),
    created_at TEXT NOT NULL
);

CREATE TABLE kb_documents (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    title TEXT NOT NULL,
    content TEXT NOT NULL,
    category TEXT NOT NULL,
    language TEXT NOT NULL DEFAULT 'en',
    source_url TEXT,
    source_ref TEXT,
    effective_date TEXT,
    last_verified_at TEXT,
    verification TEXT NOT NULL DEFAULT 'unverified' CHECK (verification IN ('verified', 'unverified', 'outdated', 'sandbox')),
    status TEXT NOT NULL DEFAULT 'draft' CHECK (status IN ('draft', 'pending_review', 'published', 'archived')),
    content_hash TEXT NOT NULL,
    version INTEGER NOT NULL DEFAULT 1,
    usage_count INTEGER NOT NULL DEFAULT 0,
    created_by INTEGER REFERENCES users(id),
    approved_by INTEGER REFERENCES users(id),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE UNIQUE INDEX idx_kb_hash ON kb_documents(content_hash) WHERE status != 'archived';

CREATE TABLE kb_versions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    document_id INTEGER NOT NULL REFERENCES kb_documents(id) ON DELETE CASCADE,
    version INTEGER NOT NULL,
    snapshot_json TEXT NOT NULL,
    changed_by INTEGER REFERENCES users(id),
    created_at TEXT NOT NULL,
    UNIQUE (document_id, version)
);

CREATE TABLE knowledge_gaps (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    normalized_query TEXT NOT NULL UNIQUE,
    sample_query TEXT NOT NULL,                      -- redacted
    category TEXT NOT NULL,
    language TEXT NOT NULL,
    occurrences INTEGER NOT NULL DEFAULT 1,
    status TEXT NOT NULL DEFAULT 'open' CHECK (status IN ('open', 'resolved', 'dismissed')),
    resolved_document_id INTEGER REFERENCES kb_documents(id),
    first_seen_at TEXT NOT NULL,
    last_seen_at TEXT NOT NULL
);

CREATE TABLE decision_events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    turn_id TEXT NOT NULL UNIQUE,
    conversation_id TEXT NOT NULL REFERENCES conversations(id) ON DELETE CASCADE,
    user_id INTEGER NOT NULL REFERENCES users(id),
    redacted_query TEXT NOT NULL,
    input_mode TEXT,
    language TEXT,
    intent TEXT,
    intent_source TEXT,                              -- rules | llm | rules+llm
    sentiment_label TEXT,
    sentiment_score REAL,
    risk TEXT,
    domain TEXT,                                     -- in_scope | out_of_scope | mixed
    retrieval_json TEXT,
    verification_json TEXT,
    proposed_action TEXT,
    final_action TEXT,
    policy_reason TEXT,
    department TEXT,
    priority TEXT,
    outcome TEXT,
    ticket_id INTEGER REFERENCES tickets(id),
    llm_provider TEXT,
    steps_json TEXT NOT NULL DEFAULT '[]',
    latency_json TEXT NOT NULL DEFAULT '{}',
    total_ms INTEGER,
    status TEXT NOT NULL DEFAULT 'processing' CHECK (status IN ('processing', 'completed', 'failed')),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE INDEX idx_decisions_time ON decision_events(created_at);
CREATE INDEX idx_decisions_conversation ON decision_events(conversation_id, id);

CREATE TABLE audit_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    actor_user_id INTEGER REFERENCES users(id),
    actor_role TEXT,
    action TEXT NOT NULL,
    target_type TEXT,
    target_id TEXT,
    details_json TEXT,
    created_at TEXT NOT NULL
);
CREATE INDEX idx_audit_time ON audit_log(created_at);

CREATE TABLE security_events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    type TEXT NOT NULL,       -- login_failed | login_locked | rate_limited | forbidden | csrf_failed | prompt_injection | blocked_operation
    user_id INTEGER REFERENCES users(id),
    detail TEXT,
    created_at TEXT NOT NULL
);
CREATE INDEX idx_security_time ON security_events(type, created_at);

CREATE TABLE provider_calls (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    component TEXT NOT NULL,  -- stt | llm | tts | embeddings
    provider TEXT NOT NULL,
    ok INTEGER NOT NULL,
    latency_ms INTEGER NOT NULL,
    error_code TEXT,
    created_at TEXT NOT NULL
);
CREATE INDEX idx_provider_calls ON provider_calls(component, created_at);

CREATE TABLE settings (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
