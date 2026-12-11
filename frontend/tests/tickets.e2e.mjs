// Browser end-to-end test of the complaint conversation between a customer and a support agent.
// Customer files a complaint -> agent claims it from the queue and replies -> customer sees the reply live
// and answers -> agent sees the answer -> agent resolves -> customer sees "Resolved".
// Servers must be running. Usage: node tests/tickets.e2e.mjs
import { chromium } from "playwright-core";

const BASE = process.env.BASE_URL || "http://127.0.0.1:5173";
const results = [];
const check = (name, ok, detail = "") => { results.push({ name, ok: !!ok }); console.log(`${ok ? "PASS" : "FAIL"} ${name}${!ok && detail ? `  [${detail}]` : ""}`); };

const pages = [];
const browser = await chromium.launch({ executablePath: "C:/Program Files/Google/Chrome/Application/chrome.exe", headless: true });
async function session(phone, pw) {
  const ctx = await browser.newContext({ viewport: { width: 1440, height: 900 } });
  const page = await ctx.newPage();
  pages.push(page);
  await page.goto(`${BASE}/login`);
  await page.fill("#phone", phone);
  await page.fill("#pw", pw);
  await page.click("button[type=submit]");
  await page.waitForURL((u) => !u.pathname.startsWith("/login"), { timeout: 15000 });
  return { ctx, page };
}

const stamp = Date.now().toString().slice(-6);
const problem = `Mobile internet stopped working near my house, test ${stamp}`;
const agentReply = `Hello, I have reset your data session (${stamp}). Please restart your phone.`;
const customerReply = `Restarted, it works now ${stamp}`;

try {
  const cust = await session("03011234567", "Customer@2026");
  const agent = await session("03000000012", "Agent@2026");

  // 1. customer files a complaint
  await cust.page.goto(`${BASE}/app/complaints`);
  await cust.page.getByRole("button", { name: "New complaint" }).click();
  await cust.page.selectOption("#cat", "technical").catch(() => {});
  await cust.page.fill("#desc", problem);
  await cust.page.getByRole("button", { name: "Submit" }).click();
  await cust.page.waitForURL(/\/app\/complaints\/\d+/, { timeout: 15000 });
  await cust.page.locator("h2", { hasText: "Complaint JZ-" }).waitFor({ timeout: 15000 });
  const ref = (await cust.page.locator("h2", { hasText: "Complaint JZ-" }).textContent()).replace("Complaint", "").trim();
  check("customer creates a complaint and gets a tracking ID", /^JZ-/.test(ref), ref);

  // 2. agent finds it (own list if auto-assigned, otherwise the department queue), claims and replies
  const find = async () => {
    for (const tab of ["My tickets", "Department queue"]) {
      await agent.page.getByRole("tab", { name: tab }).click();
      await agent.page.fill("input[aria-label='Search tickets']", ref);
      const item = agent.page.locator(".ac-item", { hasText: ref });
      try { await item.first().waitFor({ timeout: 6000 }); await item.first().click(); return true; } catch { /* try next list */ }
    }
    return false;
  };
  await agent.page.goto(`${BASE}/agent`);
  check("agent sees the new complaint", await find());
  const claim = agent.page.getByRole("button", { name: "Claim ticket" });
  await claim.or(agent.page.locator("#agent-reply")).first().waitFor({ timeout: 10000 });
  if (await claim.isVisible()) await claim.click();
  await agent.page.locator("#agent-reply").waitFor({ timeout: 10000 });
  await agent.page.fill("#agent-reply", agentReply);
  await agent.page.keyboard.press("Enter");
  await agent.page.locator(".bubble", { hasText: agentReply }).first().waitFor({ timeout: 10000 });
  check("agent replies without a separate accept step", true);

  // 3. the customer sees the reply live (no reload)
  await cust.page.locator(".bubble.agent", { hasText: agentReply }).first().waitFor({ timeout: 15000 });
  check("customer sees the agent's reply live on the complaint page", true);

  // 4. customer answers, agent sees it
  await cust.page.fill("#tmsg", customerReply);
  await cust.page.getByRole("button", { name: "Send" }).click();
  await agent.page.locator(".bubble", { hasText: customerReply }).first().waitFor({ timeout: 15000 });
  check("agent sees the customer's answer live", true);

  // 5. agent resolves, customer is told
  await agent.page.getByRole("button", { name: "Resolve" }).click();
  await agent.page.fill("#res-note", "Data session reset; customer confirmed internet works.");
  await agent.page.getByRole("button", { name: "Mark resolved" }).click();
  await cust.page.getByText("Resolved", { exact: false }).first().waitFor({ timeout: 15000 });
  check("customer sees the complaint resolved with the resolution", /customer confirmed internet works/.test(await cust.page.textContent("main")));

  // 6. the customer gets a notification about the reply
  const notes = await cust.page.evaluate(async () => (await (await fetch("/api/customer/notifications")).json()).items.map((n) => n.title).join(" | "));
  check("customer is notified of the agent's reply", /New reply on complaint/.test(notes), notes.slice(0, 160));
} catch (e) {
  check("ticket conversation flow", false, e.message.split("\n")[0]);
  for (const [i, p] of pages.entries()) await p.screenshot({ path: `tests/screenshots/ticket-fail-${i}.png` }).catch(() => {});
} finally {
  await browser.close();
}
const failed = results.filter((r) => !r.ok).length;
console.log(`\n${results.length - failed}/${results.length} ticket checks passed`);
process.exit(failed ? 1 : 0);
