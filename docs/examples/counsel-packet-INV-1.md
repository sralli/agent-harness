# Counsel packet INV-1

> A complete packet is not filing approval. Counsel and the authorised client decide whether anything is filed, by whom and where.

Packet version 1. Readiness: Needs counsel: every field is filled and counsel decides some of them. 16 fields: 10 complete, 0 missing, 6 needs counsel.

## Forms

### Disclosure form

Saved as art_9b3580fa81cecd10@1.

| Field | Value | Status |
| --- | --- | --- |
| Alternatives | a technician walk test (accurate, slow); a floor-plan upload (needs customer data, often stale). | Complete |
| Contributors | Maren Oyelaran (Lumenwick Sensing, internal); Tobias Quenby (Lumenwick Sensing, internal) | Needs counsel |
| Coverage questions for counsel | Which aspects of Self-calibration are worth protecting, given the cited references? | Complete |
| Figure list | No figures are listed in the engineering note | Complete |
| Prior-art matrix | see the feature-matrix and prior-art-families artifacts | Complete |
| Problem | after mounting, the radar's range-angle map must be aligned to the room (wall distances, fixed furniture) by a technician with a walk test, taking about 40 minutes per room. | Complete |
| Public disclosure history | D-2 2025-12-18 customer demo (public, no NDA) | Needs counsel |
| Source references | notes/INV-1-self-calibration, SYN-US-1100001, SYN-EP-1100002, SYN-US-2100001, SYN-US-3100001, SYN-US-4100001 | Complete |
| Technical explanation | during the first 48 hours the sensor builds a per-cell histogram of Doppler energy on its 32x32 range-angle grid. Cells that stay below an energy floor but return stable static reflections are labelled "boundary"; the convex hull of boundary cells gives the room outline. Cells with periodic micro-motion (fans, blinds) are masked using a 0.2 to 2 Hz spectral test. The mask and outline are stored as the calibration and refreshed weekly. | Complete |
| Title | Self-calibration | Complete |
| Unresolved questions | none recorded | Complete |

### Filing worksheet

Saved as art_01368d4f6b0af204@1.

| Field | Value | Status |
| --- | --- | --- |
| Applicant entity | Lumenwick Sensing | Needs counsel |
| Earliest public disclosure | 2025-12-18 | Complete |
| Inventors | Maren Oyelaran, Tobias Quenby | Needs counsel |
| Jurisdictions to consider | the venture's stated market: office buildings in the US and the UK (counsel confirms this) | Needs counsel |
| Ownership notes | contributors' affiliations: Maren Oyelaran (Lumenwick Sensing, internal), Tobias Quenby (Lumenwick Sensing, internal); no assignment agreements are in the records | Needs counsel |

## Technical explanation

during the first 48 hours the sensor builds a per-cell histogram of Doppler energy on its 32x32 range-angle grid. Cells that stay below an energy floor but return stable static reflections are labelled "boundary"; the convex hull of boundary cells gives the room outline. Cells with periodic micro-motion (fans, blinds) are masked using a 0.2 to 2 Hz spectral test. The mask and outline are stored as the calibration and refreshed weekly. [1]

## Alternatives

a technician walk test (accurate, slow); a floor-plan upload (needs customer data, often stale).

## Contributors and disclosure history

Contributors as recorded: Maren Oyelaran (Lumenwick Sensing, internal); Tobias Quenby (Lumenwick Sensing, internal).

| Id | Date | Kind | Venue | Detail as recorded |
| --- | --- | --- | --- | --- |
| D-2 | 2025-12-18 | customer demo (public, no NDA) | SYNTHETIC Brightfield Offices pilot | Demo showed auto-aligned room outline after two days. |

## Figures

No figures are listed in the engineering note.

## Prior-art comparison

Closest family: SYN-FAM-D [2]. Advice: counsel review.

| Feature | Against SYN-FAM-D |
| --- | --- |
| During the first 48 hours the sensor builds a per-cell histogram of Doppler energy on its 32x32 range-angle grid | not found in the text reviewed (this cannot show it is absent) |
| Cells that stay below an energy floor but return stable static reflections are labelled "boundary" | not found in the text reviewed (this cannot show it is absent) |
| The convex hull of boundary cells gives the room outline | not found in the text reviewed (this cannot show it is absent) |
| Cells with periodic micro-motion (fans, blinds) are masked using a 0.2 to 2 Hz spectral test | not found in the text reviewed (this cannot show it is absent) |
| The mask and outline are stored as the calibration and refreshed weekly | not found in the text reviewed (this cannot show it is absent) |

## Open questions for counsel

- Confirm contributors.
- Confirm public disclosure history.
- Confirm applicant entity.
- Confirm inventors.
- Confirm jurisdictions to consider.
- Confirm ownership notes.

## Sources

1. INV-1 engineering note, id notes/INV-1-self-calibration@2, URL not recorded, date 2026-03-04
2. SYN-US-4100001, Adaptive wake scheduling for presence radar, id SYN-US-4100001, URL https://patents.example/SYN-US-4100001, date 2022-07-07

## Built from

Counsel packet (art_e4e70aafb3c77ab8@1), Form (art_9b3580fa81cecd10@1), Form (art_01368d4f6b0af204@1), Invention record · INV-1 (art_c8434516de1b1862@1)
