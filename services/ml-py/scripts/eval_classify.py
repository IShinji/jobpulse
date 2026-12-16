"""评估岗位分类：规则 vs 人工标注（gold.json: key->类目），可选 TF-IDF+LR（以规则标签为弱监督）。

用法：uv run python scripts/eval_classify.py <jobs.db> <gold.json> <out.json> [--lr]
gold.json 与 JD 文本留在仓库外；out.json 只含指标与错例标题。
"""

import json
import sys
from collections import Counter
from pathlib import Path

from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression

from jobpulse_ml.classify import CATEGORIES, classify, macro_f1
from jobpulse_ml.data import read_jobs


def report(name, gold, pred, titles):
    labels = [c for c in CATEGORIES if c in set(gold) | set(pred)]
    conf = {g: dict.fromkeys(labels, 0) for g in labels}
    for g, p in zip(gold, pred, strict=True):
        conf[g][p] += 1
    acc = sum(g == p for g, p in zip(gold, pred, strict=True)) / len(gold)
    eng = [(g, p) for g, p in zip(gold, pred, strict=True) if g != "other"]
    errs = [
        {"title": t, "gold": g, "pred": p}
        for t, g, p in zip(titles, gold, pred, strict=True)
        if g != p
    ]
    return {
        "name": name,
        "n": len(gold),
        "accuracy": round(acc, 4),
        "macro_f1": round(macro_f1(gold, pred), 4),
        "macro_f1_excl_other": round(macro_f1([g for g, _ in eng], [p for _, p in eng]), 4),
        "confusion": conf,
        "errors": errs,
    }


def main():
    db, gold_p, out = sys.argv[1:4]
    gold = json.loads(Path(gold_p).read_text())
    jobs = list(read_jobs(db))
    ev = [j for j in jobs if j["key"] in gold]
    body = {j["key"]: j["description"] + "\n" + j["requirement"] for j in jobs}
    g = [gold[j["key"]] for j in ev]
    titles = [j["title"] for j in ev]
    res = [report("rules", g, [classify(j["title"], body[j["key"]]) for j in ev], titles)]
    if "--lr" in sys.argv:
        pool = [j for j in jobs if j["key"] not in gold]
        y = [classify(j["title"], body[j["key"]]) for j in pool]
        vec = TfidfVectorizer(analyzer="char_wb", ngram_range=(2, 4), min_df=2)
        x = vec.fit_transform([j["title"] for j in pool])
        clf = LogisticRegression(max_iter=2000, C=4.0).fit(x, y)
        pred = list(clf.predict(vec.transform(titles)))
        r = report("tfidf_lr_weak", g, pred, titles)
        r["train_n"] = len(pool)
        r["train_label_dist"] = dict(Counter(y))
        res.append(r)
    Path(out).write_text(json.dumps(res, ensure_ascii=False, indent=1))
    for r in res:
        print(r["name"], r["n"], r["accuracy"], r["macro_f1"], r["macro_f1_excl_other"])


main()
