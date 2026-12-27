-- Wireless Choice data model. build.py runs this file on every job run.
-- Primary and foreign keys are informational in Unity Catalog: build.py checks them.
-- Comments must not contain a semicolon at the end of a line.

CREATE CATALOG IF NOT EXISTS wireless_choice;
CREATE SCHEMA IF NOT EXISTS wireless_choice.reference;
CREATE SCHEMA IF NOT EXISTS wireless_choice.market;
CREATE SCHEMA IF NOT EXISTS wireless_choice.reviews;
CREATE SCHEMA IF NOT EXISTS wireless_choice.commerce;
CREATE SCHEMA IF NOT EXISTS wireless_choice.serving;

-- ============ reference ============
CREATE TABLE IF NOT EXISTS wireless_choice.reference.dim_source (
  source_id STRING NOT NULL,
  name STRING NOT NULL,
  kind STRING NOT NULL COMMENT 'quality | demand | spec | safety | behavior',
  license_status STRING NOT NULL COMMENT 'owned | open | approved | pending | link_only | sample',
  can_publish BOOLEAN NOT NULL,
  can_derive BOOLEAN NOT NULL COMMENT 'May we compute scores or metrics from it',
  can_use_ai BOOLEAN NOT NULL,
  retention_days INT COMMENT 'NULL means no limit',
  terms_url STRING,
  terms_checked_on DATE,
  CONSTRAINT pk_source PRIMARY KEY (source_id)
);

CREATE TABLE IF NOT EXISTS wireless_choice.reference.dim_product (
  product_id STRING NOT NULL COMMENT 'Stable slug, never reused',
  brand STRING NOT NULL,
  model_name STRING NOT NULL,
  product_line STRING,
  form_factor STRING NOT NULL COMMENT 'over-ear | on-ear | earbuds',
  price_tier STRING NOT NULL COMMENT 'Our own band. Never an Amazon price',
  released_on DATE,
  successor_product_id STRING,
  is_active BOOLEAN NOT NULL,
  CONSTRAINT pk_product PRIMARY KEY (product_id)
);

CREATE TABLE IF NOT EXISTS wireless_choice.reference.map_product_external (
  product_id STRING NOT NULL,
  source_id STRING NOT NULL,
  external_id STRING NOT NULL COMMENT 'Article title, search term, video id, ASIN',
  match_grain STRING NOT NULL COMMENT 'model | product_line | brand',
  verified_on DATE,
  CONSTRAINT pk_map PRIMARY KEY (product_id, source_id, external_id),
  CONSTRAINT fk_map_product FOREIGN KEY (product_id) REFERENCES wireless_choice.reference.dim_product,
  CONSTRAINT fk_map_source FOREIGN KEY (source_id) REFERENCES wireless_choice.reference.dim_source
);

CREATE TABLE IF NOT EXISTS wireless_choice.reference.dim_aspect (
  aspect_id STRING NOT NULL,
  label STRING NOT NULL,
  CONSTRAINT pk_aspect PRIMARY KEY (aspect_id)
);

CREATE TABLE IF NOT EXISTS wireless_choice.reference.dim_use_case_weight (
  use_case STRING NOT NULL,
  aspect_id STRING NOT NULL,
  weight INT NOT NULL,
  CONSTRAINT pk_weight PRIMARY KEY (use_case, aspect_id),
  CONSTRAINT fk_weight_aspect FOREIGN KEY (aspect_id) REFERENCES wireless_choice.reference.dim_aspect
);

CREATE TABLE IF NOT EXISTS wireless_choice.reference.fact_product_spec (
  product_id STRING NOT NULL,
  attribute STRING NOT NULL COMMENT 'battery_hours_anc_on, weight_g, codec, ip_rating, ...',
  value_text STRING NOT NULL,
  value_number DOUBLE,
  source_id STRING NOT NULL,
  source_url STRING,
  verified_on DATE COMMENT 'NULL means unverified',
  CONSTRAINT pk_spec PRIMARY KEY (product_id, attribute, source_id),
  CONSTRAINT fk_spec_product FOREIGN KEY (product_id) REFERENCES wireless_choice.reference.dim_product,
  CONSTRAINT fk_spec_source FOREIGN KEY (source_id) REFERENCES wireless_choice.reference.dim_source
);

-- ============ market: raw per source, then one conformed fact ============
CREATE TABLE IF NOT EXISTS wireless_choice.market.bronze_api_response (
  source_id STRING NOT NULL,
  request_key STRING NOT NULL COMMENT 'Endpoint and parameters, no credentials',
  ingested_at TIMESTAMP NOT NULL,
  payload STRING NOT NULL,
  expires_at TIMESTAMP COMMENT 'ingested_at + dim_source.retention_days'
) CLUSTER BY (source_id, ingested_at);

