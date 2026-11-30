# Predictive modeling for agriculture

I wanted a forecast that could be rerun with public data and checked against a simple question: would last year’s yield have been just as good? This project predicts annual national cereal yield in kilograms per hectare. The inputs are five years of historical yields, so the model can be evaluated without using the year it predicts.

![Pakistan holdout chart](../ml_suite/static/crop-cover.webp)

## Data and flow

[World Bank indicator AG.YLD.CREL.KG](https://data.worldbank.org/indicator/AG.YLD.CREL.KG), sourced from FAO, supplies annual observations from 24 countries. The training code skips incomplete five-year windows. It derives three lags, the five-year mean and change, and the most recent year-to-year change. The Ridge model fits historical data up to 2013. Residuals from 2014–2018 set the empirical prediction interval. The holdout is 2019–2024.

`Historical yields → lagged inputs → Ridge regression → estimate and interval`

## Run and reproduce

Open `/forecast/crop` on the local server, load a historical case, then change the inputs and run the forecast. The form expects the last three annual yields, five-year average, and five-year change in kg/ha.

```sh
python -m ml_suite.forecast crop
```

Use `--input /path/to/world-bank-response.json` to fit directly from a saved World Bank response. See [training code](../ml_suite/forecast.py) and [fitted artifact](../models/crop.json).

## Results and limits

Mean absolute error on 144 country-years was **235 kg/ha**. Carrying forward the previous year gave **284 kg/ha**. The empirical interval covered **80%** of holdout outcomes. This is a country-level cereal forecast. Field-level estimates would need field records, growing-season weather, crop type, and management data.
