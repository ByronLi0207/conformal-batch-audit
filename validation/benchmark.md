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
| 40 | 4, 7, 14 | Complete | 0.988 | 0.065 | 22.5 |
| 200 | 4, 7 | Complete | 0.081 | 0.243 | 21.6 |
| 200 | 4, 7, 14 | Complete | 6.083 | 0.355 | 169.9 |
| 1000 | 4, 7 | Complete | 2.714 | 1.191 | 50.1 |
| 1000 | 4, 7, 14 | Workspace guard | 0.184 | — | 20.8 |

Incomplete rows record the time to stop. A workspace guard rejects a design
whose full packed suffix table would exceed the modeled memory budget.
Timing and RSS depend on the machine and load.
