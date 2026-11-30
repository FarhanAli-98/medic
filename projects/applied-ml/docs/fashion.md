# H&M personalized fashion recommendations

Choose a few items and the recommender builds a personal list from purchase patterns. A recommendation can name the selection that contributed most to its rank. Visitors can run the app with the supplied, licensed retail model. The same training pipeline accepts the original H&M challenge files locally.

![Ranked recommendations from the UCI-trained model](../ml_suite/static/fashion-cover.webp)

## Data and flow

The [H&M Kaggle challenge](https://www.kaggle.com/competitions/h-and-m-personalized-fashion-recommendations/data) requires account access and acceptance of its terms. The local adapter reads `articles.csv` and `transactions_train.csv` in chunks and trains on a configurable time window. Store the resulting artifact under `private/`.

The public artifact uses actual purchases from [UCI Online Retail](https://archive.ics.uci.edu/dataset/352/online+retail), by Daqing Chen, distributed under CC BY 4.0. It filters descriptions for apparel and accessories, excludes returns and anonymous purchases, and uses transactions before a date cutoff. The model builds a sparse shopper-item matrix and calculates shrinkage-weighted cosine similarity between items. It can rank new candidate items from recent selections and use a popularity list for cold starts.

`Transactions → dated split → sparse co-purchases → item similarity → ranked recommendations`

## Run and reproduce

Open `/fashion`, select up to 12 items, and run the ranker.

```sh
python -m ml_suite.fashion --uci '/path/to/Online Retail.xlsx'
python -m ml_suite.fashion --hm-dir /path/to/authorized/hm-data
```

To serve the locally trained H&M model, set `FASHION_MODEL=private/hm-fashion.json` in `.env` and restart. The catalog and scores load from the chosen artifact. Raw transaction rows and shopper IDs are excluded from the artifact. The shipped model, artwork, and results are from UCI, and no H&M competition data is distributed here.

## Results and limits

The UCI run learned from 5,527 pre-cutoff purchase records and served 145 eligible catalog items. Recall@12 was **43.4%** across 144 eligible holdout shoppers. Popularity scored **46.8%** on the same shoppers. This split favors popularity over the simple affinity model, so the application exposes both. Larger datasets and a stronger hybrid ranker are candidates for a follow-up evaluation. See the [training and ranking code](../ml_suite/fashion.py) and [public model](../models/fashion.json).
