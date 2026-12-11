# Usage guide

Run these commands from the root of the cloned repository. Follow the
[install steps](../README.md#install) first.
Pass `--help` to a subcommand to print its usage and options.

## Input format

- Export comma-separated UTF-8 CSV. A byte order mark (BOM) from Excel is accepted. For `check` and `audit`, use two distinct files and keep the batch in prediction order.
- Use a `score` column with finite values. A larger score means a worse fit.
- For intervals, the default headers are `y`, `lower`, and `upper`. Select different headers on `plan --intervals` or `check --intervals` with `--actual-column`, `--lower-column`, and `--upper-column`. Each selected name applies to both CSVs. `audit` uses any headers saved in the plan.
- Headers must be unique after ignoring case and surrounding spaces. Extra columns and blank lines are allowed. Multiple blank headers at the end are ignored when their cells are empty.
- Use `.` as the decimal point and quote numbers with thousands commas, such as `"1,250.5"`. Convert decimal commas before export.
- For issued interval reports, fill missing measurements from the source before running. A blank required value stops the report.
- Reports read year-last slash dates as month/day/year by default. With `review-intervals`, `summarize-intervals`, or `compare-intervals`, use `--day-first` for day/month/year dates and timestamps. For other reports, convert day-first values to ISO before export.

## Check score files

The [README example](../README.md#check-a-batch-of-scores) checks the clustered batch and explains when scores are exchangeable.

Try `examples/dispersed.csv` with the same settings. Window coordinates start at 1 and count predictions. The strongest window helps locate misses. The p-value on the first line makes the decision.

```sh
conformal-batch-audit check --calibration examples/calibration.csv \
  --batch examples/dispersed.csv --coverage 0.9 --windows 4,7 --alpha 0.05
```

```text
No alert: Count and clustering p = 0.37468156 (limit 0.05). Review examples/dispersed.csv.
Batch: 6/40 missed (85.0% covered).
Windows checked: 4, 7 rows.
No window stands out for clustering.
Scope: one batch fixed in advance, with exchangeable scores. Cutoff ties are broken at random.
```

| Option | Meaning |
| --- | --- |
| `--coverage` | Required target coverage, such as `0.9`. |
| `--windows` | Comma-separated window widths. Defaults to 4 and 7 rows, shortened for small batches. |
| `--alpha` | Alert limit. Defaults to `0.05`. |
| `--closed` | Count scores equal to the cutoff as covered and use a p-value that makes an alert harder to trigger. |
| `--tie-seed` | Replay a recorded tie order. Find the code in `--details` or `--json`. |
| `--details` | Show diagnostic p-values, the score cutoff, and any verification results. |
| `--json` | Return the alert decision and exact p-values as JSON. |

For both text and JSON, `check` and `audit` exit 0 for no alert, 1 for an alert, and 2 for an input or design error.
Set each design option once per command.

## Read diagnostics and replay ties

When batch scores equal the cutoff, the default rule puts tied scores in random order to decide which count as misses. Find the replay code in `--details` or the JSON field `tie_seed_used`. To repeat the result, keep the same rows in the same order. Pass the code to `check --tie-seed` or put it in the plan's `tie_seed` field. The false-alarm guarantee for randomized ties applies across fresh draws. A replay falls outside that guarantee.

This coverage puts the cutoff at a score that occurs in the example batch.
Use a fixed replay code to see the same tie order each time.

```sh
conformal-batch-audit check --calibration examples/calibration.csv \
  --batch examples/dispersed.csv --coverage 0.25 --tie-seed 0x1 --details
```

```text
No alert: Count and clustering p = 0.99955826 (limit 0.05). Review examples/dispersed.csv.
Batch: 7/40 missed (82.5% covered).
Windows checked: 4, 7 rows.
Strongest window: rows 37–40, 2 misses.
Scope: replay only. The fresh-draw false-alarm guarantee does not apply.
Cutoff score: 0.25.
  count (diagnostic)     p = 0.99999998
  scan (diagnostic)      p = 0.99085239
  min (diagnostic)       p = 0.99869658
  iid (comparison only)  p = 1
Tie replay code: 0x1
```

## Plan a check for prediction intervals

Create `interval-plan.json` with the `plan` command below. Use the default headers `y`, `lower`, and `upper` or select your headers when creating the plan. The bounds must come from the same predictor before conformal calibration. The tool scores each row as `max(lower - y, y - upper)` and uses cutoff `q` to form `[lower - q, upper + q]`.
The text report shows the per-side adjustment `q` in the input units, including with `--details`. A negative adjustment shrinks the interval.

Before looking at outcomes, save the output of `plan` with your expected row counts. It checks the window design and converts coverage to a cutoff rank. Add `--closed` to use literal interval containment, including endpoints. The example CSVs contain synthetic load readings.

```sh
conformal-batch-audit plan --intervals --closed --n-calibration 19 \
  --coverage 0.9 --batch-size 12 --windows 3,4 > interval-plan.json
conformal-batch-audit audit --plan interval-plan.json \
  --calibration examples/interval-calibration.csv --batch examples/interval-batch.csv
```

```text
ALERT: Count and clustering p-value upper bound = 0.0018075046 (limit 0.05). Review examples/interval-batch.csv.
Batch: 4/12 missed (66.7% covered).
Interval adjustment: 12.0 per side (subtract from lower, add to upper).
Windows checked: 3, 4 rows.
Strongest window: rows 5–8, 4 misses (timestamp: 2025-01-15T04:00:00Z to 2025-01-15T07:00:00Z).
Misses by direction: 2 below, 2 above. Next: Check forecasts and actuals in the strongest window.
Scope: one batch fixed in advance, with exchangeable scores. Cutoff ties count as covered.
```

Omit `--intervals` in `plan` for score files, or use `check --intervals` for a direct check. Use a known cutoff rank with `plan --rank` in place of `--coverage`. The [plan guide](#save-a-plan-for-score-files) covers replay codes, optional file verification, and JSON fields.

For headers such as `actual`, `lower_90`, and `upper_90`, add `--actual-column actual --lower-column lower_90 --upper-column upper_90` to `plan --intervals` or `check --intervals`. The plan saves all three names in `interval_columns` when you use any of these options. Pass both `--calibration` and `--batch` to `plan` to save the file fingerprints too. With `audit`, you can omit the column options if the plan saved the names. Any name you supply must agree with the saved name. If the plan has no saved column names, you can select headers on `audit`.

See the [real demand forecast audit](case-isne.md) for a complete example with hourly data.
Another worked case checks [score files from a river flow forecast](case-potomac.md).
A third case checks [monthly carbon dioxide forecasts](case-maunaloa.md).

## Save a plan for score files

Print a design with a fixed cutoff rank and the default windows.

```sh
conformal-batch-audit plan --n-calibration 39 --rank 36 --batch-size 40
```

```json
{
  "n_calibration": 39,
  "rank": 36,
  "batch_size": 40,
  "windows": [
    4,
    7
  ],
  "alpha": "1/20",
  "tie_seed": null,
  "analysis_mode": "randomized",
  "alarm_rule": "product"
}
```

Create `audit-plan.json` with the `plan` command below. Fit and freeze the score rule, window widths, batch length and ordering rule before examining outcomes. Follow the [CSV input rules](#input-format). Use `plan --intervals` to record `input_format: "intervals"` so `audit` reads actual values and bounds. Plans without this field use score CSVs. Scientific notation is accepted. File order defines the audit order. A prespecified sort on a variable related to the scores can break exchangeability in that order. [Exact sorting counterexample](../validation/r4_dependence.md#exact-risk-after-sorting)

```sh
conformal-batch-audit plan --n-calibration 39 --rank 36 \
  --batch-size 40 --windows 4,7 --alpha 0.05 \
  --calibration examples/calibration.csv --batch examples/clustered.csv > audit-plan.json
conformal-batch-audit audit --plan audit-plan.json \
  --calibration examples/calibration.csv --batch examples/clustered.csv --json
```

The audit exits with code 1. This is the `product` entry under `p_values`.

```json
{
  "exact": "591875634602496/13361712659631693665",
  "value": 4.429638996733302e-05
}
```

The plan records the calibration and batch sizes, cutoff rank, window widths, and alert settings. To save just the design, omit both CSV paths. If you pass both paths, the plan saves a fingerprint for each file in `input_sha256`. The audit checks both row counts and stops if either fingerprint has changed. Changes to row order or line endings also change the fingerprint. A fingerprint saved after you see the outcomes only checks for later file changes. `audit --details` confirms when the file fingerprints match.

The rank picks the cutoff. Rank 36 means the 36th smallest calibration score. With `--coverage`, the tool multiplies the number of calibration scores plus one by the target coverage, then rounds up. The plan saves the target so the audit can check it against the rank. Coverage sets the prediction target. `--alpha` sets the alert limit. If the rank is greater than the number of calibration scores, the prediction set would have to be unbounded and the tool stops.

See how to [verify the plan](#verify-a-saved-plan), [replay ties](#read-diagnostics-and-replay-ties), and [read exact values](#read-exact-values-in-json).

## Verify a saved plan

Create `audit-plan.json` with the [score plan example](#save-a-plan-for-score-files). Use `shasum` below to save a fingerprint of the entire plan file, called a digest, in `audit-plan.sha256`.

Before scoring, `audit --plan-sha256` checks that the current plan matches the saved digest. This covers every setting in the plan, including the alert rule, alert limit, and any input file fingerprints.

Save the digest when you freeze the plan.

```sh
shasum -a 256 audit-plan.json > audit-plan.sha256
```

Use the recorded digest when you run the audit.

```sh
read -r plan_sha256 plan_filename < audit-plan.sha256
conformal-batch-audit audit --plan audit-plan.json \
  --plan-sha256 "$plan_sha256" \
  --calibration examples/calibration.csv --batch examples/clustered.csv --details
```

The audit still raises an alert. The last line confirms verification.

```text
SHA-256 verified for the saved plan and both input files.
```

## Choose what raises an alert

The default rule combines the number of misses and how much they bunch together. Use `plan --alarm-rule count` to base the alert only on the number of misses, as in the example below. The first line of the report names the rule. Use `--details` to see the other p-values.

Use `plan --closed` to count scores equal to the cutoff as covered. Any reported window shows the misses under that setting. For its decision, the combined rule uses the largest p-value it could get by breaking the ties. This makes an alert harder to trigger. In JSON, `alert` gives the decision from `check` or from `audit` with a newly generated plan.

```sh
conformal-batch-audit plan --n-calibration 39 --rank 36 \
  --batch-size 40 --windows 4,7 --alarm-rule count > count-plan.json
conformal-batch-audit audit --plan count-plan.json \
  --calibration examples/calibration.csv --batch examples/clustered.csv
```

```text
No alert: Miss count p = 0.25346762 (limit 0.05). Review examples/clustered.csv.
Batch: 6/40 missed (85.0% covered).
Windows checked: 4, 7 rows.
Strongest window: rows 13–19, 6 misses.
Scope: one batch fixed in advance, with exchangeable scores. Cutoff ties are broken at random.
```

## Read exact values in JSON

Use the bundled feeder example to see exact p-values and original window IDs.

```sh
conformal-batch-audit check --intervals --closed --coverage 0.9 --windows 3,4 \
  --calibration examples/interval-calibration.csv --batch examples/feeder-batch.csv \
  --id-column reading_id --json
```

The audit exits with code 1. The `p_values.product_bound.exact` field is `6291/1344005`.
This is the `strongest_window_endpoints` entry.

```json
{
  "column": "reading_id",
  "start_id": "F07-20250116-0400",
  "end_id": "F07-20250116-0700"
}
```

In JSON, `value` gives the p-value as an approximate number. `exact` gives the exact fraction as text. The alert uses the exact p-value for the selected rule. If a positive p-value would round to zero, `value` is null and `scientific` gives a nonzero approximation as text. See the [JSON field reference](#json-field-reference) for field formats.

When there is a strongest window, `strongest_window` gives its first and last row numbers and its miss count. With `--id-column` on `check` or `audit`, `strongest_window_endpoints` also gives `column`, `start_id`, and `end_id`. The IDs use the original CSV strings, including leading zeros. Without a strongest window, `strongest_window` is null and the endpoint field is absent.

## Locate missed predictions

Pass `--misses-output FILE` to `check` or `audit` to write one CSV row per prediction. The UTF-8 CSV keeps the original columns and adds `row_number` (one-based prediction order) and `missed` (`true` or `false`). Interval batches also add `calibrated_lower` and `calibrated_upper`. If any value in the selected actual column differs from its parsed decimal text, the CSV also adds `actual_y` with the parsed values. If a new name is already in use, the added column gets a suffix such as `_2`.

Choose a new output path. To replace an existing report and keep its file mode, pass `--overwrite-misses-output` with `--misses-output`.

A calibrated lower bound above the calibrated upper bound represents an empty interval and a miss. For example, a cutoff of `-50` shrinks `[49, 51]` to the empty interval with bounds `99` and `1`. Keep the bounds in their exported order.

```csv
id,y,lower,upper,row_number,missed,calibrated_lower,calibrated_upper
b1,50,49,51,1,true,99.0,1.0
```

The text report shows endpoints from the first unique match among `timestamp`, `time`, and `id`, in that order. Use `--id-column` to select a column with a value on every row. Column matching ignores case and surrounding spaces. With randomized ties, a value at a calibrated endpoint can be marked missed.

For interval files, `check` and `audit` count misses below and above the adjusted bounds and suggest where to look next. A randomized endpoint miss or a value outside both bounds of an empty interval gets its own count.

The example below uses synthetic feeder load readings in kW.

```sh
conformal-batch-audit check --intervals --closed --coverage 0.9 --windows 3,4 \
  --calibration examples/interval-calibration.csv --batch examples/feeder-batch.csv \
  --id-column reading_id --misses-output feeder-misses.csv
```

```text
ALERT: Count and clustering p-value upper bound = 0.0046807862 (limit 0.05). Review examples/feeder-batch.csv.
Batch: 4/12 missed (66.7% covered).
Interval adjustment: 12.0 per side (subtract from lower, add to upper).
Windows checked: 3, 4 rows.
Strongest window: rows 5–8, 4 misses (reading_id: F07-20250116-0400 to F07-20250116-0700).
Misses by direction: 0 below, 4 above. Next: Check forecasts and actuals in the strongest window.
Scope: one batch fixed in advance, with exchangeable scores. Cutoff ties count as covered.
```

## Review issued intervals

Use `review-intervals` for a retrospective report on the original limits. It counts endpoint hits as covered and uses the limits as supplied. The [synthetic day-ahead load example](../examples/synthetic-dayahead.csv) contains six hours in MW.

```sh
conformal-batch-audit review-intervals --batch examples/synthetic-dayahead.csv \
  --actual-column actual_load_mw --lower-column p05_load_mw --upper-column p95_load_mw \
  --time-column target_hour_utc --unit MW --output issued-review.csv
```

```text
Original interval coverage: 50.0% (3/6 covered).
Outside the interval: 1 below, 2 above.
Largest miss: 25.5 MW above the upper limit at 2026-10-19T23:00:00Z (model da-v2).
Model column: model_version.
Wrote issued-review.csv.
```

The CSV keeps every row and each nonempty original column in order. It adds `Direction` and `Amount outside interval (MW)`, using the unit you supply in the amount header. It adds `Review time` if any timestamp needs normalization. The amount is the distance from the limit crossed, or zero for a covered row. The example's largest miss is `1,275.5 - 1,250 = 25.5 MW`. Ties for the largest miss use the first input row.

With no column options, the required headers are `y`, `lower`, `upper`, and `timestamp`. The optional model lookup uses `model_version` first and accepts a single `Model Version` or `Model` header when it is absent. It accepts repeated or nonbreaking spaces between the words in `Model Version` and skips the selected numeric and time columns. The report names the selected header. Use the column options above and `--model-column` for custom headers or to choose between aliases. Quote names with spaces, such as `--model-column 'Forecast Version'`. The actual and both limits must share the stated unit. See the [CSV input rules](#input-format) for numbers and date order. Use an ISO time with an offset for UTC output. A time without a zone keeps its local clock value.

```sh
conformal-batch-audit review-intervals --batch examples/interval-batch.csv \
  --unit kW --output issued-no-model.csv
```

```text
Original interval coverage: 50.0% (6/12 covered).
Outside the interval: 3 below, 3 above.
Largest miss: 48 kW above the upper limit at 2025-01-15T07:00:00Z.
Model column: none.
Wrote issued-no-model.csv.
```

CSV is UTF-8 with a byte order mark for Excel. Import keys with leading zeros as text. For sharing, use `--format markdown --output issued-review.md` in place of `--output issued-review.csv`. The Markdown report shows the source keys, directions, and amounts, with shared input fields above the table. Use `--overwrite-output` to replace a report.

Use `--misses-only` to export a work-order list while computing coverage and the largest miss over the full input. The output keeps the columns of the full review, including the CSV header when every forecast is covered.

```sh
conformal-batch-audit review-intervals --batch examples/synthetic-fiber-rtt-week.csv \
  --actual-column 'Actual RTT ms' --lower-column 'P05 RTT ms' --upper-column 'P95 RTT ms' \
  --time-column 'Target UTC' --model-column 'Forecast Revision' --unit ms \
  --misses-only --output fiber-misses.csv
```

```text
Original interval coverage: 71.4% (10/14 covered).
Outside the interval: 1 below, 3 above.
Largest miss: 3.25 ms above the upper limit at 2026-12-12T17:00:00Z (model rtt-6).
Model column: Forecast Revision.
Miss rows in report: 4.
Wrote fiber-misses.csv.
```

The [synthetic parcel export](../examples/synthetic-parcel-week.csv) uses day/month/year for local target times. With `--day-first`, the CSV keeps the original target time and adds its ISO form in `Review time`.

```sh
conformal-batch-audit review-intervals --batch examples/synthetic-parcel-week.csv \
  --actual-column 'Actual Parcels' --lower-column 'P05 Parcels' --upper-column 'P95 Parcels' \
  --time-column 'Target Time' --model-column 'Model Version' --day-first --unit parcels \
  --output parcel-review.csv
```

```text
Original interval coverage: 83.3% (35/42 covered).
Outside the interval: 3 below, 4 above.
Largest miss: 420 parcels above the upper limit at 2026-09-10T00:00:00 (model sort-v3).
Model column: Model Version.
Slash dates with the year last use day/month/year.
Wrote parcel-review.csv.
```

## Summarize issued intervals by day

Use the [synthetic two-day example](../examples/synthetic-dayahead-two-days.csv) to summarize 48 hours from two invented operating days. Supply one CSV row per hour in each group. The command uses the original issued limits, with endpoint hits counted as covered.

```sh
conformal-batch-audit summarize-intervals --batch examples/synthetic-dayahead-two-days.csv \
  --group-by operating_date,feeder_id,model_version --id-column reading_id \
  --actual-column actual_load_mw --lower-column p05_load_mw --upper-column p95_load_mw \
  --unit MW --format markdown --output issued-by-day.md
```

```text
Original interval coverage: 64.6% (31/48 forecasts) across 2 groups.
Model column: model_version.
Wrote issued-by-day.md.
```

Original interval coverage: 64.6% (31/48 forecasts) across 2 groups.

Source file is synthetic-dayahead-two-days.csv. Endpoints count as covered.

Columns for actual, lower limit, and upper limit are actual\_load\_mw, p05\_load\_mw, and p95\_load\_mw.

Model column: model\_version.

Shared group keys are feeder\_id = F07, model\_version = da-v2.4.

| operating\_date | Hours covered | Below lower limit | Above upper limit | Largest miss (MW) | Largest miss record key (reading\_id) |
| --- | --- | --- | --- | --- | --- |
| 2026-09-09 | 14/24 (58.33%) | 6 | 4 | 3.4 below | F07-20260909-0600 |
| 2026-09-11 | 17/24 (70.83%) | 1 | 6 | 7.8 above | F07-20260911-1900 |

Put the operating date column first in `--group-by`. That column accepts `YYYY-MM-DD`, `YYYY/MM/DD`, or month-first `M/D/YYYY` and is written as `YYYY-MM-DD`. The other group keys and record keys keep their original values. Groups follow first appearance. If the largest misses tie, the first input row supplies the record key.

When `model_version` follows the date in `--group-by`, the summary applies the optional model lookup above, skipping the date column as well, and reports the selected header. With no matching model header, it groups by the remaining keys.

Use `--output issued-by-day.csv` without `--format markdown` for Excel. The CSV keeps every group column. The largest miss is negative below the lower limit and positive above the upper limit. The first group in the example has a largest miss of `-3.4` MW. The largest miss fields are blank for a group with full coverage, and both columns are left out if all groups have full coverage. Import keys with leading zeros as text.

### Read a decimal-comma workbook export

Use `--decimal-comma-csv` on `review-intervals` or `summarize-intervals` for UTF-8 exports that use semicolons between columns and decimal commas such as `421,5`, with thousands separators disabled. CSV reports use comma delimiters and a decimal point for calculated values, while the review keeps the original input cells.

The [synthetic chiller export](../examples/synthetic-chiller-export.csv) has two shift forecasts per day for each of two chiller banks.

```sh
conformal-batch-audit summarize-intervals --batch examples/synthetic-chiller-export.csv \
  --actual-column 'Actual kW' --lower-column 'P05 kW' --upper-column 'P95 kW' \
  --group-by 'Operating Date,Chiller Bank,Model Version' --id-column 'Forecast ID' \
  --by-week --decimal-comma-csv --unit kW --format markdown --output chiller-week.md
```

```text
Original interval coverage: 78.6% (22/28 forecasts) across 2 groups.
Weeks start on Monday, using Operating Date.
Input uses semicolon separators and decimal commas.
Wrote chiller-week.md.
```

## Find consecutive misses

The example has 672 hourly forecasts for two invented feeders and two versions over seven days. The versions share the same actual load for each feeder and target hour. [Synthetic week](../examples/synthetic-dayahead-week.csv)

Add the target time and sampling interval to the daily summary to locate runs.

```sh
conformal-batch-audit summarize-intervals --batch examples/synthetic-dayahead-week.csv \
  --group-by operating_date,feeder_id,model_version --id-column reading_id \
  --actual-column actual_load_mw --lower-column p05_load_mw --upper-column p95_load_mw \
  --time-column target_hour_utc --interval-minutes 60 --unit MW \
  --format markdown --output weekly-runs.md
```

```text
Original interval coverage: 97.6% (656/672 forecasts) across 28 groups.
Model column: model_version.
Sampling interval is 60 minutes using target_hour_utc.
Wrote weekly-runs.md.
```

On September 10, the F07 report row gives the four hours above the upper limit.

| operating\_date | feeder\_id | model\_version | Forecasts covered | Below lower limit | Above upper limit | Largest miss (MW) | Largest miss record key (reading\_id) | Longest miss run | First run key (reading\_id) | Last run key (reading\_id) |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 2026-09-10 | F07 | da-v2.4 | 20/24 (83.33%) | 0 | 4 | 1.50 above | F07-20260910-2000-da-v2.4 | 4 h above | F07-20260910-1700-da-v2.4 | F07-20260910-2000-da-v2.4 |

Four hourly misses cover four sampling intervals, with target times from 17:00 through 20:00 on UTC-07:00. The report orders targets within each group. A gap, a covered reading, a change of side, or a group boundary ends a run. When runs tie, the earlier target wins. Timestamps need a clock time. Use offsets throughout a group to measure elapsed time across clock changes, or supply local times throughout. Each group needs one row per target time.

Use `--output weekly-runs.csv` without `--format markdown` for Excel. The run length is a number in minutes (240 for the F07 run). The direction and the two original keys have their own columns. Groups with no misses have blank run fields, and the run columns are left out if all groups have full coverage.

For a version change, check coverage and width at the same hours. [Compare two issued versions](#compare-two-issued-versions)

## Compare two issued versions

Use `compare-intervals` with one CSV containing the two versions and the days you want to review. The command matches feeder IDs and target times and compares the original intervals on those paired rows. It counts endpoint hits as covered and takes the mean of upper minus lower in the supplied unit.

```sh
conformal-batch-audit compare-intervals --batch examples/synthetic-dayahead-week.csv \
  --time-column target_hour_utc --actual-column actual_load_mw \
  --lower-column p05_load_mw --upper-column p95_load_mw --unit MW \
  --peak-hours 16:00-21:00 --utc-offset=-07:00 \
  --format markdown --output weekly-comparison.md
```

```text
Compared 70 paired samples across 2 feeders.
da-v2.4 covered 88.57% with mean width 3.96 MW. da-v2.5 covered 98.57% with mean width 5.84 MW.
Source file is synthetic-dayahead-week.csv. Nominal coverage is 90%. Endpoints count as covered.
Columns for feeder, model version, target time, actual, lower limit, and upper limit are feeder_id, model_version, target_hour_utc, actual_load_mw, p05_load_mw, p95_load_mw.
Included peak hours from 16:00 to 21:00 on UTC-07:00. The end time is excluded.
Wrote weekly-comparison.md.
```

| Feeder ID | Model version | Paired samples | Coverage | Mean width (MW) |
| --- | --- | --- | --- | --- |
| F07 | da-v2.4 | 35 | 29/35 (82.86%) | 4.21 |
| F07 | da-v2.5 | 35 | 34/35 (97.14%) | 6.96 |
| F12 | da-v2.4 | 35 | 33/35 (94.29%) | 3.71 |
| F12 | da-v2.5 | 35 | 35/35 (100.00%) | 4.72 |

Use `--feeder-column`, `--model-column`, and `--time-column` to select headers. The defaults are `feeder_id`, `model_version`, and `timestamp`. Follow the [date rules](#input-format) when preparing target times. Remove leading and trailing spaces from feeder IDs and version values before comparing. Give each feeder, target time, and version one row. The actual load must agree within each pair. The report counts excluded forecasts when a matching version is missing. Use `--coverage` to label other nominal levels.

Omit both peak options to include all hours. For timestamps with offsets, pass the local fixed offset with the peak range. For local timestamps, pass just the range. The start is included and the end is excluded, so the example includes the five whole hours from 16:00 through 20:00. A range such as `22:00-02:00` wraps past midnight. Supply a consistent offset for the review dates or use an export with local target times for the peak filter. Use `--output weekly-comparison.csv` without `--format markdown` for Excel.

## Check forecast pairs before sign-off

The [synthetic sign-off week](../examples/synthetic-signoff-week.csv) has 668 forecasts in MW for two invented feeders. It has two model versions, one shared actual per feeder and target hour, and four missing forecasts. Add `--id-column` to the comparison command to export one row per feeder and target with either version present.

```sh
conformal-batch-audit compare-intervals --batch examples/synthetic-signoff-week.csv \
  --time-column target_utc --actual-column meter_mw --lower-column p05_mw --upper-column p95_mw \
  --id-column forecast_id --unit MW --coverage 0.9 \
  --peak-hours 16:00-21:00 --utc-offset=-08:00 --output peak-followup.csv
```

```text
Reviewed 70 feeder targets. 66 paired and 4 missing a version.
Source file is synthetic-signoff-week.csv. Nominal coverage is 90%. Endpoints count as covered.
Columns for feeder, model version, target time, actual, lower limit, and upper limit are feeder_id, model_version, target_utc, meter_mw, p05_mw, p95_mw.
Included peak hours from 16:00 to 21:00 on UTC-08:00. The end time is excluded.
Forecast keys come from forecast_id. Interval unit is MW. Target times use UTC.
Wrote peak-followup.csv.
```

The CSV starts with the column names. These two rows show a new upper-limit miss and one of the four missing forecasts.

```csv
Feeder ID,Target time,Forecast key 1,Result for r3.1,Forecast key 2,Result for r3.2,Missing version
B071,2026-12-04T03:00:00Z,B071-20261203-1900-r3.1,Covered,B071-20261203-1900-r3.2,Above upper limit,
B071,2026-12-05T02:00:00Z,B071-20261204-1800-r3.1,Covered,,No forecast,r3.2
```

Each forecast key belongs to the version named in the next column. Versions are listed by name. Offset timestamps are shown in UTC, and local timestamps stay on the input clock. A missing forecast has a blank key and shows `No forecast`. Columns that would be empty throughout are left out. To find new misses, filter for rows covered by the old version and above or below the limits from the new version. Import keys with leading zeros as text in Excel. For a Markdown handoff with the settings above the table, use `--format markdown --output peak-followup.md` in place of `--output peak-followup.csv`.

### Keep an overnight run together

Add `week_start` as the Monday of the local `trade_date`. If `A2` contains the local date as an Excel date, enter `=A2-WEEKDAY(A2,2)+1`, fill down, and format the new column as `YYYY-MM-DD` before exporting the CSV. The synthetic file already includes it. Group by `week_start`, feeder, and version so midnight within the week keeps both parts of the run together.

```sh
conformal-batch-audit summarize-intervals --batch examples/synthetic-signoff-week.csv \
  --group-by week_start,feeder_id,model_version --id-column forecast_id \
  --actual-column meter_mw --lower-column p05_mw --upper-column p95_mw \
  --time-column target_utc --interval-minutes 60 --unit MW \
  --format markdown --output weekly-handoff.md
```

```text
Original interval coverage: 92.7% (619/668 forecasts) across 4 groups.
Model column: model_version.
Sampling interval is 60 minutes using target_utc.
Wrote weekly-handoff.md.
```

In the B071 r3.1 row, the longest run is `6 h above`, from `B071-20261204-2100-r3.1` to `B071-20261205-0200-r3.1`. Grouping by `trade_date` instead gives two runs of `3 h above`. Use the start and end keys from the weekly row in the handoff.

Pass `--by-week` to derive `Week starting` from the date or timestamp in the first `--group-by` column. For offset timestamps, use a column recorded on the reporting clock because the date shown in the input sets the week. Consecutive misses can run through midnight within the same Monday-through-Sunday week.

```sh
conformal-batch-audit summarize-intervals --batch examples/synthetic-parcel-week.csv \
  --actual-column 'Actual Parcels' --lower-column 'P05 Parcels' --upper-column 'P95 Parcels' \
  --group-by 'Operating Date,Sort Line,Model Version' --id-column 'Forecast ID' \
  --time-column 'Target Time' --interval-minutes 60 --day-first --by-week --unit parcels \
  --format markdown --output parcel-week.md
```

```text
Original interval coverage: 83.3% (35/42 forecasts) across 2 groups.
Weeks start on Monday, using Operating Date.
Slash dates with the year last use day/month/year.
Sampling interval is 60 minutes using Target Time.
Wrote parcel-week.md.
```

| Week starting | Sort Line | Forecasts covered | Below lower limit | Above upper limit | Largest miss (parcels) | Largest miss record key (Forecast ID) | Longest miss run | First run key (Forecast ID) | Last run key (Forecast ID) |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 2026-09-07 | 01 | 17/21 (80.95%) | 1 | 3 | 420 above | L01-20260910-0000 | 3 h above | L01-20260909-2300 | L01-20260910-0100 |
| 2026-09-07 | 02 | 18/21 (85.71%) | 2 | 1 | 240 below | L02-20260912-0000 | 2 h below | L02-20260911-2300 | L02-20260912-0000 |

### Summarize a weekly export by arrival time

The [synthetic emergency department export](../examples/synthetic-ed-wait-week.csv) groups 28 arrival-to-provider wait forecasts by triage acuity and version. Use `--include-miss-rate` to report the share of forecasts below or above their issued limits for each group and overall.

```sh
conformal-batch-audit summarize-intervals --batch examples/synthetic-ed-wait-week.csv \
  --group-by 'Arrival Local,Triage Acuity,Forecast Version' --id-column 'Visit Audit ID' \
  --actual-column 'Arrival-to-Provider Minutes' --lower-column 'P05 Wait Minutes' \
  --upper-column 'P95 Wait Minutes' --by-week --include-miss-rate --unit min \
  --format markdown --output ed-week.md
```

```text
Original interval coverage: 78.6% (22/28 forecasts) across 3 groups.
Overall miss rate: 21.43% (6/28 forecasts).
Weeks start on Monday, using Arrival Local.
Wrote ed-week.md.
```

| Week starting | Triage Acuity | Forecasts covered | Miss rate | Below lower limit | Above upper limit | Largest miss (min) | Largest miss record key (Visit Audit ID) |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 2026-11-30 | 2 | 6/7 (85.71%) | 14.29% | 0 | 1 | 7 above | 00005311 |
| 2026-11-30 | 3 | 9/14 (64.29%) | 35.71% | 2 | 3 | 22 above | 00005315 |
| 2026-11-30 | 4 | 7/7 (100.00%) | 0.00% | 0 | 0 |  |  |

## Reconcile peak forecasts before sign-off

Use a schedule from dispatch with one row per expected feeder and target time. This counts targets missing both forecasts. The [synthetic roster](../examples/synthetic-signoff-roster.csv) adds two half-hour targets for feeder B109 to the hourly peak schedule for the [synthetic sign-off week](../examples/synthetic-signoff-week.csv). Both files use invented data and feeder IDs.

```sh
conformal-batch-audit compare-intervals --batch examples/synthetic-signoff-week.csv \
  --roster examples/synthetic-signoff-roster.csv --old-version r3.1 --new-version r3.2 \
  --time-column target_utc --actual-column meter_mw --lower-column p05_mw --upper-column p95_mw \
  --id-column forecast_id --unit MW --coverage 0.9 \
  --peak-hours 16:00-21:00 --utc-offset=-08:00 --output peak-signoff.csv
```

The command prints the counts, coverage and mean interval widths, settings, and output path.

```text
Expected 72 feeder targets. 66 paired, 4 missing one version, 2 missing both versions.
Follow up on 8 targets (6 with missing forecasts, 2 with new misses).
Overall paired forecasts show r3.1 57/66 covered (86.36%), mean width 3.6115152 MW and r3.2 62/66 covered (93.94%), mean width 3.6869697 MW.
Feeder B071 paired forecasts show r3.1 26/31 covered (83.87%), mean width 3.6041935 MW and r3.2 29/31 covered (93.55%), mean width 3.7016129 MW.
Feeder B109 paired forecasts show r3.1 31/35 covered (88.57%), mean width 3.618 MW and r3.2 33/35 covered (94.29%), mean width 3.674 MW.
Forecast file is synthetic-signoff-week.csv.
Roster file is synthetic-signoff-roster.csv.
Old version is r3.1. New version is r3.2. Interval unit is MW. Nominal coverage is 90%. Endpoints count as covered.
Included peak hours from 16:00 to 21:00 on UTC-08:00. The end time is excluded.
Forecast keys come from forecast_id. Target times use UTC.
Wrote peak-signoff.csv.
```

Coverage and width use the same paired targets in both versions. The peak includes the start and excludes the end on the specified local clock. Forecasts outside the selected roster stay out of the sign-off counts.

Use the exact capitalization of any version names in the forecast CSV. The command checks the full file, including rows outside peak hours or the roster, and suggests a correction if a requested name matches apart from capitalization. With a roster, a version with no rows is counted as missing for every selected target. If neither version has rows, including when the CSV contains only a header, both forecasts are counted as missing. Without a roster, both versions must appear in the CSV.

The CSV keeps the original forecast keys. It lists missing forecasts and targets covered by the old version that fall outside the new interval. Missing forecasts come first. New misses are ordered by distance outside the interval, largest first. In Excel, import keys with leading zeros as text. If there is nothing to follow up on, the CSV contains only the header.

These four rows show both types of missing forecasts and the two new misses.

```csv
Feeder ID,Target time,Result,Old forecast key,New forecast key,Actual (MW),Breached limit (MW),Amount outside (MW)
B109,2026-12-05T01:30:00Z,Missing both forecasts,,,,,
B071,2026-12-05T00:00:00Z,Missing new forecast,B071-20261204-1600-r3.1,,30.61,,
B071,2026-12-04T03:00:00Z,New miss above upper limit,B071-20261203-1900-r3.1,B071-20261203-1900-r3.2,31.79,31.05,0.74
B109,2026-12-06T04:00:00Z,New miss below lower limit,B109-20261205-2000-r3.1,B109-20261205-2000-r3.2,42.03,42.46,0.43
```

For Markdown with the settings above the table, replace `--output peak-signoff.csv` with `--format markdown --output peak-signoff.md`. If the schedule has different headers, set `--roster-feeder-column` and `--roster-time-column`. Use offset timestamps throughout both files, or local timestamps throughout both files. When a schedule is unavailable, omit `--roster` to review the targets present in the forecast export. Supply a schedule to find targets missing from both versions.

For a week with a clock change, use `--peak-hours` with an IANA clock such as `--time-zone America/Toronto`. Use explicit offsets or `Z` in both files and an installed time zone database. The [synthetic pump forecast export](../examples/synthetic-water-pump-week.csv) and [pump roster](../examples/synthetic-water-pump-roster.csv) contain both occurrences of 01:00 on the day the clocks go back.

```sh
conformal-batch-audit compare-intervals --batch examples/synthetic-water-pump-week.csv \
  --roster examples/synthetic-water-pump-roster.csv --old-version pump-v2.4 --new-version pump-v2.5 \
  --feeder-column 'Pump Station' --time-column 'Target UTC' --model-column 'Model Version' \
  --actual-column 'Observed Flow' --lower-column 'P05 Flow' --upper-column 'P95 Flow' \
  --roster-feeder-column 'Station Code' --roster-time-column 'Scheduled UTC' \
  --id-column 'Forecast Key' --unit L/s --peak-hours 01:00-03:00 \
  --time-zone America/Toronto --output pump-signoff.csv
```

```text
Expected 15 feeder targets. 13 paired, 1 missing one version, 1 missing both versions.
Follow up on 4 targets (2 with missing forecasts, 2 with new misses).
Overall paired forecasts show pump-v2.4 13/13 covered (100.00%), mean width 4 L/s and pump-v2.5 11/13 covered (84.62%), mean width 2.4 L/s.
Feeder PS-014 paired forecasts show pump-v2.4 13/13 covered (100.00%), mean width 4 L/s and pump-v2.5 11/13 covered (84.62%), mean width 2.4 L/s.
Forecast file is synthetic-water-pump-week.csv.
Roster file is synthetic-water-pump-roster.csv.
Old version is pump-v2.4. New version is pump-v2.5. Interval unit is L/s. Nominal coverage is 90%. Endpoints count as covered.
Included peak hours from 01:00 to 03:00 on America/Toronto. The end time is excluded.
Forecast keys come from Forecast Key. Target times use UTC.
Wrote pump-signoff.csv.
```

Use `--day-first` when year-last slash timestamps are written as day/month/year. It applies to the forecast file and roster, and ISO timestamps still work. In this theatre example, the [forecast export](../examples/synthetic-theatre-arrivals.csv) uses day-first timestamps and the [auditorium schedule](../examples/synthetic-theatre-roster.csv) uses ISO local times.

```sh
conformal-batch-audit compare-intervals --batch examples/synthetic-theatre-arrivals.csv \
  --roster examples/synthetic-theatre-roster.csv --old-version doors-v1 --new-version doors-v2 \
  --feeder-column Auditorium --time-column 'Arrival Slot' --model-column 'Forecast Revision' \
  --actual-column 'Scanned Tickets' --lower-column 'P05 Arrivals' --upper-column 'P95 Arrivals' \
  --roster-feeder-column 'Hall Code' --roster-time-column 'Scheduled Slot' \
  --id-column 'Forecast Ref' --day-first --unit people --output theatre-signoff.csv
```

```text
Expected 14 feeder targets. 12 paired, 1 missing one version, 1 missing both versions.
Follow up on 3 targets (2 with missing forecasts, 1 with new misses).
Overall paired forecasts show doors-v1 11/12 covered (91.67%), mean width 14 people and doors-v2 11/12 covered (91.67%), mean width 10 people.
```

## Summarize daily audits

Create `isne-audit.json` and `isne-misses.csv` with the plan and audit commands below, using the bundled [New England electricity demand inputs](case-isne.md). Give the summary each operating date, JSON report, and matching `--misses-output` file. Use `--id-column` with the timestamp column when you run the audit.

```sh
conformal-batch-audit plan --intervals --closed --coverage 0.9 \
  --n-calibration 168 --batch-size 24 --windows 4,7 > isne-plan.json
conformal-batch-audit audit --plan isne-plan.json --calibration examples/isne-calibration.csv \
  --batch examples/isne-batch.csv --id-column timestamp --json \
  --misses-output isne-misses.csv > isne-audit.json
conformal-batch-audit summarize-audits --day 2024-01-16 isne-audit.json isne-misses.csv \
  --format markdown --output daily.md
```

The audit exits with code 1 for this day. The summary command prints the following.

```text
Summarized 1 day of audited coverage (1 alert).
Wrote daily.md.
```

```markdown
Coverage uses the audited cutoff for each batch.

Target coverage is 90%. Cutoff rank is 153. Window widths are 4, 7 rows.

| Batch date | Audit decision | Audited coverage | Strongest window (UTC) | Detail file |
| --- | --- | --- | --- | --- |
| 2024-01-16 | Alert | 17/24 (70.83%) | 2024-01-16T06:00:00Z to 2024-01-16T09:00:00Z | [isne-misses.csv](isne-misses.csv) |
```

Repeat `--day DATE JSON CSV` for more days. The dates supplied set the row order. Window times require `Z` or a UTC offset. The Markdown report links to the detail files relative to the report and puts shared plan settings above the table. Send the detail files with the report to keep its links usable. Use `--output daily.csv` without `--format markdown` to get separate fields for analysis.

When the audit uses a forecast key as `--id-column`, pass `--time-column` to select the exact time header in every detail CSV. The summary checks the forecast keys against the JSON and reads window times from the selected column.

```sh
conformal-batch-audit plan --intervals --closed --coverage 0.9 --n-calibration 19 \
  --batch-size 12 --windows 3,4 --actual-column 'Observed C' \
  --lower-column 'P05 C' --upper-column 'P95 C' > greenhouse-plan.json
conformal-batch-audit audit --plan greenhouse-plan.json \
  --calibration examples/synthetic-greenhouse-calibration.csv \
  --batch examples/synthetic-greenhouse-monday.csv --id-column 'Forecast ID' \
  --json --misses-output greenhouse-monday-misses.csv > greenhouse-monday.json
conformal-batch-audit summarize-audits --day 2026-12-07 greenhouse-monday.json greenhouse-monday-misses.csv \
  --time-column 'Target UTC' --format markdown --output greenhouse-daily.md
```

```markdown
| Batch date | Audit decision | Audited coverage | Strongest window (UTC) | Detail file |
| --- | --- | --- | --- | --- |
| 2026-12-07 | Alert | 7/12 (58.33%) | 2026-12-07T01:30:00Z to 2026-12-07T03:00:00Z | [greenhouse-monday-misses.csv](greenhouse-monday-misses.csv) |
```

### Report multiple batches on one service date

For independently audited batches on the same service date, repeat `--batch DATE LABEL JSON CSV` in place of `--day`. The report keeps one row per batch and the order supplied. Labels for a date must be distinct, ignoring case and surrounding spaces. Supply separate JSON and detail files for each batch on a date.

This synthetic transit export shows two prescheduled peak-service samples. The morning audit exits with code 1 for an alert, and the evening audit exits with code 0.

```sh
conformal-batch-audit plan --intervals --closed --coverage 0.9 --n-calibration 19 \
  --batch-size 12 --windows 3,4 --actual-column observed_passengers \
  --lower-column p05_passengers --upper-column p95_passengers > transit-plan.json
for period in am pm; do
  conformal-batch-audit audit --plan transit-plan.json \
    --calibration examples/synthetic-transit-calibration.csv \
    --batch "examples/synthetic-transit-$period.csv" --id-column trip_id \
    --json --misses-output "transit-$period-misses.csv" > "transit-$period.json"
done
conformal-batch-audit summarize-audits \
  --batch 2026-12-08 'Morning peak' transit-am.json transit-am-misses.csv \
  --batch 2026-12-08 'Evening peak' transit-pm.json transit-pm-misses.csv \
  --time-column target_utc --format markdown --output transit-week.md
```

```markdown
| Batch date | Batch label | Audit decision | Audited coverage | Strongest window (UTC) | Detail file |
| --- | --- | --- | --- | --- | --- |
| 2026-12-08 | Morning peak | Alert | 7/12 (58.33%) | 2026-12-08T14:45:00Z to 2026-12-08T15:30:00Z | [transit-am-misses.csv](transit-am-misses.csv) |
| 2026-12-08 | Evening peak | No alert | 11/12 (91.67%) |  | [transit-pm-misses.csv](transit-pm-misses.csv) |
```

## From Python

```sh
python - <<'PY'
from conformal_batch_audit import AuditPlan, ExactAudit, score_batch

calibration_scores = range(1, 40)
batch_scores = [0] * 12 + [40] * 6 + [0] * 22
plan = AuditPlan(n_calibration=39, rank=36, batch_size=40, windows=(4, 7))
scored = score_batch(calibration_scores, batch_scores, plan)
result = ExactAudit(plan).evaluate(scored.misses)
print(result.miss_count, float(result.p_product))
PY
```

```text
6 4.429638996733302e-05
```

Create an `AuditPlan` and build `ExactAudit(plan)` once. Pass `evaluate` the miss flags in prediction order. Use 1 for a miss and 0 for a covered prediction. `score_batch(calibration_scores, audit_scores, plan)` checks both score counts against the plan and returns the flags in `.misses`. To score without a plan, pass an integer `rank=` to `score_batch`. It checks that the rank fits the calibration scores you supply.

P-values are exact `Fraction` objects. Window row numbers start at 1 and include both ends. Reuse the same `ExactAudit` while the plan stays the same. Build a new one if the plan changes.

If equality at the cutoff always means covered, create the plan with `--closed` or use `score_closed_batch(audit, calibration_scores, audit_scores)` in Python. The closed audit returns the literal misses, a conservative count p-value and a conservative product p-value bound. It finds the exact maximum p-value over all compatible tie completions by checking window feasibility at each possible miss total. The CLI leaves the attained null size field null in closed mode and rejects replay seeds. [Proof and exact examples](../paper/method.md#closed-endpoints)

## Compare batches in your browser

Open [`docs/index.html`](index.html) in a browser. On macOS, run this from the clone root.

```sh
open docs/index.html
```

Select Clustered and Dispersed in the Batch menu. Both show 85.0% coverage (6 misses out of 40). The demo calls its combined check for miss count and clustering the product test. At its 5% alert limit, only Clustered raises an alert.

Open **Use your own batch** to paste 40 ordered flags. Enter `0` for a covered result and `1` for a miss, then select **Check this batch**. Use the demo's cutoff at rank 36 of 39, windows of 4 and 7, and 5% alert limit. For other designs, use the CLI.

## Limits

- Under the exchangeability assumption, the default 5% limit caps the false-alarm rate averaged over fresh calibration sets and batches. If you keep a fixed cutoff in production or errors close in time tend to be more alike than errors farther apart, read the alert as a description of this batch. [Exchangeability in the first example](../README.md#check-a-batch-of-scores)
- For a fixed number of batches sharing one calibration set, see [calibration reuse](../validation/r3_reuse.md).
- Large batches and wide windows can exceed the exact table budget. Check your design with `plan`. See the [scale benchmark](../validation/benchmark.md).
- Sorting by anything related to the scores can invalidate the clustering test.
- Adding a miss can raise the combined p-value because the clustering test is conditional on the count. The count test alone never does this.

## Check the browser tables and research reports

Both checks require `make` and `uv`. Run `make browser-check` with Node.js on your PATH to check browser and Python agreement. See the [validation guide](../validation/README.md#rebuild) for the scope of `make research-check` and the cross-design study command.

See the [method](../paper/method.md) for the derivation.

## For maintainers

### Plan checks and compatibility

`plan` checks the memory needed for its count and window calculations before writing the file. `audit` rejects duplicate JSON keys. To use `--plan-sha256` with an older plan that lacks `analysis_mode` and `alarm_rule`, regenerate it with the chosen settings.

### JSON field reference

| Fields | Meaning |
| --- | --- |
| `threshold` | The CLI compares CSV scores using their exact decimal values. The cutoff is a decimal string when a JSON number would lose precision. |
| `tie_mode`, `tie_seed_used` | `tie_mode` is `random` with a fresh tie draw, `replay` with a supplied code, or `closed` with closed endpoints. The replay code, when available, is in `tie_seed_used`. |
| `alert`, `exact_alarm_size` | The decision and exact false-alarm rate for the selected rule. The exact rate is null in replay and closed modes. |
| `product_alert`, `exact_product_size` | Compatibility fields for the combined count and clustering rule. When a plan lacks explicit settings, the report uses these fields for the decision and exact rate. |
| `exact`, `exact_encoding` | Exact rational values normally use decimal integers. For large values, `exact_encoding: "hex"` marks hexadecimal integer components. |
| `exact_alarm_size_encoding`, `exact_product_size_encoding` | Mark the same hexadecimal format for the corresponding exact false-alarm rate fields. |
| `alpha` | The plan's alert limit accepts exact fractions. A large fraction can be written as `0xNUM/0xDEN`. |

The text report shows the exact decision p-value when rounding would change its apparent comparison with the alert limit.
