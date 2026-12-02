# Weather data provenance

The weather case uses daily maximum air temperature from Environment and Climate Change Canada, *Daily Climate Observations*, Historical Climate Data station `51442`. The [dataset record](https://open.canada.ca/data/en/dataset/5f963c2d-d4ed-5a79-8a31-c9c582ca5098) and its [catalogue metadata](https://open.canada.ca/data/api/3/action/package_show?id=5f963c2d-d4ed-5a79-8a31-c9c582ca5098) designate the [Open Government Licence – Canada](https://open.canada.ca/en/open-government-licence-canada). The [official climate-data documentation](https://eccc-msc.github.io/open-data/msc-data/climate_obs/readme_climateobs_en/) describes how daily observations are collected. Contains information licensed under the Open Government Licence – Canada.

The [download manifest](weather_manifest.json) records the exact official annual CSV URLs, snapshot date, byte count, row count and SHA-256. The archived [snapshot](weather_snapshot.csv) retains only the date, daily maximum temperature in degrees Celsius and its source quality flag, for the periods declared in the [replay plan](weather_plan.json). The normalization sorts rows by calendar date, serializes numeric temperatures as canonical decimals, carries through flags and retains explicit blanks for missing measurements. Station metadata and unrelated climate variables are omitted. Training and calibration use only available numeric observations. Audit positions stay on the declared calendar, with unknown miss labels handled by sensitivity analysis. Forecasts, cutoffs and audit results are project-generated derivations. The MIT licence covers the project code. The data snapshot is shared under the source licence identified above.

Run these commands from the project root, after installing the package.

```sh
uv run --locked python validation/weather.py
uv run --locked python validation/weather.py --fetch
```

The first command verifies the bundled snapshot and reproduces the case offline. The second command downloads the official annual files in sequence, recreates the normalized snapshot in memory and validates its SHA-256 before replay. A changed source fails the pinned check and leaves the archived snapshot intact. The default command produces the [routine chronological replay](weather.md) and the [event-selected extreme-heat replay](weather_event.md) from the same verified snapshot. The latter has its own pre-event training and calibration dates and cites the official review that anchors the event date. Both reports show the daily forecast interval and direct inspection back to the observed temperatures and source flags.
