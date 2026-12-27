"""Export the Databricks serving tables to data/snapshot.json, then load it.

The web server never talks to Databricks, so it holds no Databricks credentials.
"""
import json

from django.conf import settings
from django.core.management import call_command
from django.core.management.base import BaseCommand, CommandError

QUERIES = {
    "products": "SELECT product_id AS slug, brand, model_name AS name, form_factor, price_tier, "
                "anc, battery_hours, ecosystem, specs_verified, "
                "COALESCE(amazon_asin, '') AS amazon_asin "
                "FROM {c}.serving.gold_product ORDER BY slug",
    "scores": "SELECT product_id AS slug, aspect_id AS aspect, score, source_count, "
              "evidence_count, newest_evidence_on, confidence, is_publishable "
              "FROM {c}.serving.gold_scorecard ORDER BY slug, aspect",
    "buzz": "SELECT product_id AS slug, source_id, metric, geo, match_grain, external_id, "
            "value_28d, value_prev_28d, as_of FROM {c}.serving.gold_buzz ORDER BY slug",
    "weights": "SELECT use_case, aspect_id AS aspect, weight "
               "FROM {c}.reference.dim_use_case_weight ORDER BY use_case, aspect",
}
CASTS = {"BOOLEAN": lambda v: v == "true", "INT": int, "LONG": int, "DOUBLE": float}


class Command(BaseCommand):
    help = "Refresh the app from Databricks."

    def add_arguments(self, parser):
        parser.add_argument("--profile", required=True)
        parser.add_argument("--warehouse", required=True)
        parser.add_argument("--catalog", default="wireless_choice")

    def handle(self, *args, profile, warehouse, catalog, **options):
        from databricks.sdk import WorkspaceClient

        client = WorkspaceClient(profile=profile)
        snapshot = {}
        for key, sql in QUERIES.items():
            resp = client.statement_execution.execute_statement(
                warehouse_id=warehouse, statement=sql.format(c=catalog), wait_timeout="50s")
            if resp.status.state.value != "SUCCEEDED":
                raise CommandError(f"{key}: {resp.status.state.value} {resp.status.error}")
            columns = resp.manifest.schema.columns
            snapshot[key] = [
                {col.name: None if v is None else CASTS.get(col.type_name.value, str)(v)
                 for col, v in zip(columns, row)}
                for row in (resp.result.data_array or [])
            ]
        path = settings.BASE_DIR / "data" / "snapshot.json"
        path.write_text(json.dumps(snapshot, indent=1) + "\n")
        call_command("load_snapshot")
