# Prospective weather audit protocol draft

The current station replays illustrate the audit workflow. A prospective study would freeze the following record before its first forecast outcome arrives. The station list, dates and outcome adjudication policy are fields of that future record.

## Forecasts and batches

- Select held-out stations by prespecified metadata and past observation completeness, excluding the demonstration station. Record the eligible station list and a fixed start and end calendar. Include all eligible station batches in the denominator and retain a separate station identifier for spatial dependence.
- For each station, fit the seasonal forecast and calculate the split-conformal cutoff using only the distinct training and calibration periods designated in advance. Save the fitted predictions before outcome release. Freeze chronological, nonoverlapping batch boundaries, scan widths, the alarm rule and the action policy. Bind assembled score files to their plans before evaluation. Mark gaps unknown while preserving their calendar positions.
- Record product, count and the planned comparator decisions on the same outcomes. Include the geometric joint backtest among the candidate rules, with its input, tie and decision conventions written down before reviewing any prospective outcomes. Use the exact reference-null sizes when comparing synthetic power. Report observed alert frequencies on weather data with uncertainty that accounts for station and calendar clustering. Check calibration, audit and boundary dependence separately. [Geometric conformal backtesting](https://proceedings.mlr.press/v266/retzlaff25a.html)

## Outcomes and timing

- Use independent, prespecified records to identify event intervals before inspecting the audit results. Classify batches with an event, a stable reference period, or insufficient evidence under a written rule. Report unclassified batches and delayed observations with their counts.
- Report the proportion of classified stable batches that alert and the fraction of documented events detected, with interval estimates using the prespecified station and calendar clustering model. Record elapsed time from the start of each documented event to its first alert and retain events without alerts as censored at the end of follow-up. For alerts assigned to events, report overlap between the highlighted window and the independently dated interval, including empty overlap. Record the escalation decision and timing separately from the statistical alert.

The fixed-horizon calculation applies if joint exchangeability holds for the chosen order and tie procedure. The weather study would measure detection and alert behavior in chronological data with their observed dependence.
