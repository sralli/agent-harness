/** The address a link in model text may point to: a web address that one of the report's own sources names; anything else is shown as plain text. */
export function allowedHref(href: string | undefined, sourceUrls: ReadonlySet<string>): string | null {
  if (href === undefined || href === "") return null;
  let url: URL;
  try {
    url = new URL(href);
  } catch {
    return null;
  }
  if (url.protocol !== "http:" && url.protocol !== "https:") return null;
  return sourceUrls.has(href) || sourceUrls.has(url.href) ? url.href : null;
}
