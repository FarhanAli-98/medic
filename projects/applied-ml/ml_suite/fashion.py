"""Train item-to-item affinity from purchases and recommend from a visitor's selections."""
import argparse
import json
import re
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.sparse import csr_matrix

MODELS = Path(__file__).resolve().parents[1] / "models"
FASHION = (r"\b(?:SCARF|SCARVES|HANDBAG|CLUTCH|PURSE|NECKLACE|EARRINGS?|BRACELET|BROOCH|"
           r"SHOES|SLIPPERS|SOCKS?|GLOVES|HAT|JACKET|CARDIGAN|TROUSERS|TSHIRT|DRESS|APRON|HAIRBAND|"
           r"HAIR CLIP|HAIR BOBBLE|MAKE UP BAG)\b")


def load_uci(file):
    fields = ["StockCode", "Description", "Quantity", "InvoiceDate", "CustomerID"]
    data = pd.read_excel(file, usecols=fields) if file.suffix == ".xlsx" else pd.read_csv(file, usecols=fields)
    keep = data.Description.str.contains(FASHION, case=False, regex=True, na=False)
    data = data[keep & (data.Quantity > 0)].dropna(subset=["CustomerID", "InvoiceDate", "Description"]).copy()
    data["item"] = data.StockCode.astype(str)
    data["name"] = data.Description.str.strip().str.title()
    catalog = dict(data[["item", "name"]].drop_duplicates("item").itertuples(index=False, name=None))
    frame = data.rename(columns={"CustomerID": "user", "InvoiceDate": "date"})[["user", "item", "date"]]
    frame["date"] = pd.to_datetime(frame.date)
    return frame, catalog, pd.Timestamp("2011-11-15"), "UCI Online Retail / apparel and accessories"


def load_hm(folder, cutoff, window):
    articles = pd.read_csv(folder / "articles.csv", usecols=["article_id", "prod_name", "product_type_name"],
                           dtype={"article_id": str})
    catalog = {item: f"{name} / {kind}" for item, name, kind in articles.itertuples(index=False, name=None)}
    first = cutoff - pd.Timedelta(days=window)
    finish = cutoff + pd.Timedelta(days=7)
    batches = []
    for batch in pd.read_csv(folder / "transactions_train.csv", usecols=["customer_id", "article_id", "t_dat"],
                             dtype={"customer_id": str, "article_id": str}, chunksize=250_000):
        dates = pd.to_datetime(batch.t_dat)
        selected = (dates >= first) & (dates < finish)
        if selected.any():
            batches.append(pd.DataFrame({"user": batch.customer_id[selected], "item": batch.article_id[selected],
                                         "date": dates[selected]}))
    if not batches:
        raise ValueError("The selected H&M time window has no purchases.")
    return pd.concat(batches, ignore_index=True), catalog, cutoff, "H&M Kaggle competition data / local use"


def rank(model, history, limit=12, popularity_only=False):
    catalog = model["items"]
    chosen = list(dict.fromkeys(item for item in history if item in catalog))[-12:]
    if not popularity_only:
        scores = {}
        reasons = {}
        for item in chosen:
            for other, score in model["neighbors"].get(item, ()):
                if other in chosen:
                    continue
                scores[other] = scores.get(other, 0) + score
                reasons.setdefault(other, []).append((score, item))
        ordering = sorted(scores, key=lambda item: (-scores[item], item))
    else:
        scores, reasons, ordering = {}, {}, []
    found = list(dict.fromkeys(ordering + model["popular"]))
    return [{"id": item, "name": catalog[item], "score": scores.get(item, 0),
             "reason": catalog[max(reasons[item])[1]] if item in reasons else None}
            for item in found if item not in chosen][:limit]


def validate_model(model):
    """Check a recommender artifact, including a private H&M file, before serving it."""
    try:
        items, popular, neighbors = model["items"], model["popular"], model["neighbors"]
        if not isinstance(model["source"], str) or not {"recall_at_12", "evaluated_users"} <= model["metrics"].keys():
            raise ValueError("the source or holdout metrics are missing")
        if not items or not popular or any(item not in items for item in popular):
            raise ValueError("popular items must be a non-empty part of the catalog")
        if any(item not in items for pairs in neighbors.values() for item, _ in pairs):
            raise ValueError("neighbors refer to items outside the catalog")
    except (AttributeError, KeyError, TypeError) as exc:
        raise ValueError(f"Fashion model is missing or has a malformed field: {exc}") from None
    except ValueError as exc:
        raise ValueError(f"Fashion model is invalid: {exc}") from None
    return model


