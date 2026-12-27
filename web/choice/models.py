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
    slug = models.SlugField(unique=True)
    brand = models.CharField(max_length=60)
    name = models.CharField(max_length=120)
    form_factor = models.CharField(max_length=20)
    price_tier = models.CharField(max_length=10)
    anc = models.BooleanField()
    battery_hours = models.PositiveIntegerField()
    ecosystem = models.CharField(max_length=10)
    specs_verified = models.BooleanField(default=False)

    class Meta:
        ordering = ["brand", "name"]

    def __str__(self):
        return f"{self.brand} {self.name}"


class AspectScore(models.Model):
    product = models.ForeignKey(Product, related_name="scores", on_delete=models.CASCADE)
    aspect = models.CharField(max_length=20)
    score = models.FloatField()
    source_count = models.PositiveIntegerField()
    is_publishable = models.BooleanField()

    class Meta:
        constraints = [models.UniqueConstraint(
            fields=["product", "aspect", "is_publishable"], name="one_score_per_aspect")]


class Buzz(models.Model):
    product = models.OneToOneField(Product, related_name="buzz", on_delete=models.CASCADE)
    article = models.CharField(max_length=120)
    views_28d = models.PositiveIntegerField()
    views_prev_28d = models.PositiveIntegerField()
    as_of = models.DateField()

    @property
    def change_percent(self):
        if not self.views_prev_28d:
            return None
        return round(100 * (self.views_28d - self.views_prev_28d) / self.views_prev_28d)


class OutboundClick(models.Model):
    """No IP, cookie or user id is stored."""
    slug = models.SlugField()
    campaign = models.CharField(max_length=40, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
