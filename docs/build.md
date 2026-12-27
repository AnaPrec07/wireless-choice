# Build notes

## Flow

    Wikimedia API -> fetch_pageviews.py (your machine) -> CSV
    CSVs -> Databricks job (serverless) -> Unity Catalog
    serving tables -> sync_from_databricks -> web/data/snapshot.json -> Django -> Lightsail

The web server holds no Databricks credentials.

## Data model (catalog `wireless_choice`)

| Domain (schema) | Table | Grain |
|---|---|---|
| reference | dim_product | headphone model |
| reference | dim_source | data source, with license status |
| market | bronze_wiki_pageviews | article per day |
| reviews | silver_aspect_scores | product, aspect, source |
| serving | gold_scorecard | product, aspect, publishable flag |
| serving | gold_buzz | product |

Governed tags: `wc_domain`, `wc_layer`, `wc_data_status` (sample, unverified, verified),
plus one `wc_<domain>_domain` tag behind each Unity Catalog domain (a Beta API).

**Publish gate:** `dim_source.commercial_use` sets `is_publishable`. Production hides everything else.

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
   `commercial_use=true` (your own hands-on or editorial notes, source_id `editorial`).
2. Check every spec in `products.csv` against the maker's page, then set `specs_verified`.
3. Move off Databricks Free Edition if this workspace is on it (non-commercial only).

## Known gaps

- Scores are made up and specs are unverified.
- No separate read-only service principal or grants yet; sync uses your own login.
- The job schedule is paused, and pageviews are fetched by hand.
- Click counts live in the container and reset on each deploy (the log lines remain).
- Pageviews cover only products with a Wikipedia article, often a whole product line.
