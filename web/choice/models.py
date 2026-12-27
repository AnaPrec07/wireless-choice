"""Read models loaded from the Databricks serving layer, plus click tracking."""
from django.db import models

ASPECTS = {
    "sound": "Sound",
    "anc": "Noise cancelling",
    "comfort": "Comfort",
    "battery": "Battery",
    "mic": "Call quality",
    "reliability": "Reliability",
}


class Product(models.Model):
    slug = models.SlugField(unique=True)  # product_id in Databricks
    brand = models.CharField(max_length=60)
    name = models.CharField(max_length=120)
    form_factor = models.CharField(max_length=20)
    price_tier = models.CharField(max_length=10)
    anc = models.BooleanField(null=True)
    battery_hours = models.FloatField(null=True)
    ecosystem = models.CharField(max_length=10, default="any")
    specs_verified = models.BooleanField(default=False)
    amazon_asin = models.CharField(max_length=10, blank=True, default="")

    class Meta:
        ordering = ["brand", "name"]

    def __str__(self):
        return f"{self.brand} {self.name}"


class AspectScore(models.Model):
    product = models.ForeignKey(Product, related_name="scores", on_delete=models.CASCADE)
    aspect = models.CharField(max_length=20)
    score = models.FloatField()
    source_count = models.PositiveIntegerField()
    evidence_count = models.PositiveIntegerField(default=0)
    newest_evidence_on = models.DateField(null=True)
    confidence = models.CharField(max_length=10, default="low")
    is_publishable = models.BooleanField()

    class Meta:
        constraints = [models.UniqueConstraint(
            fields=["product", "aspect", "is_publishable"], name="one_score_per_aspect")]


class Buzz(models.Model):
    """One demand measure for a product. Measures are never added together."""
    product = models.ForeignKey(Product, related_name="buzz", on_delete=models.CASCADE)
    source_id = models.CharField(max_length=40)
    metric = models.CharField(max_length=40)
    geo = models.CharField(max_length=10)
    match_grain = models.CharField(max_length=20)
    external_id = models.CharField(max_length=120)
    value_28d = models.FloatField()
    value_prev_28d = models.FloatField(null=True)
    as_of = models.DateField()

    class Meta:
        constraints = [models.UniqueConstraint(
            fields=["product", "source_id", "metric", "geo", "external_id"], name="one_buzz")]

    @property
    def change_percent(self):
        if not self.value_prev_28d:
            return None
        return round(100 * (self.value_28d - self.value_prev_28d) / self.value_prev_28d)


class UseCaseWeight(models.Model):
    use_case = models.CharField(max_length=20)
    aspect = models.CharField(max_length=20)
    weight = models.PositiveIntegerField()


class SiteEvent(models.Model):
    """Anonymous. No IP, cookie or user id is stored."""
    event_type = models.CharField(max_length=20)  # campaign_visit | quiz_completed | outbound_click
    slug = models.SlugField(blank=True)
    campaign = models.CharField(max_length=40, blank=True)
    use_case = models.CharField(max_length=20, blank=True)
    budget = models.CharField(max_length=10, blank=True)
    form_factor = models.CharField(max_length=20, blank=True)
    phone = models.CharField(max_length=10, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
