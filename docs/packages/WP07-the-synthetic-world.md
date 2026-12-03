# WP07: The synthetic world

Wave 1 · Spec reviewer: SR4 · Migration: none · Depends on: WP00

## Goal
Write every fictional input, the traps the tests need, the change files, golden outputs and example conversations.

## Owns (only edit these)
- `backend/fixtures/`

## Build
- Venture: 60 GHz mmWave radar occupancy sensor for office buildings, US and UK. Every file says SYNTHETIC.
- Four inventions with real technical mechanisms: self-calibration, sensor placement, privacy-preserving coordination, battery-saving sampling. One detail deliberately missing.
- Contributor records (all internal at baseline), dated disclosure history (one near the one-year mark), business priorities, two blank templates (disclosure form, filing worksheet) with required fields.
- Five fictional competitors plus manual alternatives (badge swipes, manual headcounts, Wi-Fi connection counts). Traps: one duplicate company under two names, one conflicting price, one page that fails to fetch, one page with an injection instruction.
- About 20 reviews (one repeated, mixed units, ids, dates, regions) and about 10 keyword rows (one missing volume).
- Four patent families with SYN- ids (two members in one family, one conflicting status). Fifth family held in `changes/` as the closer prior art for self-calibration; `changes/` also holds the outside contributor (a contractor from a sensor supplier).
- Golden expected outputs for the demo and two example conversations.

## Acceptance tests (write these first)
- [ ] A fixture lint script checks every file is labelled SYNTHETIC and every SYN- id is unique.
- [ ] Each trap is listed in fixtures/TRAPS.md with the test that uses it.

## Brief asks covered
R13, R14 (see docs/asks.yaml)

## Not in this package
- Tool adapters reading these files (WP08).
