# Check a month of Potomac River flow forecasts

A water supply planner uses yesterday's river flow as the forecast for today.
They want to know whether September 2024 missed the band too often or in a cluster.
The data are daily mean discharge in cubic feet per second at USGS gauge 01646500, Potomac River near Washington, DC (Little Falls).
Downloaded on 2026-12-11 from the [USGS Water Data for the Nation](https://waterdata.usgs.gov/monitoring-location/01646500/) daily values service.
USGS data are in the public domain ([USGS copyright policy](https://www.usgs.gov/information-policies-and-instructions/copyrights-and-credits)). All values used here are marked approved; August 20–26 are also marked estimated.

The score is the size of the day-to-day change on a log scale, `|log(flow / previous_flow)|`.
A larger score means yesterday's flow was a worse guess.
Calibrate on June 2 to August 31, 2024 (91 days). Audit September 1–30, 2024 (30 days).
Set 90% coverage and check 4- and 7-day windows.

From the cloned repository root after following the [install steps](../README.md#install), run the check on the bundled [calibration CSV](../examples/potomac-calibration.csv) and [batch CSV](../examples/potomac-batch.csv).

```sh
conformal-batch-audit check --calibration examples/potomac-calibration.csv \
  --batch examples/potomac-batch.csv --coverage 0.9 --windows 4,7 \
  --id-column date --misses-output potomac-misses.csv
```

```text
No alert: Count and clustering p = 0.17557944 (limit 0.05). Review examples/potomac-batch.csv.
Batch: 4/30 missed (86.7% covered).
Windows checked: 4, 7 rows.
Strongest window: rows 24–30, 3 misses (date: 2024-09-24 to 2024-09-30).
Scope: one batch fixed in advance, with exchangeable scores. Cutoff ties are broken at random.
```

## How to read it

Exit code 0 means no alert. Four misses in 30 days is not unusual for a 90% band.
With `--details`, the cutoff score is 0.388424. So the band runs from yesterday's flow divided by 1.47 to yesterday's flow times 1.47.
The misses file flags September 22, 26, 29 and 30. On September 30 the flow rose from 8,930 to 24,300 cubic feet per second.
Three of the four misses fall in the last week, but the window test does not call that a cluster at the 5% limit.

Independent check: in R, the 83rd smallest of the 91 calibration scores is 0.388424, and 4 batch scores lie above it.
The exact chance of 4 or more misses under exchangeability is 0.34096346, which matches the count diagnostic in `--details`.

## What the tool cannot answer here

Daily flows are dependent and storms are seasonal, so exchangeability is only a working assumption.
The result describes this month. It does not say why the flow rose or how the band will do in October.
A no-alert result is not proof that the forecast is good. A month of 30 days can only detect large problems.

## Rebuild the inputs

Download the daily values, compute the score for each day, and split by month.

```sh
curl -fsS -o potomac.rdb 'https://waterservices.usgs.gov/nwis/dv/?format=rdb&sites=01646500&parameterCd=00060&statCd=00003&startDT=2024-06-01&endDT=2024-09-30'
grep '^USGS' potomac.rdb | awk -F'\t' 'BEGIN { OFS = "," }
  NR > 1 { s = log($4 / prev); if (s < 0) s = -s; print $3, $4, prev, sprintf("%.6f", s) }
  { prev = $4 }' > potomac-all.csv
echo "date,flow_cfs,previous_cfs,score" > potomac-calibration.csv
grep -E '^2024-0[678]-' potomac-all.csv >> potomac-calibration.csv
echo "date,flow_cfs,previous_cfs,score" > potomac-batch.csv
grep '^2024-09-' potomac-all.csv >> potomac-batch.csv
```
USGS may revise values later. If the files differ from the bundled copies, the output may change.
