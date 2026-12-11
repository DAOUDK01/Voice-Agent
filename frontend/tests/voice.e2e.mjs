// Voice-call behaviour tests in installed Chrome with a WAV file as the fake microphone.
//  1. Silent mic: the welcome plays without a false barge-in; muting during playback must not
//     freeze the turn queue (the next message still gets a reply).
//  2. Mic with speech-like bursts: speaking while the assistant talks stops it (barge-in).
// Servers must be running. Usage: node tests/voice.e2e.mjs
import { chromium } from "playwright-core";
import { mkdtempSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { fileURLToPath } from "node:url";

const BASE = process.env.BASE_URL || "http://127.0.0.1:5173";
const CHROME = "C:/Program Files/Google/Chrome/Application/chrome.exe";
const results = [];
const check = (name, ok, detail = "") => { results.push(ok); console.log(`${ok ? "PASS" : "FAIL"} ${name}${!ok && detail ? `  [${detail}]` : ""}`); };

function wav(path, seconds, sample) {
  const rate = 16000, n = Math.floor(rate * seconds);
  const buf = Buffer.alloc(44 + n * 2);
  buf.write("RIFF", 0); buf.writeUInt32LE(36 + n * 2, 4); buf.write("WAVE", 8); buf.write("fmt ", 12);
  buf.writeUInt32LE(16, 16); buf.writeUInt16LE(1, 20); buf.writeUInt16LE(1, 22); buf.writeUInt32LE(rate, 24);
  buf.writeUInt32LE(rate * 2, 28); buf.writeUInt16LE(2, 32); buf.writeUInt16LE(16, 34); buf.write("data", 36); buf.writeUInt32LE(n * 2, 40);
  for (let i = 0; i < n; i++) buf.writeInt16LE(Math.max(-32767, Math.min(32767, Math.round(sample(i / rate) * 32767))), 44 + i * 2);
  writeFileSync(path, buf);
}
const dir = mkdtempSync(join(tmpdir(), "voice-e2e-"));
const silent = join(dir, "silent.wav");
const speechy = join(dir, "speechy.wav");
wav(silent, 4, () => (Math.random() - 0.5) * 0.002);
// 1 s quiet, then 2.5 s of syllable-like bursts (modulated harmonics, ~0.35 amplitude), looping.
wav(speechy, 3.5, (t) => {
  if (t < 1) return (Math.random() - 0.5) * 0.002;
  const env = 0.5 + 0.5 * Math.sin(2 * Math.PI * 4 * t);
  return 0.35 * env * (Math.sin(2 * Math.PI * 180 * t) + 0.5 * Math.sin(2 * Math.PI * 360 * t) + 0.25 * Math.sin(2 * Math.PI * 720 * t)) / 1.75;
});

async function session(micFile, { phone = "03021234567", language = null } = {}) {
  const browser = await chromium.launch({
    executablePath: CHROME, headless: true,
    args: ["--use-fake-ui-for-media-stream", "--use-fake-device-for-media-stream", `--use-file-for-fake-audio-capture=${micFile}`,
      "--autoplay-policy=no-user-gesture-required"],
  });
  const ctx = await browser.newContext({ permissions: ["microphone"] });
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
  const logs = [];
  page.on("console", (m) => logs.push(m.text()));
  page.on("pageerror", (e) => logs.push(`pageerror: ${e.message}`));
  await page.goto(`${BASE}/login`);
  await page.fill("#phone", phone);
  await page.fill("#pw", "Customer@2026");
  await page.click("button[type=submit]");
  await page.waitForURL(/\/app/);
  await page.goto(`${BASE}/app/call`);
  if (language) await page.getByRole("group", { name: "Call language" }).getByRole("button", { name: language }).click();
  await page.getByRole("button", { name: "Start voice call" }).first().click();
  const status = () => page.textContent(".call-status").then((s) => s || "");
  return { browser, page, logs, status };
}

// ---- 1. silent microphone: no false barge-in, mute mid-speech must not freeze the call
{
  const { browser, page, logs, status } = await session(silent);
  try {
    await page.waitForFunction(() => /Speaking/.test(document.querySelector(".call-status")?.textContent || ""), null, { timeout: 30000 });
    check("welcome reaches Speaking with a silent mic", true);
    await page.waitForTimeout(1500);
    check("no false barge-in from a silent mic", !logs.some((l) => l.includes("barge-in")), logs.filter((l) => l.includes("barge")).join(" | "));
    await page.getByRole("button", { name: /Mute assistant voice/ }).click();
    await page.waitForFunction(() => !/Speaking/.test(document.querySelector(".call-status")?.textContent || ""), null, { timeout: 3000 });
    check("mute during playback stops speaking promptly", true);
    await page.getByRole("button", { name: "Show text chat" }).click();
    await page.locator("#call-input").waitFor();
    await page.fill("#call-input", "mera balance kitna hai");
    await page.keyboard.press("Enter");
    await page.getByText(/Aap ka maujooda balance/).waitFor({ timeout: 20000 });
    check("next message still answered after mid-speech mute (queue not frozen)", true);
  } catch (e) {
    check("silent-mic scenario", false, `${e.message.split("\n")[0]} · status=${await status().catch(() => "?")}`);
  } finally { await browser.close(); }
}

// ---- 2. speech while the assistant talks stops it
{
  const { browser, page, logs, status } = await session(speechy);
  try {
    await page.waitForFunction(() => /Speaking|Thinking|Processing/i.test(document.querySelector(".call-status")?.textContent || ""), null, { timeout: 30000 });
    const t0 = Date.now();
    while (!logs.some((l) => l.includes("barge-in")) && Date.now() - t0 < 20000) await page.waitForTimeout(200);
    check("speaking over the assistant triggers barge-in", logs.some((l) => l.includes("barge-in")));
    await page.waitForTimeout(800);
    const st = await status();
    check("assistant stops talking after barge-in", !/Speaking/.test(st), st);
    const playing = await page.evaluate(() => [...document.querySelectorAll("audio")].some((a) => !a.paused));
    check("no assistant audio still playing", !playing);
  } catch (e) {
    check("barge-in scenario", false, `${e.message.split("\n")[0]} · status=${await status().catch(() => "?")}`);
  } finally { await browser.close(); }
}

// ---- 3/4. real spoken questions (server STT only): full sentence heard, answered from the caller's own account
const FIX = fileURLToPath(new URL("./fixtures/", import.meta.url)); // decodes spaces in the path
for (const sc of [
  { file: "q_active_package_en.wav", lang: null, heard: /Which package is active on my account/, answer: /Weekly Super Plus: [\s\S]{0,200}?remaining/, label: "English" },
  { file: "q_account_ur.wav", lang: "اردو", heard: /میرا\s*(پیکی?[جچ]|پکی[جچ]|package)/i, answer: /Weekly Super Plus: [\s\S]{0,200}?باقی/, label: "Urdu" },
]) {
  const { browser, page, logs, status } = await session(join(FIX, sc.file), { phone: "03001234567", language: sc.lang });
  try {
    const serverStt = await page.evaluate(() => fetch("/api/assistant/capabilities").then((r) => r.json()).then((c) => c.stt === "server"));
    if (!serverStt) { console.log(`SKIP ${sc.label} spoken question (server speech recognition not configured)`); continue; }
    await page.getByRole("button", { name: "Show text chat" }).click(); // transcript panel (mic stays on)
    // live captions: the customer's words appear (animated) while they are still speaking / being transcribed
    const live = await page.waitForFunction(() => {
      const el = document.querySelector("[data-testid=live-caption] .caption-text");
      return el && /[A-Za-z؀-ۿ]{3,}/.test(el.textContent) ? el.textContent : false;
    }, null, { timeout: 30000, polling: 150 }).then((h) => h.jsonValue()).catch(() => "");
    check(`${sc.label}: live caption shows the words before the reply`, !!live, live || "no caption");
    const bubble = page.locator(".bubble.customer").first();
    await bubble.waitFor({ timeout: 60000 });
    const heard = (await bubble.textContent()) || "";
    check(`${sc.label}: whole spoken sentence transcribed, first words kept`, sc.heard.test(heard), heard);
    await page.locator(".bubble.ai", { hasText: sc.answer }).first().waitFor({ timeout: 20000 });
    check(`${sc.label}: answered with the caller's own package status (not a sales list)`, true);
  } catch (e) {
    const bubbles = await page.evaluate(() => [...document.querySelectorAll(".bubble")].map((x) => x.textContent.slice(0, 70))).catch(() => []);
    check(`${sc.label} spoken question`, false, `${e.message.split("\n")[0]} · status=${await status().catch(() => "?")} · ${logs.filter((l) => l.includes("[voice]")).join(" | ")} · ${bubbles.join(" || ")}`);
  } finally { await browser.close(); }
}

console.log(`\n${results.filter(Boolean).length}/${results.length} voice checks passed`);
process.exit(results.every(Boolean) ? 0 : 1);
