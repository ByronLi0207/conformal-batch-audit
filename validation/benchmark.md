# Scale benchmark

Each row used a fresh worker, the same calibration design, and a deterministic
roughly one-in-ten miss pattern. Warm evaluation reuses the exact null table.
The timer covers table construction and 100 warm
evaluations per completed design. Each worker had a 30.0-second
wall budget. Peak memory is the worker's full resident-set high-water mark.

Runtime: Python 3.9.6, Darwin arm64.

| Batch size | Window widths | Status | Build or time to stop (s) | Warm median audit (ms) | Peak RSS (MiB) |
| ---: | --- | --- | ---: | ---: | ---: |
| 40 | 4, 7 | Complete | 0.011 | 0.050 | 18.6 |
| 40 | 4, 7, 14 | Complete | 0.966 | 0.066 | 22.2 |
| 200 | 4, 7 | Complete | 0.080 | 0.246 | 21.5 |
| 200 | 4, 7, 14 | Complete | 6.011 | 0.350 | 170.0 |
| 1000 | 4, 7 | Complete | 2.769 | 1.248 | 57.9 |
| 1000 | 4, 7, 14 | Workspace guard | 0.187 | — | 20.3 |
| 1500 | 1 | Complete | 0.566 | 1.233 | 25.2 |
| 1500 | 1500 | Complete | 0.418 | 0.370 | 23.8 |
| 1500 | 1, 1500 | Complete | 0.571 | 1.226 | 25.9 |

Incomplete rows record the time to stop. A workspace guard rejects a design
whose full packed suffix table would exceed the modeled memory budget.
Timing and RSS depend on the machine and load.
