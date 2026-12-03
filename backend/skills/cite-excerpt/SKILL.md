---
name: cite-excerpt
metadata:
  version: "1"
description: "Save an exact quote from a fetched source as an excerpt, or report it Unverified if the quote is not in the source text."
agents: [research, patent]
tools: [evidence.excerpt]
---

Call `cite(source_id, source_text, quote)` from `cite_excerpt.py`. The quote must appear verbatim (whitespace-normalised) in the source text. If it does, the excerpt is saved and its id returned. If not, nothing is saved and the result is `unverified` with the reason. Snippets are never evidence; pass the fetched page text.
