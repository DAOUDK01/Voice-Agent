// Browser end-to-end UI test (installed Chrome via playwright-core). Servers must be running.
// Usage: node tests/ui.e2e.mjs [outDir]
import { chromium } from "playwright-core";
import { mkdirSync, writeFileSync } from "node:fs";

const BASE = process.env.BASE_URL || "http://127.0.0.1:5173";
const OUT = process.argv[2] || "tests/screenshots";
mkdirSync(OUT, { recursive: true });
const results = [];
const consoleErrors = [];
const check = (name, ok, detail = "") => { results.push({ name, ok: !!ok, detail }); console.log(`${ok ? "PASS" : "FAIL"} ${name}${!ok && detail ? `  [${detail}]` : ""}`); };

const browser = await chromium.launch({
  executablePath: "C:/Program Files/Google/Chrome/Application/chrome.exe",
  headless: true,
  args: ["--use-fake-ui-for-media-stream", "--use-fake-device-for-media-stream", "--autoplay-policy=no-user-gesture-required"],
});

async function newPage(opts = {}) {
  const ctx = await browser.newContext({ viewport: { width: 1440, height: 900 }, permissions: ["microphone"], ...opts });
  const page = await ctx.newPage();
  // Complaint / assignment popups (real app behaviour) are confirmed so they don't block the checks.
  for (const [id, btn] of [["ticket-alert", "OK"], ["assignment-alert", "Later"]]) {
    await page.addLocatorHandler(page.getByTestId(id), async () => {
      for (let i = 0; i < 10 && await page.getByTestId(id).isVisible().catch(() => false); i++) {
        await page.getByRole("dialog").getByRole("button", { name: btn }).click();
        await page.waitForTimeout(150);
      }
    }, { noWaitAfter: true });
  }
  page.on("pageerror", (e) => consoleErrors.push(`${page.url()} :: ${e.message}`));
  page.on("console", (m) => { if (m.type() === "error" && !/Failed to load resource/.test(m.text())) consoleErrors.push(`${page.url()} :: ${m.text()}`); });
  return { ctx, page };
}
async function login(page, phone, pw) {
  await page.goto(`${BASE}/login`);
  await page.fill("#phone", phone);
  await page.fill("#pw", pw);
  await page.click("button[type=submit]");
  await page.waitForURL((u) => !u.pathname.startsWith("/login"), { timeout: 15000 });
}
const shot = (page, name) => page.screenshot({ path: `${OUT}/${name}.png`, fullPage: false });
const step = async (name, fn) => { try { await fn(); } catch (e) { check(name, false, e.message.split("\n")[0]); } };

