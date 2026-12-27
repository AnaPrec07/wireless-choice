"""Build the wireless_choice lakehouse from the files in ../data.

Table definitions live in ../model/schema.sql. Runs as a serverless Lakeflow Job
task, where `spark` is provided by the runtime.
"""
import csv
import datetime as dt
import json
import re
import sys
from pathlib import Path

from pyspark.sql import SparkSession

spark = SparkSession.builder.getOrCreate()
CATALOG = sys.argv[1] if len(sys.argv) > 1 else "wireless_choice"
DATA = Path(sys.argv[2]) if len(sys.argv) > 2 else Path.cwd().parent / "data"
NOW = dt.datetime.now(dt.timezone.utc)

DOMAINS = ["reference", "market", "reviews", "commerce", "serving"]

# table: (layer, data status)
TABLES = {
    "reference.dim_source": ("silver", "verified"),
    "reference.dim_product": ("silver", "unverified"),
    "reference.map_product_external": ("silver", "unverified"),
    "reference.dim_aspect": ("silver", "verified"),
    "reference.dim_use_case_weight": ("silver", "verified"),
    "reference.fact_product_spec": ("silver", "unverified"),
    "market.bronze_api_response": ("bronze", "verified"),
    "market.silver_demand_signal": ("silver", "verified"),
    "reviews.silver_review_item": ("silver", "sample"),
    "reviews.silver_aspect_evidence": ("silver", "sample"),
    "commerce.silver_site_event": ("silver", "verified"),
    "serving.gold_product": ("gold", "unverified"),
    "serving.gold_scorecard": ("gold", "sample"),
    "serving.gold_buzz": ("gold", "verified"),
}

# Tables from the first prototype that reuse a name, and a column only the new shape has.
LEGACY = {
    "reference.dim_source": "can_publish",
    "reference.dim_product": "product_id",
    "serving.gold_scorecard": "product_id",
    "serving.gold_buzz": "product_id",
}


def read_csv(name):
    with open(DATA / name, newline="") as f:
        return [{k: (v if v != "" else None) for k, v in row.items()} for row in csv.DictReader(f)]


def typed(rows, **casts):
    for row in rows:
        for column, cast in casts.items():
            if row[column] is not None:
                row[column] = cast(row[column])
    return rows


def boolean(value):
    if value not in ("true", "false"):
        raise ValueError(f"expected true or false, got {value!r}")
    return value == "true"


def check_keys(name, rows, key, **references):
    """Unity Catalog does not enforce keys, so fail before anything is loaded."""
    seen = set()
    for row in rows:
        values = tuple(row[k] for k in key)
        if None in values or values in seen:
            raise ValueError(f"{name}: missing or duplicate key {values}")
        seen.add(values)
        for column, allowed in references.items():
            if row[column] not in allowed:
                raise ValueError(f"{name}: unknown {column} {row[column]!r}")


def frame(table, rows):
    return spark.createDataFrame(rows, schema=spark.table(f"{CATALOG}.{table}").schema)


def load(table, rows):
    """Replace the contents, keeping the table's definition."""
    frame(table, rows).write.insertInto(f"{CATALOG}.{table}", overwrite=True)


def overwrite(table, query):
    spark.sql(f"INSERT OVERWRITE {CATALOG}.{table} BY NAME {query.replace('{c}', CATALOG)}")


def tag(securable, tags):
    pairs = ", ".join(f"'{k}' = '{v}'" for k, v in tags.items())
    spark.sql(f"ALTER {securable} SET TAGS ({pairs})")


# ---------- read and validate every input before touching a table ----------
sources = typed(read_csv("sources.csv"), can_publish=boolean, can_derive=boolean,
                can_use_ai=boolean, retention_days=int, terms_checked_on=dt.date.fromisoformat)
products = typed(read_csv("products.csv"), released_on=dt.date.fromisoformat, is_active=boolean)
aspects = read_csv("aspects.csv")
weights = typed(read_csv("use_case_weights.csv"), weight=int)
specs = typed(read_csv("product_specs.csv"), value_number=float, verified_on=dt.date.fromisoformat)
external = typed(read_csv("product_external.csv"), verified_on=dt.date.fromisoformat)
scores = typed(read_csv("aspect_scores.csv"), score=float, published_on=dt.date.fromisoformat)
with open(DATA / "pageviews_raw.jsonl") as f:
    responses = [json.loads(line) for line in f]

