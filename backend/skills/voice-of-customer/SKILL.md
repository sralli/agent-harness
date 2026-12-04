---
name: voice-of-customer
metadata:
  version: "1"
description: Read the mock reviews and keyword data and save themed findings that keep ids, dates, regions and units.
tools: [reviews.query, keywords.query, artifacts.save]
outputs:
  - kind: voice-of-customer
    fields: [reviews_read, reviews_total, reviews_read_text, review_count_total, review_count_unique, units_preserved, review_findings, keyword_findings, keyword_note]
    grounded:
      - {at: "review_findings[]", require: [theme, review_ids, reviews, summary, sample_note, kind]}
      - {at: "review_findings[].reviews[]", require: [review_id, date, region, product]}
      - {at: "keyword_findings[]", require: [keyword_id, keyword, geography, unit, period, monthly_searches]}
    rules:
      - {name: min_items_if_read, at: [review_findings], values: [reviews_read]}
      - {name: enum, at: ["review_findings[].kind"], values: [inference]}
      - {name: no_legal_words, at: ["review_findings[].summary", "review_findings[].note", keyword_note]}
---

Reads every review and keyword row, drops exact repeats (same product, date and text) and counts them once,
then saves one `voice-of-customer` artifact:

* `reviews_read` and `reviews_total`: "n of N reviews read". Each theme says "k of n unique reviews".
* Each theme keeps its `review_ids`, and each cited review keeps `date`, `region`, `product` and its
  text as written (units untouched). A duplicate's id is listed under `duplicate_review_ids`.
* Themes are `inference`, never a fact. A theme note says the sample is small and is not market
  prevalence. No percentage of "customers" is ever claimed.
* Keyword rows keep `geography`, `unit` and `period`. A volume the source does not report stays
  `{"kind": "unknown", ...}`; it is never read as 0. Search interest is not proof of demand.
