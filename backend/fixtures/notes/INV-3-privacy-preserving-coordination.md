> SYNTHETIC: invented for testing; no real company, person or patent.

# INV-3 Privacy-preserving coordination (engineering note, SYNTHETIC)
Author: Priya Lindqvist. Date: 2026-01-20. Note version: 3.
Problem: when several sensors see the same person in an overlap zone, counts double unless sensors share tracks, which can leak movement paths.
Mechanism: each sensor publishes only a coarse occupancy bitmap of 1 m cells, XOR-masked with a rotating per-day key shared through the building gateway. The gateway sums masked bitmaps across sensors and subtracts overlap-cell duplicates, so it learns counts per cell group but no individual track. Keys rotate at 00:00 local time and are never stored with counts.
Alternatives tried: sharing raw tracks (leaks paths); each sensor counting alone (double counts in overlaps).
Contributors: Priya Lindqvist, Tobias Quenby.
Open point: none recorded.
