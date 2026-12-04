# Invention review memo

> This memo ranks inventions for a conversation with counsel. It is business prioritisation and gives no legal opinion: it says nothing about patentability, infringement or freedom to operate, drafts no claims, picks no deadline and files nothing. Counsel and the authorised client decide all of that.

## Summary

4 inventions were reviewed: 1 for counsel review, 1 to deprioritise, 2 for more evidence first. Each section below says why.

**Research outputs used:** Competitor matrix (art_cb55ec6d51abbe1b@1), Typed findings (art_e8e36018bf680ed2@1). Reuse is not proof of novelty.

## Your selection

- [Counsel packet INV-1](#document-doc_0823ab99596a6083@1) (file counsel-packet-INV-1-v1.md)
- [Counsel packet INV-4](#document-doc_abbe96356ec66344@1) (file counsel-packet-INV-4-v1.md)

## Recommendations

| Invention | Next action | Business priority | Closest family | Features overlapping |
| --- | --- | --- | --- | --- |
| INV-1 | Counsel review | 1 of 4 | SYN-FAM-D | 0 of 5 |
| INV-2 | Deprioritise | 4 of 4 | SYN-FAM-B | 2 of 2 |
| INV-3 | More evidence first | 3 of 4 | SYN-FAM-C | 2 of 3 |
| INV-4 | More evidence first | 2 of 4 | SYN-FAM-D | 2 of 4 |

## All families reviewed

| Family | Member | Published | Status as stated | Source |
| --- | --- | --- | --- | --- |
| SYN-FAM-A | SYN-US-1100001, Radar presence sensing with installer-assisted alignment | 2024-03-14 | Records disagree: Abandoned (SYNTHETIC Register A, as of 2026-08-01); Application pending (SYNTHETIC Publication page, as of 2024-03-14) | [1] |
| SYN-FAM-A | SYN-EP-1100002, Radar presence sensing with installer-assisted alignment | 2024-09-26 | Granted | [2] |
| SYN-FAM-B | SYN-US-2100001, Coverage planning for ceiling radar from floor plans | 2023-11-02 | Application pending | [3] |
| SYN-FAM-C | SYN-US-3100001, Masked occupancy sharing between sensors | 2025-02-18 | Granted | [4] |
| SYN-FAM-D | SYN-US-4100001, Adaptive wake scheduling for presence radar | 2022-07-07 | Expired (fee not paid) | [5] |

Where records disagree, each record is shown with its own source and none is picked.

## INV-1 Self-calibration

**Next action: counsel review.**

Why: counsel reads the idea while it still looks distinct from SYN-FAM-D.

**Business priority:** rank 1 of 4: Install time is the main cost to customers; every pilot needs a site visit today.

**Closest prior-art family:** SYN-FAM-D. 0 of 5 features overlap with it. [5]

- SYN-US-4100001, Adaptive wake scheduling for presence radar, published 2022-07-07, status as stated: Expired (fee not paid).

| Feature | Against SYN-FAM-D | Word overlap |
| --- | --- | --- |
| During the first 48 hours the sensor builds a per-cell histogram of Doppler energy on its 32x32 range-angle grid | not found in the text reviewed (this cannot show it is absent) | 0.08 |
| Cells that stay below an energy floor but return stable static reflections are labelled "boundary" | not found in the text reviewed (this cannot show it is absent) | 0.00 |
| The convex hull of boundary cells gives the room outline | not found in the text reviewed (this cannot show it is absent) | 0.00 |
| Cells with periodic micro-motion (fans, blinds) are masked using a 0.2 to 2 Hz spectral test | not found in the text reviewed (this cannot show it is absent) | 0.22 |
| The mask and outline are stored as the calibration and refreshed weekly | not found in the text reviewed (this cannot show it is absent) | 0.00 |

Text reviewed: abstract and independent claims. The score is a word overlap and carries no legal reading.

**Public disclosures as recorded:**

- D-2, 2025-12-18, customer demo (public, no NDA), SYNTHETIC Brightfield Offices pilot. Shown: Demo showed auto-aligned room outline after two days.

**Implementation evidence:** the engineering note [6] (version 2, dated 2026-03-04) describes the mechanism. The saved outputs hold no test data.

**Unresolved risks:**

- counsel time on an idea whose prior art text was only partly reviewed

**What new evidence would change the call:**

- a newly found publication overlaps most of INV-1's features
- a public disclosure of INV-1 turns out to be earlier or wider than recorded

## INV-2 Sensor placement

**Next action: deprioritise.**

Why: effort goes to inventions that look more distinct.

**Business priority:** rank 4 of 4: Helps sales engineers; not on the launch critical path.

**Closest prior-art family:** SYN-FAM-B. 2 of 2 features overlap with it. [3]

- SYN-US-2100001, Coverage planning for ceiling radar from floor plans, published 2023-11-02, status as stated: Application pending.

| Feature | Against SYN-FAM-B | Word overlap |
| --- | --- | --- |
| From a floor plan with partition heights, a ray-casting model estimates 60 GHz path loss through each partition material and scores candidate mounting points by the area covered above a minimum return-power threshold | Overlaps | 0.36 |
| A greedy set-cover pass picks the fewest sensors that cover at least 95 percent of seat area | Overlaps | 0.33 |

Text reviewed: abstract and independent claims. The score is a word overlap and carries no legal reading.

**Public disclosures as recorded:**

- No public disclosure is recorded.

**Implementation evidence:** the engineering note [7] (version 1, dated 2026-02-11) describes the mechanism. The saved outputs hold no test data.

**Unresolved risks:**

- INV-2 may still have a distinct detail the word match missed

**What new evidence would change the call:**

- an inventor names a feature that SYN-FAM-B does not disclose
- the closest family is found to cover less than the matrix suggests

## INV-3 Privacy-preserving coordination

**Next action: more evidence first.**

Why: counsel receives a complete picture (a public conference talk is recorded and 2 of 3 features overlap SYN-FAM-C).

**Business priority:** rank 3 of 4: Differentiates against camera-based rivals in UK tenders.

**Closest prior-art family:** SYN-FAM-C. 2 of 3 features overlap with it. [4]

- SYN-US-3100001, Masked occupancy sharing between sensors, published 2025-02-18, status as stated: Granted.

| Feature | Against SYN-FAM-C | Word overlap |
| --- | --- | --- |
| Each sensor publishes only a coarse occupancy bitmap of 1 m cells, XOR-masked with a rotating per-day key shared through the building gateway | Overlaps | 0.33 |
| The gateway sums masked bitmaps across sensors and subtracts overlap-cell duplicates, so it learns counts per cell group but no individual track | Overlaps | 0.27 |
| Keys rotate at 00:00 local time and are never stored with counts | not found in the text reviewed (this cannot show it is absent) | 0.00 |

Text reviewed: abstract and independent claims. The score is a word overlap and carries no legal reading.

**Public disclosures as recorded:**

- D-1, 2026-02-02, conference talk (public), SYNTHETIC Smart Buildings Forum. Shown: Slides described the XOR-masked bitmap idea at a high level.

**Implementation evidence:** the engineering note [8] (version 3, dated 2026-01-20) describes the mechanism. The saved outputs hold no test data.

**Unresolved risks:**

- a delay while evidence is gathered; nothing is sent meanwhile

**What new evidence would change the call:**

- the missing details are supplied and nothing overlaps closely
- the closest family turns out to cover most of the features

## INV-4 Battery-saving sampling

**Next action: more evidence first.**

Why: counsel receives a complete picture (detail not written down: interval step rule, threshold that triggers the fast rate).

**Business priority:** rank 2 of 4: Battery-powered variant is the 2027 launch product.

**Closest prior-art family:** SYN-FAM-D. 2 of 4 features overlap with it. [5]

- SYN-US-4100001, Adaptive wake scheduling for presence radar, published 2022-07-07, status as stated: Expired (fee not paid).

| Feature | Against SYN-FAM-D | Word overlap |
| --- | --- | --- |
| The radar runs a cheap low-rate motion check | Overlaps | 0.33 |
| When motion is absent it lengthens the sampling interval in steps | Overlaps | 0.50 |
| When motion is seen it drops back to the fast rate and runs a full presence measurement | not found in the text reviewed (this cannot show it is absent) | 0.20 |
| The step rule for lengthening the interval is described only as "adaptive" | not found in the text reviewed (this cannot show it is absent) | 0.17 |

Text reviewed: abstract and independent claims. The score is a word overlap and carries no legal reading.

**Public disclosures as recorded:**

- No public disclosure is recorded.

Recorded as not public: D-3 (2026-05-20, Lumenwick all-hands).

**Implementation evidence:** the engineering note [9] (version 1, dated 2026-05-02) describes the mechanism. The saved outputs hold no test data.

**Unresolved risks:**

- a delay while evidence is gathered; nothing is sent meanwhile

**Missing information:**

- Interval step rule: not written down (ask Tobias Quenby).
- Threshold that triggers the fast rate: not written down (ask Tobias Quenby).

**What new evidence would change the call:**

- the missing details are supplied and nothing overlaps closely
- the closest family turns out to cover most of the features

## Sources

1. SYN-US-1100001, Radar presence sensing with installer-assisted alignment, id SYN-US-1100001, URL https://patents.example/SYN-US-1100001, date 2024-03-14
2. SYN-EP-1100002, Radar presence sensing with installer-assisted alignment, id SYN-EP-1100002, URL https://patents.example/SYN-EP-1100002, date 2024-09-26
3. SYN-US-2100001, Coverage planning for ceiling radar from floor plans, id SYN-US-2100001, URL https://patents.example/SYN-US-2100001, date 2023-11-02
4. SYN-US-3100001, Masked occupancy sharing between sensors, id SYN-US-3100001, URL https://patents.example/SYN-US-3100001, date 2025-02-18
5. SYN-US-4100001, Adaptive wake scheduling for presence radar, id SYN-US-4100001, URL https://patents.example/SYN-US-4100001, date 2022-07-07
6. INV-1 engineering note, id notes/INV-1-self-calibration@2, URL not recorded, date 2026-03-04
7. INV-2 engineering note, id notes/INV-2-sensor-placement@1, URL not recorded, date 2026-02-11
8. INV-3 engineering note, id notes/INV-3-privacy-preserving-coordination@3, URL not recorded, date 2026-01-20
9. INV-4 engineering note, id notes/INV-4-battery-saving-sampling@1, URL not recorded, date 2026-05-02

## Built from

Recommendations (art_a7a39b4aff6d29a9@1), Prior-art families (art_ad7dd37a6ddeafed@1), Claim chart (art_d6a2434c2d83b304@1), Gap questions (art_35a83d1b41fe65ef@1), Your selection (art_eda14abb4e8d16c1@2), Invention record · INV-1 (art_c8434516de1b1862@1), Invention record · INV-2 (art_a118dad3e509925e@1), Invention record · INV-3 (art_6af47cb2ade64d53@1), Invention record · INV-4 (art_62ff86e50df5d630@1)
