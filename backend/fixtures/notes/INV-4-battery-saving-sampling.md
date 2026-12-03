> SYNTHETIC: invented for testing; no real company, person or patent.

# INV-4 Battery-saving sampling (engineering note, SYNTHETIC)
Author: Tobias Quenby. Date: 2026-05-02. Note version: 1.
Problem: continuous 60 GHz sensing drains a coin-cell pack in weeks.
Mechanism: the radar runs a cheap low-rate motion check; when motion is absent it lengthens the sampling interval in steps. When motion is seen it drops back to the fast rate and runs a full presence measurement. The step rule for lengthening the interval is described only as "adaptive".
Alternatives tried: fixed 1 Hz duty cycle (lasts about 5 weeks); fixed 0.1 Hz (misses short visits).
Contributors: Tobias Quenby.
MISSING: the interval step rule and the threshold that triggers the fast rate are not written down. Do not guess; ask the inventor.
