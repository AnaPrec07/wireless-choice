"""Build the wireless_choice lakehouse: reference -> market -> reviews -> serving.

Runs as a serverless Lakeflow Job task. `spark` is provided by the runtime.
"""
import csv
import datetime as dt
import json
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

from pyspark.sql import SparkSession

spark = SparkSession.builder.getOrCreate()
CATALOG = sys.argv[1] if len(sys.argv) > 1 else "wireless_choice"
DATA = Path(sys.argv[2]) if len(sys.argv) > 2 else Path.cwd().parent / "data"

# Schemas are the business domains. The medallion layer is the table prefix.
SCHEMAS = {
    "reference": "Product catalog and source registry",
    "market": "Demand signals (buzz). Popularity, never quality",
    "reviews": "Per-aspect quality evidence",
    "serving": "Publish-gated tables read by the web app",
}


def read_csv(name):
    with open(DATA / name, newline="") as f:
        return list(csv.DictReader(f))


def write(table, rows, schema, comment, tags):
    full = f"{CATALOG}.{table}"
    (spark.createDataFrame(rows, schema).write.mode("overwrite")
        .option("overwriteSchema", "true").saveAsTable(full))
    spark.sql(f"COMMENT ON TABLE {full} IS '{comment}'")
    tag(f"TABLE {full}", tags)


def tag(securable, tags):
    pairs = ", ".join(f"'{k}' = '{v}'" for k, v in tags.items())
    spark.sql(f"ALTER {securable} SET TAGS ({pairs})")


def pageviews(article, start, end):
    title = urllib.parse.quote(article.replace(" ", "_"), safe="")
    url = ("https://wikimedia.org/api/rest_v1/metrics/pageviews/per-article/"
           f"en.wikipedia/all-access/user/{title}/daily/{start:%Y%m%d}/{end:%Y%m%d}")
    req = urllib.request.Request(url, headers={"User-Agent": "wireless-choice-prototype/0.1"})
    with urllib.request.urlopen(req, timeout=30) as resp:
        return json.load(resp)["items"]


spark.sql(f"CREATE CATALOG IF NOT EXISTS {CATALOG}")
for name, comment in SCHEMAS.items():
    spark.sql(f"CREATE SCHEMA IF NOT EXISTS {CATALOG}.{name} COMMENT '{comment}'")
    tag(f"SCHEMA {CATALOG}.{name}", {"wc_domain": name, f"wc_{name}_domain": "true"})

products = read_csv("products.csv")
for p in products:
    p["anc"] = p["anc"] == "true"
    p["battery_hours"] = int(p["battery_hours"])
    p["specs_verified"] = False
write("reference.dim_product", products,
      "slug string, brand string, name string, form_factor string, price_tier string, "
      "anc boolean, battery_hours int, ecosystem string, wikipedia_article string, specs_verified boolean",
      "One row per headphone model. Specs are unverified until checked against the maker",
      {"wc_domain": "reference", "wc_layer": "silver", "wc_data_status": "unverified"})

sources = read_csv("sources.csv")
for s in sources:
    s["commercial_use"] = s["commercial_use"] == "true"
write("reference.dim_source", sources,
      "source_id string, name string, kind string, url string, license_status string, commercial_use boolean",
      "Source registry. commercial_use controls what may be published",
      {"wc_domain": "reference", "wc_layer": "silver", "wc_data_status": "verified"})

# Market: Wikipedia pageviews, last 90 days
end = dt.date.today() - dt.timedelta(days=2)
start = end - dt.timedelta(days=90)
raw, failed = [], []
for article in sorted({p["wikipedia_article"] for p in products if p["wikipedia_article"]}):
    try:
        for item in pageviews(article, start, end):
            raw.append({"article": article,
                        "view_date": dt.datetime.strptime(item["timestamp"][:8], "%Y%m%d").date(),
                        "views": item["views"]})
    except urllib.error.URLError as exc:
        failed.append(f"{article}: {exc}")
    time.sleep(1)
for line in failed:
    print("pageviews skipped ->", line)
if not raw:
    raise RuntimeError("No pageviews fetched; keeping the previous market tables")
write("market.bronze_wiki_pageviews", raw, "article string, view_date date, views long",
      "Raw daily Wikipedia pageviews",
      {"wc_domain": "market", "wc_layer": "bronze", "wc_data_status": "verified"})

reviews = read_csv("aspect_scores.csv")
for r in reviews:
    r["score"] = float(r["score"])
write("reviews.silver_aspect_scores", reviews,
      "slug string, aspect string, score double, source_id string, evidence_url string",
      "One score per product, aspect and source, on a 0-10 scale",
      {"wc_domain": "reviews", "wc_layer": "silver", "wc_data_status": "sample"})

# Serving: the publish gate. is_publishable comes from the source registry.
spark.sql(f"""
CREATE OR REPLACE TABLE {CATALOG}.serving.gold_scorecard
COMMENT 'Average score per product and aspect. Rows with is_publishable=false are development data' AS
SELECT r.slug, r.aspect, ROUND(AVG(r.score), 1) AS score, COUNT(*) AS source_count,
       s.commercial_use AS is_publishable
FROM {CATALOG}.reviews.silver_aspect_scores r
JOIN {CATALOG}.reference.dim_source s USING (source_id)
GROUP BY r.slug, r.aspect, s.commercial_use
""")
spark.sql(f"""
CREATE OR REPLACE TABLE {CATALOG}.serving.gold_buzz
COMMENT 'Wikipedia views, last 28 days against the 28 before. Article level, may cover a product line' AS
WITH latest AS (SELECT MAX(view_date) AS d FROM {CATALOG}.market.bronze_wiki_pageviews)
SELECT p.slug, p.wikipedia_article AS article,
  SUM(CASE WHEN v.view_date > date_sub(l.d, 28) THEN v.views ELSE 0 END) AS views_28d,
  SUM(CASE WHEN v.view_date <= date_sub(l.d, 28) AND v.view_date > date_sub(l.d, 56)
      THEN v.views ELSE 0 END) AS views_prev_28d,
  l.d AS as_of
FROM {CATALOG}.reference.dim_product p
JOIN {CATALOG}.market.bronze_wiki_pageviews v ON v.article = p.wikipedia_article
CROSS JOIN latest l
GROUP BY p.slug, p.wikipedia_article, l.d
""")
for t in ("gold_scorecard", "gold_buzz"):
    tag(f"TABLE {CATALOG}.serving.{t}", {"wc_domain": "serving", "wc_layer": "gold",
        "wc_data_status": "sample" if t == "gold_scorecard" else "verified"})
print("done")
