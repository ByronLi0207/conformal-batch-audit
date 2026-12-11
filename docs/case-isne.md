# Check a day of New England electricity demand

A grid forecasting analyst wants to know whether demand missed the forecast bands too often or in a cluster.
These are ISO New England's hourly demand and day-ahead point forecasts in MWh.
Downloaded on 2026-12-10 from the [U.S. Energy Information Administration, Form EIA-930](https://www.eia.gov/electricity/930-content/about.html).
The data are in the public domain under the [EIA reuse policy](https://www.eia.gov/about/copyrights_reuse.php).

From the cloned repository root after following the [install steps](../README.md#install), create `isne-case-plan.json` with the `plan` command below.
The example uses the bundled [calibration CSV](../examples/isne-calibration.csv) and [batch CSV](../examples/isne-batch.csv).
Calibrate on January 8–14, 2024, and audit January 16 in Eastern Standard Time.
Leave January 15 for day-ahead forecast issuance. Use hour-ending UTC order.
Set 90% coverage and check 4- and 7-hour windows.

```sh
conformal-batch-audit plan --intervals --closed --coverage 0.9 \
  --n-calibration 168 --batch-size 24 --windows 4,7 > isne-case-plan.json
conformal-batch-audit audit --plan isne-case-plan.json \
  --calibration examples/isne-calibration.csv --batch examples/isne-batch.csv \
  --misses-output isne-case-misses.csv
```

```text
ALERT: Count and clustering p-value upper bound = 0.0089448889 (limit 0.05). Review examples/isne-batch.csv.
Batch: 7/24 missed (70.8% covered).
Interval adjustment: 769.0 per side (subtract from lower, add to upper).
Windows checked: 4, 7 rows.
Strongest window: rows 1–4, 3 misses (timestamp: 2024-01-16T06:00Z to 2024-01-16T09:00Z).
Misses by direction: 0 below, 7 above. Next: Check forecasts and actuals in the strongest window.
Scope: one batch fixed in advance, with exchangeable scores. Cutoff ties count as covered.
```

The forecast band extends 769 MWh on each side of the point forecast.
The text report shows that all seven misses were above the band.
The four-hour window has the smaller local p-value after accounting for window length.
Exit code 1 signals an alert. Hourly errors can be dependent, so read the alert as
a description of this day. The cause of the errors and future coverage remain unknown.

## Rebuild the inputs

Download the hourly data to `eia-load.json` with `curl`. The public demo key may hit a request limit.
Pair demand (`D`) with forecast (`DF`) and use the point forecast for both raw endpoints.

```sh
curl -fsSLG 'https://api.eia.gov/v2/electricity/rto/region-data/data/' \
  --data-urlencode 'api_key=DEMO_KEY' --data-urlencode 'frequency=hourly' \
  --data-urlencode 'data[0]=value' --data-urlencode 'facets[respondent][]=ISNE' \
  --data-urlencode 'facets[type][]=D' --data-urlencode 'facets[type][]=DF' \
  --data-urlencode 'start=2024-01-08T06' --data-urlencode 'end=2024-01-17T05' -o eia-load.json
```

After the download succeeds, write new copies of both input CSVs in the current directory.

```sh
python3 - <<'PY'
import csv, json
data = json.load(open("eia-load.json", encoding="utf-8"))["response"]["data"]
values = {(r["period"], r["type"]): int(r["value"]) for r in data}
splits = [("calibration", "2024-01-08T06", "2024-01-15T05"), ("batch", "2024-01-16T06", "2024-01-17T05")]
for name, start, end in splits:
    periods = sorted(p for p, kind in values if kind == "DF" and start <= p <= end)
    with open(f"isne-{name}.csv", "w", encoding="utf-8", newline="") as output:
        writer = csv.writer(output, lineterminator="\n")
        writer.writerow(["timestamp", "y", "lower", "upper"])
        writer.writerows((p + ":00Z", values[p, "D"], values[p, "DF"], values[p, "DF"]) for p in periods)
PY
```
