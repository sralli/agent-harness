// Playwright driver for scripts/screenshots.py. Usage: node screenshots.mjs <outdir>
// One browser session: login, Research chat, Patent chat, approval card, the change command and
// the recheck. Every shot is the viewport with the thing in the middle, so the sticky composer
// never hides a table row or a card.
import { createRequire } from "node:module";
const require = createRequire(import.meta.url);
const { chromium } = require("playwright");
const [out] = process.argv.slice(2);
const base = process.env.WEB_URL ?? "http://127.0.0.1:3000";
const browser = await chromium.launch();
const ctx = await browser.newContext({ viewport: { width: 1280, height: 900 }, deviceScaleFactor: 1 });
const page = await ctx.newPage();
const shot = (name) => page.screenshot({ path: `${out}/${name}.png` });
const center = async (locator) => {
  await locator.evaluate((el) => el.scrollIntoView({ block: "center" }));
  await page.waitForTimeout(400);
};
const settled = () => page.waitForFunction(() => document.querySelectorAll(".word-in").length === 0, null, { timeout: 30000 }); // every word has faded in
const send = async (text) => {
  await page.getByRole("textbox", { name: "Message" }).fill(text);
  await page.getByRole("button", { name: "Send" }).click();
  await page.mouse.move(0, 0);
};
try {
  await page.goto(`${base}/sign-in`, { waitUntil: "networkidle" });
  await page.waitForTimeout(2000);
  await page.getByLabel("Email").fill("reviewer@example.com");
  await page.getByLabel("Password").fill("correct-horse-battery");
  await shot("01-login");
  await page.getByRole("button", { name: "Sign in" }).click();
  await page.waitForURL(/\/chat\/[^/]+$/); // a new chat: the address names it

  const welcome = page.getByRole("region", { name: "What I can do" }); // the empty chat shows what the agents can do
  await welcome.waitFor({ timeout: 30000 });
  await page.waitForTimeout(500);
  await shot("11b-empty-chat-welcome");
  await send("hi"); // a greeting is answered with the same card, under the reply
  await page.getByText("Do you want market and competitor research").waitFor({ timeout: 60000 });
  await welcome.waitFor({ timeout: 30000 });
  await page.waitForTimeout(800);
  await center(welcome);
  await shot("11-welcome-capabilities");

  // The greeting stays in its own chat, so the long run below is titled by its research request.
  const newChat = page.getByRole("button", { name: "New chat", exact: true });
  await newChat.click();
  await page.getByRole("heading", { name: "What should we look into?" }).waitFor({ timeout: 30000 });
  await send("Research who already solves room occupancy sensing and what customers say is missing.");
  const table = page.getByRole("table", { name: "Competitors" });
  await table.waitFor({ timeout: 90000 });
  const researchReport = page.getByRole("region", { name: "Run report" }).first();
  await researchReport.waitFor({ timeout: 60000 });
  await page.getByRole("list", { name: "Follow-ups" }).waitFor({ timeout: 30000 }); // the answer has finished streaming
  await settled();
  await center(table);
  await shot("02-research-competitor-table");

  await researchReport.getByRole("button", { name: /^Details/ }).click(); // the findings behind the answer
  await researchReport.evaluate((el) => el.scrollIntoView({ block: "start" }));
  await page.waitForTimeout(400);
  await researchReport.getByRole("button", { name: /NimbleRoom Analytics page/ }).first().hover(); // the excerpt tooltip
  await page.waitForTimeout(400);
  await shot("12-research-report");
  await page.mouse.move(0, 0);

  const landscape = page.getByRole("list", { name: "Documents" }).first(); // the written report under the answer
  await landscape.waitFor({ timeout: 30000 });
  await landscape.getByRole("button", { name: /^Open Competitor landscape/ }).click();
  const doc = page.getByRole("dialog");
  await doc.getByRole("article", { name: "Document" }).waitFor({ timeout: 30000 });
  await doc.getByRole("heading", { name: "Conflicts kept side by side" }).evaluate((el) => el.scrollIntoView({ block: "start" })); // both prices, side by side
  await page.waitForTimeout(600);
  await shot("15-research-document");
  await doc.getByRole("button", { name: "Close" }).click();

  await page.getByRole("region", { name: "Run trace" }).first().getByRole("button").click(); // open the run trace
  await page.getByRole("tab", { name: "Outputs" }).click();
  await page.waitForTimeout(500);
  await center(page.getByLabel("Steps"));
  await shot("03-run-timeline-and-outputs");

  await send("Review our patent disclosures: which inventions deserve counsel review?");
  const card = page.getByRole("form", { name: "Question" });
  await card.waitFor({ timeout: 120000 });
  await settled();
  await page.getByRole("tab", { name: "Plan" }).click();
  await center(card);
  await shot("04-patent-selection-form");
  const patentReport = page.getByRole("region", { name: "Run report" }).last();
  await patentReport.getByRole("button", { name: /^Details/ }).click();
  await patentReport.evaluate((el) => el.scrollIntoView({ block: "start" }));
  await page.waitForTimeout(400);
  await patentReport.getByRole("button", { name: /status record/ }).first().hover(); // one of the two conflicting status records
  await page.waitForTimeout(400);
  await shot("13-patent-report");
  await page.mouse.move(0, 0);
  const memo = page.getByRole("list", { name: "Documents" }).last(); // the review memo, written before the person chooses
  await memo.getByRole("button", { name: /^Open Invention review memo/ }).click();
  const memoView = page.getByRole("dialog");
  await memoView.getByRole("article", { name: "Document" }).waitFor({ timeout: 30000 });
  await memoView.getByRole("heading", { name: /^INV-1 / }).evaluate((el) => el.scrollIntoView({ block: "start" }));
  await page.waitForTimeout(600);
  await shot("16-patent-memo");
  await memoView.getByRole("button", { name: "Close" }).click();
  // The chat list: one more chat while this one waits for the selection, then back to it.
  for (const text of ["Is this tool free to use?"]) {
    await newChat.click();
    await page.getByRole("heading", { name: "What should we look into?" }).waitFor({ timeout: 30000 }); // an empty chat is the welcome state
    await send(text);
    await page.getByRole("region", { name: "What I can do" }).waitFor({ timeout: 60000 });
    await settled();
  }
  await page.getByRole("navigation", { name: "Your chats" }).getByRole("link", { name: /^Research who already/ }).click(); // the long chat: the one that is waiting
  await card.waitFor({ timeout: 60000 }); // the open question came back with it, still answerable
  await settled();
  await page.waitForTimeout(800);
  await center(card);
  await page.mouse.move(700, 450); // off the list: no hover menu over the time
  await shot("17-sidebar-chats");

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
  await approval.waitFor({ timeout: 120000 });
  await settled();
  await page.waitForTimeout(1000);
  await center(approval);
  await shot("05-approval-card");
  await page.getByRole("button", { name: "Edit", exact: true }).click(); // an edit needs a fresh approval
  await page.getByLabel("Recipient").fill("ip-counsel@firm.example");
  await page.getByRole("button", { name: "Send edit for fresh approval" }).click();
  await page.getByText("Edited. This is a new request; the old one was cancelled.").waitFor({ timeout: 60000 });
  await page.waitForTimeout(800);
  await center(page.getByLabel("Approval required"));
  await shot("05b-approval-edited");
  await page.getByRole("button", { name: "Approve" }).click();
  await page.getByText("Nothing more is waiting for approval").waitFor({ timeout: 60000 });

  await send("apply the change files"); // CH-1 and CH-2: the app marks work stale and blocks what needs counsel
  const change = page.getByRole("region", { name: "Change" });
  await change.waitFor({ timeout: 60000 });
  await settled();
  await page.waitForTimeout(1000);
  await center(change);
  await shot("06-stale-and-blocked-after-change");

  await change.getByRole("button", { name: "Recheck affected work" }).click(); // only a person starts it
  const result = page.getByRole("region", { name: "Recheck result" });
  await result.waitFor({ timeout: 120000 });
  await settled();
  await page.getByRole("textbox", { name: "Message" }).waitFor({ state: "visible" });
  await page.waitForTimeout(1500);
  await center(result);
  await shot("07-recheck-result");

  await page.getByRole("tab", { name: "Outputs" }).click(); // open an artifact: the rebuilt packet has two versions
  await page.getByRole("tabpanel").getByRole("button", { name: /^Open Counsel packet/ }).first().click();
  const viewer = page.getByRole("dialog");
  await viewer.getByRole("group", { name: "Versions" }).waitFor({ timeout: 30000 });
  await page.waitForTimeout(800);
  await shot("08-artifact-viewer");
  await viewer.getByRole("button", { name: "Close" }).click();

  // A reload is the same chat, whole: the address names it.
  await page.reload({ waitUntil: "networkidle" }); // the address is the chat: a reload shows it whole again
  await page.getByRole("region", { name: "Recheck result" }).waitFor({ timeout: 60000 });

  await page.setViewportSize({ width: 950, height: 900 }); // a narrow pane: composer pinned, details folded away
  await page.waitForTimeout(500);
  const recs = page.getByRole("table", { name: "Recommendations" });
  await center(recs);
  await shot("09-narrow-recommendations");
  const chip = recs.getByRole("button", { name: /INV-\d+ notes/ }).first();
  await chip.scrollIntoViewIfNeeded(); // the chip must be on screen and still before the click
  await chip.waitFor({ state: "visible" });
  await page.waitForTimeout(400);
  await chip.click({ timeout: 15000 });
  await page.getByRole("button", { name: "Back to chat" }).waitFor(); // clicking a chip opened the details
  await page.waitForTimeout(500);
  await center(page.getByRole("region", { name: "Why" }));
  await shot("10-narrow-why-panel");

  await page.getByRole("button", { name: "Back to chat" }).click();
  const narrow = page.getByRole("region", { name: "Run report" }).first(); // tooltips at 950 px
  if ((await narrow.getByRole("button", { name: /^Details/ }).getAttribute("aria-expanded")) !== "true") await narrow.getByRole("button", { name: /^Details/ }).click();
  await narrow.evaluate((el) => el.scrollIntoView({ block: "start" }));
  await narrow.getByRole("button", { name: /Veltrix Sensing page/ }).first().hover();
  await page.waitForTimeout(400);
  await shot("14-narrow-report-tooltip");

  await page.mouse.move(0, 0);
  await page.getByRole("button", { name: "Open chats" }).click(); // narrow: the list slides over the chat
  await page.getByRole("dialog", { name: "Chats" }).waitFor();
  await page.waitForTimeout(500);
  await shot("18-narrow-sidebar");
} catch (e) {
  await shot("error").catch(() => {});
  console.error(String(e));
  process.exitCode = 1;
}
await browser.close();
