# Scale benchmark

Each row used a fresh worker, the same calibration design, and a deterministic
roughly one-in-ten miss pattern. Warm evaluation reuses the exact null table.
The timer covers table construction and 100 warm
evaluations per completed design. Each worker had a 30.0-second
wall budget. Peak memory is the worker's full resident-set high-water mark.

Runtime: Python 3.9.6, Darwin arm64.

| Batch size | Window widths | Status | Build or time to stop (s) | Warm median audit (ms) | Peak RSS (MiB) |
| ---: | --- | --- | ---: | ---: | ---: |
| 40 | 4, 7 | Complete | 0.010 | 0.049 | 17.8 |
| 40 | 4, 7, 14 | Complete | 0.985 | 0.066 | 22.3 |
| 200 | 4, 7 | Complete | 0.080 | 0.240 | 20.8 |
| 200 | 4, 7, 14 | Complete | 5.859 | 0.345 | 169.6 |
| 1000 | 4, 7 | Complete | 2.736 | 1.215 | 55.2 |
| 1000 | 4, 7, 14 | Workspace guard | 11.445 | — | 623.2 |

Incomplete rows record the time to stop. A workspace guard rejects a design
whose full packed suffix table would exceed the modeled memory budget.
Timing and RSS depend on the machine and load.
