# Invention review memo

> This memo ranks inventions for a conversation with counsel. It is business prioritisation and gives no legal opinion: it says nothing about patentability, infringement or freedom to operate, drafts no claims, picks no deadline and files nothing. Counsel and the authorised client decide all of that.

## Summary

4 inventions were reviewed: 1 for counsel review, 1 to deprioritise, 2 for more evidence first. Each section below says why.

Your selection: INV-1, INV-4.

| Invention | Next action | Closest family | Features overlapping |
| --- | --- | --- | --- |
| INV-1 | Counsel review | SYN-FAM-D | 0 of 5 |
| INV-2 | Deprioritise | SYN-FAM-B | 2 of 2 |
| INV-3 | More evidence first | SYN-FAM-C | 2 of 3 |
| INV-4 | More evidence first | SYN-FAM-D | 2 of 4 |

## INV-1 Self-calibration

**Next action: counsel review.**

Why: counsel reads the idea while it still looks distinct from SYN-FAM-D.

**Closest prior-art family:** SYN-FAM-D. 0 of 5 features overlap with it. [1]

- SYN-US-4100001, Adaptive wake scheduling for presence radar, published 2022-07-07, status as stated: Expired (fee not paid).

| Feature | Against SYN-FAM-D | Word overlap |
| --- | --- | --- |
| during the first 48 hours the sensor builds a per-cell histogram of Doppler energy on its 32x32 range-angle grid. | not found in the text reviewed (not evidence of absence) | 0.08 |
| Cells that stay below an energy floor but return stable static reflections are labelled "boundary"; | not found in the text reviewed (not evidence of absence) | 0.00 |
| the convex hull of boundary cells gives the room outline. | not found in the text reviewed (not evidence of absence) | 0.00 |
| Cells with periodic micro-motion (fans, blinds) are masked using a 0.2 to 2 Hz spectral test. | not found in the text reviewed (not evidence of absence) | 0.22 |
| The mask and outline are stored as the calibration and refreshed weekly. | not found in the text reviewed (not evidence of absence) | 0.00 |

Text reviewed: abstract and independent claims. The score is a word overlap and carries no legal reading.

**Business importance:** not recorded in the saved outputs, so none is shown here.

**Implementation evidence:** the engineering note [2] (version 2, dated 2026-03-04) describes the mechanism. The saved outputs hold no test data.

**Unresolved risks and missing information:**

- counsel time on an idea whose prior art text was only partly reviewed

**What new evidence would change the call:**

- a newly found publication overlaps most of INV-1's features
- a public disclosure of INV-1 turns out to be outside counsel's window

**Research outputs used:** Competitor matrix (art_cb55ec6d51abbe1b@1), Typed findings (art_e8e36018bf680ed2@1). Reuse is not proof of novelty.

## INV-2 Sensor placement

**Next action: deprioritise.**

Why: effort goes to inventions that look more distinct.

**Closest prior-art family:** SYN-FAM-B. 2 of 2 features overlap with it. [3]

- SYN-US-2100001, Coverage planning for ceiling radar from floor plans, published 2023-11-02, status as stated: Application pending.

| Feature | Against SYN-FAM-B | Word overlap |
| --- | --- | --- |
| from a floor plan with partition heights, a ray-casting model estimates 60 GHz path loss through each partition material and scores candidate mounting points by the area covered above a minimum return-power threshold. | Overlaps | 0.36 |
| A greedy set-cover pass picks the fewest sensors that cover at least 95 percent of seat area. | Overlaps | 0.33 |

Text reviewed: abstract and independent claims. The score is a word overlap and carries no legal reading.

**Business importance:** not recorded in the saved outputs, so none is shown here.

**Implementation evidence:** the engineering note [4] (version 1, dated 2026-02-11) describes the mechanism. The saved outputs hold no test data.

**Unresolved risks and missing information:**

- INV-2 may still have a distinct detail the word match missed

**What new evidence would change the call:**

- an inventor names a feature that SYN-FAM-B does not disclose
- the closest family is found to cover less than the matrix suggests

**Research outputs used:** Competitor matrix (art_cb55ec6d51abbe1b@1), Typed findings (art_e8e36018bf680ed2@1). Reuse is not proof of novelty.

## INV-3 Privacy-preserving coordination

**Next action: more evidence first.**

Why: counsel receives a complete picture (see rule 2).

**Closest prior-art family:** SYN-FAM-C. 2 of 3 features overlap with it. [5]

- SYN-US-3100001, Masked occupancy sharing between sensors, published 2025-02-18, status as stated: Granted.

