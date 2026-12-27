# Data model

Table definitions: [databricks/model/schema.sql](../databricks/model/schema.sql).
`build.py` creates and fills these tables in the `wireless_choice` catalog.

## Principles

1. **The source's terms are data.** What may be published, derived, sent to AI or kept is stored in `dim_source`.
2. **One product id, many external ids.** Every source names headphones differently, at different grains.
3. **Quality and demand never share a table.**
4. **Evidence before scores.** Every score traces to a dated item with a URL or a hands-on note.
5. **Small data.** No partitioning; liquid clustering on the growing tables only.

## Diagram

```mermaid
erDiagram
  dim_product ||--o{ map_product_external : "known as"
  dim_source ||--o{ map_product_external : names
  dim_product ||--o{ fact_product_spec : has
  dim_source ||--o{ fact_product_spec : states
  dim_source ||--o{ silver_demand_signal : measures
  map_product_external }o..o{ silver_demand_signal : "matched on external_id"
  dim_product ||--o{ silver_review_item : "reviewed in"
  dim_source ||--o{ silver_review_item : supplies
  silver_review_item ||--o{ silver_aspect_evidence : contains
  dim_aspect ||--o{ silver_aspect_evidence : rates
  dim_aspect ||--o{ dim_use_case_weight : weighted
  dim_product ||--o{ silver_site_event : "clicked in"
  dim_product ||--|| gold_product : serves
  dim_product ||--o{ gold_scorecard : serves
  dim_product ||--o{ gold_buzz : serves
```

## Sources

| Source | Status | Grain | Lands in | Rule |
|---|---|---|---|---|
| Own hands-on and editorial notes | Owned | review, aspect | review_item, aspect_evidence | The first publishable quality data |
| Manufacturer pages | Link and cite facts | model, attribute | fact_product_spec | Record URL and check date |
| Wikipedia pageviews | Open, in use | article, day | demand_signal | Often a product line, not a model |
| Google Search Console | Needs a live site | query, country, day | demand_signal | Country level, not state |
| Google Trends | Alpha, pending | term, region, day | demand_signal | Relative index: compare only within a `comparison_group` |
| YouTube Data API | Pending | video | bronze, review_item | Expire stored data; no derived scores without approval |
| RTINGS and review sites | Link only | article | review_item | No extraction without permission |
| Amazon | Links only | ASIN | map_product_external | No prices, ratings or reviews stored |
| Site events | Owned | event | silver_site_event | No IP, cookie or user id |
| Made-up scores | Development | product, aspect | review_item, aspect_evidence | `can_publish = false` |

Set each flag in `dim_source` from the current terms before loading that source.

## Rules the pipeline must enforce

- Keys are unique and references exist (Unity Catalog does not enforce them).
- A score reaches `gold_scorecard` only if its source has `can_derive`; it is publishable only with `can_publish`.
- AI extraction runs only on sources with `can_use_ai`.
- Rows past `expires_at` are deleted, then the table is vacuumed.
- `confidence`: low = one source, medium = two, high = three or more with one hands-on.

## What changed from the prototype

| Prototype | Now | Why |
|---|---|---|
| Specs are columns on `dim_product` | `fact_product_spec` | Each value has a source and check date |
| `wikipedia_article` column | `map_product_external` | Works for every source and records match grain |
| AirPods 4 gets the whole AirPods article as its buzz | `match_grain` on `gold_buzz` | Readers can see it covers a product line |
| `bronze_wiki_pageviews` | `bronze_api_response` + `silver_demand_signal` | New demand sources need no new tables |
| Score rows with an evidence URL | review item + aspect evidence | Dates, expiry and method are traceable |
| Weights hardcoded in `recommender.py` | `dim_use_case_weight` | Tunable without a code change |

## App database (Django SQLite)

Keeps read copies of `gold_product`, `gold_scorecard`, `gold_buzz` and `dim_use_case_weight`,
plus its own anonymous `SiteEvent` table. Nothing raw goes to the web server.

## Not done yet

- Site events are not exported to `commerce.silver_site_event`, which is empty. The deployed
  container's SQLite resets on each deploy, so this needs durable storage first.
- Sources marked pending or link-only have no loader.
- The prototype tables `market.bronze_wiki_pageviews` and `reviews.silver_aspect_scores`
  are unused and can be dropped.
- `dim_source.terms_checked_on` is empty: check each source's terms and record the date.