// ---------------------------------------------------------------- public + customer
{
  const { ctx, page } = await newPage();
  await step("landing page renders with product title", async () => {
    await page.goto(BASE);
    await page.getByRole("heading", { level: 1 }).waitFor();
    const title = await page.title();
    check("landing page renders with product title", title === "AI Voice Assisstant For Automated Customer Support Using Intelligent Decision Making");
    const text = await page.textContent("body");
    check("no academic wording on landing page", !/(FYP|university|student|COMSATS|final year)/i.test(text));
    check("sandbox / non-affiliation disclosure shown", /Not affiliated/i.test(text));
    await shot(page, "01-landing");
  });
  await step("protected route redirects to login", async () => {
    await page.goto(`${BASE}/app`);
    await page.waitForURL(/\/login/);
    check("protected route redirects to login", true);
  });
  await step("invalid login shows generic error", async () => {
    await page.fill("#phone", "03001234567");
    await page.fill("#pw", "wrongpass1");
    await page.click("button[type=submit]");
    await page.getByText("Invalid phone number or password").waitFor({ timeout: 8000 });
    check("invalid login shows generic error", true);
  });
  await step("register validation", async () => {
    await page.goto(`${BASE}/register`);
    await page.fill("#fn", "A");
    await page.fill("#ph", "12345");
    await page.fill("#pw", "abc");
    await page.click("button[type=submit]");
    const errs = await page.locator(".field .error").count();
    check("register client-side validation shows field errors", errs >= 3, `errors=${errs}`);
    await shot(page, "02-register-validation");
  });

  await login(page, "03001234567", "Customer@2026");
  await step("customer dashboard", async () => {
    await page.getByText("Available balance").waitFor();
    await page.waitForTimeout(800);
    const txt = await page.textContent("main");
    check("customer dashboard shows balance and masked phone", /Rs\s[\d,]+/.test(txt) && /0300-\*\*\*4567/.test(await page.textContent("body")));
    check("start voice call is prominent", await page.getByRole("button", { name: "Start voice call" }).isVisible());
    await shot(page, "03-customer-dashboard");
  });
  await step("packages page + compare + activation modal", async () => {
    await page.goto(`${BASE}/app/packages`);
    await page.locator("article.pkg").first().waitFor();
    const n = await page.locator("article.pkg").count();
    check("package catalog lists packages", n >= 10, `n=${n}`);
    await page.getByLabel("Search packages").fill("weekly");
    await page.waitForTimeout(700);
    const nf = await page.locator("article.pkg").count();
    check("package search filters results", nf > 0 && nf < n, `filtered=${nf}`);
    await page.getByLabel("Search packages").fill("");
    await page.waitForTimeout(700);
    const boxes = page.locator("article.pkg input[type=checkbox]");
    await boxes.nth(0).check(); await boxes.nth(1).check();
    await page.getByRole("button", { name: /^Compare/ }).click();
    await page.getByRole("dialog", { name: "Compare packages" }).waitFor();
    check("package comparison dialog opens", true);
    await shot(page, "04-package-compare");
    await page.getByRole("dialog").getByRole("button", { name: "Close" }).last().click();
    const freedom = page.locator("article.pkg", { hasText: "Monthly X Plus" });
    await freedom.getByRole("button", { name: "Activate" }).click();
    await page.getByRole("dialog").waitFor();
    await page.waitForTimeout(800);
    const dlg = await page.getByRole("dialog").textContent();
    check("unaffordable activation shows shortfall, nothing charged", /Nothing has been charged/i.test(dlg), dlg.slice(0, 120));
    await shot(page, "05-activation-insufficient");
    await page.getByRole("button", { name: "Done" }).click();
  });
  await step("recommender", async () => {
    await page.fill("#rb", "100");
    await page.getByRole("button", { name: "Recommend" }).click();
    await page.getByText(/Ranked by fixed rules/).waitFor();
    check("recommender returns ranked packages", true);
  });
  await step("transactions/complaints/history pages", async () => {
    for (const [path, needle] of [["/app/transactions", "Balance after"], ["/app/complaints", "Complaints"], ["/app/history", "Conversation history"]]) {
      await page.goto(`${BASE}${path}`);
      await page.getByText(needle).first().waitFor();
    }
    check("transactions, complaints and history pages load", true);
  });
  await step("voice call page: text mode, mute, out-of-scope", async () => {
    await page.goto(`${BASE}/app/call`);
    await page.getByRole("button", { name: "Start with typing instead" }).click();
    await page.locator("#call-input").waitFor();
    const before = await page.locator(".bubble").count();
    check("call started in text mode shows welcome", before >= 1);
    await page.fill("#call-input", "what is the weather in karachi");
    await page.keyboard.press("Enter");
    await page.getByText(/I'm here to help with mobile packages/).waitFor({ timeout: 20000 });
    check("weather question politely redirected in call", true);
    await page.fill("#call-input", "mera balance kitna hai");
    await page.keyboard.press("Enter");
    await page.getByText(/Aap ka maujooda balance/).waitFor({ timeout: 20000 });
    check("Roman Urdu balance answered in call", true);
    const mute = page.getByRole("button", { name: /Mute assistant voice/ });
    await mute.click();
    check("speaker mute toggles independently", await page.getByRole("button", { name: /Unmute assistant voice/ }).getAttribute("aria-pressed") === "true");
    await page.fill("#call-input", "activate weekly super max");
    await page.keyboard.press("Enter");
    await page.getByRole("region", { name: "Confirmation required" }).waitFor({ timeout: 20000 });
    check("activation in call shows explicit confirmation card", true);
    await shot(page, "06-call-confirmation");
    await page.getByRole("button", { name: "Cancel" }).click();
    await page.getByText(/haven't activated anything/).waitFor({ timeout: 20000 });
    check("cancel confirmation charges nothing", true);
    await page.getByRole("button", { name: "End call" }).click();
    await page.getByText("How was your support experience?").waitFor();
    check("end call shows feedback and keeps transcript", (await page.locator(".bubble").count()) > before);
    await shot(page, "07-call-ended");
  });
  await step("voice call with fake microphone", async () => {
    await page.goto(`${BASE}/app/call`);
    await page.getByRole("button", { name: "Start voice call" }).first().click();
    await page.waitForFunction(() => /Listening|Speaking|Microphone paused|Ready/.test(document.querySelector(".call-status")?.textContent || ""), null, { timeout: 25000 });
    const st = await page.textContent(".call-status");
    check("voice call starts (mic granted) and reaches a live state", /Listening|Speaking|paused|Ready/.test(st), st);
    await shot(page, "08-voice-call-live");
    await page.getByRole("button", { name: "Show text chat" }).click();
    await page.locator("#call-input").waitFor();
    check("text panel opens inside the same call", true);
    await page.getByRole("button", { name: "End call" }).click();
  });
  await step("mobile + dark theme", async () => {
    await page.setViewportSize({ width: 390, height: 844 });
    await page.goto(`${BASE}/app`);
    await page.getByText("Available balance").waitFor();
    await page.getByRole("button", { name: /Switch to (dark|light) theme/ }).click();
    const theme = await page.evaluate(() => document.documentElement.dataset.theme);
    await page.reload();
    await page.getByText("Available balance").waitFor();
    const after = await page.evaluate(() => document.documentElement.dataset.theme);
    check("theme toggle persists across reload", theme === after, `${theme}/${after}`);
    const overflow = await page.evaluate(() => document.documentElement.scrollWidth > window.innerWidth + 2);
    check("no horizontal overflow on mobile dashboard", !overflow);
    await shot(page, "09-mobile-theme");
    await page.setViewportSize({ width: 1440, height: 900 });
  });
  await ctx.close();
}

// ---------------------------------------------------------------- agent
{
  const { ctx, page } = await newPage();
  await step("agent console", async () => {
    await login(page, "03000000012", "Agent@2026");
    await page.waitForURL(/\/agent/);
    await page.waitForTimeout(2000);
    const txt = await page.textContent("main");
    check("agent console loads with department and tickets", /Technical|queue|tickets/i.test(txt));
    await shot(page, "10-agent-console");
    await page.goto(`${BASE}/app`);
    await page.waitForURL(/\/agent/);
    check("agent cannot open customer portal (redirected)", true);
  });
  await ctx.close();
}

// ---------------------------------------------------------------- admin
{
  const { ctx, page } = await newPage();
  await login(page, "03000000001", "Admin@2026");
  const pages = [["", "admin-analytics"], ["/inspector", "admin-inspector"], ["/evaluation", "admin-evaluation"], ["/health", "admin-health"],
    ["/tickets", "admin-tickets"], ["/customers", "admin-customers"], ["/staff", "admin-staff"], ["/outages", "admin-outages"],
    ["/packages", "admin-packages"], ["/knowledge", "admin-knowledge"], ["/gaps", "admin-gaps"], ["/audit", "admin-audit"]];
  let i = 11;
  for (const [p, name] of pages) {
    await step(`admin ${name}`, async () => {
      const errBefore = consoleErrors.length;
      await page.goto(`${BASE}/admin${p}`);
      await page.waitForLoadState("networkidle").catch(() => {});
      await page.waitForTimeout(1200);
      const failed = await page.locator("text=Something went wrong").count();
      check(`admin page ${name} renders without error`, failed === 0 && consoleErrors.length === errBefore, consoleErrors.slice(errBefore).join(" | ").slice(0, 200));
      await shot(page, `${i++}-${name}`);
    });
  }
  await step("inspector shows decision events", async () => {
    await page.goto(`${BASE}/admin/inspector`);
    await page.waitForTimeout(2500);
    const rows = await page.locator(".event-row").count();
    check("inspector lists recorded decision events", rows > 0, `rows=${rows}`);
    if (rows) { await page.locator(".event-row").first().click(); await page.waitForTimeout(800); await shot(page, "23-inspector-detail"); }
  });
  await ctx.close();
}

await browser.close();
const failed = results.filter((r) => !r.ok);
console.log(`\n${results.length - failed.length}/${results.length} UI checks passed`);
if (consoleErrors.length) console.log("Console errors:\n" + [...new Set(consoleErrors)].slice(0, 15).join("\n"));
writeFileSync(`${OUT}/results.json`, JSON.stringify({ results, consoleErrors }, null, 1));
process.exit(failed.length ? 1 : 0);