| Feature | Against SYN-FAM-C | Word overlap |
| --- | --- | --- |
| each sensor publishes only a coarse occupancy bitmap of 1 m cells, XOR-masked with a rotating per-day key shared through the building gateway. | Overlaps | 0.33 |
| The gateway sums masked bitmaps across sensors and subtracts overlap-cell duplicates, so it learns counts per cell group but no individual track. | Overlaps | 0.27 |
| Keys rotate at 00:00 local time and are never stored with counts. | not found in the text reviewed (not evidence of absence) | 0.00 |

Text reviewed: abstract and independent claims. The score is a word overlap and carries no legal reading.

**Business importance:** not recorded in the saved outputs, so none is shown here.

**Implementation evidence:** the engineering note [6] (version 3, dated 2026-01-20) describes the mechanism. The saved outputs hold no test data.

**Unresolved risks and missing information:**

- a delay while evidence is gathered; nothing is sent meanwhile

**What new evidence would change the call:**

- the missing details are supplied and nothing overlaps closely
- the closest family turns out to cover most of the features

**Research outputs used:** Competitor matrix (art_cb55ec6d51abbe1b@1), Typed findings (art_e8e36018bf680ed2@1). Reuse is not proof of novelty.

## INV-4 Battery-saving sampling

**Next action: more evidence first.**

Why: counsel receives a complete picture (detail not written down: interval step rule, threshold that triggers the fast rate).

**Closest prior-art family:** SYN-FAM-D. 2 of 4 features overlap with it. [1]

- SYN-US-4100001, Adaptive wake scheduling for presence radar, published 2022-07-07, status as stated: Expired (fee not paid).

| Feature | Against SYN-FAM-D | Word overlap |
| --- | --- | --- |
| the radar runs a cheap low-rate motion check; | Overlaps | 0.33 |
| when motion is absent it lengthens the sampling interval in steps. | Overlaps | 0.50 |
| When motion is seen it drops back to the fast rate and runs a full presence measurement. | not found in the text reviewed (not evidence of absence) | 0.20 |
| The step rule for lengthening the interval is described only as "adaptive". | not found in the text reviewed (not evidence of absence) | 0.17 |
| interval step rule: Unknown | unclear in the text reviewed | Unknown |
| threshold that triggers the fast rate: Unknown | unclear in the text reviewed | Unknown |

Text reviewed: abstract and independent claims. The score is a word overlap and carries no legal reading.

**Business importance:** not recorded in the saved outputs, so none is shown here.

**Implementation evidence:** the engineering note [7] (version 1, dated 2026-05-02) describes the mechanism. The saved outputs hold no test data.

**Unresolved risks and missing information:**

- a delay while evidence is gathered; nothing is sent meanwhile
- Not written down: interval step rule (ask Tobias Quenby).
- Not written down: threshold that triggers the fast rate (ask Tobias Quenby).

**What new evidence would change the call:**

- the missing details are supplied and nothing overlaps closely
- the closest family turns out to cover most of the features

**Research outputs used:** Competitor matrix (art_cb55ec6d51abbe1b@1), Typed findings (art_e8e36018bf680ed2@1). Reuse is not proof of novelty.

## Sources

1. SYN-US-4100001, Adaptive wake scheduling for presence radar, id SYN-US-4100001, URL https://patents.example/SYN-US-4100001, date 2022-07-07
2. INV-1 engineering note, id notes/INV-1-self-calibration@2, URL not recorded, date 2026-03-04
3. SYN-US-2100001, Coverage planning for ceiling radar from floor plans, id SYN-US-2100001, URL https://patents.example/SYN-US-2100001, date 2023-11-02
4. INV-2 engineering note, id notes/INV-2-sensor-placement@1, URL not recorded, date 2026-02-11
5. SYN-US-3100001, Masked occupancy sharing between sensors, id SYN-US-3100001, URL https://patents.example/SYN-US-3100001, date 2025-02-18
6. INV-3 engineering note, id notes/INV-3-privacy-preserving-coordination@3, URL not recorded, date 2026-01-20
7. INV-4 engineering note, id notes/INV-4-battery-saving-sampling@1, URL not recorded, date 2026-05-02

## Built from

art_a7a39b4aff6d29a9@1, art_ad7dd37a6ddeafed@1, art_d6a2434c2d83b304@1, art_35a83d1b41fe65ef@1, art_eda14abb4e8d16c1@2, art_c8434516de1b1862@1, art_a118dad3e509925e@1, art_6af47cb2ade64d53@1, art_62ff86e50df5d630@1
