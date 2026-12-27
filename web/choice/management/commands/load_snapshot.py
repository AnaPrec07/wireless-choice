import json

from django.conf import settings
from django.core.management.base import BaseCommand
from django.db import transaction

from choice.models import AspectScore, Buzz, Product, UseCaseWeight


class Command(BaseCommand):
    help = "Load data/snapshot.json (exported from Databricks) into the app database."

    @transaction.atomic
    def handle(self, *args, **options):
        data = json.loads((settings.BASE_DIR / "data" / "snapshot.json").read_text())
        if not data["products"]:
            raise ValueError("Snapshot has no products; keeping current data")
        Product.objects.all().delete()  # cascades to scores and buzz
        UseCaseWeight.objects.all().delete()
        UseCaseWeight.objects.bulk_create(UseCaseWeight(**w) for w in data["weights"])
        ids = {}
        for p in data["products"]:
            ids[p["slug"]] = Product.objects.create(**p)
        AspectScore.objects.bulk_create(
            AspectScore(product=ids[s.pop("slug")], **s) for s in data["scores"])
        Buzz.objects.bulk_create(Buzz(product=ids[b.pop("slug")], **b) for b in data["buzz"])
        self.stdout.write(f"Loaded {len(ids)} products")
