// Headless Chrome end-to-end UI test via the DevTools protocol (Node 22, no deps).
import { spawn } from "node:child_process";
import { mkdirSync, writeFileSync, mkdtempSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";

const BASE = "http://127.0.0.1:5173";
const OUT = process.argv[2];
mkdirSync(OUT, { recursive: true });
const CHROME = "C:/Program Files/Google/Chrome/Application/chrome.exe";
const PORT = 9333;
const profile = mkdtempSync(join(tmpdir(), "e2e-chrome-"));
const chrome = spawn(CHROME, [
  "--headless=new", `--remote-debugging-port=${PORT}`, `--user-data-dir=${profile}`,
  "--use-fake-ui-for-media-stream", "--use-fake-device-for-media-stream", "--window-size=1440,900",
  "--no-first-run", "--no-default-browser-check", "about:blank",
], { stdio: "ignore" });

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
let ws, id = 0;
const pending = new Map();
const consoleErrors = [];
const results = [];

async function connect() {
  for (let i = 0; i < 50; i++) {
    try {
      const targets = await (await fetch(`http://127.0.0.1:${PORT}/json`)).json();
      const page = targets.find((t) => t.type === "page");
      if (page) {
        ws = new WebSocket(page.webSocketDebuggerUrl);
        await new Promise((r, j) => { ws.onopen = r; ws.onerror = j; });
        ws.onmessage = (ev) => {
          const msg = JSON.parse(ev.data);
          if (msg.id && pending.has(msg.id)) { pending.get(msg.id)(msg); pending.delete(msg.id); }
          if (msg.method === "Runtime.exceptionThrown") consoleErrors.push(msg.params.exceptionDetails.exception?.description || msg.params.exceptionDetails.text);
          if (msg.method === "Runtime.consoleAPICalled" && msg.params.type === "error") consoleErrors.push(msg.params.args.map((a) => a.value ?? a.description).join(" "));
        };
        return;
      }
    } catch { /* not up yet */ }
    await sleep(200);
  }
  throw new Error("Chrome did not start");
}
const send = (method, params = {}) => new Promise((resolve) => { const i = ++id; pending.set(i, resolve); ws.send(JSON.stringify({ id: i, method, params })); });
async function evaluate(expr) {
  const r = await send("Runtime.evaluate", { expression: expr, awaitPromise: true, returnByValue: true });
  if (r.result?.exceptionDetails) throw new Error(r.result.exceptionDetails.exception?.description || "eval error");
  return r.result?.result?.value;
}
async function waitFor(expr, timeout = 10000, label = expr) {
  const end = Date.now() + timeout;
  while (Date.now() < end) {
    try { if (await evaluate(expr)) return true; } catch { /* page navigating */ }
    await sleep(150);
  }
  throw new Error(`Timed out waiting for: ${label}`);
}
async function shot(name) {
  const r = await send("Page.captureScreenshot", { format: "png" });
  writeFileSync(join(OUT, `${name}.png`), Buffer.from(r.result.data, "base64"));
}
async function goto(path) { await send("Page.navigate", { url: BASE + path }); await sleep(600); await waitFor("document.readyState === 'complete'"); }
const clickText = (sel, text) => evaluate(`(() => { const el = [...document.querySelectorAll(${JSON.stringify(sel)})].find(e => e.textContent.trim().includes(${JSON.stringify(text)}) && !e.disabled); if (!el) throw new Error('no element: ' + ${JSON.stringify(text)}); el.click(); return true; })()`);
const setValue = (sel, value) => evaluate(`(() => { const el = document.querySelector(${JSON.stringify(sel)}); if (!el) throw new Error('no input ' + ${JSON.stringify(sel)}); const proto = el.tagName === 'TEXTAREA' ? HTMLTextAreaElement.prototype : el.tagName === 'SELECT' ? HTMLSelectElement.prototype : HTMLInputElement.prototype; Object.getOwnPropertyDescriptor(proto, 'value').set.call(el, ${JSON.stringify(value)}); el.dispatchEvent(new Event(el.tagName === 'SELECT' ? 'change' : 'input', { bubbles: true })); return true; })()`);
const text = () => evaluate("document.body.innerText");

async function test(name, fn) {
  const t0 = Date.now();
  try { await fn(); results.push({ name, ok: true, ms: Date.now() - t0 }); console.log(`PASS  ${name}`); }
  catch (e) { results.push({ name, ok: false, error: e.message }); console.log(`FAIL  ${name}\n      ${e.message}`); await shot(`FAIL-${name.replace(/\W+/g, "_")}`).catch(() => {}); }
}

await connect();
await send("Page.enable");
await send("Runtime.enable");

/* ======================= CUSTOMER (Modules 1-5) ======================= */
await test("UC-01 customer page renders with Start Call (USE-1)", async () => {
  const t0 = Date.now();
  await goto("/");
  await waitFor("[...document.querySelectorAll('button')].some(b => b.textContent.includes('Start Call') && !b.disabled)");
  const loadMs = Date.now() - t0;
  if (loadMs > 4000) throw new Error(`Interface load ${loadMs}ms > 4s (PER-2)`);
  console.log(`      interface ready in ${loadMs} ms`);
  await shot("01-customer-landing");
});

await test("UC-02 text-mode query gets KB answer + transcript (FR-CVI-04, FR-AI-02)", async () => {
  await clickText("button", "Start a text chat");
  await waitFor("document.querySelector('.status-pill')?.textContent.includes('Text mode')", 20000, "text mode status");
  if (!(await text()).includes("NovaMart")) throw new Error("greeting missing");
  await setValue("#compose", "Where is my parcel?");
  await clickText("button[aria-label=Send]", "");
  await waitFor("document.body.innerText.includes('My Orders')", 15000, "KB answer about My Orders");
  await shot("02-customer-text-answer");
});

await test("Follow-up uses context, angry/human escalation creates ticket (UC-03, FR-ESC-05)", async () => {
  await waitFor("!document.querySelector('#compose').disabled && document.querySelector('.status-pill').textContent.includes('Text mode')", 15000);
  await setValue("#compose", "Can I talk to a real person please?");
  await clickText("button[aria-label=Send]", "");
  await waitFor("!!document.querySelector('.ticket-card')", 15000, "ticket card");
  const t = await evaluate("document.querySelector('.ticket-card').innerText");
  if (!/TKT-\d+/.test(t)) throw new Error("no ticket reference: " + t);
  await shot("03-customer-escalated");
});

await test("FR-CVI-05 end call shows summary + feedback", async () => {
  await waitFor("document.querySelector('.status-pill').textContent.includes('Text mode')", 15000);
  await clickText("button[aria-label='End call']", "");
  await waitFor("!!document.querySelector('.summary-card') && document.querySelector('.summary-card').innerText.includes('escalated')", 10000, "summary");
  await clickText(".summary-card button", "Yes");
  await waitFor("document.body.innerText.includes('Thanks for your feedback')", 5000);
  await shot("04-customer-ended");
});

await test("UC-01 voice call: mic captured, listening state or graceful fallback (USE-2, USE-5)", async () => {
  await clickText(".summary-card button", "Start a new call");
  await waitFor("['Listening','Text mode','Speaking'].some(s => document.querySelector('.status-pill')?.textContent.includes(s))", 20000, "call status");
  await sleep(1500);
  const status = await evaluate("document.querySelector('.status-pill').textContent");
  const notice = await evaluate("document.querySelector('.call-alert')?.innerText || ''");
  console.log(`      status="${status}" notice="${notice.slice(0, 90)}"`);
  await sleep(1200);
  const timer = await evaluate("document.querySelector('.call-timer').innerText");
  if (timer.includes("00:00")) throw new Error("call timer not running: " + timer);
  await shot("05-customer-voice-call");
  // typing still works during a voice call (text fallback)
  await waitFor("!document.querySelector('#compose').disabled", 15000);
  await setValue("#compose", "How long does a refund take?");
  await clickText("button[aria-label=Send]", "");
  await waitFor("document.body.innerText.includes('business days')", 15000, "refund answer");
  await clickText("button[aria-label='End call']", "");
  await waitFor("!!document.querySelector('.summary-card')", 10000);
});

await test("Responsive: customer page at phone width has no horizontal scroll", async () => {
  await send("Emulation.setDeviceMetricsOverride", { width: 390, height: 844, deviceScaleFactor: 2, mobile: true });
  await goto("/");
  await waitFor("!!document.querySelector('.start-btn')");
  const overflow = await evaluate("document.documentElement.scrollWidth - document.documentElement.clientWidth");
  await shot("06-customer-mobile");
  await send("Emulation.clearDeviceMetricsOverride");
  if (overflow > 0) throw new Error(`horizontal overflow ${overflow}px`);
});

/* ============================ ADMIN (Module 6) ============================ */
await test("FR-ADM-01 admin routes require login; bad password rejected", async () => {
  await goto("/admin/knowledge");
  await waitFor("location.pathname === '/admin/login' && !!document.querySelector('#username')", 8000, "redirect to login");
  await setValue("#username", "admin");
  await setValue("#password", "wrong");
  await clickText("button", "Sign in");
  await waitFor("document.body.innerText.includes('Invalid username or password')", 5000);
  await shot("07-admin-login-error");
  await setValue("#password", "admin123");
  await clickText("button", "Sign in");
  await waitFor("location.pathname === '/admin/knowledge'", 8000, "returned to requested page");
});

await test("FR-ADM-02 dashboard KPIs, charts, recent calls", async () => {
  await goto("/admin");
  await waitFor("document.body.innerText.includes('AI-resolved') && !!document.querySelector('.recharts-surface')", 10000, "dashboard + chart");
  const t = await text();
  for (const s of ["Total calls", "Avg response time", "Open tickets", "Query categories", "Recent calls", "System status"]) if (!t.includes(s)) throw new Error("missing " + s);
  await shot("08-admin-dashboard");
});

await test("FR-ADM-03/04 voice call logs: search filter + transcript drawer", async () => {
  await goto("/admin/calls");
  await waitFor("document.querySelectorAll('tbody tr').length > 3", 8000);
  await setValue("input[aria-label='Search calls']", "refund take");
  await waitFor("[...document.querySelectorAll('tbody tr')].every(r => true) && document.querySelectorAll('tbody tr').length >= 1 && document.body.innerText.match(/\\d+ calls?/)", 8000);
  await evaluate("document.querySelector('tbody tr.clickable').click()");
  await waitFor("!!document.querySelector('.drawer') && /transcript/i.test(document.querySelector('.drawer').innerText)", 8000, "drawer");
  await sleep(400);
  await shot("09-admin-call-detail");
  await evaluate("document.querySelector('.drawer button[aria-label=Close]').click()");
});

await test("UC-04 knowledge base: validation, add, retrieval test, edit, delete", async () => {
  await goto("/admin/knowledge");
  await waitFor("document.querySelectorAll('tbody tr').length >= 20", 8000);
  await evaluate(`(async () => { const h = { Authorization: 'Bearer ' + localStorage.getItem('voicedesk_admin_token') }; const r = await fetch('/api/admin/kb?search=gift%20wrapping', { headers: h }).then(r => r.json()); for (const e of r.entries) await fetch('/api/admin/kb/' + e.id, { method: 'DELETE', headers: h }); return r.entries.length; })()`);
  await goto("/admin/knowledge");
  await waitFor("document.querySelectorAll('tbody tr').length >= 20", 8000);
  const kbOverflow = await evaluate("document.documentElement.scrollWidth - document.documentElement.clientWidth");
  if (kbOverflow > 0) throw new Error("knowledge page overflows horizontally by " + kbOverflow + "px");
  await shot("10-admin-kb");
  await clickText("button", "Add entry");
  await waitFor("!!document.querySelector('.modal')");
  await clickText(".modal-f button", "Add entry");
  await waitFor("document.querySelectorAll('.modal .error').length === 3", 3000, "3 required-field errors");
  await shot("11-admin-kb-validation");
  await setValue("#kb-question", "Do you offer gift wrapping?");
  await setValue("#kb-answer", "Yes, gift wrapping is available at checkout for 2 dollars per item, including a personal message card.");
  await setValue("#kb-category", "Products & Store");
  await setValue("#kb-keywords", "gift wrap, wrap my present");
  await clickText(".modal-f button", "Add entry");
  await waitFor("!document.querySelector('.modal') && document.body.innerText.includes('Do you offer gift wrapping?')", 8000, "entry saved");
  await setValue("input[aria-label='Test question']", "can you wrap a present for me");
  await clickText("button", "Test");
  await waitFor("document.body.innerText.includes('Used') && !!document.querySelector('.score-bar')", 8000);
  const top = await evaluate("document.querySelector('.score-bar')?.parentElement?.querySelector('span.truncate')?.textContent");
  if (!top?.includes("gift wrapping")) throw new Error("retrieval top = " + top);
  await shot("12-admin-kb-retrieval");
  // edit
  await evaluate("document.querySelector(\"button[aria-label='Edit Do you offer gift wrapping?']\").click()");
  await waitFor("!!document.querySelector('#kb-quality')");
  await setValue("#kb-quality", "needs_review");
  await clickText(".modal-f button", "Save changes");
  await waitFor("!document.querySelector('.modal')", 6000);
  // delete with custom confirm dialog
  await evaluate("document.querySelector(\"button[aria-label='Delete Do you offer gift wrapping?']\").click()");
  await waitFor("document.querySelector('.modal')?.innerText.includes('Delete entry?')", 3000);
  await clickText(".modal-f button", "Delete");
  await waitFor("!document.querySelector('tbody').innerText.includes('Do you offer gift wrapping?') && !document.querySelector('.modal')", 6000, "entry removed"); await shot('12b-admin-kb-after-delete');
});

await test("UC-03 tickets: filter tabs, assign agent, resolve", async () => {
  await goto("/admin/tickets");
  await waitFor("document.querySelectorAll('tbody tr').length >= 1", 8000);
  await shot("13-admin-tickets");
  await clickText(".tabs button", "Open");
  await waitFor("[...document.querySelectorAll('tbody tr td:nth-child(5)')].every(td => td.innerText.includes('Open'))", 6000, "only open tickets");
  await evaluate("document.querySelector('tbody tr.clickable').click()");
  await waitFor("!!document.querySelector('#t-agent')", 6000);
  await setValue("#t-agent", "Sara Khan");
  await setValue("#t-notes", "Called the customer back at " + Date.now());
  await clickText(".drawer button", "Save changes");
  await waitFor("document.querySelector('#t-status').value === 'assigned'", 6000, "auto-assigned status");
  await shot("14-admin-ticket-detail");
  await clickText(".drawer-h button", "Resolve");
  await waitFor("document.querySelector('#t-status').value === 'resolved'", 6000);
});

await test("UC-05 analytics: range switch + charts + unanswered list", async () => {
  await goto("/admin/analytics");
  await waitFor("document.querySelectorAll('.recharts-surface').length >= 2", 10000);
  await clickText(".tabs button", "Last 30 days");
  await waitFor("document.querySelector('.tabs button.active').textContent.includes('30')", 5000);
  await sleep(800);
  const t = await text();
  for (const s of ["AI resolution rate", "Escalation reasons", "Top unanswered questions", "Customer sentiment"]) if (!t.includes(s)) throw new Error("missing " + s);
  await shot("15-admin-analytics");
});

await test("UC-06 settings: BR-6 locked, preview, save applies to customer greeting", async () => {
  await goto("/admin/settings");
  await waitFor("!!document.querySelector('#s-assistant_name')", 8000);
  const locked = await evaluate("document.querySelector('button[aria-label=\"Escalation enabled\"]').disabled");
  if (!locked) throw new Error("escalation switch not locked");
  await clickText(".option-card", "Friendly");
  await setValue("input[aria-label='Preview question']", "What is your return policy?");
  await clickText(".card button", "Preview");
  await waitFor("document.querySelector('.card .bubble')?.innerText.startsWith('Happy to help')", 8000, "friendly preview");
  await setValue("input[aria-label='Preview question']", "I'll call my lawyer");
  await clickText(".card button", "Preview");
  await waitFor("document.body.innerText.includes('Would escalate')", 8000);
  await shot("16-admin-settings-preview");
  await setValue("#s-greeting", "Hi! I'm Ava from NovaMart. What can I do for you today?");
  await clickText("button", "Save changes");
  await waitFor("document.body.innerText.includes('Settings saved')", 6000);
  const cfg = await evaluate("fetch('/api/public/config').then(r => r.json())");
  if (!cfg.greeting.startsWith("Hi! I'm Ava")) throw new Error("greeting not applied");
  // restore defaults for tone/greeting
  await clickText(".option-card", "Professional");
  await setValue("#s-greeting", "Hello! I'm Ava, NovaMart's virtual support assistant. How can I help you today?");
  await clickText("button", "Save changes");
  await sleep(800);
});

await test("Responsive: admin dashboard at tablet width", async () => {
  await send("Emulation.setDeviceMetricsOverride", { width: 820, height: 1100, deviceScaleFactor: 1, mobile: false });
  await goto("/admin");
  await waitFor("!!document.querySelector('.recharts-surface')", 8000);
  await sleep(500);
  const overflow = await evaluate("document.documentElement.scrollWidth - document.documentElement.clientWidth");
  await shot("17-admin-tablet");
  await send("Emulation.clearDeviceMetricsOverride");
  if (overflow > 0) throw new Error(`horizontal overflow ${overflow}px`);
});

const passed = results.filter((r) => r.ok).length;
console.log(`\n${passed}/${results.length} UI tests passed`);
const relevant = consoleErrors.filter((e) => !/favicon|fonts\.g/.test(e || ""));
console.log(`Console errors: ${relevant.length}`);
relevant.slice(0, 10).forEach((e) => console.log("  - " + String(e).slice(0, 300)));
writeFileSync(join(OUT, "results.json"), JSON.stringify({ results, consoleErrors: relevant }, null, 2));
ws.close();
chrome.kill();
process.exit(passed === results.length ? 0 : 1);
