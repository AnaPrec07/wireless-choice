# Build notes

## Flow

    Wikimedia API -> fetch_pageviews.py (your machine) -> raw JSON lines
    input files -> Databricks job (serverless) -> Unity Catalog
    serving tables -> sync_from_databricks -> web/data/snapshot.json -> Django -> Lightsail

The web server holds no Databricks credentials.

## Data model

See [data_model.md](data_model.md). Tables are defined in `databricks/model/schema.sql`.
Domains: reference, market, reviews, commerce, serving. Governed tags: `wc_domain`, `wc_layer`,
`wc_data_status`, plus one `wc_<domain>_domain` tag behind each Unity Catalog domain (Beta API).

**Publish gate:** `dim_source.can_publish` sets `is_publishable`. Production hides everything else.

## Input files (`databricks/data/`)

| File | Contents |
|---|---|
| products.csv, product_specs.csv | Models and their specs |
| product_external.csv | Each product's name in each source (add Amazon ASINs here, source `amazon`) |
| sources.csv | Sources and what each permits |
| aspects.csv, use_case_weights.csv | Quiz ranking settings |
| aspect_scores.csv | Scores (currently made up) |
| pageviews_raw.jsonl | Written by fetch_pageviews.py |

## Run

    ./databricks/setup_governance.sh dev          # once
    python3 databricks/src/fetch_pageviews.py
    (cd databricks && databricks bundle deploy -p dev && databricks bundle run wireless_choice_daily -p dev)
    cd web
    uv venv .venv && uv pip install -p .venv -r requirements-dev.txt
    export DJANGO_DEBUG=true
    .venv/bin/python manage.py migrate
    .venv/bin/python manage.py sync_from_databricks --profile dev --warehouse <warehouse-id>
    .venv/bin/python manage.py test choice
    .venv/bin/python manage.py runserver

Deploy: see the header of `deploy/lightsail.sh`.

## Before going public

1. Replace `databricks/data/aspect_scores.csv` with real scores under a source marked
   `can_publish=true` (your own hands-on or editorial notes, source_id `editorial`,
   method `hands_on` or `editor`).
2. Check every spec in `product_specs.csv` against the maker's page and fill in `verified_on`.
3. Move off Databricks Free Edition if this workspace is on it (non-commercial only).

## Known gaps

- Scores are made up and specs are unverified.
- No separate read-only service principal or grants yet; sync uses your own login.
- The job schedule is paused, and pageviews are fetched by hand.
- Click counts live in the container and reset on each deploy (the log lines remain).
- Pageviews cover only products with a Wikipedia article, often a whole product line.