def train(frame, catalog, cutoff, source, max_items=3000, max_users=2000):
    if frame.empty:
        raise ValueError("No purchases matched the selected dataset.")
    frame = frame.dropna().drop_duplicates(["user", "item", "date"])
    before, after = frame[frame.date < cutoff], frame[frame.date >= cutoff]
    popular = sorted(before.item.value_counts().items(), key=lambda row: (-row[1], row[0]))
    items = [item for item, count in popular[:max_items] if count >= 4 and item in catalog]
    if len(items) < 2:
        raise ValueError("The model needs at least two catalog items with four or more purchases.")
    train_data = before[before.item.isin(items)].drop_duplicates(["user", "item"])
    users, codes = pd.factorize(train_data.user, sort=True)[0], pd.Categorical(train_data.item, categories=items).codes
    n_users = int(users.max()) + 1
    matrix = csr_matrix((np.ones(len(users), dtype=np.float32), (users, codes)), shape=(n_users, len(items)))
    pair = (matrix.T @ matrix).tocsr()
    counts = pair.diagonal()
    neighbors = {}
    for index, item in enumerate(items):
        start, end = pair.indptr[index:index+2]
        candidates = []
        for other, count in zip(pair.indices[start:end], pair.data[start:end], strict=True):
            if index == other or count < 2:
                continue
            # Shrink scores from rare co-purchases toward zero.
            score = count / np.sqrt(counts[index]*counts[other]) * count / (count + 6)
            candidates.append((items[other], float(score)))
        neighbors[item] = sorted(candidates, key=lambda row: (-row[1], row[0]))[:30]
    model = {"source": source, "cutoff": str(cutoff.date()), "items": {item: catalog[item] for item in items},
             "neighbors": neighbors, "popular": items, "fit_users": n_users, "fit_events": len(before)}
    histories = train_data.sort_values("date").groupby("user").item.agg(list).to_dict()
    later = after[after.item.isin(items)].groupby("user").item.agg(set)
    scores = []
    evaluation_users = sorted(later.index, key=str)
    if len(evaluation_users) > max_users:
        sample = np.random.default_rng(42).choice(len(evaluation_users), size=max_users, replace=False)
        evaluation_users = [evaluation_users[i] for i in sorted(sample)]
    for user in evaluation_users:
        history = histories.get(user, [])
        valid = later.loc[user] - set(history)
        if not history or not valid:
            continue
        predictions = {item["id"] for item in rank(model, history)}
        baseline = {item["id"] for item in rank(model, history, popularity_only=True)}
        scores.append((len(valid & predictions)/len(valid), len(valid & baseline)/len(valid),
                       bool(valid & predictions), bool(valid & baseline)))
    means = np.asarray(scores).mean(axis=0).tolist() if scores else [None] * 4
    model["metrics"] = {"evaluated_users": len(scores), "recall_at_12": means[0], "popularity_recall_at_12": means[1],
                        "hit_rate_at_12": means[2], "popularity_hit_rate_at_12": means[3]}
    return model


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    inputs = parser.add_mutually_exclusive_group(required=True)
    inputs.add_argument("--uci", type=Path, help="UCI Online Retail.xlsx or CSV export")
    inputs.add_argument("--hm-dir", type=Path, help="Local folder with Kaggle articles.csv and transactions_train.csv")
    parser.add_argument("--cutoff", default="2020-09-16")
    parser.add_argument("--window", type=int, default=56)
    parser.add_argument("--max-items", type=int, default=3000)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    dataset = load_uci(args.uci) if args.uci else load_hm(args.hm_dir, pd.Timestamp(args.cutoff), args.window)
    output = args.output or (MODELS / "fashion.json" if args.uci else Path("private/hm-fashion.json"))
    result = train(*dataset, max_items=args.max_items)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(result, ensure_ascii=False, separators=(",", ":"), allow_nan=False) + "\n", encoding="utf-8")
    print(result["source"], len(result["items"]), result["fit_events"], result["metrics"])