CREATE TABLE IF NOT EXISTS wireless_choice.market.silver_demand_signal (
  source_id STRING NOT NULL,
  external_id STRING NOT NULL,
  metric STRING NOT NULL COMMENT 'pageviews | search_interest_index | search_impressions | search_clicks',
  geo STRING NOT NULL COMMENT 'GLOBAL, US, US-UT',
  signal_date DATE NOT NULL,
  value DOUBLE NOT NULL,
  comparison_group STRING NOT NULL COMMENT 'Only values in the same group are comparable',
  ingested_at TIMESTAMP NOT NULL,
  CONSTRAINT pk_demand PRIMARY KEY (source_id, external_id, metric, geo, signal_date, comparison_group),
  CONSTRAINT fk_demand_source FOREIGN KEY (source_id) REFERENCES wireless_choice.reference.dim_source
) CLUSTER BY (external_id, signal_date);

-- ============ reviews ============
CREATE TABLE IF NOT EXISTS wireless_choice.reviews.silver_review_item (
  review_id STRING NOT NULL,
  source_id STRING NOT NULL,
  product_id STRING NOT NULL,
  author STRING COMMENT 'Publication or channel, not private people',
  url STRING,
  title STRING,
  published_on DATE,
  retrieved_at TIMESTAMP NOT NULL,
  expires_at TIMESTAMP,
  CONSTRAINT pk_review PRIMARY KEY (review_id),
  CONSTRAINT fk_review_source FOREIGN KEY (source_id) REFERENCES wireless_choice.reference.dim_source,
  CONSTRAINT fk_review_product FOREIGN KEY (product_id) REFERENCES wireless_choice.reference.dim_product
) CLUSTER BY (product_id);

CREATE TABLE IF NOT EXISTS wireless_choice.reviews.silver_aspect_evidence (
  review_id STRING NOT NULL,
  aspect_id STRING NOT NULL,
  score DOUBLE NOT NULL COMMENT 'Normalized 0-10',
  note STRING COMMENT 'Our own words, not copied text',
  method STRING NOT NULL COMMENT 'hands_on | editor | model | sample',
  method_version STRING,
  confidence DOUBLE,
  CONSTRAINT pk_evidence PRIMARY KEY (review_id, aspect_id, method),
  CONSTRAINT fk_evidence_review FOREIGN KEY (review_id) REFERENCES wireless_choice.reviews.silver_review_item,
  CONSTRAINT fk_evidence_aspect FOREIGN KEY (aspect_id) REFERENCES wireless_choice.reference.dim_aspect
);

-- ============ commerce: first-party behaviour, no personal data ============
CREATE TABLE IF NOT EXISTS wireless_choice.commerce.silver_site_event (
  event_id STRING NOT NULL,
  occurred_at TIMESTAMP NOT NULL,
  event_type STRING NOT NULL COMMENT 'campaign_visit | quiz_completed | outbound_click',
  product_id STRING,
  campaign STRING,
  use_case STRING,
  budget STRING,
  form_factor STRING,
  phone STRING,
  CONSTRAINT pk_event PRIMARY KEY (event_id)
) CLUSTER BY (occurred_at);

-- ============ serving: rebuilt each run, the only tables the app reads ============
CREATE TABLE IF NOT EXISTS wireless_choice.serving.gold_product (
  product_id STRING NOT NULL,
  brand STRING NOT NULL,
  model_name STRING NOT NULL,
  form_factor STRING NOT NULL,
  price_tier STRING NOT NULL,
  anc BOOLEAN,
  battery_hours DOUBLE,
  ecosystem STRING,
  specs_verified BOOLEAN NOT NULL,
  amazon_asin STRING COMMENT 'Entered by hand, for links only',
  CONSTRAINT pk_gold_product PRIMARY KEY (product_id)
);

CREATE TABLE IF NOT EXISTS wireless_choice.serving.gold_scorecard (
  product_id STRING NOT NULL,
  aspect_id STRING NOT NULL,
  is_publishable BOOLEAN NOT NULL,
  score DOUBLE NOT NULL,
  source_count INT NOT NULL,
  evidence_count INT NOT NULL,
  newest_evidence_on DATE,
  confidence STRING NOT NULL COMMENT 'low | medium | high',
  CONSTRAINT pk_scorecard PRIMARY KEY (product_id, aspect_id, is_publishable)
);

CREATE TABLE IF NOT EXISTS wireless_choice.serving.gold_buzz (
  product_id STRING NOT NULL,
  source_id STRING NOT NULL,
  metric STRING NOT NULL,
  geo STRING NOT NULL,
  match_grain STRING NOT NULL COMMENT 'Shown to readers when not model',
  external_id STRING NOT NULL,
  value_28d DOUBLE NOT NULL,
  value_prev_28d DOUBLE,
  as_of DATE NOT NULL,
  CONSTRAINT pk_buzz PRIMARY KEY (product_id, source_id, metric, geo, external_id)
);
