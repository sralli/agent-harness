// Close what a half-arrived reply leaves open, so the parser never shows raw syntax mid-stream.
// Only the tail is looked at: complete text is returned unchanged.

const count = (text: string, re: RegExp): number => (text.match(re) ?? []).length;

/** Close an open code fence, code span, bold or italic run, and hold back a half-written table row or link. */
export function repairMarkdown(text: string): string {
  let out = text;
  if (count(out, /^```/gm) % 2 === 1) return `${out}\n\`\`\``; // inside a fence: nothing else is markup
  const lastBreak = out.lastIndexOf("\n");
  const tail = out.slice(lastBreak + 1);
  if (/^\s*\|/.test(tail) && !/\|\s*$/.test(tail)) out = out.slice(0, Math.max(lastBreak, 0)); // a row still arriving
  out = out.replace(/\[[^\]\n]*$/, (m) => (/^\[\d{0,2}$/.test(m) ? "" : m.slice(1))); // an open [ or [n: no raw bracket
  out = out.replace(/\]\([^)\n]*$/, "]"); // a link whose address is still arriving
  const noCode = out.replace(/`[^`\n]*`/g, "");
  if (count(noCode, /`/g) % 2 === 1) out += "`";
  if (count(noCode, /\*\*/g) % 2 === 1) out += "**";
  const singles = count(noCode.replace(/\*\*/g, ""), /\*/g);
  if (singles % 2 === 1 && !/(^|\n)\s*\*\s/.test(tail)) out += "*";
  return out;
}
