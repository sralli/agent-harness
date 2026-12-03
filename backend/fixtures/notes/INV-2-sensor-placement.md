> SYNTHETIC: invented for testing; no real company, person or patent.

# INV-2 Sensor placement (engineering note, SYNTHETIC)
Author: Idris Falconer. Date: 2026-02-11. Note version: 1.
Problem: ceiling-mounted radars leave blind zones behind partitions; installers place by rule of thumb.
Mechanism: from a floor plan with partition heights, a ray-casting model estimates 60 GHz path loss through each partition material and scores candidate mounting points by the area covered above a minimum return-power threshold. A greedy set-cover pass picks the fewest sensors that cover at least 95 percent of seat area.
Alternatives tried: fixed grid spacing of 4 m (over-buys sensors); manual survey (slow).
Contributors: Idris Falconer, Priya Lindqvist.
Open point: none recorded.