source_by_id = {s["source_id"]: s for s in sources}
product_ids = {p["product_id"] for p in products}
aspect_ids = {a["aspect_id"] for a in aspects}
check_keys("sources", sources, ["source_id"])
check_keys("products", products, ["product_id"])
check_keys("aspects", aspects, ["aspect_id"])
check_keys("weights", weights, ["use_case", "aspect_id"], aspect_id=aspect_ids)
check_keys("specs", specs, ["product_id", "attribute", "source_id"],
           product_id=product_ids, source_id=source_by_id)
check_keys("external ids", external, ["product_id", "source_id", "external_id"],
           product_id=product_ids, source_id=source_by_id)
check_keys("scores", scores, ["product_id", "aspect_id", "source_id", "method"],
           product_id=product_ids, aspect_id=aspect_ids, source_id=source_by_id)
if any(not 0 <= s["score"] <= 10 for s in scores):
    raise ValueError("scores must be between 0 and 10")


def expires(source_id, retrieved_at):
    days = source_by_id[source_id]["retention_days"]
    return retrieved_at + dt.timedelta(days=days) if days else None


# One review item per source and product (or per URL, when there is one).
reviews, evidence = {}, []
for s in scores:
    review_id = ":".join(filter(None, [s["source_id"], s["product_id"], s["url"]]))
    reviews[review_id] = {
        "review_id": review_id, "source_id": s["source_id"], "product_id": s["product_id"],
        "author": None, "url": s["url"], "title": None, "published_on": s["published_on"],
        "retrieved_at": NOW, "expires_at": expires(s["source_id"], NOW)}
    evidence.append({"review_id": review_id, "aspect_id": s["aspect_id"], "score": s["score"],
                     "note": s["note"], "method": s["method"], "method_version": None,
                     "confidence": None})

bronze, demand = [], {}
for r in responses:
    ingested = dt.datetime.fromisoformat(r["ingested_at"])
    bronze.append({"source_id": r["source_id"], "request_key": r["request_key"],
                   "ingested_at": ingested, "payload": r["payload"],
                   "expires_at": expires(r["source_id"], ingested)})
    for item in json.loads(r["payload"])["items"]:
        day = dt.datetime.strptime(item["timestamp"][:8], "%Y%m%d").date()
        demand[(r["external_id"], day)] = {
            "source_id": r["source_id"], "external_id": r["external_id"], "metric": "pageviews",
            "geo": "GLOBAL", "signal_date": day, "value": float(item["views"]),
            "comparison_group": "en.wikipedia", "ingested_at": ingested}
if not demand:
    raise ValueError("no demand data; keeping the current tables")

# ---------- structure ----------
for table, new_column in LEGACY.items():
    full = f"{CATALOG}.{table}"
    if spark.catalog.tableExists(full) and new_column not in spark.table(full).columns:
        print("replacing prototype table", full)
        spark.sql(f"DROP TABLE {full}")

ddl = (DATA.parent / "model" / "schema.sql").read_text().replace("wireless_choice", CATALOG)
ddl = re.sub(r"(?m)^--.*$", "", ddl)
for statement in re.split(r";\s*\n", ddl):
    if statement.strip():
        spark.sql(statement)

# ---------- load ----------
for table, rows in [
    ("reference.dim_source", sources), ("reference.dim_product", products),
    ("reference.dim_aspect", aspects), ("reference.dim_use_case_weight", weights),
    ("reference.fact_product_spec", specs), ("reference.map_product_external", external),
    ("reviews.silver_review_item", list(reviews.values())),
    ("reviews.silver_aspect_evidence", evidence),
    ("market.silver_demand_signal", list(demand.values())),
]:
    load(table, rows)

