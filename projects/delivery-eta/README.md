# Delivery ETA with prediction intervals
AI-assisted portfolio lab, implemented November 2026. Runnable experiment on simulated delivery data; not a production model.
Train two gradient-boosted quantile regressors on earlier deliveries, calibrate intervals on a separate time window, then assess coverage, mean interval width and median absolute error on later deliveries. Compare against a historical median plus residual-width baseline. No real customer or GPS data.

## Workflow output

![Estimated delivery times with prediction intervals and durations from the chronological holdout](workflow.png)

Fourteen deliveries from the holdout show how the arrival window varies by route. Across all 480 holdout deliveries, the interval covered 85% of simulated durations and the median absolute error was 5.4 minutes.

## Run locally

From this directory with Python 3.11 or 3.12:

```sh
python -m pip install -r requirements.txt
python eta.py
python -m unittest discover -v
```
The simulation includes a gradual time drift and heteroskedastic noise. Split conformal calibration does not guarantee nominal coverage under distribution shift. The CLI prints actual measured results, not precomputed claims. Architecture: batch experiment with explicit chronological fit/calibrate/test phases. Review code and results before presenting them as your own work.
