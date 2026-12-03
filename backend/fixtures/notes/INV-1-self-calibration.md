> SYNTHETIC: invented for testing; no real company, person or patent.

# INV-1 Self-calibration (engineering note, SYNTHETIC)
Author: Maren Oyelaran. Date: 2026-03-04. Note version: 2.
Problem: after mounting, the radar's range-angle map must be aligned to the room (wall distances, fixed furniture) by a technician with a walk test, taking about 40 minutes per room.
Mechanism: during the first 48 hours the sensor builds a per-cell histogram of Doppler energy on its 32x32 range-angle grid. Cells that stay below an energy floor but return stable static reflections are labelled "boundary"; the convex hull of boundary cells gives the room outline. Cells with periodic micro-motion (fans, blinds) are masked using a 0.2 to 2 Hz spectral test. The mask and outline are stored as the calibration and refreshed weekly.
Alternatives tried: a technician walk test (accurate, slow); a floor-plan upload (needs customer data, often stale).
Contributors: Maren Oyelaran, Tobias Quenby.
Open point: none recorded.