# Bronze is append-only, so re-running the job does not duplicate a response.
frame("market.bronze_api_response", bronze).createOrReplaceTempView("incoming")
spark.sql(f"""
MERGE INTO {CATALOG}.market.bronze_api_response t USING incoming i
ON t.source_id = i.source_id AND t.request_key = i.request_key AND t.ingested_at = i.ingested_at
WHEN NOT MATCHED THEN INSERT *
""")
for table in ("market.bronze_api_response", "reviews.silver_review_item"):
    spark.sql(f"DELETE FROM {CATALOG}.{table} WHERE expires_at < current_timestamp()")

# ---------- serving ----------
overwrite("serving.gold_product", """
WITH spec AS (
  SELECT product_id,
    MAX(CASE WHEN attribute = 'anc' THEN value_text = 'true' END) AS anc,
    MAX(CASE WHEN attribute = 'battery_hours_anc_on' THEN value_number END) AS battery_hours,
    MAX(CASE WHEN attribute = 'ecosystem' THEN value_text END) AS ecosystem,
    COUNT(*) = COUNT(verified_on) AS specs_verified
  FROM {c}.reference.fact_product_spec GROUP BY product_id),
asin AS (
  SELECT product_id, MIN(external_id) AS amazon_asin
  FROM {c}.reference.map_product_external WHERE source_id = 'amazon' GROUP BY product_id)
SELECT p.product_id, p.brand, p.model_name, p.form_factor, p.price_tier, s.anc, s.battery_hours,
  s.ecosystem, COALESCE(s.specs_verified, false) AS specs_verified, a.amazon_asin
FROM {c}.reference.dim_product p
LEFT JOIN spec s USING (product_id)
LEFT JOIN asin a USING (product_id)
WHERE p.is_active
""")
overwrite("serving.gold_scorecard", """
SELECT r.product_id, e.aspect_id, s.can_publish AS is_publishable,
  ROUND(AVG(e.score), 1) AS score,
  COUNT(DISTINCT r.source_id) AS source_count,
  COUNT(*) AS evidence_count,
  MAX(COALESCE(r.published_on, CAST(r.retrieved_at AS DATE))) AS newest_evidence_on,
  CASE WHEN COUNT(DISTINCT r.source_id) >= 3 AND BOOL_OR(e.method = 'hands_on') THEN 'high'
       WHEN COUNT(DISTINCT r.source_id) >= 2 THEN 'medium' ELSE 'low' END AS confidence
FROM {c}.reviews.silver_aspect_evidence e
JOIN {c}.reviews.silver_review_item r USING (review_id)
JOIN {c}.reference.dim_source s USING (source_id)
WHERE s.can_derive
GROUP BY r.product_id, e.aspect_id, s.can_publish
""")
overwrite("serving.gold_buzz", """
WITH latest AS (
  SELECT source_id, metric, geo, MAX(signal_date) AS d
  FROM {c}.market.silver_demand_signal GROUP BY source_id, metric, geo)
SELECT m.product_id, v.source_id, v.metric, v.geo, m.match_grain, m.external_id,
  SUM(CASE WHEN v.signal_date > date_sub(l.d, 28) THEN v.value ELSE 0 END) AS value_28d,
  SUM(CASE WHEN v.signal_date <= date_sub(l.d, 28) AND v.signal_date > date_sub(l.d, 56)
      THEN v.value END) AS value_prev_28d,
  l.d AS as_of
FROM {c}.reference.map_product_external m
JOIN {c}.market.silver_demand_signal v USING (source_id, external_id)
JOIN latest l ON l.source_id = v.source_id AND l.metric = v.metric AND l.geo = v.geo
JOIN {c}.reference.dim_source s ON s.source_id = v.source_id AND s.can_publish
GROUP BY m.product_id, v.source_id, v.metric, v.geo, m.match_grain, m.external_id, l.d
""")

# ---------- governance ----------
for domain in DOMAINS:
    tag(f"SCHEMA {CATALOG}.{domain}", {"wc_domain": domain, f"wc_{domain}_domain": "true"})
for table, (layer, status) in TABLES.items():
    tag(f"TABLE {CATALOG}.{table}", {"wc_domain": table.split(".")[0], "wc_layer": layer,
                                     "wc_data_status": status})
print("done")
