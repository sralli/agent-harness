// Playwright driver for scripts/walkthrough.py. Usage: node walkthrough.mjs <phase> <outdir> <state>
// phase "before-restart": sign in, Research, Patent, select, approve, apply the change files.
// phase "after-restart": reopen the chat on the restarted API and press Recheck affected work.
// Each phase records one video; a caption bar says what the viewer is looking at.
import { writeFileSync, readFileSync } from "node:fs";
import { createRequire } from "node:module";
const require = createRequire(import.meta.url);
const { chromium } = require("playwright");
const [phase, out, state] = process.argv.slice(2);
const base = process.env.WEB_URL ?? "http://127.0.0.1:3000";
const headed = process.env.WALKTHROUGH_HEADED === "1";
// live Claude writes and checks each step's code, so a run takes minutes, not seconds
const slow = process.env.WALKTHROUGH_MODEL === "live" ? 10 : 1;
const size = { width: 1280, height: 800 };
const browser = await chromium.launch({
  headless: !headed,
  channel: headed ? "chrome" : undefined, // a visible window needs full Chrome; headless uses the shell
  slowMo: 120,
});
const ctx = await browser.newContext({
  viewport: size,
  recordVideo: { dir: out, size },
  ...(phase === "after-restart" ? { storageState: state } : {}),
});
const page = await ctx.newPage();
const pause = (ms) => page.waitForTimeout(ms);
const caption = async (text) => {
  await page.evaluate((t) => {
    let bar = document.getElementById("walkthrough-caption");
    if (!bar) {
      bar = document.createElement("div");
      bar.id = "walkthrough-caption";
      bar.style.cssText =
        "position:fixed;left:50%;bottom:72px;transform:translateX(-50%);z-index:9999;max-width:880px;" +
        "background:#111827;color:#fff;font:500 15px/1.4 system-ui,sans-serif;padding:10px 16px;" +
        "border-radius:10px;box-shadow:0 6px 24px rgba(0,0,0,.25);pointer-events:none";
      document.body.appendChild(bar);
    }
    bar.textContent = t;
  }, text);
  await pause(2600);
};
const center = async (locator) => {
  await locator.evaluate((el) => el.scrollIntoView({ block: "center", behavior: "smooth" }));
  await pause(900);
};
const send = async (text) => {
  await page.getByRole("textbox", { name: "Message" }).pressSequentially(text, { delay: 18 });
  await page.getByRole("button", { name: "Send" }).click();
};

async function beforeRestart() {
  await page.goto(`${base}/sign-in`, { waitUntil: "networkidle" });
  await caption("Each user signs in; runs, outputs and approvals are kept per user.");
  await page.getByLabel("Email").fill("reviewer@example.com");
  await page.getByLabel("Password").fill("correct-horse-battery");
  await page.getByRole("button", { name: "Sign in" }).click();
  await page.waitForURL(/\/chat\/[^/]+$/); // a new chat, named in the address

  await caption("1. A research question. The harness routes it and says which agent took it and why.");
  await send("Research who already solves room occupancy sensing and what customers say is missing.");
  const table = page.getByRole("table", { name: "Competitors" });
  await table.waitFor({ timeout: 90000 * slow });
  const report = page.getByRole("region", { name: "Run report" }).first();
  await report.waitFor({ timeout: 60000 * slow });
  await page.getByRole("list", { name: "Follow-ups" }).waitFor({ timeout: 30000 * slow });
  await page.waitForFunction(() => document.querySelectorAll(".word-in").length === 0, null, { timeout: 30000 * slow });
  await caption("The answer streams in with numbered sources. The trace above it opens into the steps: real tool calls, counted per step; the failed page fetch stays visible.");
  await page.getByRole("region", { name: "Run trace" }).first().getByRole("button").click();
  await center(page.getByLabel("Steps"));
  await pause(2500);
  await page.getByRole("tab", { name: "Outputs" }).click();
  await caption("Every output is saved with a name, a version and what it was made from.");
  await center(table);
  await caption("Competitor table: verified rows cite the page excerpt; the unverified one stays unverified.");

  await caption("2. The Patent agent reviews the four inventions and reads the Research outputs by id and version.");
  await send("Review our patent disclosures: which inventions deserve counsel review?");
  const card = page.getByRole("form", { name: "Question" });
  await card.waitFor({ timeout: 120000 * slow });
  await page.getByRole("tab", { name: "Plan" }).click();
  await center(page.getByRole("table", { name: "Recommendations" }).last());
  await caption("One next action per candidate, the closest prior art, and what would change each recommendation.");
  await center(card);
  await caption("The run pauses: only a person chooses which candidates go to counsel.");
  const selects = card.locator("select");
  await selects.nth(0).selectOption("INV-1");
  await selects.nth(1).selectOption("INV-4");
  await card.getByRole("button", { name: "Answer" }).click();
  // INV-4's note leaves out two details, so the chat asks about each before it builds the forms
  for (const reply of ["interval doubles after each quiet minute", "fast rate above 3 dB over the floor"]) {
    const gap = page.getByRole("form", { name: "Question" }).last();
    await gap.getByRole("textbox").fill(reply);
    await gap.getByRole("button", { name: "Answer" }).click();
    await page.waitForTimeout(1500);
  }
  const approval = page.getByLabel("Approval required");
  await approval.waitFor({ timeout: 120000 * slow });
  await center(approval);
  await caption("Forms are filled from source facts. Sending needs its own approval of this exact packet version.");
  await page.getByRole("button", { name: "Approve" }).click();
  await page.getByText("Nothing more is waiting for approval").waitFor({ timeout: 60000 * slow });
  await caption("Approved: the mock counsel service receives packet v1 once.");

  await caption("3. Facts change: closer prior art for INV-1 and an outside contributor to its key mechanism.");
  await send("apply the change files");
  const change = page.getByRole("region", { name: "Change" });
  await change.waitFor({ timeout: 60000 * slow });
  await center(change);
  await caption("Affected work is marked stale and blocked for counsel; unrelated research and INV-4 are kept.");
  await caption("Next the API process is stopped and started again on the same database.");
  await ctx.storageState({ path: state });
  writeFileSync(`${state}.url`, page.url()); // the chat to reopen: the walkthrough never opens a blank chat
}

async function afterRestart() {
  await page.goto(readFileSync(`${state}.url`, "utf8"), { waitUntil: "networkidle" }); // the same chat, whole
  await pause(1500);
  await caption("4. The API was restarted. The blocked steps and the recheck button come back from the database.");
  const button = page.getByRole("button", { name: "Recheck affected work" }).first();
  await button.waitFor({ timeout: 60000 * slow });
  await center(button);
  await caption("A person starts the recheck; the agents do not start it on their own.");
  await button.click();
  const result = page.getByRole("region", { name: "Recheck result" });
  await result.waitFor({ timeout: 120000 * slow });
  await page.getByRole("textbox", { name: "Message" }).waitFor({ state: "visible" });
  await center(result);
  await caption("Only INV-1's work reran. Its advice moved to more evidence first, so no send was requested.");
  await caption("The old v1 approval is void, nothing was sent twice, and counsel still has to answer about P-5.");
}

let code = 0;
try {
  await (phase === "before-restart" ? beforeRestart() : afterRestart());
} catch (e) {
  await page.screenshot({ path: `${out}/error-${phase}.png` }).catch(() => {});
  console.error(String(e));
  code = 1;
}
const video = page.video();
await ctx.close();
if (video) await video.saveAs(`${out}/${phase === "before-restart" ? "1-before-restart" : "2-after-restart"}.webm`);
if (video) await video.delete();
await browser.close();
process.exit(code);
