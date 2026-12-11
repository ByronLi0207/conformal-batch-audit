# Check two years of monthly carbon dioxide forecasts

A climate data analyst predicts next month's carbon dioxide level at Mauna Loa with a simple rule.
They want to know whether 2024 and 2025 missed the band too often or in a cluster.
The data are monthly mean carbon dioxide mole fractions in parts per million (ppm) from the NOAA Global Monitoring Laboratory.
Downloaded on 2026-12-11 from the [Mauna Loa monthly mean file](https://gml.noaa.gov/webdata/ccgg/trends/co2/co2_mm_mlo.csv). [Trends page](https://gml.noaa.gov/ccgg/trends/)
NOAA makes these data freely available and asks for citation of the laboratory. December 2022 to June 2023 were measured at Maunakea after the Mauna Loa eruption.

The forecast for a month is the value 12 months earlier plus the latest 12-month change. The score is the size of the forecast error in ppm.
Calibrate on 2016–2023 (96 months). Audit 2024–2025 (24 months).
Set 90% coverage and check 3- and 6-month windows.

From the cloned repository root after following the [install steps](../README.md#install), run the check on the bundled [calibration CSV](../examples/maunaloa-calibration.csv) and [batch CSV](../examples/maunaloa-batch.csv).

```sh
conformal-batch-audit check --calibration examples/maunaloa-calibration.csv \
  --batch examples/maunaloa-batch.csv --coverage 0.9 --windows 3,6 \
  --id-column month --misses-output maunaloa-misses.csv
```

```text
No alert: Count and clustering p = 0.22400673 (limit 0.05). Review examples/maunaloa-batch.csv.
Batch: 4/24 missed (83.3% covered).
Windows checked: 3, 6 rows.
Strongest window: rows 2–4, 2 misses (month: 2024-02 to 2024-04).
Scope: one batch fixed in advance, with exchangeable scores. Cutoff ties are broken at random.
```

## How to read it

Exit code 0 means no alert. Four misses in 24 months is more than the 2.4 expected at 90% coverage, but not unusual.
With `--details`, the cutoff score is 0.89. So the band is the forecast plus or minus 0.89 ppm.
The misses file flags February 2024, April 2024, February 2025 and June 2025.
The largest error was 1.31 ppm in February 2025. No two misses are in consecutive months.

Independent check: in R, the 88th smallest of the 96 calibration scores is 0.89, and 4 batch scores lie above it.
The exact chance of 4 or more misses under exchangeability is 0.19579159, which matches the count diagnostic in `--details`.

## What the tool cannot answer here

Monthly errors share a seasonal cycle and a growing trend, so exchangeability is only a working assumption.
The result does not say why carbon dioxide grew fast in 2024 or how the band will do in 2026.
The site change in 2022–2023 falls inside the calibration years. The tool cannot tell whether it changed the errors.
A no-alert result is not proof that the forecast is good. Two years of months can only detect large problems.

## Rebuild the inputs

Download the monthly file, compute the forecast and score for each month, and split by year.

```sh
curl -fsS -o co2_mm_mlo.csv https://gml.noaa.gov/webdata/ccgg/trends/co2/co2_mm_mlo.csv
grep -v '^#' co2_mm_mlo.csv | awk -F, 'NR > 1 { i++; y[i] = $4; m = sprintf("%d-%02d", $1, $2)
  if (i > 13) { f = y[i-12] + y[i-1] - y[i-13]; s = y[i] - f; if (s < 0) s = -s
  print m "," y[i] "," sprintf("%.2f", f) "," sprintf("%.2f", s) } }' > co2-all.csv
echo "month,co2_ppm,forecast_ppm,score" > maunaloa-calibration.csv
grep -E '^20(1[6-9]|2[0-3])-' co2-all.csv >> maunaloa-calibration.csv
echo "month,co2_ppm,forecast_ppm,score" > maunaloa-batch.csv
grep -E '^202[45]-' co2-all.csv >> maunaloa-batch.csv
```
NOAA may revise recent months. If the files differ from the bundled copies, the output may change.
