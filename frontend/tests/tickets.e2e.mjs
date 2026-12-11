// Browser end-to-end test of the complaint conversation between a customer and a support agent.
// Customer files a complaint -> agent claims it from the queue -> customer gets an "agent assigned" popup
// with the tracking ID -> agent replies -> customer sees the reply live and answers -> agent resolves.
// Then: an online agent is auto-assigned a new complaint and gets a "new ticket" popup.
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
  const cust = await session("03001234567", "Customer@2026");
  // Any older complaint popup on login is dismissed; the popups under test are checked explicitly.
  const dismissOld = async () => { const ok = cust.page.getByTestId("ticket-alert"); if (await ok.isVisible().catch(() => false)) await cust.page.getByRole("button", { name: "OK" }).click(); };
  await cust.page.waitForTimeout(1500);
  await dismissOld();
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
  await cust.page.goto(`${BASE}/app`); // customer is elsewhere in the portal when the agent picks it up
  await agent.page.goto(`${BASE}/agent`);
  check("agent sees the new complaint", await find());
  const claim = agent.page.getByRole("button", { name: "Claim ticket" });
  await claim.or(agent.page.locator("#agent-reply")).first().waitFor({ timeout: 10000 });
  if (await claim.isVisible()) await claim.click();

  // customer popup: agent assigned, with the tracking ID token
  const alert = cust.page.getByTestId("ticket-alert");
  await alert.filter({ hasText: ref }).filter({ hasText: "Ahmed Raza" }).waitFor({ timeout: 15000 });
  const alertText = await alert.textContent();
  check("customer gets an 'agent assigned' popup with the tracking ID", /An agent has been assigned/.test(await cust.page.textContent(".modal")) && alertText.includes(ref) && /Ahmed Raza/.test(alertText), alertText.slice(0, 160));
  await cust.page.getByRole("button", { name: "View complaint" }).click();
  await cust.page.waitForURL(/\/app\/complaints\/\d+/);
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

  // 4b. customer is on another page: the agent's next reply pops up with the agent's words and a reply box
  await cust.page.goto(`${BASE}/app/packages`);
  const second = `Could you also tell me which area you are in? (${stamp})`;
  await agent.page.fill("#agent-reply", second);
  await agent.page.keyboard.press("Enter");
  const pop = cust.page.getByTestId("ticket-alert");
  await pop.filter({ hasText: second }).waitFor({ timeout: 15000 });
  check("customer gets a 'new reply' popup showing the agent's message", /New reply from customer support/.test(await cust.page.textContent(".modal")) && /Ahmed/.test(await pop.textContent()));
  const answer = `F-7 Markaz, Islamabad (${stamp})`;
  await cust.page.fill("#alert-reply", answer);
  await cust.page.getByRole("button", { name: "Send reply" }).click();
  await agent.page.locator(".bubble", { hasText: answer }).first().waitFor({ timeout: 15000 });
  check("customer replies straight from the popup and the agent sees it", true);
  await cust.page.getByRole("button", { name: "View complaint" }).click();
  await cust.page.waitForURL(/\/app\/complaints\/\d+/);

  // 5. agent resolves, customer is told
  await agent.page.getByRole("button", { name: "Resolve" }).click();
  await agent.page.fill("#res-note", "Data session reset; customer confirmed internet works.");
  await agent.page.getByRole("button", { name: "Mark resolved" }).click();
  await cust.page.getByText("Resolved", { exact: false }).first().waitFor({ timeout: 15000 });
  check("customer sees the complaint resolved with the resolution", /customer confirmed internet works/.test(await cust.page.textContent("main")));

  // 6. the customer gets a notification about the reply
  const notes = await cust.page.evaluate(async () => (await (await fetch("/api/customer/notifications")).json()).items.map((n) => n.title).join(" | "));
  check("customer is notified of the agent's reply", /New reply on complaint/.test(notes), notes.slice(0, 160));

  // 7. agent popup: an Online agent is auto-assigned a new complaint
  const gen = await session("03000000014", "Agent@2026"); // General Support
  await gen.page.goto(`${BASE}/agent`);
  await gen.page.getByText("General Support").first().waitFor({ timeout: 10000 });
  for (let i = 0; i < 3; i++) {
    await gen.page.getByRole("button", { name: "● Online" }).click();
    try { await gen.page.getByText("You're offline").waitFor({ state: "hidden", timeout: 4000 }); break; } catch { /* retry */ }
  }
  await gen.page.waitForTimeout(1500);
  while (await gen.page.getByTestId("assignment-alert").isVisible().catch(() => false)) await gen.page.getByRole("button", { name: "Later" }).click();
  await cust.page.goto(`${BASE}/app/complaints`);
  await cust.page.getByRole("button", { name: "New complaint" }).click();
  await cust.page.selectOption("#cat", "general");
  await cust.page.fill("#desc", `Please explain how international roaming works, test ${stamp}`);
  await cust.page.getByRole("button", { name: "Submit" }).click();
  await cust.page.locator("h2", { hasText: "Complaint JZ-" }).waitFor({ timeout: 15000 });
  const ref2 = (await cust.page.locator("h2", { hasText: "Complaint JZ-" }).textContent()).replace("Complaint", "").trim();
  let seen = false;
  for (let i = 0; i < 6 && !seen; i++) {
    const a = gen.page.getByTestId("assignment-alert");
    await a.waitFor({ timeout: 10000 });
    if ((await a.textContent()).includes(ref2)) { seen = true; break; }
    await gen.page.getByRole("button", { name: "Later" }).click();
  }
  check("agent gets a 'new ticket assigned' popup for an auto-assigned complaint", seen, ref2);
  await gen.page.getByRole("button", { name: "Open ticket" }).click();
  await gen.page.waitForURL(/\/agent\/tickets\/\d+/);
  await gen.page.locator("#agent-reply").waitFor({ timeout: 10000 });
  await gen.page.fill("#agent-reply", "Roaming is activated by dialling *11# before travelling. Anything else?");
  await gen.page.keyboard.press("Enter");
  await gen.page.locator(".bubble", { hasText: "Roaming is activated" }).first().waitFor({ timeout: 10000 });
  await gen.page.getByRole("button", { name: "Resolve" }).click();
  await gen.page.fill("#res-note", "Explained roaming activation.");
  await gen.page.getByRole("button", { name: "Mark resolved" }).click();
  await gen.page.waitForTimeout(800);
  await gen.page.getByRole("button", { name: "Offline" }).click();

  // 8. live call handover: the agent's message is shown on the call screen
  // (complaint popups that arrive meanwhile are confirmed with OK)
  await cust.page.addLocatorHandler(cust.page.getByTestId("ticket-alert"), async () => {
    for (let i = 0; i < 10 && await cust.page.getByTestId("ticket-alert").isVisible().catch(() => false); i++) {
      await cust.page.getByRole("dialog").getByRole("button", { name: "OK" }).click();
      await cust.page.waitForTimeout(150);
    }
  }, { noWaitAfter: true });
  await cust.page.goto(`${BASE}/app/call`);
  await cust.page.getByRole("button", { name: /Start with typing instead/ }).click();
  await cust.page.locator("#call-input").waitFor({ timeout: 15000 });
  await cust.page.fill("#call-input", `I was charged 50 rupees that I did not approve, I want a refund ${stamp}`);
  await cust.page.keyboard.press("Enter");
  const badge = cust.page.locator("a .badge", { hasText: "Ticket JZ-" }).first();
  await badge.waitFor({ timeout: 20000 });
  const ref3 = (await badge.textContent()).replace("Ticket", "").trim();
  const bill = await session("03000000011", "Agent@2026"); // Billing
  await bill.page.addLocatorHandler(bill.page.getByTestId("assignment-alert"), async () => {
    for (let i = 0; i < 10 && await bill.page.getByTestId("assignment-alert").isVisible().catch(() => false); i++) {
      await bill.page.getByRole("dialog").getByRole("button", { name: "Later" }).click();
      await bill.page.waitForTimeout(150);
    }
  }, { noWaitAfter: true });
  await bill.page.goto(`${BASE}/agent`);
  for (const tab of ["My tickets", "Department queue"]) {
    await bill.page.getByRole("tab", { name: tab }).click();
    await bill.page.fill("input[aria-label='Search tickets']", ref3);
    if (await bill.page.locator(".ac-item", { hasText: ref3 }).first().isVisible({ timeout: 5000 }).catch(() => false)) break;
    await bill.page.waitForTimeout(4000);
  }
  await bill.page.locator(".ac-item", { hasText: ref3 }).first().click();
  const claim3 = bill.page.getByRole("button", { name: "Claim ticket" });
  await claim3.or(bill.page.locator("#agent-reply")).first().waitFor({ timeout: 10000 });
  if (await claim3.isVisible()) await claim3.click();
  await bill.page.locator("#agent-reply").waitFor({ timeout: 10000 });
  const live = `Hi, this is Sana from billing. I can see the Rs 50 charge and I'm checking it now (${stamp}).`;
  await bill.page.fill("#agent-reply", live);
  await bill.page.keyboard.press("Enter");
  await cust.page.getByTestId("support-message").filter({ hasText: live }).waitFor({ timeout: 15000 });
  check("during a live call the agent's message is shown on the call screen", /Sana/.test(await cust.page.getByTestId("support-message").textContent()));
  await bill.page.getByRole("button", { name: "Resolve" }).click();
  await bill.page.fill("#res-note", "Checked the charge with the customer.");
  await bill.page.getByRole("button", { name: "Mark resolved" }).click();
  await bill.page.waitForTimeout(800);
} catch (e) {
  check("ticket conversation flow", false, e.message.split("\n")[0]);
  for (const [i, p] of pages.entries()) await p.screenshot({ path: `tests/screenshots/ticket-fail-${i}.png` }).catch(() => {});
} finally {
  await browser.close();
}
const failed = results.filter((r) => !r.ok).length;
console.log(`\n${results.length - failed}/${results.length} ticket checks passed`);
process.exit(failed ? 1 : 0);
