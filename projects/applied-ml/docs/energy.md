# Energy consumption prediction

This model predicts the next hour of appliance use in watt-hours. The idea is to give a homeowner or building operator an estimate from readings they already have.

![Energy forecast chart](../ml_suite/static/energy-cover.webp)

## Data and flow

The [Appliances Energy Prediction dataset](https://archive.ics.uci.edu/dataset/374/appliances+energy+prediction), by Luis M. Candanedo from UCI, provides ten-minute readings for one monitored home. The pipeline sums six readings per complete hour. The model uses earlier usage values, prior-hour temperatures, and cyclical hour and weekday features. Usage and temperature inputs are shifted to avoid using future readings. The first 65% of the series trains the model, the next 15% calibrates its interval, and the final 20% is held out.

`10-minute meter data → hourly aggregates → lagged features → Ridge estimate and interval`

## Run and reproduce

Open `/forecast/energy` on the local server. Try a holdout hour or enter your own usage and temperature readings.

```sh
python -m ml_suite.forecast energy --input /path/to/energydata_complete.csv
```

See [training code](../ml_suite/forecast.py) and [fitted artifact](../models/energy.json).

## Results and limits

Mean absolute error on 624 holdout hours was **181 Wh**, compared with **188 Wh** when repeating the last hourly reading. The empirical interval covered about **85%**. Large spikes are difficult to predict from ordinary recent usage. Generalizing to other homes requires new site-level measurements and evaluation.
