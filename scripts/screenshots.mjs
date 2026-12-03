// Playwright driver for scripts/screenshots.py. Usage: node screenshots.mjs <phase> <outdir> <state.json>
// phase "run":    login, Research chat, Patent chat, approval card; saves the browser state.
// phase "change": reload the saved session, type the change command, shoot the stale view.
import { createRequire } from "node:module";
import fs from "node:fs";
const require = createRequire(import.meta.url);
const { chromium } = require("playwright");
const [phase, out, stateFile] = process.argv.slice(2);
const base = process.env.WEB_URL ?? "http://127.0.0.1:3000";
const shot = (page, name) => page.screenshot({ path: `${out}/${name}.png`, fullPage: true });
const browser = await chromium.launch();
const ctx = await browser.newContext({
  viewport: { width: 1280, height: 900 },
  deviceScaleFactor: 1,
  ...(phase === "change" ? { storageState: stateFile } : {}),
});
const page = await ctx.newPage();
const send = async (text) => {
  await page.getByRole("textbox", { name: "Message" }).fill(text);
  await page.getByRole("button", { name: "Send" }).click();
};
try {
  if (phase === "run") {
    await page.goto(`${base}/sign-in`, { waitUntil: "networkidle" });
    await page.waitForTimeout(2000);
    await page.getByLabel("Email").fill("reviewer@example.com");
    await page.getByLabel("Password").fill("correct-horse-battery");
    await shot(page, "01-login");
    await page.getByRole("button", { name: "Sign in" }).click();
    await page.waitForURL("**/chat");
    await send("Research who already solves room occupancy sensing and what customers say is missing.");
    await page.getByRole("table", { name: "Competitors" }).waitFor({ timeout: 90000 });
    await page.getByText("done").first().waitFor({ timeout: 30000 });
    await page.waitForTimeout(1500);
    await page.screenshot({ path: `${out}/02-research-competitor-table.png`, clip: { x: 0, y: 0, width: 1280, height: 640 } });
    await page.setViewportSize({ width: 1280, height: 2600 }); // the tracker scrolls inside the viewport
    await page.getByRole("complementary", { name: "Tracker" }).screenshot({ path: `${out}/03-tracker-steps-and-outputs.png` });
    await page.setViewportSize({ width: 1280, height: 900 });
    await send("Review our patent disclosures: which inventions deserve counsel review?");
    await page.getByRole("form", { name: "Question" }).waitFor({ timeout: 120000 });
    await shot(page, "04-patent-selection-form");
    const card = page.getByRole("form", { name: "Question" });
    const selects = card.locator("select");
    await selects.nth(0).selectOption("INV-1");
    await selects.nth(1).selectOption("INV-4");
    await card.getByRole("button", { name: "Answer" }).click();
    await page.getByLabel("Approval required").waitFor({ timeout: 120000 });
    await page.waitForTimeout(1000);
    await shot(page, "05-approval-card");
    await page.getByRole("button", { name: "Approve" }).click();
    await page.getByRole("textbox", { name: "Message" }).waitFor({ state: "visible" });
    await page.waitForTimeout(1500);
    await ctx.storageState({ path: stateFile });
  } else {
    await page.goto(`${base}/chat`);
    await page.waitForTimeout(3000);
    await send("apply the change files"); // the app applies CH-1 and CH-2 and marks work stale
    await page.waitForTimeout(3000);
    await page.reload(); // the tracker reads the thread's work as the change left it
    await page.waitForTimeout(3000);
    await page.setViewportSize({ width: 1280, height: 2600 }); // show the whole tracker, not its scrolled top
    await page.waitForTimeout(500);
    await shot(page, "06-stale-and-blocked-after-change");
  }
} catch (e) {
  await shot(page, `error-${phase}`).catch(() => {});
  console.error(String(e));
  process.exitCode = 1;
}
await browser.close();
